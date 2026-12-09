import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import type { Comparison, DataSource, LicenceRecord, SourceLink } from '@/services/dataSources';
import { renderRoute, signIn } from '@/test/render';
import { server } from '@/test/server';

// An invented register: names, licences and figures are made up
const record: LicenceRecord = {
  name: 'Ghatte Khola HEP', capacity_mw: '24.500', river: 'Ghatte Khola', licence_no: 'AA-101',
  issue_bs: '2071-03-15', issue_ad: '2014-06-29', validity_bs: '2106-03-14', validity_ad: null,
  promoter: 'Ghatte Hydro Pvt. Ltd.', address: 'Kathmandu', latitude: '28.258333', longitude: '83.975000',
  district: 'Kaski', local_area: 'Lumle',
};

const source: DataSource = {
  key: 'doed_hydro_licence', label: 'DoED generation licences: hydro above 1 MW',
  publisher: 'Department of Electricity Development', url: 'https://doed.gov.np/pages/clhydromorethan1/', provider: 'doed',
  fields: ['generation_license_number', 'district', 'province'],
  last_fetch: null, current: null, links: { suggested: 1, confirmed: 1, rejected: 0 },
};
source.current = source.last_fetch = {
  id: 'snap-1', fetched_at: '2026-12-08T09:00:00Z', fetched_by: 'admin', status: 'ok', http_status: 200,
  source_updated_text: 'October 15, 2026', source_as_of: '2026-10-15', row_count: 3, declared_count: 3,
  declared_capacity_mw: '64.500', parsed_capacity_mw: '64.500', changes: { added: [], removed: [], changed: ['AA-101'] }, error: null,
};

// A second source: plants in operation, with their commercial operation date
const plants: DataSource = {
  ...source, key: 'doed_hydro_plants', label: 'DoED power plants in operation: hydro above 1 MW',
  url: 'https://doed.gov.np/pages/powerplantsmorethan1/', fields: [...source.fields, 'acod'],
  links: { suggested: 0, confirmed: 0, rejected: 0 },
};
const plant: LicenceRecord = {
  ...record, name: 'Rato Khola Plant', licence_no: '1_gtd', record_id: '1_gtd/Rato Khola Plant', shared_licence: true,
  district: null, districts: ['Kaski', 'Syangja'], cod_bs: '2060-04-01', cod_ad: '2003-07-17',
};

const link = (over: Partial<SourceLink>): SourceLink => ({
  id: 'l-1', source: source.key, external_id: 'AA-101', status: 'suggested', match_method: 'name_capacity', score: 0.9,
  reasons: { name: { hpms: 'Ghatte Khola Hydropower Project', source: 'Ghatte Khola HEP', similarity: 1 },
             capacity: { hpms: '24.5', source: '24.500', difference_pct: 0 } },
  suggested_at: '2026-12-08T09:00:00Z', decided_by: null, decided_at: null, note: null,
  project: { id: 'p-1', code: 'GS-001', name: 'Ghatte Khola Hydropower Project', capacity_mw: '24.5' }, record, ...over,
});

const comparison: Comparison = {
  link_id: 'l-2', source: source.key, snapshot_id: 'snap-1', source_as_of: '2026-10-15', external_id: 'AA-101', record,
  project: { id: 'p-1', name: 'Ghatte Khola Hydropower Project', code: 'GS-001', capacity_mw: '24.5' },
  fields: [
    { field_key: 'generation_license_number', label: 'Generation licence number', current: 'AA-101', official: 'AA-101',
      current_label: null, official_label: null, state: 'same', note: null, provenance: null },
    { field_key: 'province', label: 'Province', current: null, official: 'Province 4', current_label: null,
      official_label: 'Gandaki', state: 'missing', note: null, provenance: null },
    { field_key: 'district', label: 'District', current: null, official: 'KASKI', current_label: null,
      official_label: 'Kaski', state: 'missing', note: null, provenance: null },
    { field_key: 'generation_license_expiry_date', label: 'Licence expiry', current: null, official: null,
      current_label: null, official_label: null, state: 'unavailable',
      note: 'Valid to 2106-03-14 BS, beyond the date tables (BS 2100); kept in BS only', provenance: null },
  ],
};

function serve() {
  const decided: unknown[] = [];
  const proposed: unknown[] = [];
  const linked: unknown[] = [];
  server.use(
    http.get('*/api/v1/sources', () => HttpResponse.json({ data: [source, plants] })),
    http.get('*/api/v1/sources/:key/links', ({ request }) => {
      const status = new URL(request.url).searchParams.get('status');
      return HttpResponse.json({
        data: status === 'suggested' ? [link({})]
          : status === 'confirmed' ? [link({ id: 'l-2', status: 'confirmed', decided_by: 'maker', decided_at: '2026-12-08T10:00:00Z' })] : [],
      });
    }),
    http.get('*/api/v1/sources/:key/records', ({ params }) =>
      HttpResponse.json(params.key === 'doed_hydro_plants' ? { data: [plant], total: 1 } : { data: [record], total: 1 })),
    http.post('*/api/v1/sources/:key/links', async ({ request, params }) => {
      linked.push({ key: params.key, ...(await request.json() as object) });
      return HttpResponse.json({ data: link({ status: 'confirmed', record: plant, external_id: plant.record_id! }) });
    }),
    http.post('*/api/v1/sources/links/:id/decision', async ({ request, params }) => {
      decided.push({ id: params.id, ...(await request.json() as object) });
      return HttpResponse.json({ data: link({ status: 'confirmed' }) });
    }),
    http.get('*/api/v1/sources/links/:id/comparison', () => HttpResponse.json({ data: comparison })),
    http.post('*/api/v1/mutations/submit-with-justification', async ({ request }) => {
      proposed.push(await request.json());
      return HttpResponse.json({ data: { approval_request_id: 'ar-1', current_state: 'submitted' } });
    }),
  );
  return { decided, proposed, linked };
}

describe('Data sources', () => {
  it('shows the register as published, and lets a maker confirm a suggested link', async () => {
    signIn({ roles: ['maker'] });
    const { decided } = serve();
    renderRoute('/data-sources');

    expect(await screen.findByText('DoED generation licences: hydro above 1 MW')).toBeInTheDocument();
    expect(screen.getByText('October 15, 2026')).toBeInTheDocument();
    expect(screen.getByText('64.5 MW')).toBeInTheDocument();
    expect(screen.getByText('Since the copy before: 0 added · 1 changed · 0 removed')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /check now/i })).not.toBeInTheDocument(); // administrators only

    const queue = screen.getByRole('table', { name: 'Suggested links to review' });
    expect(await within(queue).findByText('Name 100% alike')).toBeInTheDocument();
    expect(within(queue).getByText('Same capacity')).toBeInTheDocument();
    fireEvent.click(within(queue).getByRole('button', { name: 'Confirm Ghatte Khola Hydropower Project' }));
    await waitFor(() => expect(decided).toEqual([{ id: 'l-1', confirm: true }]));
    expect(await screen.findByRole('status')).toHaveTextContent('linked to licence AA-101');
  });

  it('still opens when the API is a release behind and sends no field list', async () => {
    signIn({ roles: ['maker'] });
    serve();
    const older: Partial<DataSource> = { ...source };
    delete older.fields;
    server.use(http.get('*/api/v1/sources', () => HttpResponse.json({ data: [older] })));
    renderRoute('/data-sources');

    expect(await screen.findByText('DoED generation licences: hydro above 1 MW')).toBeInTheDocument();
    expect(await screen.findByRole('columnheader', { name: 'Valid to' })).toBeInTheDocument();
  });

  it('compares a linked project with the record and proposes the missing values together', async () => {
    signIn({ roles: ['maker'] });
    const { proposed } = serve();
    renderRoute('/data-sources');

    fireEvent.click(await screen.findByRole('button', { name: 'Compare values for Ghatte Khola Hydropower Project' }));
    const table = await screen.findByRole('table', { name: 'Profile values beside the official record' });
    expect(within(table).getByText('Kaski')).toBeInTheDocument();
    expect(within(table).getByText('Gandaki')).toBeInTheDocument();
    expect(within(table).getByText(/beyond the date tables/)).toBeInTheDocument();
    expect(screen.getByText('1 of 4 values match.', { exact: false })).toBeInTheDocument();

    // Choosing the district brings its province along
    fireEvent.click(screen.getByRole('checkbox', { name: 'Propose the official district' }));
    expect(screen.getByRole('checkbox', { name: 'Propose the official province' })).toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'Propose for approval' }));

    const dialog = await screen.findByRole('dialog', { name: /justification/i });
    fireEvent.change(within(dialog).getByLabelText(/justification/i), {
      target: { value: 'Profile location taken from the DoED licence register' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: /submit for approval/i }));
    await waitFor(() => expect(proposed).toHaveLength(1));
    expect(proposed[0]).toMatchObject({
      entity_type: 'OFFICIAL_VALUES', entity_id: 'p-1',
      changes: {
        source: 'doed_hydro_licence', snapshot_id: 'snap-1', external_id: 'AA-101', district: 'KASKI', province: 'Province 4',
        source_reference: 'DoED generation licences: hydro above 1 MW, as published October 15, 2026',
      },
    });
    expect(await screen.findByRole('status')).toHaveTextContent('2 official values sent for approval');
  });

  it('switches to the power-plant list, which shows operation dates and links a shared licence by plant', async () => {
    signIn({ roles: ['maker'] });
    const { linked } = serve();
    const { router } = renderRoute('/data-sources');

    expect(await screen.findByRole('tab', { name: /generation licences/i, selected: true })).toHaveTextContent('1 to review');
    fireEvent.click(screen.getByRole('tab', { name: 'Power plants in operation' }));
    expect(router.state.location.search).toBe('?source=doed_hydro_plants');

    const register = await screen.findByRole('table', { name: 'Records in the register' });
    expect(await within(register).findByText('2060-04-01 BS')).toBeInTheDocument();
    expect(within(register).getByText('Kaski, Syangja')).toBeInTheDocument();
    fireEvent.click(within(register).getByRole('button', { name: 'Link Rato Khola Plant to a project' }));
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByRole('option', { name: /Upper Trishuli/ });
    fireEvent.change(within(dialog).getByLabelText('Project'), { target: { value: 'p-1' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Link' }));
    await waitFor(() => expect(linked).toEqual([
      { key: 'doed_hydro_plants', project_id: 'p-1', external_id: '1_gtd/Rato Khola Plant' }]));
  });
});

import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import type { FieldDefinition, FieldSection, ProjectProfile } from '@/services/profile';
import { renderRoute, signIn } from '@/test/render';
import { server } from '@/test/server';
import { displayLabel, formatValue } from '@/utils/profileFormat';

function field(overrides: Partial<FieldDefinition>): FieldDefinition {
  return {
    field_key: 'f', module: 'profile', section: '3', display_order: 10, label_en: 'Field', label_np: null,
    help_text: null, input_type: 'text', unit: null, decimals: null, option_list: null, option_parent_field: null,
    provider: 'consultant', source: 'manual', repeating_group: null, condition: null, required: null,
    read_only: false, editable: 'yes', edit_note: null, notes: null, ...overrides,
  };
}

const SCHEMA: FieldSection[] = [
  {
    module: 'profile', section: 'banner', title: 'Customer',
    fields: [field({ field_key: 'profile_cif_display', section: 'banner', label_en: 'Customer CIF Number', provider: 'bank' })],
  },
  {
    module: 'profile', section: '1', title: 'Company and contacts',
    fields: [
      field({ field_key: 'company_name', section: '1', label_en: 'Company Name', provider: 'bank', source: 'cbs', required: 'accept',
              read_only: true, editable: 'override', edit_note: 'Company Name comes from the core banking system' }),
      field({ field_key: 'contact_person_name', section: '1', label_en: 'Contact Person Name', provider: 'developer', required: 'accept' }),
    ],
  },
  {
    module: 'profile', section: '3', title: 'Technical design',
    fields: [
      field({ field_key: 'gross_head_m', label_en: 'Gross Head (m)', input_type: 'number', unit: 'm', decimals: 2 }),
      field({
        field_key: 'turbine_type', label_en: 'Turbine Type', input_type: 'select', option_list: 'turbine_type',
        options: [{ code: 'francis', label_en: 'Francis', label_np: null, parent_code: null }],
      }),
      field({
        field_key: 'conveyance_type', label_en: 'Conveyance System Type', input_type: 'radio', option_list: 'conveyance_type',
        options: [
          { code: 'combined', label_en: 'Combined (Tunnel + Penstock)', label_np: null, parent_code: null },
          { code: 'canal_based', label_en: 'Canal-based', label_np: null, parent_code: null },
        ],
      }),
      field({ field_key: 'headrace_tunnel_length_m', label_en: 'Headrace Tunnel Length (m)', input_type: 'number', unit: 'm',
              condition: { field: 'conveyance_type', in: ['combined'] } }),
      field({ field_key: 'power_density_w_m2', label_en: 'Power Density (W/m2)', input_type: 'number', unit: 'W/m2',
              provider: 'calculated', source: 'auto', read_only: true, editable: 'no', edit_note: 'Power Density (W/m2) is calculated' }),
      field({ field_key: 'installed_capacity_mw', label_en: 'Installed Capacity (MW)', input_type: 'number', unit: 'MW',
              editable: 'no', edit_note: 'Installed Capacity (MW) changes through a project change request' }),
    ],
  },
  {
    module: 'profile', section: '9', title: 'Security and insurance',
    fields: [
      field({ field_key: 'collateral_value_npr_mn', section: '9', label_en: 'Collateral Value (NPR Mn)', input_type: 'number',
              unit: 'NPR Mn', repeating_group: 'collateral' }),
      field({ field_key: 'collateral_ltv_pct', section: '9', label_en: 'LTV Ratio (%)', input_type: 'number', unit: '%',
              provider: 'calculated', source: 'auto' }),
    ],
  },
];

const PROFILE: ProjectProfile = {
  project_id: 'p-1',
  values: { company_name: 'Field Khola Hydropower Ltd', cif_number: 'C-77', contact_person_name: null,
            gross_head_m: '312.5', turbine_type: 'francis', conveyance_type: 'canal_based', headrace_tunnel_length_m: null,
            installed_capacity_mw: '25' },
  groups: { collateral: [{ id: 'c1', values: { collateral_value_npr_mn: '3000' }, provenance: {} }] },
  calculated: { power_density_w_m2: '2500000', collateral_rows: [{ id: 'c1', collateral_ltv_pct: '80' }] },
  provenance: {
    gross_head_m: { provider: 'consultant', channel: 'template_upload', status: 'unverified', as_of_ad: '2026-11-30',
                    recorded_by: 'maker', recorded_at: '2026-11-30T10:00:00Z', verified_by: null, verified_at: null },
  },
  not_applicable: ['headrace_tunnel_length_m'],
  completeness: {
    applicable: 6, filled: 4, verified: 1,
    by_provider: {
      bank: { applicable: 1, filled: 1, verified: 1, required_missing: [] },
      developer: { applicable: 1, filled: 0, verified: 0, required_missing: ['contact_person_name'] },
      consultant: { applicable: 4, filled: 3, verified: 0, required_missing: [] },
    },
  },
};

/** Serves the registry, the profile and the approvals queue; records each change request proposed. */
function serveProfile(queue: unknown[] = []) {
  const proposed: { entity_type: string; entity_id: string; changes: Record<string, unknown>; justification: string }[] = [];
  server.use(
    http.get('*/api/v1/field-schema', () => HttpResponse.json({ data: SCHEMA })),
    http.get('*/api/v1/projects/:id/profile', () => HttpResponse.json({ data: PROFILE })),
    http.get('*/api/v1/mutations/approval-queue', () => HttpResponse.json({ data: { total: queue.length, approvals: queue } })),
    http.post('*/api/v1/mutations/submit-with-justification', async ({ request }) => {
      proposed.push((await request.json()) as (typeof proposed)[number]);
      return HttpResponse.json({ data: { approval_request_id: 'ar-9' } });
    }),
  );
  return proposed;
}

describe('profile tab', () => {
  it('shows each section with who supplies each value, calculated figures and repeating rows', async () => {
    serveProfile();
    signIn();
    renderRoute('/projects/p-1?tab=profile');

    expect(await screen.findByRole('heading', { name: '3. Technical design' })).toBeInTheDocument();
    expect(screen.getByText('Field Khola Hydropower Ltd', { selector: 'header p' })).toHaveTextContent('CIF C-77');
    expect(screen.getByText('4 of 6 received · 1 verified')).toBeInTheDocument();

    // Number with its unit moved out of the label; the select shows its label, not its code
    expect(screen.getByText('Gross head')).toBeInTheDocument();
    expect(screen.getByText('312.5 m')).toBeInTheDocument();
    expect(screen.getByText('Francis')).toBeInTheDocument();
    expect(screen.getByLabelText('Not yet verified')).toBeInTheDocument();

    // A field whose condition is not met is left out; a missing required one says so
    expect(screen.queryByText('Headrace tunnel length')).not.toBeInTheDocument();
    expect(screen.getAllByText('Not received')).toHaveLength(1);
    expect(screen.getAllByText('1 required missing').length).toBeGreaterThan(0);

    // Calculated figure, and the per-row LTV inside the collateral table
    expect(screen.getByText('25,00,000 W/m2')).toBeInTheDocument();
    const row = within(screen.getByRole('table', { name: 'Collateral' })).getAllByRole('row')[1];
    expect(row).toHaveTextContent('3,000');
    expect(row).toHaveTextContent('80%');
    expect(screen.queryByRole('heading', { name: /Customer/ })).not.toBeInTheDocument();
  });

  it('tags a value taken from a government register with the register, verified', async () => {
    serveProfile();
    const official: ProjectProfile = {
      ...PROFILE,
      provenance: {
        ...PROFILE.provenance,
        turbine_type: { provider: 'doed', channel: 'gov_source', status: 'verified', as_of_ad: '2026-10-15',
                        recorded_by: 'admin', recorded_at: '2026-12-09T10:00:00Z', verified_by: 'admin',
                        verified_at: '2026-12-09T10:00:00Z' },
      },
    };
    server.use(http.get('*/api/v1/projects/:id/profile', () => HttpResponse.json({ data: official })));
    signIn();
    renderRoute('/projects/p-1?tab=profile');

    const tag = (await screen.findByText('DoED')).parentElement!;
    expect(tag).toHaveAttribute('title', expect.stringContaining(
      'Supplied by: Department of Electricity Development (DoED), via the government register, through Data sources'));
    expect(within(tag).getByLabelText('Verified')).toBeInTheDocument();
    expect(within(tag).getByText('Department of Electricity Development (DoED)')).toHaveClass('sr-only');
  });

  it('labels follow the app sentence case but keep acronyms', () => {
    expect(displayLabel(field({ label_en: 'Point of Interconnection with NEA Grid' }), 'en'))
      .toBe('Point of interconnection with NEA grid');
    expect(displayLabel(field({ label_en: 'Local Level (Municipality / Rural Municipality)' }), 'en'))
      .toBe('Local level (municipality / rural municipality)');
    expect(displayLabel(field({ label_en: 'Elevation Headwork / Powerhouse (masl)', unit: 'masl' }), 'en'))
      .toBe('Elevation headwork / powerhouse (masl)');
    expect(displayLabel(field({ label_en: 'Installed Capacity (MW)', input_type: 'number', unit: 'MW' }), 'en'))
      .toBe('Installed capacity');
    expect(displayLabel(field({ label_en: 'Gross Head (m)', label_np: 'कुल हेड' }), 'ne')).toBe('कुल हेड');
  });

  it('formats values by type and unit', () => {
    const money = field({ input_type: 'number', unit: 'NPR Mn', decimals: 2 });
    expect(formatValue(money, '4600', 'en')).toBe('NPR 4,600 Mn');
    expect(formatValue(field({ input_type: 'number', unit: '%' }), '82.5', 'en')).toBe('82.5%');
    expect(formatValue(field({ input_type: 'toggle' }), true, 'en')).toBe('Yes');
    expect(formatValue(field({ input_type: 'date' }), null, 'en')).toBe('—');
    const banks = field({ input_type: 'multi_select', options: [
      { code: 'a', label_en: 'Bank A', label_np: null, parent_code: null },
      { code: 'b', label_en: 'Bank B', label_np: null, parent_code: null }] });
    expect(formatValue(banks, ['b', 'a'], 'en')).toBe('Bank B, Bank A');
  });
});

describe('editing the profile', () => {
  it('proposes only the changed fields, with their source, for approval', async () => {
    const proposed = serveProfile();
    const user = userEvent.setup();
    signIn();
    renderRoute('/projects/p-1?tab=profile');

    await user.click(await screen.findByRole('button', { name: 'Edit Technical design' }));
    const submit = screen.getByRole('button', { name: 'Submit for approval' });
    expect(submit).toBeDisabled();

    // Calculated and guarded fields are shown, not editable, with where they change instead
    expect(screen.queryByLabelText('Installed capacity (MW)')).not.toBeInTheDocument();
    expect(screen.getByText('Installed Capacity (MW) changes through a project change request')).toBeInTheDocument();

    // The tunnel field appears once the conveyance makes it apply
    expect(screen.queryByLabelText('Headrace tunnel length (m)')).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Conveyance system type'), 'combined');
    await user.type(screen.getByLabelText('Headrace tunnel length (m)'), '4,200');
    await user.clear(screen.getByLabelText('Gross head (m)'));
    await user.type(screen.getByLabelText('Gross head (m)'), 'abc');
    expect(screen.getByText('Enter a number')).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Gross head (m)'));
    await user.type(screen.getByLabelText('Gross head (m)'), '320');

    await user.type(screen.getByLabelText('Source of these values'), "Consultant's DPR revision 2");
    await user.type(screen.getByLabelText('Justification'), 'Revised design received from the consultant');
    expect(screen.getByText(/3 changes to propose/)).toBeInTheDocument();
    await user.click(submit);

    await waitFor(() => expect(proposed).toHaveLength(1));
    expect(proposed[0].entity_type).toBe('PROFILE');
    expect(proposed[0].entity_id).toBe('p-1');
    expect(proposed[0].changes).toEqual({
      conveyance_type: 'combined', headrace_tunnel_length_m: '4200', gross_head_m: '320',
      source_reference: "Consultant's DPR revision 2", as_of_ad: new Date().toISOString().slice(0, 10),
    });
    expect(await screen.findByText(/Changes to technical design submitted for approval/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Submit for approval' })).not.toBeInTheDocument();
  }, 20_000);

  it('keys a core-banking value only as an override, and edits repeating rows', async () => {
    const proposed = serveProfile();
    const user = userEvent.setup();
    signIn();
    renderRoute('/projects/p-1?tab=profile');

    await user.click(await screen.findByRole('button', { name: 'Edit Company and contacts' }));
    expect(screen.queryByLabelText('Company name')).not.toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: /Key core-banking values by hand/ }));
    await user.clear(screen.getByLabelText('Company name'));
    await user.type(screen.getByLabelText('Company name'), 'Field Khola Hydro Ltd');
    await user.type(screen.getByLabelText('Contact person name'), 'Maya Rai');
    await user.type(screen.getByLabelText('Source of these values'), 'Registration certificate');
    await user.type(screen.getByLabelText('Justification'), 'Company renamed after the share swap');
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }));
    await waitFor(() => expect(proposed).toHaveLength(1));
    expect(proposed[0].changes).toMatchObject({ company_name: 'Field Khola Hydro Ltd', contact_person_name: 'Maya Rai', override: true });

    await user.click(screen.getByRole('button', { name: 'Edit Security and insurance' }));
    await user.click(screen.getByRole('button', { name: 'Remove' }));
    expect(screen.getByText('Will be removed')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Add collateral item' }));
    await user.type(screen.getByLabelText('Collateral value (NPR Mn)'), '1500');
    await user.type(screen.getByLabelText('Source of these values'), 'Valuation report');
    await user.type(screen.getByLabelText('Justification'), 'Old deposit released, new mortgage taken');
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }));
    await waitFor(() => expect(proposed).toHaveLength(2));
    expect(proposed[1].changes.collateral).toEqual([{ id: 'c1', remove: true }, { collateral_value_npr_mn: '1500' }]);
  }, 20_000);

  it('is read-only for checkers and says how many changes are awaiting approval', async () => {
    serveProfile([{ id: 'ar-1', entity_type: 'PROFILE', entity_id: 'p-1', current_state: 'submitted' },
                  { id: 'ar-2', entity_type: 'PROFILE', entity_id: 'p-2', current_state: 'submitted' }]);
    signIn({ roles: ['approver'] });
    renderRoute('/projects/p-1?tab=profile');

    expect(await screen.findByText(/1 profile change is awaiting approval/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Edit / })).not.toBeInTheDocument();
  });
});

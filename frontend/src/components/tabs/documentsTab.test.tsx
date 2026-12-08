import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DocumentVersion, ProjectDocument } from '@/services/documents';
import { localToday } from '@/services/documents';
import { envelope } from '@/test/fixtures';
import { renderRoute, signIn } from '@/test/render';
import { server } from '@/test/server';

const inDays = (days: number) => {
  const d = new Date(`${localToday()}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
};

function version(overrides: Partial<DocumentVersion> = {}): DocumentVersion {
  return {
    id: 'v1', version_number: 1, is_current: true, file_name: 'letter.pdf', file_size_bytes: 2048,
    mime_type: 'application/pdf', sha256: 'x', encrypted: true, upload_comment: null, uploaded_by: 'maker',
    uploaded_at: '2026-07-16T00:00:00Z', ...overrides,
  };
}

function doc(overrides: Partial<ProjectDocument> = {}): ProjectDocument {
  return {
    id: 'd1', document_code: 'DOC-1', title: 'Sanction letter', description: null, classification: 'sanction_letter',
    status: 'draft', document_date: '2026-07-16', expiry_date: null, source_reference: 'Ref 12', version_count: 1,
    created_by: 'maker', created_at: null, current_version: version(), ...overrides,
  };
}

const DOCS = [
  doc(),
  doc({ id: 'd2', document_code: 'DOC-2', title: 'Fire policy', classification: 'insurance', expiry_date: inDays(30),
        current_version: version({ id: 'v2', file_name: 'policy.pdf' }) }),
  doc({ id: 'd3', document_code: 'DOC-3', title: 'Generation licence', classification: 'water_license', expiry_date: '2001-01-01',
        current_version: version({ id: 'v3', file_name: 'licence.pdf' }) }),
  doc({ id: 'd4', document_code: 'DOC-4', title: 'Financial model', classification: 'financial_analysis',
        current_version: version({ id: 'v4', file_name: 'model.xlsx', mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }) }),
];

const views: string[] = [];

function serveDocuments() {
  server.use(
    http.get('*/api/v1/projects/:id/documents', () => HttpResponse.json(envelope(DOCS))),
    http.get('*/api/v1/projects/:id/documents/types', () =>
      HttpResponse.json({ data: { classifications: ['sanction_letter', 'ppa', 'insurance'], extensions: ['.pdf'], max_mb: 25 } })),
    http.get('*/api/v1/projects/:id/documents/:docId/versions', ({ params }) => {
      const found = DOCS.find((d) => d.id === params.docId)!;
      return HttpResponse.json(envelope([found.current_version]));
    }),
    http.get('*/api/v1/projects/:id/documents/:docId/versions/:versionId/download', ({ request, params }) => {
      if (new URL(request.url).searchParams.get('view') === 'true') views.push(String(params.versionId));
      return new HttpResponse(new Blob(['%PDF-1.4']), { headers: { 'Content-Type': 'application/pdf' } });
    }),
  );
}

beforeEach(() => {
  views.length = 0;
  // jsdom has no object URLs
  URL.createObjectURL = vi.fn(() => 'blob:preview');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.restoreAllMocks());

describe('Documents tab', () => {
  it('lists what a project under construction should have on file, and what state each is in', async () => {
    serveDocuments();
    signIn({ roles: ['maker'] });
    renderRoute('/projects/p-1?tab=documents');

    const checklist = await screen.findByRole('list', { name: 'Required documents' });
    const item = (name: string) => within(checklist).getByText(name, { selector: 'p.font-medium' }).closest('li') as HTMLElement;
    expect(item('Sanction letter')).toHaveTextContent('On file');
    expect(item('Insurance')).toHaveTextContent('Expiring soon');
    expect(item('Water license')).toHaveTextContent('Expired');
    expect(item('PPA')).toHaveTextContent('Missing');
    // Only the stage's documents count: the financial model is not on the construction list
    expect(within(checklist).queryByText('Financial analysis')).not.toBeInTheDocument();
    expect(screen.getByText('of 8 in order', { exact: false })).toHaveTextContent('1 of 8 in order · 7 need attention');

    // A missing document can be filed from the checklist, with its type chosen
    await userEvent.click(within(item('PPA')).getByRole('button', { name: 'File PPA' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByLabelText('Type')).toHaveValue('ppa');
    expect(within(dialog).getByLabelText('Title')).toHaveValue('PPA');
  }, 15_000);

  it('opens a PDF beside the list, audited as a view, and offers a download for Excel', async () => {
    serveDocuments();
    signIn({ roles: ['auditor'] });
    renderRoute('/projects/p-1?tab=documents');

    await userEvent.click(await screen.findByRole('button', { name: /^Sanction letter/ }));
    const viewer = await screen.findByRole('region', { name: 'Viewer: Sanction letter' });
    expect(await within(viewer).findByTitle('Preview of letter.pdf')).toHaveAttribute('src', 'blob:preview#view=FitH');
    expect(views).toEqual(['v1']);
    expect(within(viewer).getByText('Ref 12')).toBeInTheDocument();
    // An auditor reads but does not file
    expect(within(viewer).queryByRole('button', { name: 'New version' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'File PPA' })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /^Financial model/ }));
    const sheet = await screen.findByRole('region', { name: 'Viewer: Financial model' });
    expect(within(sheet).getByText('No preview for this file type')).toBeInTheDocument();
    expect(within(sheet).getAllByRole('button', { name: 'Download v1' }).length).toBeGreaterThan(0);
    expect(views).toEqual(['v1']);

    await userEvent.click(within(sheet).getByRole('button', { name: 'Close viewer' }));
    expect(screen.queryByRole('region', { name: /^Viewer/ })).not.toBeInTheDocument();
  }, 15_000);

  it('opens a document from the checklist', async () => {
    serveDocuments();
    signIn({ roles: ['maker'] });
    renderRoute('/projects/p-1?tab=documents');

    await userEvent.click(await screen.findByRole('button', { name: 'Open Insurance' }));
    const viewer = await screen.findByRole('region', { name: 'Viewer: Fire policy' });
    expect(within(viewer).getByText('Expiring soon')).toBeInTheDocument();
    expect(within(viewer).getByRole('button', { name: 'New version' })).toBeInTheDocument();
  }, 15_000);
});

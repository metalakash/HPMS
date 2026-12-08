import { describe, expect, it } from 'vitest';
import {
  documentChecklist,
  type DocumentRules,
  type DocumentVersion,
  expiryState,
  fileProblem,
  formatBytes,
  previewKind,
  type ProjectDocument,
} from './documents';

const rules: DocumentRules = { classifications: ['sanction_letter'], extensions: ['.pdf', '.docx'], max_mb: 1 };
const file = (name: string, size: number) => new File([new Uint8Array(size)], name);

describe('fileProblem', () => {
  it('accepts an allowed file within the limit, whatever the case of its extension', () => {
    expect(fileProblem(file('Letter.PDF', 10), rules)).toBeNull();
  });

  it('names the accepted types for anything else', () => {
    expect(fileProblem(file('tool.exe', 10), rules)).toBe('Attach one of: .pdf, .docx');
    expect(fileProblem(file('no-extension', 10), rules)).toMatch(/Attach one of/);
  });

  it('refuses empty and oversized files with the size', () => {
    expect(fileProblem(file('empty.pdf', 0), rules)).toBe('This file is empty');
    expect(fileProblem(file('big.pdf', 1024 * 1024 + 1), rules)).toBe('This file is 1.0 MB; the limit is 1 MB');
  });

  it('says nothing until a file and the rules are known', () => {
    expect(fileProblem(null, rules)).toBeNull();
    expect(fileProblem(file('a.exe', 1), undefined)).toBeNull();
  });
});

const TODAY = '2026-12-08';
const docOf = (classification: string, expiry_date: string | null, overrides: Partial<ProjectDocument> = {}) =>
  ({ id: `${classification}-${expiry_date}`, classification, expiry_date, status: 'draft', title: classification, ...overrides }) as ProjectDocument;

describe('expiryState', () => {
  it('is on file with no expiry or one beyond the window, expiring within it, expired before today', () => {
    expect(expiryState(null, TODAY)).toBe('on_file');
    expect(expiryState('2027-06-01', TODAY)).toBe('on_file');
    expect(expiryState(TODAY, TODAY)).toBe('expiring');
    expect(expiryState('2027-03-08', TODAY)).toBe('expiring'); // exactly 90 days
    expect(expiryState('2026-12-07', TODAY)).toBe('expired');
  });
});

describe('documentChecklist', () => {
  it('asks more of each later stage', () => {
    expect(documentChecklist([], 'feasibility', TODAY)).toHaveLength(3);
    expect(documentChecklist([], 'construction', TODAY)).toHaveLength(8);
    expect(documentChecklist([], 'operation', TODAY)).toHaveLength(9);
    expect(documentChecklist([], 'unknown', TODAY)).toEqual([]);
    expect(documentChecklist([], null, TODAY)).toEqual([]);
  });

  it('answers each requirement with the document valid longest, ignoring archived ones', () => {
    const items = documentChecklist(
      [
        docOf('water_license', '2026-01-01'),
        docOf('water_license', '2027-01-15'),
        docOf('feasibility_study', null, { status: 'archived' }),
        docOf('environmental_clearance', '2030-01-01'),
        docOf('environmental_clearance', null),
      ],
      'feasibility',
      TODAY,
    );
    expect(items.map((i) => [i.classification, i.state, i.document?.expiry_date])).toEqual([
      ['feasibility_study', 'missing', undefined],
      ['water_license', 'expiring', '2027-01-15'],
      ['environmental_clearance', 'on_file', null],
    ]);
  });
});

describe('previewKind', () => {
  it('shows PDFs and images and nothing else', () => {
    const v = (mime_type: string | null) => ({ mime_type }) as DocumentVersion;
    expect(previewKind(v('application/pdf'))).toBe('pdf');
    expect(previewKind(v('image/png'))).toBe('image');
    expect(previewKind(v('image/svg+xml'))).toBeNull();
    expect(previewKind(v('application/msword'))).toBeNull();
    expect(previewKind(null)).toBeNull();
  });
});

describe('formatBytes', () => {
  it('uses the largest sensible unit', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(2048)).toBe('2 KB');
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB');
  });
});

/** Project documents: list, file, add a version, view, download, archive (RFP C.1, C.3, C.10, G.5). */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import type { ProjectStage } from '@/types/api';
import { api } from './api';

export interface DocumentVersion {
  id: string;
  version_number: number;
  is_current: boolean;
  file_name: string;
  file_size_bytes: number;
  mime_type: string | null;
  sha256: string;
  encrypted: boolean;
  upload_comment: string | null;
  uploaded_by: string | null;
  uploaded_at: string | null;
}

export interface ProjectDocument {
  id: string;
  document_code: string;
  title: string;
  description: string | null;
  classification: string;
  status: string;
  document_date: string | null;
  expiry_date: string | null;
  source_reference: string | null;
  version_count: number;
  created_by: string | null;
  created_at: string | null;
  current_version: DocumentVersion | null;
}

export interface DocumentRules {
  classifications: string[];
  extensions: string[];
  max_mb: number;
}

export interface NewDocument {
  file: File;
  title: string;
  classification: string;
  document_date?: string;
  expiry_date?: string;
  source_reference?: string;
  upload_comment?: string;
}

// Uploads of several megabytes take longer than the default 30 seconds on a slow link. The client's default
// JSON content type would turn the form into JSON; multipart lets the browser add the boundary.
const UPLOAD_TIMEOUT = 120_000;
const MULTIPART = { timeout: UPLOAD_TIMEOUT, headers: { 'Content-Type': 'multipart/form-data' } };
const base = (projectId: string) => `/api/v1/projects/${projectId}/documents`;

function form(fields: Record<string, string | File | undefined>): FormData {
  const data = new FormData();
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined && value !== '') data.append(key, value);
  }
  return data;
}

export const documentsApi = {
  rules: (projectId: string) => api.get<{ data: DocumentRules }>(`${base(projectId)}/types`).then((r) => r.data.data),
  list: (projectId: string, includeArchived: boolean) =>
    api
      .get<{ data: ProjectDocument[] }>(base(projectId), { params: { include_archived: includeArchived } })
      .then((r) => r.data.data),
  versions: (projectId: string, documentId: string) =>
    api.get<{ data: DocumentVersion[] }>(`${base(projectId)}/${documentId}/versions`).then((r) => r.data.data),
  file: (projectId: string, doc: NewDocument) =>
    api.post(base(projectId), form({ ...doc }), MULTIPART).then((r) => r.data.data as ProjectDocument),
  addVersion: (projectId: string, documentId: string, file: File, comment: string) =>
    api
      .post(`${base(projectId)}/${documentId}/versions`, form({ file, upload_comment: comment }), MULTIPART)
      .then((r) => r.data.data as ProjectDocument),
  archive: (projectId: string, documentId: string, reason: string) =>
    api.post(`${base(projectId)}/${documentId}/archive`, form({ reason }), MULTIPART).then((r) => r.data.data as ProjectDocument),
  /** Fetches the file with the session's token and hands it to the browser to save. */
  download: async (projectId: string, documentId: string, version: DocumentVersion) => {
    const response = await api.get<Blob>(`${base(projectId)}/${documentId}/versions/${version.id}/download`, {
      responseType: 'blob',
      timeout: UPLOAD_TIMEOUT,
    });
    const url = URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.download = version.file_name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  /**
   * The file of a PDF or image version, for display in the app; the server audits it as a view. The blob is
   * typed from the version's own type, never the response's, so only a PDF or image is ever rendered.
   */
  view: async (projectId: string, documentId: string, version: DocumentVersion): Promise<Blob> => {
    const response = await api.get<Blob>(`${base(projectId)}/${documentId}/versions/${version.id}/download`, {
      params: { view: true },
      responseType: 'blob',
      timeout: UPLOAD_TIMEOUT,
    });
    return new Blob([response.data], { type: version.mime_type ?? '' });
  },
};

/** Types the browser shows itself; Word and Excel are only downloaded. Matches the server's list. */
const VIEWABLE = new Set(['application/pdf', 'image/jpeg', 'image/png']);
export type PreviewKind = 'pdf' | 'image' | null;

export function previewKind(version: DocumentVersion | null | undefined): PreviewKind {
  const mime = version?.mime_type ?? '';
  if (!VIEWABLE.has(mime)) return null;
  return mime === 'application/pdf' ? 'pdf' : 'image';
}

const listKey = (projectId: string) => ['projects', projectId, 'documents'];

export function useDocuments(projectId: string, includeArchived: boolean) {
  return useQuery({
    queryKey: [...listKey(projectId), includeArchived],
    queryFn: () => documentsApi.list(projectId, includeArchived),
  });
}

export function useDocumentRules(projectId: string) {
  return useQuery({ queryKey: ['documents', 'rules'], queryFn: () => documentsApi.rules(projectId), staleTime: Infinity });
}

export function useDocumentVersions(projectId: string, documentId: string | null) {
  return useQuery({
    queryKey: [...listKey(projectId), documentId, 'versions'],
    queryFn: () => documentsApi.versions(projectId, documentId!),
    enabled: Boolean(documentId),
  });
}

/**
 * A URL for a blob, released when the blob changes or the component unmounts. The URL is published after the
 * effect, so React's double run of effects in development never hands out one already released.
 */
function useObjectUrl(blob: Blob | undefined): string | null {
  const [entry, setEntry] = useState<{ blob: Blob; url: string } | null>(null);
  useEffect(() => {
    if (!blob) return undefined;
    const url = URL.createObjectURL(blob);
    let live = true;
    void Promise.resolve().then(() => live && setEntry({ blob, url }));
    return () => {
      live = false;
      URL.revokeObjectURL(url);
    };
  }, [blob]);
  return entry && entry.blob === blob ? entry.url : null;
}

/**
 * An object URL for showing one version in the page, or nothing for Word and Excel. The file is fetched once
 * per version while the viewer is open (each fetch is one "viewed" entry in the audit log) and the URL is
 * released when the viewer moves on.
 */
export function useDocumentPreview(projectId: string, documentId: string, version: DocumentVersion | null) {
  const kind = previewKind(version);
  const query = useQuery({
    queryKey: [...listKey(projectId), documentId, 'view', version?.id],
    queryFn: () => documentsApi.view(projectId, documentId, version!),
    enabled: Boolean(version && kind),
    staleTime: Infinity,
    gcTime: 5 * 60_000,
    retry: false,
  });
  const url = useObjectUrl(query.data);
  return { kind, url, isLoading: query.isLoading, error: query.error, refetch: query.refetch };
}

// ---- What a project should have on file

/**
 * The documents a lender expects on file at each stage of a project; each stage adds to the one before.
 * A prototype of the bank's credit checklist: the bank confirms the list before it is enforced anywhere.
 */
export const REQUIRED_DOCUMENTS: Record<ProjectStage, string[]> = {
  feasibility: ['feasibility_study', 'water_license', 'environmental_clearance'],
  construction: [
    'feasibility_study', 'water_license', 'environmental_clearance',
    'sanction_letter', 'ppa', 'land_deed', 'contract', 'insurance',
  ],
  operation: [
    'feasibility_study', 'water_license', 'environmental_clearance',
    'sanction_letter', 'ppa', 'land_deed', 'contract', 'insurance', 'technical_report',
  ],
};

/** How far ahead an expiry counts as "expiring soon". */
export const EXPIRING_WITHIN_DAYS = 90;

export type ChecklistState = 'on_file' | 'expiring' | 'expired' | 'missing';

export interface ChecklistItem {
  classification: string;
  state: ChecklistState;
  /** The document that answers the requirement best: the one valid longest. */
  document: ProjectDocument | null;
}

const RANK: Record<ChecklistState, number> = { on_file: 0, expiring: 1, expired: 2, missing: 3 };

function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** Whether a document is still valid on `today` (ISO date), about to lapse, or has lapsed. */
export function expiryState(expiry: string | null, today: string): Exclude<ChecklistState, 'missing'> {
  if (!expiry) return 'on_file';
  if (expiry < today) return 'expired';
  return expiry <= addDays(today, EXPIRING_WITHIN_DAYS) ? 'expiring' : 'on_file';
}

/** Each document the stage requires, with the best one on file; archived documents do not count. */
export function documentChecklist(documents: ProjectDocument[], stage: ProjectStage | string | null | undefined, today: string): ChecklistItem[] {
  const required = REQUIRED_DOCUMENTS[(stage ?? '') as ProjectStage];
  if (!required) return [];
  return required.map((classification) => {
    let best: ChecklistItem = { classification, state: 'missing', document: null };
    for (const doc of documents) {
      if (doc.classification !== classification || doc.status === 'archived') continue;
      const state = expiryState(doc.expiry_date, today);
      const better =
        RANK[state] < RANK[best.state] ||
        (RANK[state] === RANK[best.state] && (doc.expiry_date ?? '9999') > (best.document?.expiry_date ?? '9999'));
      if (better) best = { classification, state, document: doc };
    }
    return best;
  });
}

/** Today's date where the user is, as the ISO date the API uses. */
export function localToday(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

/** Any change to a project's documents refreshes its list and version histories. */
export function useDocumentMutation<T>(projectId: string, run: (input: T) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: () => client.invalidateQueries({ queryKey: listKey(projectId) }),
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** The file chosen is checked before upload, with the same rules the server applies. */
export function fileProblem(file: File | null, rules: DocumentRules | undefined): string | null {
  if (!file || !rules) return null;
  const extension = file.name.includes('.') ? `.${file.name.split('.').pop()!.toLowerCase()}` : '';
  if (!rules.extensions.includes(extension)) return `Attach one of: ${rules.extensions.join(', ')}`;
  if (file.size === 0) return 'This file is empty';
  if (file.size > rules.max_mb * 1024 * 1024) return `This file is ${formatBytes(file.size)}; the limit is ${rules.max_mb} MB`;
  return null;
}

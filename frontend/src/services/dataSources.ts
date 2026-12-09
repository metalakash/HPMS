/**
 * Government data sources (backend/app/api/routes_sources.py): dated snapshots of public registers, and the
 * links between their records and the bank's projects. Values move into a profile only by an OFFICIAL_VALUES
 * change request, proposed with useProposeChange.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './api';

export interface SourceSnapshot {
  id: string;
  fetched_at: string;
  fetched_by: string;
  status: 'ok' | 'unchanged' | 'failed';
  http_status: number | null;
  source_updated_text: string | null;
  source_as_of: string | null;
  row_count: number | null;
  declared_count: number | null;
  declared_capacity_mw: string | null;
  parsed_capacity_mw: string | null;
  changes: { added?: string[]; removed?: string[]; changed?: string[]; same_as?: string; first_copy?: boolean } | null;
  error: string | null;
}

export interface DataSource {
  key: string;
  label: string;
  publisher: string;
  url: string;
  provider: string;
  /** Profile fields its records can supply; `acod` marks a list of plants in operation. */
  fields: string[];
  last_fetch: SourceSnapshot | null;
  current: SourceSnapshot | null;
  links: { suggested: number; confirmed: number; rejected: number };
}

/** One licence as DoED lists it; dates in BS as published, and in AD where the date tables reach. */
export interface LicenceRecord {
  name: string;
  capacity_mw: string;
  river: string | null;
  licence_no: string;
  issue_bs: string | null;
  issue_ad: string | null;
  validity_bs: string | null;
  validity_ad: string | null;
  promoter: string | null;
  address: string | null;
  latitude: string | null;
  longitude: string | null;
  /** The one district, when the record names exactly one. */
  district: string | null;
  /** Every district named; a project can span several. Absent on copies kept before December 2026. */
  districts?: string[];
  local_area: string | null;
  /** How the record is known across copies: the licence number, with the plant name when a licence is shared. */
  record_id?: string;
  shared_licence?: boolean;
  /** Power-plant lists only: the commercial operation date. */
  cod_bs?: string | null;
  cod_ad?: string | null;
}

export const recordId = (record: LicenceRecord) => record.record_id ?? record.licence_no;

export interface MatchReasons {
  capacity?: { hpms: string | null; source: string | null; difference_pct: number | null };
  licence_number?: { hpms: string; source: string };
  name?: { hpms: string; source: string | null; similarity: number };
  promoter?: { hpms: string; source: string | null; similarity: number };
  river?: { hpms: string; source: string | null; agrees: boolean };
  distance_km?: number;
  linked_by_hand?: string;
}

export interface SourceLink {
  id: string;
  source: string;
  external_id: string;
  status: 'suggested' | 'confirmed' | 'rejected';
  match_method: string;
  score: number | null;
  reasons: MatchReasons | null;
  suggested_at: string;
  decided_by: string | null;
  decided_at: string | null;
  note: string | null;
  project: { id: string; code: string; name: string; capacity_mw: string } | null;
  record: LicenceRecord | null;
}

export type ComparedState = 'same' | 'missing' | 'differs' | 'unavailable';

export interface ComparedField {
  field_key: string;
  label: string;
  current: string | number | null;
  official: string | null;
  current_label: string | null;
  official_label: string | null;
  state: ComparedState;
  note: string | null;
  provenance: { provider: string | null; channel: string; status: string; as_of_ad: string | null } | null;
}

export interface Comparison {
  link_id: string;
  source: string;
  snapshot_id: string;
  source_as_of: string | null;
  external_id: string;
  record: LicenceRecord;
  project: { id: string; name: string; code: string; capacity_mw: string };
  fields: ComparedField[];
}

export const sourcesApi = {
  // An API one release behind sends no field list; read that as none rather than failing the page
  list: () => api.get<{ data: (Omit<DataSource, 'fields'> & { fields?: string[] })[] }>('/api/v1/sources')
    .then((r) => r.data.data.map((source) => ({ ...source, fields: source.fields ?? [] }))),
  sync: (key: string) => api.post<{ data: SourceSnapshot }>(`/api/v1/sources/${key}/sync`).then((r) => r.data.data),
  links: (key: string, status: SourceLink['status']) =>
    api.get<{ data: SourceLink[] }>(`/api/v1/sources/${key}/links`, { params: { status } }).then((r) => r.data.data),
  records: (key: string, q: string) =>
    api
      .get<{ data: LicenceRecord[]; total: number }>(`/api/v1/sources/${key}/records`, { params: { q, limit: 25 } })
      .then((r) => r.data),
  decide: (linkId: string, confirm: boolean, note?: string) =>
    api.post<{ data: SourceLink }>(`/api/v1/sources/links/${linkId}/decision`, { confirm, note }).then((r) => r.data.data),
  link: (key: string, projectId: string, externalId: string) =>
    api
      .post<{ data: SourceLink }>(`/api/v1/sources/${key}/links`, { project_id: projectId, external_id: externalId })
      .then((r) => r.data.data),
  comparison: (linkId: string) =>
    api.get<{ data: Comparison }>(`/api/v1/sources/links/${linkId}/comparison`).then((r) => r.data.data),
};

export function useDataSources() {
  return useQuery({ queryKey: ['sources'], queryFn: sourcesApi.list });
}

export function useSourceLinks(key: string | undefined, status: SourceLink['status']) {
  return useQuery({
    queryKey: ['sources', key, 'links', status],
    queryFn: () => sourcesApi.links(key!, status),
    enabled: Boolean(key),
  });
}

export function useSourceRecords(key: string | undefined, q: string) {
  return useQuery({
    queryKey: ['sources', key, 'records', q],
    queryFn: () => sourcesApi.records(key!, q),
    enabled: Boolean(key),
  });
}

export function useComparison(linkId: string | null) {
  return useQuery({
    queryKey: ['sources', 'comparison', linkId],
    queryFn: () => sourcesApi.comparison(linkId!),
    enabled: Boolean(linkId),
  });
}

/** Every source query: links, counts and comparisons move together. */
function useRefreshSources() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ['sources'] });
}

export function useSyncSource() {
  const refresh = useRefreshSources();
  return useMutation({ mutationFn: sourcesApi.sync, onSuccess: refresh });
}

export function useDecideLink() {
  const refresh = useRefreshSources();
  return useMutation({
    mutationFn: ({ linkId, confirm, note }: { linkId: string; confirm: boolean; note?: string }) =>
      sourcesApi.decide(linkId, confirm, note),
    onSuccess: refresh,
  });
}

export function useLinkByHand() {
  const refresh = useRefreshSources();
  return useMutation({
    mutationFn: ({ key, projectId, externalId }: { key: string; projectId: string; externalId: string }) =>
      sourcesApi.link(key, projectId, externalId),
    onSuccess: refresh,
  });
}

/** The project profile: the field registry (what each field is) and one project's values, with provenance. */
import { useQuery } from '@tanstack/react-query';
import { api } from './api';

export type Provider = 'bank' | 'developer' | 'consultant' | 'calculated';
export type InputType =
  | 'text' | 'number' | 'date' | 'select' | 'multi_select' | 'radio' | 'toggle' | 'email' | 'tel';

export interface FieldOption {
  code: string;
  label_en: string;
  label_np: string | null;
  parent_code: string | null;
}

export interface FieldDefinition {
  field_key: string;
  module: 'profile' | 'quarterly';
  section: string;
  display_order: number;
  label_en: string;
  label_np: string | null;
  help_text: string | null;
  input_type: InputType;
  unit: string | null;
  decimals: number | null;
  option_list: string | null;
  option_parent_field: string | null;
  provider: Provider;
  /** manual: typed in; cbs: from the core banking system; auto: calculated */
  source: 'manual' | 'cbs' | 'auto';
  repeating_group: string | null;
  condition: { field: string; in?: unknown[]; equals?: unknown } | { quarter: 'first' } | null;
  required: 'accept' | 'row' | null;
  read_only: boolean;
  /** Whether a profile change request may set it: freely, only as a core-banking override, or not here. */
  editable: 'yes' | 'override' | 'no';
  /** Why it is not freely editable, and where it changes instead. */
  edit_note: string | null;
  notes: string | null;
  options?: FieldOption[];
}

export interface FieldSection {
  module: string;
  section: string;
  title: string;
  fields: FieldDefinition[];
}

export interface Provenance {
  provider: string;
  channel: 'bank_entry' | 'cbs_sync' | 'template_upload' | 'portal' | 'gov_source';
  status: 'verified' | 'unverified' | 'override' | 'mismatch' | 'stale';
  as_of_ad: string | null;
  recorded_by: string;
  recorded_at: string;
  verified_by: string | null;
  verified_at: string | null;
}

export type FieldValue = string | number | boolean | string[] | null;

export interface ProfileRow {
  id: string;
  values: Record<string, FieldValue>;
  provenance: Record<string, Provenance | null>;
}

export interface CollateralLtv {
  id: string;
  collateral_ltv_pct: string | null;
}

export interface ProviderCompleteness {
  applicable: number;
  filled: number;
  verified: number;
  required_missing: string[];
}

export interface ProjectProfile {
  project_id: string;
  values: Record<string, FieldValue>;
  groups: Record<string, ProfileRow[]>;
  /** Calculated fields by key; ``collateral_rows`` holds the LTV of each collateral row. */
  calculated: Record<string, FieldValue | CollateralLtv[]>;
  provenance: Record<string, Provenance | null>;
  not_applicable: string[];
  completeness: { applicable: number; filled: number; verified: number; by_provider: Record<string, ProviderCompleteness> };
}

export const profileApi = {
  schema: (module: 'profile' | 'quarterly') =>
    api.get<{ data: FieldSection[] }>('/api/v1/field-schema', { params: { module } }).then((r) => r.data.data),
  get: (projectId: string) =>
    api.get<{ data: ProjectProfile }>(`/api/v1/projects/${projectId}/profile`).then((r) => r.data.data),
};

export function useFieldSchema(module: 'profile' | 'quarterly', enabled = true) {
  // The registry changes only by approved change request: keep it for the session
  return useQuery({
    queryKey: ['field-schema', module],
    queryFn: () => profileApi.schema(module),
    staleTime: 30 * 60_000,
    enabled,
  });
}

export function useProjectProfile(projectId: string) {
  return useQuery({ queryKey: ['project-profile', projectId], queryFn: () => profileApi.get(projectId) });
}

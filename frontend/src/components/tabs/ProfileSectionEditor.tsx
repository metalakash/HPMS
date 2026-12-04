import { useId, useState } from 'react';
import { Plus, RotateCcw, Trash2 } from 'lucide-react';
import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Input, Select } from '@/components/common/Field';
import { getErrorMessage } from '@/services/api';
import { useProposeChange } from '@/services/changeRequests';
import type { FieldDefinition, FieldSection, FieldValue, ProfileRow, ProjectProfile } from '@/services/profile';
import type { Language } from '@/store/useUIStore';
import { cn } from '@/utils/cn';
import { humanize } from '@/utils/format';
import { conditionMet, displayLabel, formatValue } from '@/utils/profileFormat';

/** What a form control holds: text for most fields, a flag for yes/no, codes for multiple choice. */
type Draft = string | boolean | string[] | null;
type Drafts = Record<string, Draft>;

const MIN_JUSTIFICATION = 20; // the server's rule for every change request
const NUMBER = /^-?\d[\d,]*(\.\d+)?$/;
const today = () => new Date().toISOString().slice(0, 10);

const GROUP_ROW: Record<string, string> = { shareholders: 'shareholder', collateral: 'collateral item', insurance: 'policy' };

function toDraft(field: FieldDefinition, value: FieldValue | undefined): Draft {
  if (value === null || value === undefined) return field.input_type === 'multi_select' ? [] : field.input_type === 'toggle' ? null : '';
  if (field.input_type === 'toggle') return Boolean(value);
  if (Array.isArray(value)) return value;
  return String(value);
}

/** Drafts compared as the server would see them: blanks are one thing, text trimmed, lists unordered. */
function same(a: Draft, b: Draft): boolean {
  const norm = (v: Draft) =>
    v === null || v === '' || (Array.isArray(v) && v.length === 0) ? null
      : Array.isArray(v) ? [...v].sort().join('|') : typeof v === 'string' ? v.trim() : v;
  return norm(a) === norm(b);
}

function toPayload(field: FieldDefinition, draft: Draft): unknown {
  if (draft === '' || draft === null || (Array.isArray(draft) && draft.length === 0)) return null;
  if (typeof draft === 'string') return field.input_type === 'number' ? draft.trim().replace(/,/g, '') : draft.trim();
  return draft;
}

function localProblem(field: FieldDefinition, draft: Draft): string | null {
  if (field.input_type === 'number' && typeof draft === 'string' && draft.trim() && !NUMBER.test(draft.trim())) {
    return 'Enter a number';
  }
  return null;
}

function inputLabel(field: FieldDefinition, language: Language) {
  const label = displayLabel(field, language);
  return field.input_type === 'number' && field.unit ? `${label} (${field.unit})` : label;
}

/** One profile field as a form control, by its type; choices follow the parent field where the list cascades. */
export function FieldInput({
  field, value, onChange, parentValue, disabled, language, error, choices,
}: {
  field: FieldDefinition;
  value: Draft;
  onChange: (value: Draft) => void;
  parentValue?: Draft;
  disabled?: boolean;
  language: Language;
  error?: string | null;
  /** Choices from elsewhere on the profile (the collateral a policy covers), instead of an option list. */
  choices?: { value: string; label: string }[];
}) {
  const groupId = useId();
  const label = inputLabel(field, language);
  if (choices) {
    return (
      <Select
        label={label}
        value={typeof value === 'string' ? value : ''}
        onChange={(e) => onChange(e.target.value)}
        options={[{ value: '', label: choices.length ? '—' : 'No collateral recorded yet' }, ...choices]}
        disabled={disabled || choices.length === 0}
      />
    );
  }
  const options = (field.options ?? [])
    .filter((o) => !field.option_parent_field || o.parent_code === parentValue)
    .map((o) => ({ value: o.code, label: language === 'ne' && o.label_np ? o.label_np : o.label_en }));

  if (field.input_type === 'multi_select') {
    const chosen = new Set(Array.isArray(value) ? value : []);
    return (
      <fieldset className="flex flex-col gap-1.5 sm:col-span-2 xl:col-span-3" disabled={disabled}>
        <legend className="mb-1 text-sm font-medium">{label}</legend>
        <div className="grid max-h-48 grid-cols-1 gap-1 overflow-y-auto rounded-md border border-line p-2 sm:grid-cols-2">
          {options.map((o) => (
            <label key={o.value} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={chosen.has(o.value)}
                onChange={(e) => {
                  const next = new Set(chosen);
                  if (e.target.checked) next.add(o.value);
                  else next.delete(o.value);
                  onChange([...next]);
                }}
              />
              {o.label}
            </label>
          ))}
        </div>
      </fieldset>
    );
  }
  if (field.input_type === 'toggle') {
    return (
      <Select
        label={label}
        value={value === null ? '' : value ? 'yes' : 'no'}
        onChange={(e) => onChange(e.target.value === '' ? null : e.target.value === 'yes')}
        options={[{ value: '', label: '—' }, { value: 'yes', label: 'Yes' }, { value: 'no', label: 'No' }]}
        disabled={disabled}
      />
    );
  }
  const cascadesWithoutList = field.option_parent_field && options.length === 0 && Boolean(parentValue);
  if ((field.input_type === 'select' || field.input_type === 'radio') && field.options && !cascadesWithoutList) {
    const waiting = field.option_parent_field && !parentValue;
    return (
      <Select
        label={label}
        value={typeof value === 'string' ? value : ''}
        onChange={(e) => onChange(e.target.value)}
        options={[{ value: '', label: waiting ? `Choose the ${humanize(field.option_parent_field)} first` : '—' }, ...options]}
        disabled={disabled || Boolean(waiting)}
      />
    );
  }
  return (
    <Input
      id={`${groupId}-${field.field_key}`}
      label={label}
      type={field.input_type === 'date' ? 'date' : field.input_type === 'email' ? 'email' : 'text'}
      inputMode={field.input_type === 'number' ? 'decimal' : field.input_type === 'tel' ? 'tel' : undefined}
      value={typeof value === 'string' ? value : ''}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      error={error ?? undefined}
    />
  );
}

/** A field the profile cannot change here: its current value, and where it changes instead. */
function LockedField({ field, value, language }: { field: FieldDefinition; value: FieldValue | undefined; language: Language }) {
  return (
    <div className="flex flex-col gap-1.5" title={field.edit_note ?? undefined}>
      <span className="text-sm font-medium text-muted">{inputLabel(field, language)}</span>
      <span className="flex h-10 items-center rounded-md border border-dashed border-line px-3 text-sm text-muted">
        {formatValue(field, value, language)}
      </span>
      {field.edit_note && <span className="text-xs text-muted">{field.edit_note}</span>}
    </div>
  );
}

interface RowDraft {
  id: string | null;
  drafts: Drafts;
  original: Drafts;
  remove: boolean;
}

function GroupEditor({
  name, title, fields, rows, setRows, language, choicesFor,
}: {
  name: string;
  title: string;
  fields: FieldDefinition[];
  rows: RowDraft[];
  setRows: (rows: RowDraft[]) => void;
  language: Language;
  choicesFor: (field: FieldDefinition) => { value: string; label: string }[] | undefined;
}) {
  const update = (index: number, patch: Partial<RowDraft>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  const blank = (): RowDraft => {
    const drafts = Object.fromEntries(fields.map((f) => [f.field_key, toDraft(f, null)]));
    return { id: null, drafts, original: drafts, remove: false };
  };
  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-2 text-sm font-semibold">{title}</legend>
      {rows.length === 0 && <p className="text-sm text-muted">No {title.toLowerCase()} yet.</p>}
      {rows.map((row, index) => {
        const changed = row.id === null || fields.some((f) => !same(row.drafts[f.field_key], row.original[f.field_key]));
        return (
          <div
            key={row.id ?? `new-${index}`}
            className={cn('rounded-md border border-line p-3', row.remove && 'bg-danger-soft/40')}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-medium">
                {row.id === null ? `New ${GROUP_ROW[name] ?? 'row'}` : `${humanize(GROUP_ROW[name] ?? 'row')} ${index + 1}`}
                {row.remove && <Badge tone="danger">Will be removed</Badge>}
                {!row.remove && row.id !== null && changed && <Badge tone="info">Changed</Badge>}
              </span>
              {row.id === null ? (
                <Button variant="ghost" size="sm" onClick={() => setRows(rows.filter((_, i) => i !== index))}>
                  <Trash2 className="size-4" aria-hidden="true" /> Discard
                </Button>
              ) : (
                <Button variant="ghost" size="sm" onClick={() => update(index, { remove: !row.remove })}>
                  {row.remove ? <><RotateCcw className="size-4" aria-hidden="true" /> Keep</> : <><Trash2 className="size-4" aria-hidden="true" /> Remove</>}
                </Button>
              )}
            </div>
            {!row.remove && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {fields.map((f) => (
                  <FieldInput
                    key={f.field_key}
                    field={f}
                    value={row.drafts[f.field_key]}
                    onChange={(value) => update(index, { drafts: { ...row.drafts, [f.field_key]: value } })}
                    language={language}
                    error={localProblem(f, row.drafts[f.field_key])}
                    choices={choicesFor(f)}
                  />
                ))}
              </div>
            )}
          </div>
        );
      })}
      <div>
        <Button variant="secondary" size="sm" onClick={() => setRows([...rows, blank()])}>
          <Plus className="size-4" aria-hidden="true" /> Add {GROUP_ROW[name] ?? 'row'}
        </Button>
      </div>
    </fieldset>
  );
}

/**
 * Edits one section of the profile as a change request: only the fields that differ are proposed, with where
 * the values come from and why. Nothing changes until checkers approve it.
 */
export function ProfileSectionEditor({
  projectId, section, profile, groupTitles, language, onCancel, onSubmitted,
}: {
  projectId: string;
  section: FieldSection;
  profile: ProjectProfile;
  groupTitles: Record<string, string>;
  language: Language;
  onCancel: () => void;
  onSubmitted: (message: string) => void;
}) {
  const propose = useProposeChange('PROFILE');
  const inputs = section.fields.filter((f) => f.source !== 'auto' && !f.repeating_group);
  const groupFields = new Map<string, FieldDefinition[]>();
  for (const f of section.fields) {
    if (f.repeating_group) groupFields.set(f.repeating_group, [...(groupFields.get(f.repeating_group) ?? []), f]);
  }
  const original: Drafts = Object.fromEntries(inputs.map((f) => [f.field_key, toDraft(f, profile.values[f.field_key])]));
  const [drafts, setDrafts] = useState<Drafts>(original);
  const [groups, setGroups] = useState<Record<string, RowDraft[]>>(() =>
    Object.fromEntries(
      [...groupFields.entries()].map(([name, fields]) => [
        name,
        (profile.groups[name] ?? []).map((row: ProfileRow) => {
          const values = Object.fromEntries(fields.map((f) => [f.field_key, toDraft(f, row.values[f.field_key])]));
          return { id: row.id, drafts: values, original: values, remove: false };
        }),
      ]),
    ),
  );
  const [override, setOverride] = useState(false);
  const [source, setSource] = useState('');
  const [asOf, setAsOf] = useState(today());
  const [justification, setJustification] = useState('');
  const justificationId = useId();

  // Conditions follow what is being typed: choosing "Combined" brings the tunnel and penstock fields in
  const live = { ...profile.values, ...Object.fromEntries(Object.entries(drafts).map(([k, v]) => [k, v === '' ? null : v])) };
  const applies = (f: FieldDefinition) => conditionMet(f.condition, live as Record<string, FieldValue>);
  const canOverride = inputs.some((f) => f.editable === 'override');

  // A policy covers one of the collateral items already on record (not one being added or removed in this edit)
  const collateralChoices = (groups.collateral ?? [])
    .filter((row) => row.id && !row.remove)
    .map((row, index) => ({
      value: row.id as string,
      label: String(row.original.collateral_description || '') ||
        `${humanize(String(row.original.collateral_type || 'collateral'))} (item ${index + 1})`,
    }));
  const savedCollateral = (profile.groups.collateral ?? []).map((row, index) => ({
    value: row.id,
    label: String(row.values.collateral_description || '') ||
      `${humanize(String(row.values.collateral_type || 'collateral'))} (item ${index + 1})`,
  }));
  const choicesFor = (f: FieldDefinition) =>
    f.field_key === 'insurance_collateral_ref' ? (groups.collateral ? collateralChoices : savedCollateral) : undefined;

  const changes: Record<string, unknown> = {};
  for (const f of inputs) {
    if (f.editable === 'no' || (f.editable === 'override' && !override)) continue;
    if (!same(drafts[f.field_key], original[f.field_key])) changes[f.field_key] = toPayload(f, drafts[f.field_key]);
  }
  for (const [name, rows] of Object.entries(groups)) {
    const fields = groupFields.get(name) ?? [];
    const proposed = rows.flatMap((row) => {
      if (row.remove) return [{ id: row.id, remove: true }];
      const changed = fields.filter((f) => row.id === null || !same(row.drafts[f.field_key], row.original[f.field_key]));
      if (changed.length === 0) return [];
      const values = Object.fromEntries(changed.map((f) => [f.field_key, toPayload(f, row.drafts[f.field_key])]));
      return [row.id ? { id: row.id, ...values } : values];
    });
    if (proposed.length) changes[name] = proposed;
  }
  const problems = [
    ...inputs.map((f) => localProblem(f, drafts[f.field_key])),
    ...Object.entries(groups).flatMap(([name, rows]) =>
      rows.flatMap((row) => (groupFields.get(name) ?? []).map((f) => localProblem(f, row.drafts[f.field_key])))),
  ].filter(Boolean);
  const count = Object.keys(changes).length;
  const ready = count > 0 && problems.length === 0 && source.trim().length >= 3 &&
    justification.trim().length >= MIN_JUSTIFICATION && Boolean(asOf) && asOf <= today();

  const submit = () =>
    propose.mutate(
      {
        entityId: projectId,
        changes: { ...changes, source_reference: source.trim(), as_of_ad: asOf, ...(override ? { override: true } : {}) },
        justification: justification.trim(),
      },
      { onSuccess: () => onSubmitted(`Changes to ${section.title.toLowerCase()} submitted for approval.`) },
    );

  const serverProblems = propose.error ? getErrorMessage(propose.error).split('; ') : [];

  return (
    <form
      className="flex flex-col gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) submit();
      }}
    >
      {canOverride && (
        <label className="flex items-start gap-2 rounded-md bg-warning-soft p-3 text-sm">
          <input type="checkbox" className="mt-0.5" checked={override} onChange={(e) => setOverride(e.target.checked)} />
          <span>
            <span className="font-medium">Key core-banking values by hand.</span>{' '}
            These normally come from the core banking system. Values entered here are marked as an override until the
            next sync confirms them.
          </span>
        </label>
      )}

      {inputs.length > 0 && (
        // Bottom-aligned so a label that wraps does not push its input out of line with the row
        <div className="grid grid-cols-1 items-end gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {inputs.filter(applies).map((f) =>
            f.editable === 'no' || (f.editable === 'override' && !override) ? (
              <LockedField key={f.field_key} field={f} value={profile.values[f.field_key]} language={language} />
            ) : (
              <FieldInput
                key={f.field_key}
                field={f}
                value={drafts[f.field_key]}
                onChange={(value) => setDrafts((d) => ({ ...d, [f.field_key]: value }))}
                parentValue={f.option_parent_field ? drafts[f.option_parent_field] ?? (profile.values[f.option_parent_field] as Draft) : undefined}
                language={language}
                error={localProblem(f, drafts[f.field_key])}
              />
            ),
          )}
        </div>
      )}

      {[...groupFields.entries()].map(([name, fields]) => (
        <GroupEditor
          key={name}
          name={name}
          title={groupTitles[name] ?? humanize(name)}
          fields={fields}
          rows={groups[name] ?? []}
          setRows={(rows) => setGroups((g) => ({ ...g, [name]: rows }))}
          language={language}
          choicesFor={choicesFor}
        />
      ))}

      <div className="grid grid-cols-1 gap-4 border-t border-line pt-4 sm:grid-cols-2">
        <Input
          label="Source of these values"
          placeholder="e.g. Consultant's DPR revision 2, letter of 12 Nov"
          value={source}
          onChange={(e) => setSource(e.target.value)}
        />
        <Input label="True as of" type="date" max={today()} value={asOf} onChange={(e) => setAsOf(e.target.value)} />
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <label htmlFor={justificationId} className="text-sm font-medium">Justification</label>
          <textarea
            id={justificationId}
            rows={3}
            className="w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-muted"
            placeholder="Why these values change (at least 20 characters)"
            value={justification}
            onChange={(e) => setJustification(e.target.value)}
          />
        </div>
      </div>

      {serverProblems.length > 0 && (
        <div role="alert" className="rounded-md bg-danger-soft p-3 text-sm text-danger">
          <p className="font-medium">The change request was not accepted:</p>
          <ul className="mt-1 list-disc pl-5">{serverProblems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-3">
        <span className="mr-auto text-sm text-muted">
          {count === 0 ? 'No changes yet' : `${count} ${count === 1 ? 'change' : 'changes'} to propose`} · nothing
          changes until two checkers approve
        </span>
        <Button variant="secondary" onClick={onCancel} disabled={propose.isPending}>Cancel</Button>
        <Button type="submit" disabled={!ready} loading={propose.isPending}>Submit for approval</Button>
      </div>
    </form>
  );
}


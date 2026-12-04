import { useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { CircleCheck, CircleDashed, Pencil, Sigma, TriangleAlert } from 'lucide-react';
import { Badge, type BadgeTone } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardBody, CardHeader } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Skeleton } from '@/components/common/Skeleton';
import { EmptyState, ErrorState } from '@/components/common/States';
import { useApprovalQueue } from '@/hooks/queries';
import {
  type CollateralLtv,
  type FieldDefinition,
  type FieldSection,
  type FieldValue,
  type ProfileRow,
  type ProjectProfile,
  type Provenance,
  useFieldSchema,
  useProjectProfile,
} from '@/services/profile';
import { type Language, useUIStore } from '@/store/useUIStore';
import { cn } from '@/utils/cn';
import { formatDate, formatNumber, formatPercent, humanize } from '@/utils/format';
import { displayLabel, formatValue, isEmpty } from '@/utils/profileFormat';
import { ProfileSectionEditor } from './ProfileSectionEditor';

/** Sections whose repeating rows show as tables, with the title of each table. */
const GROUP_TITLES: Record<string, string> = {
  shareholders: 'Shareholders',
  collateral: 'Collateral',
  insurance: 'Insurance policies',
};
/** Calculated per row of a repeating table, not shown as a section figure. */
const ROW_CALCULATIONS = new Set(['collateral_ltv_pct']);

const PROVIDERS: { key: string; label: string; hint: string }[] = [
  { key: 'bank', label: 'Bank', hint: 'Bank staff and the core banking system' },
  { key: 'developer', label: 'Developer', hint: 'Company, licences, PPA, ownership, insurance' },
  { key: 'consultant', label: 'Consultant', hint: 'Design, progress and valuations' },
];

// ---------------------------------------------------------------- display helpers

const SOURCE_LABEL: Record<string, string> = { bank: 'Bank', developer: 'Developer', consultant: 'Consultant' };
const CHANNEL_LABEL: Record<string, string> = {
  bank_entry: 'entered by the bank', cbs_sync: 'core banking sync', template_upload: 'template upload', portal: 'portal',
};

function sourceName(field: FieldDefinition) {
  return field.source === 'cbs' ? 'CBS' : SOURCE_LABEL[field.provider] ?? humanize(field.provider);
}

function provenanceText(field: FieldDefinition, p: Provenance | null | undefined, filled: boolean): string {
  const who = field.source === 'cbs' ? 'Core banking system' : SOURCE_LABEL[field.provider] ?? field.provider;
  if (!p && filled) return `Supplied by: ${who}. Recorded in HPMS before the profile existed; its source was not recorded.`;
  if (!p) return `Supplied by: ${who}. Not received yet.`;
  const parts = [
    `Supplied by: ${SOURCE_LABEL[p.provider] ?? p.provider}`,
    `via ${CHANNEL_LABEL[p.channel] ?? p.channel}`,
    p.as_of_ad ? `as of ${p.as_of_ad}` : null,
    p.status === 'verified' ? `verified by ${p.verified_by}` : p.status === 'override' ? 'keyed by hand (override)' : 'not yet verified by the bank',
  ];
  return parts.filter(Boolean).join(', ');
}

/** Who supplies the field and whether the bank has verified it; the full trail is in the tooltip. */
function SourceTag({ field, provenance, filled }: { field: FieldDefinition; provenance?: Provenance | null; filled: boolean }) {
  const status = provenance?.status;
  const cbs = field.source === 'cbs';
  const verified = filled && (status === 'verified' || (cbs && status !== 'override'));
  const override = status === 'override';
  // A value stored before the registry (no provenance) was never submitted: no verification mark
  const pending = filled && !verified && !override && provenance != null;
  return (
    <span
      className="inline-flex items-center gap-1 text-[11px] font-medium leading-none text-muted"
      title={provenanceText(field, provenance, filled)}
    >
      <span className={cn('rounded px-1.5 py-0.5', cbs ? 'bg-primary-soft text-primary' : 'bg-neutral-soft')}>
        {sourceName(field)}
      </span>
      {filled && verified && <CircleCheck className="size-3.5 text-success" aria-label="Verified" />}
      {filled && override && <TriangleAlert className="size-3.5 text-warning" aria-label="Keyed by hand" />}
      {pending && <CircleDashed className="size-3.5" aria-label="Not yet verified" />}
    </span>
  );
}

function FieldItem({
  field, value, provenance, language,
}: { field: FieldDefinition; value: FieldValue | undefined; provenance?: Provenance | null; language: Language }) {
  const empty = isEmpty(value);
  const long = field.input_type === 'text' && typeof value === 'string' && value.length > 48;
  return (
    <div className={cn('min-w-0', long && 'sm:col-span-2')}>
      <dt className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
        <span>{displayLabel(field, language)}</span>
        <SourceTag field={field} provenance={provenance} filled={!empty} />
      </dt>
      <dd className={cn('mt-1 text-sm', empty ? 'text-muted' : 'font-medium')}>
        {empty && field.required === 'accept' ? <Badge tone="warning">Required, not received</Badge> : formatValue(field, value, language)}
      </dd>
    </div>
  );
}

function CalculatedFigure({ field, value, language }: { field: FieldDefinition; value: FieldValue | undefined; language: Language }) {
  return (
    <div className="rounded-md bg-surface-2 p-3" title={field.notes ?? undefined}>
      <dt className="flex items-center gap-1 text-xs text-muted">
        <Sigma className="size-3.5" aria-hidden="true" />
        {displayLabel(field, language)}
      </dt>
      <dd className="mt-1 font-semibold">{formatValue(field, value, language)}</dd>
    </div>
  );
}

function Meter({ filled, verified, applicable }: { filled: number; verified: number; applicable: number }) {
  const pct = (n: number) => (applicable ? Math.round((n / applicable) * 100) : 0);
  return (
    <div
      className="h-2 w-full overflow-hidden rounded-full bg-neutral-soft"
      role="img"
      aria-label={`${filled} of ${applicable} filled, ${verified} verified`}
    >
      <div className="flex h-full">
        <div className="h-full bg-success" style={{ width: `${pct(verified)}%` }} />
        <div className="h-full bg-primary/40" style={{ width: `${pct(filled - verified)}%` }} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- repeating tables

function daysUntil(iso: string): number {
  const today = new Date(new Date().toISOString().slice(0, 10)).getTime();
  return Math.round((new Date(iso).getTime() - today) / 86_400_000);
}

function expiryTone(days: number): BadgeTone {
  if (days < 0) return 'danger';
  return days <= 90 ? 'warning' : 'success';
}

function GroupTable({
  name, fields, rows, profile, language,
}: { name: string; fields: FieldDefinition[]; rows: ProfileRow[]; profile: ProjectProfile; language: Language }) {
  const collateral = profile.groups.collateral ?? [];
  const rowsLtv = (profile.calculated.collateral_rows ?? []) as CollateralLtv[];
  const ltv = new Map(rowsLtv.map((r) => [r.id, r.collateral_ltv_pct]));
  const columns: Column<ProfileRow>[] = fields.map((field, index) => ({
    key: field.field_key,
    header: displayLabel(field, language) + (field.unit && field.unit !== '%' ? ` (${field.unit})` : ''),
    align: field.input_type === 'number' ? 'right' : 'left',
    hideOnMobile: index > 2,
    render: (row: ProfileRow) => {
      const value = row.values[field.field_key];
      if (field.field_key === 'insurance_collateral_ref' && typeof value === 'string') {
        const item = collateral.find((c) => c.id === value);
        return item ? String(item.values.collateral_description ?? humanize(String(item.values.collateral_type))) : '—';
      }
      if (field.input_type === 'number' && field.unit && !isEmpty(value)) {
        return formatNumber(value as string, language, field.decimals ?? 2) + (field.unit === '%' ? '%' : '');
      }
      if (field.field_key === 'policy_expiry_date' && typeof value === 'string') {
        const days = daysUntil(value);
        return (
          <span className="flex flex-wrap items-center gap-2">
            {formatDate(value, language)}
            <Badge tone={expiryTone(days)}>{days < 0 ? 'Expired' : `${days} days`}</Badge>
          </span>
        );
      }
      return formatValue(field, value, language);
    },
  }));
  if (name === 'collateral') {
    columns.splice(columns.length - 1, 0, {
      key: 'ltv',
      header: 'LTV',
      align: 'right',
      render: (row) => formatPercent(ltv.get(row.id) ?? null, language),
    });
  }
  return (
    <DataTable
      caption={GROUP_TITLES[name] ?? humanize(name)}
      columns={columns}
      rows={rows}
      rowKey={(r) => r.id}
      empty={<EmptyState title={`No ${(GROUP_TITLES[name] ?? name).toLowerCase()} received`} />}
    />
  );
}

// ---------------------------------------------------------------- sections

interface SectionView {
  section: FieldSection;
  inputs: FieldDefinition[];
  calculated: FieldDefinition[];
  groups: [string, FieldDefinition[]][];
  filled: number;
  applicable: number;
}

function buildSections(schema: FieldSection[], profile: ProjectProfile): SectionView[] {
  const hidden = new Set(profile.not_applicable);
  return schema
    .filter((s) => s.section !== 'banner')
    .map((section) => {
      const visible = section.fields.filter((f) => !hidden.has(f.field_key));
      const inputs = visible.filter((f) => f.source !== 'auto' && !f.repeating_group);
      const calculated = visible.filter((f) => f.source === 'auto' && !ROW_CALCULATIONS.has(f.field_key));
      const groups = new Map<string, FieldDefinition[]>();
      for (const f of visible) if (f.repeating_group) groups.set(f.repeating_group, [...(groups.get(f.repeating_group) ?? []), f]);
      let filled = inputs.filter((f) => !isEmpty(profile.values[f.field_key])).length;
      let applicable = inputs.length;
      for (const [name] of groups) {
        applicable += 1;
        if ((profile.groups[name] ?? []).length) filled += 1;
      }
      return { section, inputs, calculated, groups: [...groups.entries()], filled, applicable };
    });
}

function SectionCard({
  view, profile, language, projectId, canEdit, editing, onEdit, onDone,
}: {
  view: SectionView;
  profile: ProjectProfile;
  language: Language;
  projectId: string;
  canEdit: boolean;
  editing: boolean;
  onEdit: () => void;
  onDone: (message: string | null) => void;
}) {
  const { section, inputs, calculated, groups } = view;
  const missing = inputs.filter((f) => f.required === 'accept' && isEmpty(profile.values[f.field_key])).length;
  const editable = section.fields.some((f) => f.editable !== 'no');
  return (
    <Card id={`profile-section-${section.section}`} className={cn('scroll-mt-4', editing && 'ring-2 ring-primary/40')}>
      <CardHeader
        title={`${section.section}. ${section.title}`}
        description={editing ? 'Editing: propose changes for approval' : `${view.filled} of ${view.applicable} received`}
        actions={
          <>
            {missing > 0 && !editing && <Badge tone="warning">{missing} required missing</Badge>}
            {canEdit && editable && !editing && (
              <Button variant="secondary" size="sm" onClick={onEdit} aria-label={`Edit ${section.title}`}>
                <Pencil className="size-4" aria-hidden="true" /> Edit
              </Button>
            )}
          </>
        }
      />
      {editing ? (
        <CardBody>
          <ProfileSectionEditor
            projectId={projectId}
            section={section}
            profile={profile}
            groupTitles={GROUP_TITLES}
            language={language}
            onCancel={() => onDone(null)}
            onSubmitted={(message) => onDone(message)}
          />
        </CardBody>
      ) : (
      <>
      {(calculated.length > 0 || inputs.length > 0) && (
        <CardBody className="flex flex-col gap-5">
          {calculated.length > 0 && (
            <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {calculated.map((f) => (
                <CalculatedFigure key={f.field_key} field={f} value={profile.calculated[f.field_key] as FieldValue} language={language} />
              ))}
            </dl>
          )}
          {inputs.length > 0 && (
            <dl className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
              {inputs.map((f) => (
                <FieldItem
                  key={f.field_key}
                  field={f}
                  value={profile.values[f.field_key]}
                  provenance={profile.provenance[f.field_key]}
                  language={language}
                />
              ))}
            </dl>
          )}
        </CardBody>
      )}
      {groups.map(([name, fields]) => (
        <div key={name} className="border-t border-line">
          <h3 className="px-4 pt-3 text-sm font-semibold">{GROUP_TITLES[name] ?? humanize(name)}</h3>
          <GroupTable name={name} fields={fields} rows={profile.groups[name] ?? []} profile={profile} language={language} />
        </div>
      ))}
      </>
      )}
    </Card>
  );
}

function Summary({ profile, language }: { profile: ProjectProfile; language: Language }) {
  const c = profile.completeness;
  const company = profile.values.company_name;
  const cif = profile.values.cif_number;
  return (
    <Card>
      <CardHeader
        title="Project profile"
        description={
          company ? (
            <>
              {String(company)}
              {cif ? <span className="text-muted"> · CIF {String(cif)}</span> : null}
            </>
          ) : (
            'No borrower linked yet'
          )
        }
        actions={
          <span className="text-sm text-muted">
            {c.filled} of {c.applicable} received · {c.verified} verified
          </span>
        }
      />
      <CardBody>
        <dl className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {PROVIDERS.map((p) => {
            const entry = c.by_provider[p.key] ?? { applicable: 0, filled: 0, verified: 0, required_missing: [] };
            const pct = entry.applicable ? Math.round((entry.filled / entry.applicable) * 100) : 0;
            return (
              <div key={p.key} className="rounded-md border border-line p-3">
                <dt className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-medium">{p.label}</span>
                  <span className="text-xs text-muted">{formatNumber(pct, language, 0)}%</span>
                </dt>
                <dd className="mt-2 flex flex-col gap-2">
                  <Meter filled={entry.filled} verified={entry.verified} applicable={entry.applicable} />
                  <span className="text-xs text-muted">
                    {entry.filled} of {entry.applicable} received · {entry.verified} verified
                  </span>
                  <span className="text-xs text-muted">{p.hint}</span>
                  {entry.required_missing.length > 0 && (
                    <Badge tone="warning">{entry.required_missing.length} required missing</Badge>
                  )}
                </dd>
              </div>
            );
          })}
        </dl>
        <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
          <span className="inline-flex items-center gap-1"><CircleCheck className="size-3.5 text-success" aria-hidden="true" /> Verified by the bank</span>
          <span className="inline-flex items-center gap-1"><CircleDashed className="size-3.5" aria-hidden="true" /> Received, not yet verified</span>
          <span className="inline-flex items-center gap-1"><TriangleAlert className="size-3.5 text-warning" aria-hidden="true" /> CBS figure keyed by hand</span>
          <span className="inline-flex items-center gap-1"><Sigma className="size-3.5" aria-hidden="true" /> Calculated</span>
        </p>
      </CardBody>
    </Card>
  );
}

function SectionNav({ views }: { views: SectionView[] }) {
  return (
    <nav aria-label="Profile sections" className="hidden lg:block">
      <ol className="sticky top-4 flex flex-col gap-0.5 rounded-lg border border-line bg-surface p-2 text-sm">
        {views.map((v) => (
          <li key={v.section.section}>
            <a
              href={`#profile-section-${v.section.section}`}
              onClick={(e) => {
                e.preventDefault();
                document.getElementById(`profile-section-${v.section.section}`)?.scrollIntoView({ behavior: 'smooth' });
              }}
              className="flex items-start justify-between gap-2 rounded-md px-2 py-1.5 text-muted hover:bg-surface-2 hover:text-fg"
            >
              <span>{v.section.section}. {v.section.title}</span>
              <span className="text-xs tabular-nums">{v.filled}/{v.applicable}</span>
            </a>
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** Profile change requests for this project still waiting for a checker (makers see their own). */
function usePendingProfileChanges(projectId: string): number {
  const queue = useApprovalQueue({ entity_type: 'PROFILE' });
  return (queue.data?.approvals ?? []).filter(
    (a) => a.entity_type === 'PROFILE' && a.entity_id === projectId && ['submitted', 'recommended'].includes(a.current_state),
  ).length;
}

export function ProfileTab({ projectId, canEdit = false }: { projectId: string; canEdit?: boolean }) {
  const language = useUIStore((s) => s.language);
  const schema = useFieldSchema('profile');
  const profile = useProjectProfile(projectId);
  const [editing, setEditing] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const pending = usePendingProfileChanges(projectId);
  const failed = schema.isError ? schema : profile.isError ? profile : null;
  if (failed) {
    return (
      <Card>
        <ErrorState error={failed.error} onRetry={() => void failed.refetch()} />
      </Card>
    );
  }
  if (!schema.data || !profile.data) return <Skeleton className="h-48 w-full" />;
  const views = buildSections(schema.data, profile.data);
  let body: ReactNode = views.map((v) => (
    <SectionCard
      key={v.section.section}
      view={v}
      profile={profile.data}
      language={language}
      projectId={projectId}
      canEdit={canEdit}
      editing={editing === v.section.section}
      onEdit={() => {
        setEditing(v.section.section);
        setNotice(null);
      }}
      onDone={(message) => {
        setEditing(null);
        if (message) setNotice(message);
      }}
    />
  ));
  if (views.length === 0) body = <Card><EmptyState title="No profile fields are set up" /></Card>;
  return (
    <div className="flex flex-col gap-6">
      {(notice || pending > 0) && (
        <p role="status" className={cn('rounded-md p-3 text-sm', notice ? 'bg-success-soft text-success' : 'bg-primary-soft text-primary')}>
          {notice && <>{notice} The values change once two checkers approve it. </>}
          {pending > 0 && <>{pending} profile {pending === 1 ? 'change is' : 'changes are'} awaiting approval. </>}
          <Link to="/approvals" className="font-medium underline">View approvals</Link>
        </p>
      )}
      <Summary profile={profile.data} language={language} />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <SectionNav views={views} />
        <div className="flex flex-col gap-6">{body}</div>
      </div>
    </div>
  );
}

import { useEffect, useState, type ReactNode } from 'react';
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

const SOURCE_LABEL: Record<string, string> = {
  bank: 'Bank', developer: 'Developer', consultant: 'Consultant',
  doed: 'Department of Electricity Development (DoED)',
};
const CHANNEL_LABEL: Record<string, string> = {
  bank_entry: 'entered by the bank', cbs_sync: 'core banking sync', template_upload: 'template upload', portal: 'portal',
  gov_source: 'the government register, through Data sources',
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

/** Short codes keep the source column narrow; the full name is read out and shown in the tooltip. */
const SOURCE_CODE: Record<string, string> = { bank: 'Bank', developer: 'Dev', consultant: 'Cons', doed: 'DoED' };

/** Who supplies the field and whether the bank has verified it; the full trail is in the tooltip. */
function SourceTag({ field, provenance, filled }: { field: FieldDefinition; provenance?: Provenance | null; filled: boolean }) {
  const status = provenance?.status;
  const cbs = field.source === 'cbs';
  const verified = filled && (status === 'verified' || (cbs && status !== 'override'));
  const override = status === 'override';
  // A value stored before the registry (no provenance) was never submitted: no verification mark
  const pending = filled && !verified && !override && provenance != null;
  // A value taken from a government register is tagged with the register, whoever usually supplies the field
  const official = filled && provenance?.channel === 'gov_source' && provenance.provider ? provenance.provider : null;
  const code = cbs ? 'CBS' : official ? SOURCE_CODE[official] ?? official.toUpperCase()
    : SOURCE_CODE[field.provider] ?? humanize(field.provider);
  return (
    <span
      className="inline-flex items-center justify-end gap-1 text-2xs font-semibold uppercase tracking-wider text-muted"
      title={provenanceText(field, provenance, filled)}
    >
      <span aria-hidden="true" className={cn((cbs || official) && 'text-primary')}>{code}</span>
      <span className="sr-only">{official ? SOURCE_LABEL[official] ?? official : sourceName(field)}</span>
      <span className="grid size-3.5 place-items-center">
        {filled && verified && <CircleCheck className="size-3.5 text-success" aria-label="Verified" />}
        {filled && override && <TriangleAlert className="size-3.5 text-warning" aria-label="Keyed by hand" />}
        {pending && <CircleDashed className="size-3.5" aria-label="Not yet verified" />}
      </span>
    </span>
  );
}

/** One ledger row: label, value, source. Rows sit in one or two columns with hairline rules between them. */
function FieldItem({
  field, value, provenance, language,
}: { field: FieldDefinition; value: FieldValue | undefined; provenance?: Provenance | null; language: Language }) {
  const empty = isEmpty(value);
  const required = field.required === 'accept';
  return (
    <div className="relative grid grid-cols-[minmax(7rem,2fr)_minmax(0,3fr)_4.25rem] items-baseline gap-x-3 border-b border-line px-4 py-2 text-[13px] leading-5 xl:odd:border-r">
      <dt className="min-w-0 text-muted">
        <span>{displayLabel(field, language)}</span>
        {required && (
          <>
            <span aria-hidden="true" className="ml-0.5 text-warning">*</span>
            <span className="sr-only"> (required)</span>
          </>
        )}
      </dt>
      <dd className={cn('min-w-0 break-words', empty ? 'text-muted' : 'font-medium tabular-nums')}>
        {empty && required ? (
          <span className="inline-flex items-center gap-1.5 font-medium text-warning">
            <span className="size-1.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
            Not received
          </span>
        ) : (
          formatValue(field, value, language)
        )}
      </dd>
      <dd className="text-right">
        <SourceTag field={field} provenance={provenance} filled={!empty} />
      </dd>
    </div>
  );
}

function CalculatedFigure({ field, value, language }: { field: FieldDefinition; value: FieldValue | undefined; language: Language }) {
  return (
    <div className="w-1/2 border-r border-line px-4 py-2.5 even:border-r-0 lg:w-1/4 lg:even:border-r lg:[&:nth-child(4n)]:border-r-0" title={field.notes ?? undefined}>
      <dt className="flex items-center gap-1 text-2xs font-semibold uppercase tracking-wider text-muted">
        <Sigma className="size-3" aria-hidden="true" />
        {displayLabel(field, language)}
      </dt>
      <dd className="mt-0.5 text-base font-semibold tabular-nums">{formatValue(field, value, language)}</dd>
    </div>
  );
}

function Meter({ filled, verified, applicable, className }: { filled: number; verified: number; applicable: number; className?: string }) {
  const pct = (n: number) => (applicable ? Math.round((n / applicable) * 100) : 0);
  return (
    <div
      className={cn('h-1.5 w-full overflow-hidden rounded-sm bg-neutral-soft', className)}
      role="img"
      aria-label={`${filled} of ${applicable} filled, ${verified} verified`}
    >
      <div className="flex h-full">
        <div className="h-full bg-success" style={{ width: `${pct(verified)}%` }} />
        <div className="h-full bg-primary/50" style={{ width: `${pct(filled - verified)}%` }} />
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
      empty={<p className="px-4 pb-3 text-[13px] text-muted">No {(GROUP_TITLES[name] ?? name).toLowerCase()} received</p>}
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
    <Card id={`profile-section-${section.section}`} className={cn('scroll-mt-4 overflow-hidden', editing && 'ring-2 ring-primary/40')}>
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
      {calculated.length > 0 && (
        <dl className="flex flex-wrap border-b border-line">
          {calculated.map((f) => (
            <CalculatedFigure key={f.field_key} field={f} value={profile.calculated[f.field_key] as FieldValue} language={language} />
          ))}
        </dl>
      )}
      {inputs.length > 0 && (
        // -mb-px tucks the last row's rule under the panel's own border
        <dl className="-mb-px grid grid-cols-1 xl:grid-cols-2">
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
      {groups.map(([name, fields]) => (
        <div key={name} className="border-t border-line">
          <h3 className="px-4 pb-1.5 pt-3 text-2xs font-semibold uppercase tracking-wider text-muted">
            {GROUP_TITLES[name] ?? humanize(name)}
          </h3>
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
  const overall = c.applicable ? Math.round((c.filled / c.applicable) * 100) : 0;
  return (
    <Card className="overflow-hidden">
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
          <div className="flex items-center gap-3">
            <span className="whitespace-nowrap text-xs text-muted">
              {c.filled} of {c.applicable} received · {c.verified} verified
            </span>
            <Meter filled={c.filled} verified={c.verified} applicable={c.applicable} className="hidden w-28 sm:block" />
            <span className="text-sm font-semibold tabular-nums">{formatNumber(overall, language, 0)}%</span>
          </div>
        }
      />
      <dl className="grid grid-cols-1 divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0">
        {PROVIDERS.map((p) => {
          const entry = c.by_provider[p.key] ?? { applicable: 0, filled: 0, verified: 0, required_missing: [] };
          const pct = entry.applicable ? Math.round((entry.filled / entry.applicable) * 100) : 0;
          return (
            <div key={p.key} className="flex flex-col gap-1.5 px-4 py-3">
              <dt className="flex items-baseline justify-between gap-2">
                <span className="text-2xs font-semibold uppercase tracking-wider text-muted" title={p.hint}>{p.label}</span>
                <span className="text-base font-semibold tabular-nums">{formatNumber(pct, language, 0)}%</span>
              </dt>
              <dd className="flex flex-col gap-1.5">
                <Meter filled={entry.filled} verified={entry.verified} applicable={entry.applicable} />
                <span className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                  <span className="tabular-nums">
                    {entry.filled} of {entry.applicable} received · {entry.verified} verified
                  </span>
                  {entry.required_missing.length > 0 && (
                    <Badge tone="warning">{entry.required_missing.length} required missing</Badge>
                  )}
                </span>
                <span className="text-xs text-muted">{p.hint}</span>
              </dd>
            </div>
          );
        })}
      </dl>
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line bg-surface-2 px-4 py-2 text-2xs text-muted">
        <span className="inline-flex items-center gap-1"><CircleCheck className="size-3.5 text-success" aria-hidden="true" /> Verified by the bank</span>
        <span className="inline-flex items-center gap-1"><CircleDashed className="size-3.5" aria-hidden="true" /> Received, not yet verified</span>
        <span className="inline-flex items-center gap-1"><TriangleAlert className="size-3.5 text-warning" aria-hidden="true" /> CBS figure keyed by hand</span>
        <span className="inline-flex items-center gap-1"><Sigma className="size-3.5" aria-hidden="true" /> Calculated</span>
        <span className="inline-flex items-center gap-1"><span className="text-warning" aria-hidden="true">*</span> Required</span>
        <span className="inline-flex items-center gap-1 sm:ml-auto">
          Sources: <b className="font-semibold text-primary">CBS</b> core banking · <b className="font-semibold">Bank</b> · <b className="font-semibold">Dev</b> developer · <b className="font-semibold">Cons</b> consultant
        </span>
      </p>
    </Card>
  );
}

/** The section in view, so the index can mark it while the officer scrolls a long profile. */
function useActiveSection(ids: string[]): string | null {
  const [active, setActive] = useState<string | null>(ids[0] ?? null);
  const key = ids.join(',');
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return;
    const visible = new Map<string, number>();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const e of entries) visible.set(e.target.id, e.isIntersecting ? e.boundingClientRect.top : Infinity);
        const top = [...visible.entries()].filter(([, t]) => t !== Infinity).sort((x, y) => x[1] - y[1])[0];
        if (top) setActive(top[0].replace('profile-section-', ''));
      },
      { root: document.getElementById('main'), rootMargin: '0px 0px -60% 0px' },
    );
    for (const id of key.split(',')) {
      const el = document.getElementById(`profile-section-${id}`);
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, [key]);
  return active;
}

function SectionNav({ views, profile }: { views: SectionView[]; profile: ProjectProfile }) {
  const active = useActiveSection(views.map((v) => v.section.section));
  return (
    <nav aria-label="Profile sections" className="sticky top-0 hidden self-start lg:block">
      <div className="overflow-hidden rounded-lg border border-line bg-surface shadow-card">
        <p className="border-b border-line bg-surface-2 px-3 py-2 text-2xs font-semibold uppercase tracking-wider text-muted">
          Sections
        </p>
        <ol className="flex flex-col py-1 text-[13px]">
          {views.map((v) => {
            const current = active === v.section.section;
            const missing = v.inputs.some((f) => f.required === 'accept' && isEmpty(profile.values[f.field_key]));
            return (
              <li key={v.section.section}>
                <a
                  href={`#profile-section-${v.section.section}`}
                  aria-current={current ? 'location' : undefined}
                  onClick={(e) => {
                    e.preventDefault();
                    document.getElementById(`profile-section-${v.section.section}`)?.scrollIntoView({ behavior: 'smooth' });
                  }}
                  className={cn(
                    'relative flex flex-col gap-1 px-3 py-1.5 transition-colors',
                    "before:absolute before:inset-y-1 before:left-0 before:w-0.5 before:content-['']",
                    current ? 'bg-primary-soft/60 text-fg before:bg-primary' : 'text-muted hover:bg-surface-2 hover:text-fg',
                  )}
                >
                  <span className="flex items-start justify-between gap-2">
                    <span className="flex min-w-0 gap-1.5">
                      <span className="w-4 shrink-0 tabular-nums text-muted">{v.section.section}</span>
                      <span className={cn(current && 'font-medium')}>{v.section.title}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5 text-2xs tabular-nums">
                      {missing && <span className="size-1.5 rounded-full bg-warning" title="Required fields missing" />}
                      {v.filled}/{v.applicable}
                    </span>
                  </span>
                  <Meter filled={v.filled} verified={0} applicable={v.applicable} className="ml-5.5 h-0.5 w-auto" />
                </a>
              </li>
            );
          })}
        </ol>
      </div>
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
    <div className="flex flex-col gap-4">
      {(notice || pending > 0) && (
        <p role="status" className={cn('rounded-md p-3 text-sm', notice ? 'bg-success-soft text-success' : 'bg-primary-soft text-primary')}>
          {notice && <>{notice} The values change once two checkers approve it. </>}
          {pending > 0 && <>{pending} profile {pending === 1 ? 'change is' : 'changes are'} awaiting approval. </>}
          <Link to="/approvals" className="font-medium underline">View approvals</Link>
        </p>
      )}
      <Summary profile={profile.data} language={language} />
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <SectionNav views={views} profile={profile.data} />
        <div className="flex flex-col gap-4">{body}</div>
      </div>
    </div>
  );
}

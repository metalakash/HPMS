import { useMemo, useState } from 'react';
import { CheckCircle2, ExternalLink, Link2, RefreshCw, Search, X } from 'lucide-react';
import { Link, useSearchParams } from 'react-router';
import { Badge, type BadgeTone } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Input, Select } from '@/components/common/Field';
import { Skeleton } from '@/components/common/Skeleton';
import { EmptyState, ErrorState } from '@/components/common/States';
import { DetailDrawer } from '@/components/drawers/DetailDrawer';
import { PageHeader } from '@/components/layout/PageHeader';
import { BaseModal } from '@/components/modals/BaseModal';
import { JustificationModal } from '@/components/modals/JustificationModal';
import { useProjects } from '@/hooks/queries';
import { getErrorMessage } from '@/services/api';
import { useProposeChange } from '@/services/changeRequests';
import {
  type ComparedField, type ComparedState, type Comparison, type DataSource, type LicenceRecord, type MatchReasons,
  type SourceLink, type SourceSnapshot, recordId, useComparison, useDataSources, useDecideLink, useLinkByHand,
  useSourceLinks, useSourceRecords, useSyncSource,
} from '@/services/dataSources';
import { useAuthStore } from '@/store/useAuthStore';
import { cn } from '@/utils/cn';
import { formatDate, formatNumber, toNumber } from '@/utils/format';

const mw = (value: string | null | undefined) => {
  const n = toNumber(value ?? null);
  return n === null ? '—' : `${formatNumber(n, 'en', n % 1 === 0 ? 0 : 1)} MW`;
};
/** The district, or all of them when the record spans several. */
const place = (record: LicenceRecord) => record.district ?? (record.districts?.length ? record.districts.join(', ') : null);
const pct = (value: number) => `${Math.round(value * 100)}%`;
const dateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : '—';

const SNAPSHOT_TONE: Record<SourceSnapshot['status'], BadgeTone> = { ok: 'success', unchanged: 'neutral', failed: 'danger' };
const SNAPSHOT_LABEL: Record<SourceSnapshot['status'], string> = { ok: 'Read and checked', unchanged: 'No change', failed: 'Not read' };

/** Why the matcher put a record beside a project, in a line a reviewer can check. */
function why(reasons: MatchReasons | null, method: string): string[] {
  if (!reasons) return [];
  if (reasons.linked_by_hand) return [`Linked by hand by ${reasons.linked_by_hand}`];
  if (reasons.licence_number) return [`Licence ${reasons.licence_number.source} is on file`];
  const out: string[] = [];
  if (method === 'coordinates' && reasons.distance_km !== undefined) out.push(`${reasons.distance_km} km apart`);
  const name = reasons.name?.similarity ?? 0;
  const promoter = reasons.promoter?.similarity ?? 0;
  if (name >= promoter && name > 0) out.push(`Name ${pct(name)} alike`);
  else if (promoter > 0) out.push(`Promoter name ${pct(promoter)} alike`);
  const gap = reasons.capacity?.difference_pct;
  if (gap !== null && gap !== undefined) out.push(gap === 0 ? 'Same capacity' : `Capacity ${gap}% apart`);
  if (reasons.river) out.push(reasons.river.agrees ? 'Same river' : 'Different river');
  if (method !== 'coordinates' && reasons.distance_km !== undefined) out.push(`${reasons.distance_km} km apart`);
  return out;
}

function ProjectCell({ link }: { link: SourceLink }) {
  if (!link.project) return <span className="text-muted">—</span>;
  return (
    <Link to={`/projects/${link.project.id}`} className="rounded-sm font-medium text-primary hover:underline">
      {link.project.name}
      <span className="block text-xs font-normal text-muted">
        {link.project.code} · {mw(link.project.capacity_mw)}
      </span>
    </Link>
  );
}

function RecordCell({ record, licence }: { record: LicenceRecord | null; licence: string }) {
  if (!record) return <span className="text-muted">Licence {licence}, no longer listed</span>;
  return (
    <div>
      <span className="font-medium">{record.name}</span>
      <span className="block text-xs text-muted">
        Licence {record.licence_no} · {mw(record.capacity_mw)}
        {place(record) ? ` · ${place(record)}` : ''}
      </span>
      {record.promoter && <span className="block text-xs text-muted">{record.promoter}</span>}
    </div>
  );
}

// ---------------------------------------------------------------- the source itself

function SourceCard({ source, isAdmin, onNotice }: { source: DataSource; isAdmin: boolean; onNotice: (m: string) => void }) {
  const sync = useSyncSource();
  const current = source.current;
  const last = source.last_fetch;
  const changes = current?.changes;
  const changed = changes && !changes.same_as && !changes.first_copy
    ? [`${changes.added?.length ?? 0} added`, `${changes.changed?.length ?? 0} changed`, `${changes.removed?.length ?? 0} removed`].join(' · ')
    : null;
  return (
    <Card>
      <CardHeader
        title={source.label}
        description={
          <>
            {source.publisher} ·{' '}
            <a href={source.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
              Open the published page <ExternalLink className="size-3" aria-hidden="true" />
            </a>
          </>
        }
        actions={
          isAdmin && (
            <Button
              variant="secondary"
              size="sm"
              loading={sync.isPending}
              onClick={() =>
                sync.mutate(source.key, {
                  onSuccess: (s) =>
                    onNotice(
                      s.status === 'failed'
                        ? `${source.publisher}: the page was not read. ${s.error ?? ''}`
                        : s.status === 'unchanged'
                          ? `${source.publisher}: no change since the last check.`
                          : `${source.publisher}: ${s.row_count} records read and checked against the page's totals.`,
                    ),
                })
              }
            >
              <RefreshCw aria-hidden="true" /> Check now
            </Button>
          )
        }
      />
      <dl className="grid grid-cols-2 gap-x-6 gap-y-4 px-4 pb-4 sm:grid-cols-4">
        <div>
          <dt className="text-xs text-muted">As published</dt>
          <dd className="mt-0.5 font-medium">{current?.source_updated_text ?? '—'}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Licences listed</dt>
          <dd className="mt-0.5 font-medium tabular-nums">{current?.row_count ?? '—'}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Capacity listed</dt>
          <dd className="mt-0.5 font-medium tabular-nums">{mw(current?.parsed_capacity_mw)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Last checked</dt>
          <dd className="mt-0.5">
            {last ? (
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{dateTime(last.fetched_at)}</span>
                <Badge tone={SNAPSHOT_TONE[last.status]}>{SNAPSHOT_LABEL[last.status]}</Badge>
              </span>
            ) : (
              <span className="text-muted">Never</span>
            )}
          </dd>
        </div>
      </dl>
      {(changed || last?.error || sync.isError) && (
        <div className="flex flex-col gap-1 border-t border-line px-4 py-3 text-sm">
          {changed && <p className="text-muted">Since the copy before: {changed}</p>}
          {last?.status === 'failed' && last.error && (
            <p className="text-danger">The last check was not kept: {last.error}</p>
          )}
          {sync.isError && <p role="alert" className="text-danger">{getErrorMessage(sync.error)}</p>}
        </div>
      )}
      {!current && !last && (
        <p className="border-t border-line px-4 py-3 text-sm text-muted">
          No copy of this register yet.{isAdmin ? ' Check now to read it.' : ' An administrator can read it.'}
        </p>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- suggested links

function ReviewQueue({ source, canDecide, onNotice }: { source: DataSource; canDecide: boolean; onNotice: (m: string) => void }) {
  const links = useSourceLinks(source.key, 'suggested');
  const decide = useDecideLink();
  const [busy, setBusy] = useState<string | null>(null);
  const act = (link: SourceLink, confirm: boolean) => {
    setBusy(link.id);
    decide.mutate(
      { linkId: link.id, confirm },
      {
        onSuccess: () =>
          onNotice(
            confirm
              ? `${link.project?.name}: linked to licence ${link.external_id}. Compare its values under Linked projects.`
              : `${link.project?.name}: licence ${link.external_id} will not be suggested again.`,
          ),
        onSettled: () => setBusy(null),
      },
    );
  };
  const columns: Column<SourceLink>[] = [
    { key: 'project', header: 'Project', render: (link) => <ProjectCell link={link} /> },
    { key: 'record', header: 'Listed by the source', render: (link) => <RecordCell record={link.record} licence={link.external_id} /> },
    {
      key: 'why',
      header: 'Why it was suggested',
      hideOnMobile: true,
      render: (link) => (
        <ul className="text-xs text-muted">
          {why(link.reasons, link.match_method).map((line) => <li key={line}>{line}</li>)}
        </ul>
      ),
    },
    { key: 'score', header: 'Match', align: 'right', render: (link) => (link.score === null ? '—' : pct(link.score)) },
  ];
  if (canDecide) {
    columns.push({
      key: 'decide',
      header: 'Decision',
      align: 'right',
      render: (link) => (
        <div className="flex flex-col items-end gap-1.5 xl:flex-row xl:justify-end">
          <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => act(link, false)} aria-label={`Not ${link.project?.name}`}>
            <X aria-hidden="true" /> Not this
          </Button>
          <Button size="sm" loading={busy === link.id && decide.isPending} disabled={busy !== null} onClick={() => act(link, true)} aria-label={`Confirm ${link.project?.name}`}>
            <CheckCircle2 aria-hidden="true" /> Same project
          </Button>
        </div>
      ),
    });
  }
  return (
    <Card>
      <CardHeader
        title="To review"
        description="Records that look like one of the bank's projects. Nothing is linked until someone confirms it."
      />
      {links.isError ? (
        <ErrorState error={links.error} onRetry={() => void links.refetch()} />
      ) : (
        <DataTable
          caption="Suggested links to review"
          columns={columns}
          rows={links.data ?? []}
          rowKey={(link) => link.id}
          loading={links.isLoading}
          empty={<EmptyState title="Nothing to review" description="New suggestions appear after each check of the source." />}
        />
      )}
      {decide.isError && <p role="alert" className="px-4 pb-3 text-sm text-danger">{getErrorMessage(decide.error)}</p>}
    </Card>
  );
}

// ---------------------------------------------------------------- confirmed links and their values

function LinkedProjects({ source, onCompare }: { source: DataSource; onCompare: (link: SourceLink) => void }) {
  const links = useSourceLinks(source.key, 'confirmed');
  const columns: Column<SourceLink>[] = [
    { key: 'project', header: 'Project', render: (link) => <ProjectCell link={link} /> },
    { key: 'record', header: 'Listed by the source', render: (link) => <RecordCell record={link.record} licence={link.external_id} /> },
    {
      key: 'confirmed',
      header: 'Confirmed',
      hideOnMobile: true,
      render: (link) => (
        <>
          {formatDate(link.decided_at?.slice(0, 10))}
          <span className="block text-xs text-muted">{link.decided_by}</span>
        </>
      ),
    },
    {
      key: 'compare',
      header: 'Values',
      align: 'right',
      render: (link) => (
        <Button size="sm" variant="secondary" onClick={() => onCompare(link)} aria-label={`Compare values for ${link.project?.name}`}>
          Compare
        </Button>
      ),
    },
  ];
  return (
    <Card>
      <CardHeader title="Linked projects" description="Compare a project's profile with the official record, and propose what differs." />
      {links.isError ? (
        <ErrorState error={links.error} onRetry={() => void links.refetch()} />
      ) : (
        <DataTable
          caption="Projects linked to a record"
          columns={columns}
          rows={links.data ?? []}
          rowKey={(link) => link.id}
          loading={links.isLoading}
          empty={<EmptyState title="No linked projects yet" description="Confirm a suggestion, or link a record by hand below." />}
        />
      )}
    </Card>
  );
}

const STATE: Record<ComparedState, { tone: BadgeTone; label: string }> = {
  same: { tone: 'success', label: 'Matches' },
  missing: { tone: 'warning', label: 'Not in profile' },
  differs: { tone: 'danger', label: 'Differs' },
  unavailable: { tone: 'neutral', label: 'Not given' },
};
// District and province travel together: the district list depends on the province
const PAIRED: Record<string, string> = { district: 'province', province: 'district' };

const shown = (value: string | number | null, label: string | null) =>
  value === null || value === '' ? '—' : label ? `${label}` : String(value);

function ComparisonTable({ comparison, chosen, onToggle, canPropose }: {
  comparison: Comparison; chosen: Set<string>; onToggle: (field: ComparedField) => void; canPropose: boolean;
}) {
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Profile values beside the official record</caption>
      <thead>
        <tr className="border-b border-line text-left text-xs text-muted">
          {canPropose && <th scope="col" className="w-8 py-2"><span className="sr-only">Propose</span></th>}
          <th scope="col" className="py-2 pr-3 font-medium">Field</th>
          <th scope="col" className="py-2 pr-3 font-medium">In the profile</th>
          <th scope="col" className="py-2 pr-3 font-medium">Official</th>
        </tr>
      </thead>
      <tbody>
        {comparison.fields.map((field) => {
          const proposable = field.state === 'missing' || field.state === 'differs';
          return (
            <tr key={field.field_key} className="border-b border-line align-top last:border-0">
              {canPropose && (
                <td className="py-2.5">
                  {proposable && (
                    <input
                      type="checkbox"
                      className="size-4 accent-primary"
                      checked={chosen.has(field.field_key)}
                      onChange={() => onToggle(field)}
                      aria-label={`Propose the official ${field.label.toLowerCase()}`}
                    />
                  )}
                </td>
              )}
              <th scope="row" className="py-2.5 pr-3 text-left font-medium">
                {field.label}
                <span className="mt-1 block"><Badge tone={STATE[field.state].tone}>{STATE[field.state].label}</Badge></span>
              </th>
              <td className="py-2.5 pr-3">
                {shown(field.current, field.current_label)}
                {field.provenance?.provider && (
                  <span className="block text-xs text-muted">
                    from {field.provenance.provider}
                    {field.provenance.as_of_ad ? `, ${formatDate(field.provenance.as_of_ad)}` : ''}
                  </span>
                )}
              </td>
              <td className="py-2.5 pr-3">
                {shown(field.official, field.official_label)}
                {field.note && <span className="block text-xs text-muted">{field.note}</span>}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function ComparisonDrawer({ link, source, canPropose, onClose, onNotice }: {
  link: SourceLink; source: DataSource; canPropose: boolean; onClose: () => void; onNotice: (m: string) => void;
}) {
  const comparison = useComparison(link.id);
  const propose = useProposeChange('OFFICIAL_VALUES');
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState(false);
  const data = comparison.data;
  const proposable = useMemo(
    () => new Set((data?.fields ?? []).filter((f) => f.state === 'missing' || f.state === 'differs').map((f) => f.field_key)),
    [data],
  );
  const toggle = (field: ComparedField) =>
    setChosen((previous) => {
      const next = new Set(previous);
      const keys = [field.field_key, PAIRED[field.field_key]].filter((k) => k && proposable.has(k));
      const on = !previous.has(field.field_key);
      keys.forEach((k) => (on ? next.add(k) : next.delete(k)));
      return next;
    });
  const reference = `${source.label}, as published ${source.current?.source_updated_text ?? formatDate(data?.source_as_of)}`;
  const sameCount = data?.fields.filter((f) => f.state === 'same').length ?? 0;

  return (
    <>
      <DetailDrawer
        isOpen
        onClose={onClose}
        title={`Official values: ${link.project?.name ?? link.external_id}`}
        loading={comparison.isLoading}
        footer={
          canPropose && data ? (
            <div className="flex flex-wrap items-center justify-end gap-3">
              <span className="text-xs text-muted">
                {proposable.size === 0 ? 'The profile already holds every official value given.' : `${chosen.size} of ${proposable.size} chosen`}
              </span>
              <Button disabled={chosen.size === 0} onClick={() => setAsking(true)}>Propose for approval</Button>
            </div>
          ) : undefined
        }
      >
        {comparison.isError ? (
          <ErrorState error={comparison.error} onRetry={() => void comparison.refetch()} />
        ) : data ? (
          <div className="flex flex-col gap-4">
            <div className="rounded-md bg-surface-2 p-3 text-sm">
              <p className="font-medium">{data.record.name}</p>
              <p className="text-muted">
                Licence {data.record.licence_no} · {mw(data.record.capacity_mw)} · issued {data.record.issue_bs ?? '—'} BS
                {data.record.validity_bs ? ` · valid to ${data.record.validity_bs} BS` : ''}
                {data.record.cod_bs ? ` · operating since ${data.record.cod_bs} BS` : ''}
              </p>
              {data.record.promoter && <p className="text-muted">{data.record.promoter}</p>}
              <p className="mt-1 text-xs text-muted">
                Copy as published {source.current?.source_updated_text ?? formatDate(data.source_as_of)}. Profile capacity{' '}
                {mw(data.project.capacity_mw)}; capacity changes go through a project change request.
              </p>
            </div>
            <p className="text-sm text-muted">
              {sameCount} of {data.fields.length} values match.{' '}
              {canPropose ? 'Choose what to take from the record; checkers approve it before the profile changes.' : ''}
            </p>
            <ComparisonTable comparison={data} chosen={chosen} onToggle={toggle} canPropose={canPropose} />
          </div>
        ) : (
          <Skeleton className="h-64 w-full" />
        )}
      </DetailDrawer>
      {asking && data && (
        <JustificationModal
          isOpen
          onClose={() => setAsking(false)}
          entityType="Official values"
          entityId={data.project.code}
          actionName={`taking official values for ${data.project.name}`}
          isLoading={propose.isPending}
          allowDocument={false}
          onSubmit={async ({ reason }) => {
            const values = Object.fromEntries(
              data.fields.filter((f) => chosen.has(f.field_key)).map((f) => [f.field_key, f.official]),
            );
            try {
              await propose.mutateAsync({
                entityId: data.project.id,
                changes: {
                  source: data.source, snapshot_id: data.snapshot_id, external_id: data.external_id,
                  source_reference: reference, ...values,
                },
                justification: reason,
              });
            } catch (error) {
              throw new Error(getErrorMessage(error), { cause: error });
            }
            setAsking(false);
            onNotice(`${data.project.name}: ${chosen.size} official value${chosen.size === 1 ? '' : 's'} sent for approval.`);
            onClose();
          }}
        >
          <ul className="mb-3 text-sm">
            {data.fields.filter((f) => chosen.has(f.field_key)).map((f) => (
              <li key={f.field_key}>
                <span className="text-muted">{f.label}:</span> {shown(f.official, f.official_label)}
              </li>
            ))}
          </ul>
          <p className="mb-3 text-xs text-muted">Source: {reference}</p>
        </JustificationModal>
      )}
    </>
  );
}

// ---------------------------------------------------------------- the register itself

function LinkModal({ record, source, onClose, onNotice }: {
  record: LicenceRecord; source: DataSource; onClose: () => void; onNotice: (m: string) => void;
}) {
  const projects = useProjects({ page_size: 100 });
  const link = useLinkByHand();
  const [projectId, setProjectId] = useState('');
  const options = (projects.data?.data ?? [])
    .map((p) => ({ value: p.id, label: `${p.name_en} (${p.project_code}, ${mw(p.installed_capacity_mw)})` }))
    .sort((a, b) => a.label.localeCompare(b.label));
  return (
    <BaseModal
      isOpen
      onClose={onClose}
      title={`Link licence ${record.licence_no}`}
      description={`${record.name}, ${mw(record.capacity_mw)}${place(record) ? `, ${place(record)}` : ''}`}
      size="md"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!projectId}
            loading={link.isPending}
            onClick={() =>
              link.mutate(
                { key: source.key, projectId, externalId: recordId(record) },
                {
                  onSuccess: (l) => {
                    onNotice(`${l.project?.name}: linked to licence ${record.licence_no}.`);
                    onClose();
                  },
                },
              )
            }
          >
            Link
          </Button>
        </div>
      }
    >
      <Select
        label="Project"
        placeholder={projects.isLoading ? 'Loading projects…' : 'Choose a project'}
        options={options}
        value={projectId}
        onChange={(e) => setProjectId(e.target.value)}
      />
      <p className="mt-2 text-xs text-muted">Use this when the suggestions missed the project. The link counts as confirmed by you.</p>
      {link.isError && <p role="alert" className="mt-2 text-sm text-danger">{getErrorMessage(link.error)}</p>}
    </BaseModal>
  );
}

function Register({ source, canLink, onNotice }: { source: DataSource; canLink: boolean; onNotice: (m: string) => void }) {
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [linking, setLinking] = useState<LicenceRecord | null>(null);
  const records = useSourceRecords(source.current ? source.key : undefined, query);
  const columns: Column<LicenceRecord>[] = [
    {
      key: 'name',
      header: 'Project',
      render: (r) => (
        <>
          <span className="font-medium">{r.name}</span>
          {r.river && <span className="block text-xs text-muted">{r.river}</span>}
        </>
      ),
    },
    { key: 'licence', header: 'Licence', render: (r) => r.licence_no },
    { key: 'capacity', header: 'Capacity', align: 'right', render: (r) => mw(r.capacity_mw) },
    { key: 'district', header: 'District', hideOnMobile: true, render: (r) => place(r) ?? '—' },
    { key: 'promoter', header: 'Promoter', hideOnMobile: true, render: (r) => r.promoter ?? '—' },
    source.fields.includes('acod')
      ? { key: 'cod', header: 'Operating since', hideOnMobile: true, render: (r) => (r.cod_bs ? `${r.cod_bs} BS` : '—') }
      : { key: 'valid', header: 'Valid to', hideOnMobile: true, render: (r) => (r.validity_bs ? `${r.validity_bs} BS` : '—') },
  ];
  if (canLink) {
    columns.push({
      key: 'link',
      header: 'Link',
      align: 'right',
      render: (r) => (
        <Button size="sm" variant="ghost" onClick={() => setLinking(r)} aria-label={`Link ${r.name} to a project`}>
          <Link2 aria-hidden="true" /> Link
        </Button>
      ),
    });
  }
  return (
    <Card>
      <CardHeader
        title="The register"
        description={
          records.data ? `${records.data.total} of ${source.current?.row_count ?? 0} records${query ? ` matching "${query}"` : ''}` : 'Search by name, promoter, river, district or licence number'
        }
      />
      <form
        className="flex items-end gap-2 px-4 pb-3"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(text.trim());
        }}
      >
        <Input label="Search the register" hideLabel placeholder="Name, promoter, river, district or licence" value={text} onChange={(e) => setText(e.target.value)} className="w-full max-w-md" />
        <Button type="submit" variant="secondary"><Search aria-hidden="true" /> Search</Button>
      </form>
      {!source.current ? (
        <EmptyState title="No copy of the register yet" />
      ) : records.isError ? (
        <ErrorState error={records.error} onRetry={() => void records.refetch()} />
      ) : (
        <DataTable
          caption="Records in the register"
          columns={columns}
          rows={records.data?.data ?? []}
          rowKey={recordId}
          loading={records.isLoading}
          empty={<EmptyState title="No record matches" />}
        />
      )}
      {linking && <LinkModal record={linking} source={source} onClose={() => setLinking(null)} onNotice={onNotice} />}
    </Card>
  );
}

// ---------------------------------------------------------------- page

/** "DoED power plants in operation: hydro above 1 MW" -> "Power plants in operation". */
const tabLabel = (source: DataSource) => {
  const name = source.label.replace(/^DoED\s+/, '').split(':')[0];
  return name.charAt(0).toUpperCase() + name.slice(1);
};

export default function DataSourcesPage() {
  const roles = useAuthStore((state) => state.user?.roles ?? []);
  const isAdmin = roles.includes('admin');
  const canAuthor = isAdmin || roles.includes('maker');
  const sources = useDataSources();
  const [notice, setNotice] = useState<string | null>(null);
  const [comparing, setComparing] = useState<SourceLink | null>(null);
  const [params, setParams] = useSearchParams();
  const list = sources.data ?? [];
  const source = list.find((s) => s.key === params.get('source')) ?? list[0];

  return (
    <>
      <PageHeader
        title="Data sources"
        description="Public registers checked against the portfolio. Official values reach a project only through approval."
      />
      {notice && (
        <p role="status" className="mb-4 flex items-center gap-2 rounded-md bg-success-soft px-3 py-2 text-sm text-success">
          <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" /> {notice}
        </p>
      )}
      {sources.isError ? (
        <ErrorState error={sources.error} onRetry={() => void sources.refetch()} />
      ) : sources.isLoading || !source ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        <>
          <div role="tablist" aria-label="Sources" className="mb-5 flex gap-1 overflow-x-auto border-b border-line">
            {list.map((s) => (
              <button
                key={s.key}
                type="button"
                role="tab"
                id={`source-tab-${s.key}`}
                aria-selected={s.key === source.key}
                aria-controls="source-tabpanel"
                onClick={() => {
                  setComparing(null);
                  setParams(s.key === list[0].key ? {} : { source: s.key }, { replace: true });
                }}
                className={cn(
                  '-mb-px flex items-center gap-2 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors',
                  s.key === source.key ? 'border-primary text-primary' : 'border-transparent text-muted hover:text-fg',
                )}
              >
                {tabLabel(s)}
                {s.links.suggested > 0 && <Badge tone="warning">{`${s.links.suggested} to review`}</Badge>}
              </button>
            ))}
          </div>
          <section
            id="source-tabpanel"
            role="tabpanel"
            aria-labelledby={`source-tab-${source.key}`}
            aria-label={source.label}
            className="flex flex-col gap-6"
          >
            <SourceCard source={source} isAdmin={isAdmin} onNotice={setNotice} />
            <ReviewQueue source={source} canDecide={canAuthor} onNotice={setNotice} />
            <LinkedProjects source={source} onCompare={setComparing} />
            <Register key={source.key} source={source} canLink={canAuthor} onNotice={setNotice} />
            {comparing && comparing.source === source.key && (
              <ComparisonDrawer
                link={comparing}
                source={source}
                canPropose={canAuthor}
                onClose={() => setComparing(null)}
                onNotice={setNotice}
              />
            )}
          </section>
        </>
      )}
    </>
  );
}

import { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { AlertTriangle } from 'lucide-react';
import { Badge, type BadgeTone } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card } from '@/components/common/Card';
import { Pagination } from '@/components/common/Pagination';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Select } from '@/components/common/Field';
import { EmptyState, ErrorState } from '@/components/common/States';
import { PageHeader } from '@/components/layout/PageHeader';
import { BaseModal } from '@/components/modals/BaseModal';
import { useApprovalQueue, useDecideApproval } from '@/hooks/queries';
import { getErrorMessage } from '@/services/api';
import { type FieldDefinition, useFieldSchema } from '@/services/profile';
import type { ApprovalItem, ApprovalQueueFilters, ApprovalStateName } from '@/types/api';
import { fieldLabel, formatDate, humanize } from '@/utils/format';
import { displayLabel, formatValue } from '@/utils/profileFormat';

const MIN_REJECTION_REMARKS = 10;

const STATES: { value: ApprovalStateName; label: string; tone: BadgeTone }[] = [
  { value: 'submitted', label: 'Awaiting first check', tone: 'warning' },
  { value: 'recommended', label: 'Awaiting final approval', tone: 'info' },
  { value: 'approved', label: 'Approved', tone: 'success' },
  { value: 'rejected', label: 'Rejected', tone: 'danger' },
];

function StateBadge({ state }: { state: string }) {
  const known = STATES.find((s) => s.value === state);
  return <Badge tone={known?.tone ?? 'neutral'}>{known?.label ?? humanize(state)}</Badge>;
}

const PAGE_SIZE = 50;

function display(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
}

/** How a request's fields are named and shown: by the field registry for profile requests, generically otherwise. */
interface Labelling {
  label: (key: string) => string;
  show: (key: string, value: unknown) => string;
}

const GENERIC: Labelling = { label: fieldLabel, show: (_key, value) => display(value) };

function profileLabelling(fields: Map<string, FieldDefinition>): Labelling {
  return {
    label: (key) => {
      const field = fields.get(key);
      if (field) return displayLabel(field, 'en');
      if (key === 'as_of_ad') return 'True as of';
      if (key === 'override') return 'Core-banking override';
      if (key === 'external_id') return 'Record';
      if (key === 'snapshot_id') return 'Snapshot';
      return fieldLabel(key);
    },
    show: (key, value) => {
      const field = fields.get(key);
      if (key === 'remove') return value ? 'Remove this row' : '—';
      if (typeof value === 'boolean' && !field) return value ? 'Yes' : 'No';
      return field ? formatValue(field, value as never, 'en') : display(value);
    },
  };
}

/** A list of records (budget lines, projection quarters, profile rows) as a small table rather than raw data. */
function Value({ value, labelling = GENERIC, field }: { value: unknown; labelling?: Labelling; field?: string }) {
  if (!Array.isArray(value) || value.length === 0 || typeof value[0] !== 'object' || value[0] === null) {
    return <>{field ? labelling.show(field, value) : display(value)}</>;
  }
  const keys = [...new Set(value.flatMap((row) => Object.keys((row ?? {}) as object)))].filter((k) => k !== 'id');
  return (
    <table className="text-xs">
      <thead>
        <tr>{keys.map((k) => <th key={k} scope="col" className="pr-2 text-left font-medium text-muted">{labelling.label(k)}</th>)}</tr>
      </thead>
      <tbody>
        {value.map((row, index) => (
          <tr key={index}>
            {row === null ? (
              <td colSpan={keys.length} className="pr-2 text-muted">New row</td>
            ) : (
              keys.map((k) => (
                <td key={k} className="pr-2 tabular-nums">{labelling.show(k, (row as Record<string, unknown>)[k])}</td>
              ))
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Requests that set profile fields: by hand, or official values taken from a government source. */
const PROFILE_KINDS = ['PROFILE', 'OFFICIAL_VALUES'];
/** Where a request's values come from, rather than values it changes. */
const ABOUT = ['source_reference', 'as_of_ad', 'source', 'snapshot_id', 'external_id'];

/** Profile requests are named and shown by the field registry, loaded only when the queue holds one. */
function useLabelling(items: ApprovalItem[]): (item: ApprovalItem) => Labelling {
  const schema = useFieldSchema('profile', items.some((a) => PROFILE_KINDS.includes(a.entity_type)));
  const profile = useMemo(() => {
    const fields = new Map((schema.data ?? []).flatMap((s) => s.fields.map((f) => [f.field_key, f] as const)));
    return profileLabelling(fields);
  }, [schema.data]);
  return (item) => (PROFILE_KINDS.includes(item.entity_type) ? profile : GENERIC);
}

function summary(item: ApprovalItem, labelling: Labelling): string {
  const fields = Object.keys(item.changes ?? {}).filter((k) => !ABOUT.includes(k));
  return fields.length ? fields.map(labelling.label).join(', ') : '—';
}

/** Change requests the signed-in user may see: checkers see all, makers their own. */
export default function ApprovalQueuePage() {
  const [params, setParams] = useSearchParams();
  const status = params.get('status') ?? '';
  const page = Math.max(1, Number(params.get('page')) || 1);
  // The queue is paged: it used to show only the newest 50 requests, with no way to reach older ones
  const query = useApprovalQueue({ status, skip: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE } as ApprovalQueueFilters);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const approvals = query.data?.approvals ?? [];
  const selected = approvals.find((a) => a.id === selectedId) ?? null;
  const labellingFor = useLabelling(approvals);

  const columns: Column<ApprovalItem>[] = [
    {
      key: 'request',
      header: 'Request',
      render: (a) => (
        <div className="min-w-0">
          <p className="font-medium">{a.entity_label ?? a.entity_id}</p>
          <p className="text-xs text-muted">{humanize(a.entity_type)}</p>
        </div>
      ),
    },
    {
      key: 'changes',
      header: 'Fields changed',
      hideOnMobile: true,
      render: (a) => <span className="line-clamp-2 max-w-xs text-muted">{summary(a, labellingFor(a))}</span>,
    },
    {
      key: 'maker',
      header: 'Submitted by',
      hideOnMobile: true,
      render: (a) => a.maker_name ?? a.maker_id,
    },
    {
      key: 'submitted',
      header: 'Submitted',
      hideOnMobile: true,
      render: (a) => <span className="whitespace-nowrap">{formatDate(a.submitted_at)}</span>,
    },
    { key: 'state', header: 'Status', render: (a) => <StateBadge state={a.current_state} /> },
    {
      key: 'action',
      header: 'Action',
      align: 'right',
      render: (a) => (
        <Button variant="secondary" size="sm" onClick={() => setSelectedId(a.id)}>
          {a.can_decide ? 'Review' : 'View'}
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Approvals"
        description="Change requests under maker-checker control. A change takes effect after two different checkers approve it."
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Select
          label="Status"
          className="w-full sm:w-64"
          value={status}
          onChange={(e) => setParams(e.target.value ? { status: e.target.value } : {})}
          placeholder="All requests"
          options={STATES.map((s) => ({ value: s.value, label: s.label }))}
        />
      </div>

      <Card>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : (
          <DataTable
            caption="Change requests"
            columns={columns}
            rows={approvals}
            rowKey={(a) => a.id}
            loading={query.isLoading}
            empty={
              <EmptyState
                title={status ? 'No requests in this state' : 'No change requests'}
                description={
                  status
                    ? undefined
                    : 'Requests appear here when a maker proposes a change to a project or loan.'
                }
              />
            }
          />
        )}
        {(query.data?.total ?? 0) > PAGE_SIZE && (
          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            totalCount={query.data?.total ?? 0}
            onPageChange={(next) => setParams({ ...(status ? { status } : {}), page: String(next) })}
          />
        )}
      </Card>

      {selected && (
        <ReviewModal key={selected.id} item={selected} labelling={labellingFor(selected)} onClose={() => setSelectedId(null)} />
      )}
    </>
  );
}

function ReviewModal({ item, labelling, onClose }: { item: ApprovalItem; labelling: Labelling; onClose: () => void }) {
  const decide = useDecideApproval();
  const [remarks, setRemarks] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const remarksRef = useRef<HTMLTextAreaElement>(null);

  // Rejecting needs a reason, so the cursor goes straight to where it is written
  useEffect(() => {
    if (rejecting) remarksRef.current?.focus();
  }, [rejecting]);

  // The backend says whether the next approval applies the change (a one-check rule has no recommendation)
  const finalStep = (item as ApprovalItem & { final_step?: boolean }).final_step ?? item.current_state === 'recommended';
  // What is changing first; where it comes from and the date it holds for after
  const META = ['source_reference', 'as_of_ad', 'override'];
  const fields = Object.keys(item.changes ?? {}).sort((a, b) => Number(META.includes(a)) - Number(META.includes(b)));
  const remarksOk = remarks.trim().length >= MIN_REJECTION_REMARKS;

  const act = (verb: 'approve' | 'reject') =>
    decide.mutate({ id: item.id, verb, remarks: remarks.trim() }, { onSuccess: onClose });

  const footer = item.can_decide ? (
    <div className="flex flex-wrap justify-end gap-2">
      {rejecting ? (
        <>
          <Button variant="ghost" onClick={() => setRejecting(false)} disabled={decide.isPending}>
            Back
          </Button>
          <Button
            variant="danger"
            onClick={() => act('reject')}
            disabled={!remarksOk}
            loading={decide.isPending}
          >
            Confirm rejection
          </Button>
        </>
      ) : (
        <>
          <Button
            variant="secondary"
            onClick={() => setRejecting(true)}
            disabled={decide.isPending}
          >
            Reject
          </Button>
          <Button onClick={() => act('approve')} loading={decide.isPending}>
            {finalStep ? 'Approve and apply' : 'Recommend'}
          </Button>
        </>
      )}
    </div>
  ) : undefined;

  return (
    <BaseModal
      isOpen
      onClose={onClose}
      size="lg"
      title={item.entity_label ?? `${humanize(item.entity_type)} ${item.entity_id}`}
      description={`${humanize(item.entity_type)} change request`}
      footer={footer}
    >
      <div className="flex flex-col gap-4 text-sm">
        <dl className="grid grid-cols-1 gap-x-4 gap-y-3 rounded-md bg-surface-2 p-3 sm:grid-cols-2">
          <div>
            <dt className="text-muted">Status</dt>
            <dd className="mt-1">
              <StateBadge state={item.current_state} />
            </dd>
          </div>
          <div>
            <dt className="text-muted">Submitted by</dt>
            <dd className="mt-1 font-medium">{item.maker_name ?? item.maker_id}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-muted">Justification</dt>
            <dd className="mt-1">{item.justification ?? '—'}</dd>
          </div>
        </dl>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <caption className="sr-only">Proposed changes</caption>
            <thead>
              <tr className="border-b border-line text-left text-muted">
                <th scope="col" className="py-2 pr-3 font-medium">
                  Field
                </th>
                <th scope="col" className="py-2 pr-3 font-medium">
                  Value when submitted
                </th>
                <th scope="col" className="py-2 font-medium">
                  Proposed
                </th>
              </tr>
            </thead>
            <tbody>
              {fields.map((field) => (
                <tr key={field} className="border-b border-line last:border-0">
                  <th scope="row" className="py-2 pr-3 text-left align-top font-medium">
                    {labelling.label(field)}
                  </th>
                  <td className="py-2 pr-3 align-top text-muted">
                    <Value value={item.previous_values?.[field]} labelling={labelling} field={field} />
                  </td>
                  <td className="py-2 align-top font-medium">
                    <Value value={item.changes?.[field]} labelling={labelling} field={field} />
                  </td>
                </tr>
              ))}
              {fields.length === 0 && (
                <tr>
                  <td colSpan={3} className="py-2 text-muted">
                    The details of this request are not available.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {item.can_decide && (
          <div className="flex flex-col gap-1.5">
            <label htmlFor="decision-remarks" className="font-medium">
              Remarks{rejecting ? ' (required to reject)' : ' (optional)'}
            </label>
            <textarea
              ref={remarksRef}
              id="decision-remarks"
              rows={3}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              className="w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-muted"
              aria-invalid={rejecting && !remarksOk ? true : undefined}
              aria-describedby={rejecting && !remarksOk ? 'decision-remarks-hint' : undefined}
            />
            {rejecting && !remarksOk && (
              <p id="decision-remarks-hint" className="text-muted">
                Give a reason of at least {MIN_REJECTION_REMARKS} characters.
              </p>
            )}
          </div>
        )}

        {item.can_decide && !finalStep && !rejecting && (
          <p className="text-muted">
            Recommending passes this to a second checker for final approval. Nothing changes yet.
          </p>
        )}

        {decide.isError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md bg-danger-soft p-3 text-danger"
          >
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {getErrorMessage(decide.error)}
          </div>
        )}
      </div>
    </BaseModal>
  );
}

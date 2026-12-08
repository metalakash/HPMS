import { useState } from 'react';
import { AlertCircle, AlertTriangle, Check, CheckCircle2 } from 'lucide-react';
import { Card, CardHeader } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Skeleton } from '@/components/common/Skeleton';
import { StatCard } from '@/components/common/StatCard';
import { EmptyState, ErrorState } from '@/components/common/States';
import {
  CovenantDetailDrawer,
  CovenantStatusBadge,
  formatRatio,
} from '@/components/drawers/CovenantDetailDrawer';
import { ProposeFiguresModal, ProposeTermsModal } from '@/components/covenants/CovenantInputModals';
import { PageHeader } from '@/components/layout/PageHeader';
import { useCovenantResults } from '@/hooks/queries';
import { useAuthStore } from '@/store/useAuthStore';
import type { CovenantMetric, CovenantResultRow } from '@/types/api';
import { cn } from '@/utils/cn';
import { formatDate, formatFiscalQuarter, humanize } from '@/utils/format';

/** A count that matters only when it is above zero: coloured then, plain at zero. */
function Count({ value, tone }: { value: number; tone: 'danger' | 'warning' }) {
  return <span className={cn(value > 0 && (tone === 'danger' ? 'text-danger' : 'text-warning'))}>{value}</span>;
}

function Ratio({ metric, unit }: { metric: CovenantMetric; unit: 'x' | '%' }) {
  const tone =
    metric.status === 'breached' ? 'text-danger' : metric.status === 'warning' ? 'text-warning' : '';
  return (
    <span className={cn('whitespace-nowrap tabular-nums', tone, tone && 'font-semibold')}>
      {formatRatio(metric, unit)}
      {tone && <span className="sr-only"> ({metric.status})</span>}
    </span>
  );
}

export default function CompliancePage() {
  const results = useCovenantResults();
  const [selected, setSelected] = useState<CovenantResultRow | null>(null);
  const [proposing, setProposing] = useState<'figures' | 'terms' | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const roles = useAuthStore((state) => state.user?.roles ?? []);
  const isAdmin = roles.includes('admin');
  const canProposeFigures = isAdmin || roles.includes('maker');
  const ProposeModal = proposing === 'terms' ? ProposeTermsModal : ProposeFiguresModal;
  const rows = results.data ?? [];
  const count = (status: CovenantResultRow['overall_status']) =>
    rows.filter((row) => row.overall_status === status).length;

  const columns: Column<CovenantResultRow>[] = [
    {
      key: 'project',
      header: 'Project',
      render: (row) => (
        <button
          type="button"
          onClick={() => setSelected(row)}
          className="rounded-sm text-left font-medium text-primary hover:underline"
        >
          {row.project_name}
          <span className="block text-xs font-normal text-muted">{row.project_code}</span>
        </button>
      ),
    },
    { key: 'stage', header: 'Stage', hideOnMobile: true, render: (row) => humanize(row.project_stage) },
    { key: 'dscr', header: 'DSCR', align: 'right', render: (row) => <Ratio metric={row.dscr} unit="x" /> },
    { key: 'icr', header: 'ICR', align: 'right', render: (row) => <Ratio metric={row.icr} unit="x" /> },
    { key: 'ltv', header: 'LTV', align: 'right', render: (row) => <Ratio metric={row.ltv} unit="%" /> },
    { key: 'status', header: 'Status', render: (row) => <CovenantStatusBadge status={row.overall_status} /> },
    {
      key: 'tested',
      header: 'Tested at',
      hideOnMobile: true,
      render: (row) => (
        <>
          {formatFiscalQuarter(row.quarter)}
          <span className="block text-xs text-muted">{formatDate(row.test_date)}</span>
        </>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Compliance"
        description="Covenant tests calculated from each borrower's reported financials and loan schedule"
      />

      {notice && (
        <p role="status" className="mb-4 flex items-start gap-2 rounded-md bg-success-soft p-3 text-sm text-success">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>{notice}</span>
        </p>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="Projects tested"
          icon={<Check className="size-4" />}
          value={rows.length}
          loading={results.isLoading}
        />
        <StatCard
          label="In breach"
          icon={<AlertCircle className="size-4" />}
          value={<Count value={count('breached')} tone="danger" />}
          loading={results.isLoading}
        />
        <StatCard
          label="Close to a limit"
          icon={<AlertTriangle className="size-4" />}
          value={<Count value={count('warning')} tone="warning" />}
          loading={results.isLoading}
        />
      </div>

      <div className="mt-6">
        <Card>
          <CardHeader
            title="Covenant status"
            description="Latest test per project, breaches first. Select a project to see the calculation and its history."
          />
          {results.isError ? (
            <ErrorState error={results.error} onRetry={() => void results.refetch()} />
          ) : results.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-48 w-full" />
            </div>
          ) : (
            <DataTable
              caption="Latest covenant test per project"
              columns={columns}
              rows={rows}
              rowKey={(row) => row.project_id}
              empty={
                <EmptyState
                  title="No covenant tests yet"
                  description="Results appear once a project's quarterly financials are recorded."
                />
              }
            />
          )}
        </Card>
      </div>

      {selected && !proposing && (
        <CovenantDetailDrawer
          isOpen
          onClose={() => setSelected(null)}
          projectId={selected.project_id}
          projectName={selected.project_name}
          onProposeFigures={canProposeFigures ? () => setProposing('figures') : undefined}
          onProposeTerms={isAdmin ? () => setProposing('terms') : undefined}
        />
      )}
      {selected && proposing && (
        <ProposeModal
          projectId={selected.project_id}
          projectName={selected.project_name}
          onClose={() => setProposing(null)}
          onSubmitted={(message) => {
            setNotice(message);
            setProposing(null);
            setSelected(null);
          }}
        />
      )}
    </>
  );
}

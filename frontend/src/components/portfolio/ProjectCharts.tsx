import { BarList } from '@/components/charts/BarList';
import { LineChart } from '@/components/charts/LineChart';
import { Card, CardBody, CardHeader } from '@/components/common/Card';
import { Skeleton } from '@/components/common/Skeleton';
import { EmptyState, ErrorState } from '@/components/common/States';
import { useLoanProjection, useProjectLoans } from '@/hooks/queries';
import { useUIStore } from '@/store/useUIStore';
import type { ProjectionQuarter } from '@/types/api';
import { formatCrore, toNumber } from '@/utils/format';

const sum = (values: (string | null | undefined)[]) => values.reduce((total, v) => total + (toNumber(v) ?? 0), 0);
const pct = (part: number, whole: number) => (whole > 0 ? `${Math.round((part / whole) * 100)}%` : '—');

/** Sanctioned, drawn and still owed across the project's loan accounts, on one scale. */
export function LoanPositionCard({ projectId }: { projectId: string }) {
  const language = useUIStore((s) => s.language);
  const loans = useProjectLoans(projectId);
  const rows = loans.data?.data ?? [];
  const sanctioned = sum(rows.map((l) => l.sanctioned_amount));
  const disbursed = sum(rows.map((l) => l.disbursed_amount));
  const outstanding = sum(rows.map((l) => l.outstanding_principal));

  return (
    <Card>
      <CardHeader
        title="Loan position"
        description={rows.length > 0 ? `${rows.length} ${rows.length === 1 ? 'account' : 'accounts'}, in NPR` : undefined}
      />
      <CardBody>
        {loans.isError ? (
          <ErrorState error={loans.error} onRetry={() => void loans.refetch()} />
        ) : loans.isLoading ? (
          <div className="space-y-4" aria-hidden="true">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState title="No loan accounts linked" />
        ) : (
          <BarList
            label="Loan position"
            max={Math.max(sanctioned, disbursed, outstanding)}
            items={[
              { key: 'sanctioned', label: 'Sanctioned', value: sanctioned, valueLabel: formatCrore(sanctioned, language) },
              {
                key: 'disbursed',
                label: 'Disbursed',
                value: disbursed,
                valueLabel: formatCrore(disbursed, language),
                note: `${pct(disbursed, sanctioned)} of sanctioned`,
              },
              {
                key: 'outstanding',
                label: 'Outstanding',
                value: outstanding,
                valueLabel: formatCrore(outstanding, language),
                note: `${pct(disbursed - outstanding, disbursed)} repaid`,
              },
            ]}
          />
        )}
      </CardBody>
    </Card>
  );
}

const quarterAxis = (q: ProjectionQuarter) => `${q.label.replace(/ end$/i, '')} ${q.fiscal_year.slice(2)}`;
const quarterTitle = (q: ProjectionQuarter) => `FY ${q.fiscal_year} · ${q.label}`;

/** This project's quarter-end outstanding from its disbursement and repayment plan. */
export function ProjectProjectionCard({ projectId, className }: { projectId: string; className?: string }) {
  const language = useUIStore((s) => s.language);
  const query = useLoanProjection();
  const quarters = query.data?.quarters ?? [];
  const borrower = query.data?.projects.find((p) => p.project_id === projectId);
  const today = new Date().toISOString().slice(0, 10);
  const todayIndex = quarters.findIndex((q) => q.period_end_ad >= today);

  return (
    <Card className={className}>
      <CardHeader
        title="Projected outstanding"
        description="Quarter-end principal from this borrower's disbursement and repayment plan"
      />
      <CardBody>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.isLoading ? (
          <Skeleton className="h-60 w-full" />
        ) : !borrower || quarters.length < 2 ? (
          <EmptyState
            title="No repayment plan on file"
            description="The projected balance appears once this borrower's plan is loaded."
          />
        ) : (
          <LineChart
            caption="Projected outstanding for this project by quarter"
            periods={quarters.map(quarterAxis)}
            periodTitles={quarters.map(quarterTitle)}
            series={[
              {
                key: 'outstanding',
                label: 'Outstanding',
                color: 'var(--c-series-1)',
                values: borrower.outstanding.map((v) => toNumber(v)),
              },
            ]}
            formatValue={(n) => formatCrore(n, language)}
            formatTick={(n) => formatCrore(n, language, { bare: true })}
            marker={todayIndex > 0 ? { index: todayIndex, label: 'Now' } : undefined}
          />
        )}
      </CardBody>
    </Card>
  );
}

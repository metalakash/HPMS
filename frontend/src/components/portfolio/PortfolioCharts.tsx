import { Link } from 'react-router';
import { BarList, type BarListItem } from '@/components/charts/BarList';
import { LineChart, type LineSeries } from '@/components/charts/LineChart';
import { Card, CardBody, CardHeader } from '@/components/common/Card';
import { Skeleton } from '@/components/common/Skeleton';
import { EmptyState, ErrorState } from '@/components/common/States';
import { useLoanProjection, usePortfolioBreakdown } from '@/hooks/queries';
import { useUIStore } from '@/store/useUIStore';
import type { ExposureGroup, ProjectionQuarter } from '@/types/api';
import { formatCrore, formatMW, formatNumber, humanize, toNumber } from '@/utils/format';
import { projectName } from '@/utils/status';

const amount = (value: string | null | undefined) => toNumber(value) ?? 0;
const share = (part: number, whole: number) => (whole > 0 ? (part / whole) * 100 : 0);
const pct = (value: number) => `${value >= 10 || value === 0 ? Math.round(value) : value.toFixed(1)}%`;

const BAR_WIDTHS = ['w-11/12', 'w-3/4', 'w-3/5', 'w-2/5', 'w-1/3', 'w-1/4'];

function ChartSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-4" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="space-y-2">
          <Skeleton className="h-3.5 w-1/3" />
          <Skeleton className={`h-2.5 ${BAR_WIDTHS[i % BAR_WIDTHS.length]}`} />
        </div>
      ))}
    </div>
  );
}

/** Sanctioned, drawn and outstanding for the whole book, with how much of the sanction is drawn. */
export function LoanBookCard() {
  const language = useUIStore((s) => s.language);
  const query = usePortfolioBreakdown();
  const totals = query.data?.totals;
  const sanctioned = amount(totals?.sanctioned_amount);
  const disbursed = amount(totals?.disbursed_amount);
  const outstanding = amount(totals?.outstanding_principal);
  const drawn = share(disbursed, sanctioned);

  return (
    <Card>
      <CardHeader title="Loan book" description="All bank-financed projects you can see" />
      <CardBody>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : !totals ? (
          <div className="space-y-3" aria-hidden="true">
            <Skeleton className="h-9 w-2/3" />
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="mt-6 h-2.5" />
          </div>
        ) : totals.projects === 0 ? (
          <EmptyState title="No financed projects to show" />
        ) : (
          <>
            <p className="text-sm text-muted">Outstanding principal</p>
            <p className="mt-1 text-h2 font-semibold sm:text-h1">{formatCrore(outstanding, language)}</p>
            <p className="mt-1 text-sm text-muted">
              across {formatNumber(totals.projects, language)} projects · {formatMW(totals.capacity_mw, language)}
            </p>

            <dl className="mt-6 grid grid-cols-2 gap-4 text-sm">
              <div>
                <dt className="text-muted">Sanctioned</dt>
                <dd className="mt-0.5 font-medium tabular-nums">{formatCrore(sanctioned, language)}</dd>
              </div>
              <div>
                <dt className="text-muted">Disbursed</dt>
                <dd className="mt-0.5 font-medium tabular-nums">{formatCrore(disbursed, language)}</dd>
              </div>
            </dl>

            <div className="mt-5">
              <div className="flex items-baseline justify-between text-sm">
                <span className="text-muted">Drawn of sanctioned</span>
                <span className="font-medium tabular-nums">{pct(drawn)}</span>
              </div>
              <div
                role="meter"
                aria-label="Drawn of sanctioned"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(drawn)}
                aria-valuetext={pct(drawn)}
                className="mt-1.5 h-2.5 overflow-hidden rounded-[4px] bg-neutral-soft"
              >
                <div className="h-full rounded-r-[4px] bg-series-1" style={{ width: `${Math.min(100, drawn)}%` }} />
              </div>
              <p className="mt-1.5 text-xs text-muted">
                {formatCrore(Math.max(0, sanctioned - disbursed), language)} sanctioned and not yet drawn
              </p>
            </div>
          </>
        )}
      </CardBody>
    </Card>
  );
}

const quarterAxis = (q: ProjectionQuarter) => `${q.label.replace(/ end$/i, '')} ${q.fiscal_year.slice(2)}`;
const quarterTitle = (q: ProjectionQuarter) => `FY ${q.fiscal_year} · ${q.label}`;

/** Quarter-end outstanding from the repayment plan, with planned new lending where the viewer sees it. */
export function ProjectedOutstandingCard({ className }: { className?: string }) {
  const language = useUIStore((s) => s.language);
  const query = useLoanProjection();
  const quarters = query.data?.quarters ?? [];
  const today = new Date().toISOString().slice(0, 10);
  const todayIndex = quarters.findIndex((q) => q.period_end_ad >= today);
  const withNew = quarters.some((q) => amount(q.new_loan_disbursement) > 0);

  const series: LineSeries[] = [
    {
      key: 'book',
      label: 'Existing loans',
      color: 'var(--c-series-1)',
      values: quarters.map((q) => toNumber(q.outstanding)),
    },
  ];
  if (withNew) {
    series.push({
      key: 'with-new',
      label: 'With planned new loans',
      color: 'var(--c-series-2)',
      dashed: true,
      values: quarters.map((q) => toNumber(q.outstanding_with_new_loans)),
    });
  }

  return (
    <Card className={className}>
      <CardHeader
        title="Projected outstanding"
        description="Quarter-end principal from each borrower's disbursement and repayment plan"
        actions={
          <Link to="/projection" className="text-sm font-medium text-primary hover:underline">
            Open projection
          </Link>
        }
      />
      <CardBody>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.isLoading ? (
          <Skeleton className="h-60 w-full" />
        ) : quarters.length < 2 ? (
          <EmptyState title="No projection on file" description="Projected balances appear once repayment plans are loaded." />
        ) : (
          <LineChart
            caption="Projected outstanding by quarter"
            periods={quarters.map(quarterAxis)}
            periodTitles={quarters.map(quarterTitle)}
            series={series}
            formatValue={(n) => formatCrore(n, language)}
            formatTick={(n) => formatCrore(n, language, { bare: true })}
            marker={todayIndex > 0 ? { index: todayIndex, label: 'Now' } : undefined}
          />
        )}
      </CardBody>
    </Card>
  );
}

function groupItems(
  groups: ExposureGroup[],
  total: number,
  label: (g: ExposureGroup) => string,
  language: 'en' | 'ne',
): BarListItem[] {
  return groups.map((g) => {
    const outstanding = amount(g.outstanding_principal);
    return {
      key: g.key ?? 'none',
      label: label(g),
      sublabel: `${formatNumber(g.projects, language)} ${g.projects === 1 ? 'project' : 'projects'} · ${formatMW(g.capacity_mw, language)}`,
      value: outstanding,
      valueLabel: formatCrore(outstanding, language),
      note: pct(share(outstanding, total)),
      muted: g.key === null,
    };
  });
}

/** Outstanding split two ways: by where the project is in its life, and by province. */
export function ExposureBreakdownCards() {
  const language = useUIStore((s) => s.language);
  const query = usePortfolioBreakdown();
  const total = amount(query.data?.totals.outstanding_principal);

  const body = (groups: ExposureGroup[] | undefined, label: (g: ExposureGroup) => string, name: string) =>
    query.isError ? (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    ) : !groups ? (
      <ChartSkeleton />
    ) : groups.length === 0 ? (
      <EmptyState title="No financed projects to show" />
    ) : (
      <BarList label={name} items={groupItems(groups, total, label, language)} />
    );

  return (
    <>
      <Card>
        <CardHeader title="Outstanding by pipeline status" description="Share of outstanding principal" />
        <CardBody>
          {body(query.data?.by_status, (g) => humanize(g.key), 'Outstanding by pipeline status')}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Outstanding by province" description="Share of outstanding principal" />
        <CardBody>
          {body(query.data?.by_province, (g) => g.key ?? 'Province not recorded', 'Outstanding by province')}
        </CardBody>
      </Card>
    </>
  );
}

/** The largest borrowers by outstanding, and how much of the book they hold together. */
export function LargestExposuresCard({ className }: { className?: string }) {
  const language = useUIStore((s) => s.language);
  const query = usePortfolioBreakdown();
  const total = amount(query.data?.totals.outstanding_principal);
  const top = query.data?.top_exposures ?? [];
  const topTotal = top.reduce((sum, t) => sum + amount(t.outstanding_principal), 0);

  return (
    <Card className={className}>
      <CardHeader
        title="Largest exposures"
        description={
          top.length > 0
            ? `The ${top.length} largest hold ${pct(share(topTotal, total))} of outstanding principal`
            : 'Projects with the most outstanding principal'
        }
      />
      <CardBody>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.isLoading ? (
          <ChartSkeleton rows={6} />
        ) : top.length === 0 ? (
          <EmptyState title="Nothing outstanding yet" />
        ) : (
          <BarList
            label="Largest exposures"
            items={top.map((t) => {
              const name = projectName({ name_en: t.name_en, name_np: t.name_np ?? '' }, language);
              const outstanding = amount(t.outstanding_principal);
              return {
                key: t.project_id,
                label: name,
                title: name,
                sublabel: `${humanize(t.pipeline_status)} · ${formatMW(t.installed_capacity_mw, language)}`,
                value: outstanding,
                valueLabel: formatCrore(outstanding, language),
                note: pct(share(outstanding, total)),
                href: `/projects/${t.project_id}`,
              };
            })}
          />
        )}
      </CardBody>
    </Card>
  );
}

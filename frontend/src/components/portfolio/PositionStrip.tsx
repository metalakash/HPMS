import { Link } from 'react-router';
import { AlertTriangle, CheckCircle2, ChevronRight, OctagonAlert } from 'lucide-react';
import { Badge, type BadgeTone } from '@/components/common/Badge';
import { Card, CardHeader } from '@/components/common/Card';
import { Skeleton } from '@/components/common/Skeleton';
import { ErrorState } from '@/components/common/States';
import { usePortfolioPosition } from '@/hooks/queries';
import { useUIStore, type Language } from '@/store/useUIStore';
import type { PositionFigure, PositionStatus, PositionUnit } from '@/types/api';
import { formatCrore, formatDate, formatNumber, toNumber } from '@/utils/format';

/** Status is carried by an icon and a word as well as the colour. */
const STATUS: Record<PositionStatus, { tone: BadgeTone; label: string; icon: typeof CheckCircle2 }> = {
  green: { tone: 'success', label: 'Within limit', icon: CheckCircle2 },
  amber: { tone: 'warning', label: 'Watch', icon: AlertTriangle },
  red: { tone: 'danger', label: 'Above limit', icon: OctagonAlert },
};

/** Where each figure is worked through in detail. */
const DRILL: Record<string, { to: string; label: string }> = {
  exposure: { to: '/loans', label: 'Open loan accounts' },
  asset_quality: { to: '/loans', label: 'Open loan accounts' },
  covenants: { to: '/compliance', label: 'Open compliance' },
  construction_delay: { to: '/projects?status=under_construction', label: 'Open projects' },
};

function formatPositionValue(
  value: string | number | null,
  unit: PositionUnit,
  language: Language,
): string {
  const n = toNumber(value);
  if (n === null) return '—';
  switch (unit) {
    case 'npr':
      return formatCrore(n, language);
    case 'pct':
      return `${formatNumber(n, language, 1)}%`;
    case 'ratio':
      return `${formatNumber(n, language, 2)}x`;
    case 'months':
      return `${formatNumber(n, language, 1)} ${n === 1 ? 'month' : 'months'}`;
    default:
      return formatNumber(n, language, 0);
  }
}

function coverageText(figure: PositionFigure, language: Language): string {
  const { covered, of, exposure_pct } = figure.coverage;
  if (of === 0) return 'No projects it applies to';
  const share = toNumber(exposure_pct);
  const exposure = share === null ? '' : ` · ${formatNumber(share, language, 0)}% of exposure`;
  return `Covers ${covered} of ${of} projects${exposure}`;
}

function thresholdText(figure: PositionFigure, language: Language): string | null {
  if (!figure.thresholds) return null;
  const amber = formatNumber(figure.thresholds.amber, language, 1);
  const red = formatNumber(figure.thresholds.red, language, 1);
  return `Amber from ${amber}%, red from ${red}%. The bank sets these in Settings.`;
}

function PositionTile({ figure }: { figure: PositionFigure }) {
  const language = useUIStore((s) => s.language);
  const status = figure.status ? STATUS[figure.status] : null;
  const drill = DRILL[figure.key];
  const thresholds = thresholdText(figure, language);

  return (
    <article
      aria-labelledby={`position-${figure.key}`}
      className="flex flex-col rounded-lg border border-line bg-surface px-4 py-3 shadow-card"
    >
      <div className="flex items-start justify-between gap-2">
        <h3
          id={`position-${figure.key}`}
          className="pt-0.5 text-2xs font-semibold uppercase tracking-wider text-muted"
        >
          {figure.label}
        </h3>
        {status && (
          <Badge tone={status.tone}>
            <status.icon className="size-3" aria-hidden="true" />
            {status.label}
          </Badge>
        )}
      </div>

      <p className="mt-1 text-[1.375rem] font-semibold leading-7 tracking-tight tabular-nums">
        {formatPositionValue(figure.value, figure.unit, language)}
      </p>

      <dl className="mt-2 space-y-0.5 text-xs">
        {figure.details.map((d) => (
          <div key={d.label} className="flex items-baseline justify-between gap-3">
            <dt className="text-muted">{d.label}</dt>
            <dd className="font-medium tabular-nums">{formatPositionValue(d.value, d.unit, language)}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-auto pt-3">
        <p className="text-2xs text-muted">{coverageText(figure, language)}</p>
        {figure.coverage.note && <p className="text-2xs text-muted">{figure.coverage.note}</p>}
        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <details className="text-2xs">
            <summary className="cursor-pointer font-medium text-primary hover:underline">
              How it's calculated
            </summary>
            <p className="mt-1 text-muted">{figure.definition}</p>
            {thresholds && <p className="mt-1 text-muted">{thresholds}</p>}
          </details>
          {drill && (
            <Link
              to={drill.to}
              className="inline-flex items-center text-2xs font-medium text-primary hover:underline"
            >
              {drill.label}
              <ChevronRight className="size-3" aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>
    </article>
  );
}

function TileSkeleton() {
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3 shadow-card" aria-hidden="true">
      <Skeleton className="h-3 w-28" />
      <Skeleton className="mt-2 h-7 w-24" />
      <Skeleton className="mt-3 h-3 w-full" />
      <Skeleton className="mt-1.5 h-3 w-4/5" />
    </div>
  );
}

/** The portfolio's position in five headline figures, each with its status, coverage and definition. */
export function PositionStrip() {
  const language = useUIStore((s) => s.language);
  const query = usePortfolioPosition();
  const data = query.data;

  const description = data
    ? [
        `As of ${formatDate(data.as_of, language)}`,
        data.data_as_of ? `core banking data from ${formatDate(data.data_as_of, language)}` : null,
        `${data.projects} financed ${data.projects === 1 ? 'project' : 'projects'}`,
      ]
        .filter(Boolean)
        .join(' · ')
    : 'The headline figures of the portfolio';

  return (
    <Card>
      <CardHeader title="Position at a glance" description={description} />
      {query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="grid grid-cols-1 gap-3 p-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
          {data
            ? data.figures.map((figure) => <PositionTile key={figure.key} figure={figure} />)
            : Array.from({ length: 5 }, (_, i) => <TileSkeleton key={i} />)}
        </div>
      )}
    </Card>
  );
}

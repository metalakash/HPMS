import type { ReactNode } from 'react';
import { Skeleton } from './Skeleton';

/**
 * Stat tile: small-caps label, a large tabular figure, optional context line.
 * Tabular figures keep a row of tiles aligned like a statement.
 */
export function StatCard({
  label,
  value,
  hint,
  icon,
  loading = false,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  loading?: boolean;
}) {
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3 shadow-card">
      <div className="flex items-start justify-between gap-2">
        <p className="pt-0.5 text-2xs font-semibold uppercase tracking-wider text-muted">{label}</p>
        {icon && (
          <span
            className="grid size-6 shrink-0 place-items-center rounded-md bg-surface-2 text-muted [&_svg]:size-3.5"
            aria-hidden="true"
          >
            {icon}
          </span>
        )}
      </div>
      {loading ? (
        <Skeleton className="mt-1.5 h-7 w-24" />
      ) : (
        <p className="mt-1 text-[1.375rem] font-semibold leading-7 tracking-tight tabular-nums">{value}</p>
      )}
      {hint && !loading && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  );
}

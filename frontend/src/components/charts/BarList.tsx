import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { cn } from '@/utils/cn';

export interface BarListItem {
  key: string;
  label: ReactNode;
  /** Full text of the label, for the hover title when the label is cut off. */
  title?: string;
  /** Secondary line beside the label, e.g. "8 projects · 210 MW". */
  sublabel?: ReactNode;
  value: number;
  /** The value as printed at the bar's tip. */
  valueLabel: ReactNode;
  /** Extra figure after the value, e.g. a share of the total. */
  note?: ReactNode;
  href?: string;
  /** A catch-all group ("Not recorded"): drawn in neutral so it doesn't read as one more category. */
  muted?: boolean;
}

/**
 * Horizontal bars for one measure across named groups, largest first. Each row is label and
 * value on one line with its bar beneath, so the numbers are always printed (no colour-only
 * reading) and long names truncate rather than squeeze the bars. Bars share one baseline and
 * one scale; the longest fills the row.
 */
export function BarList({
  items,
  label,
  max,
  className,
}: {
  items: BarListItem[];
  /** Accessible name of the list. */
  label: string;
  /** Top of the scale; defaults to the largest value. */
  max?: number;
  className?: string;
}) {
  const top = max ?? Math.max(0, ...items.map((i) => i.value));
  return (
    <ul aria-label={label} className={cn('space-y-3', className)}>
      {items.map((item) => {
        const share = top > 0 ? Math.max(0, item.value / top) : 0;
        const content = (
          <>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="min-w-0 truncate" title={item.title}>
                <span className={cn('font-medium', item.muted && 'text-muted')}>{item.label}</span>
                {item.sublabel && <span className="ml-2 text-xs text-muted">{item.sublabel}</span>}
              </span>
              <span className="shrink-0 whitespace-nowrap tabular-nums">
                <span className="font-medium">{item.valueLabel}</span>
                {item.note && <span className="ml-1.5 text-xs text-muted">{item.note}</span>}
              </span>
            </div>
            <div aria-hidden="true" className="mt-1.5 h-2.5 border-l border-line-strong">
              <div
                className={cn(
                  'h-full rounded-r-[4px] transition-[width] duration-500 motion-reduce:transition-none',
                  item.muted ? 'bg-line-strong' : 'bg-series-1',
                )}
                // A sliver for tiny non-zero values, so "small" never looks like "none"
                style={{ width: item.value > 0 ? `max(2px, ${share * 100}%)` : 0 }}
              />
            </div>
          </>
        );
        return (
          <li key={item.key}>
            {item.href ? (
              <Link
                to={item.href}
                className="-mx-2 block rounded-md px-2 py-1 transition-colors hover:bg-surface-2"
              >
                {content}
              </Link>
            ) : (
              <div className="py-1">{content}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

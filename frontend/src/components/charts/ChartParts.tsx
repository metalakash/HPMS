import type { ReactNode } from 'react';
import { cn } from '@/utils/cn';

export interface LegendEntry {
  label: string;
  /** A CSS colour, normally a series token such as var(--c-series-1). */
  color: string;
  /** How the series is drawn, so the key matches the mark. */
  shape?: 'line' | 'dashed' | 'swatch' | 'tick';
}

/** The identity channel for two or more series: a mark beside plain text, never coloured text. */
export function ChartLegend({ entries, className }: { entries: LegendEntry[]; className?: string }) {
  return (
    <ul className={cn('flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted', className)}>
      {entries.map((e) => (
        <li key={e.label} className="inline-flex items-center gap-1.5">
          <LegendKey {...e} />
          {e.label}
        </li>
      ))}
    </ul>
  );
}

function LegendKey({ color, shape = 'swatch' }: LegendEntry) {
  if (shape === 'swatch') {
    return <span aria-hidden="true" className="size-2.5 rounded-[3px]" style={{ background: color }} />;
  }
  return (
    <svg aria-hidden="true" width="16" height="10" viewBox="0 0 16 10">
      <line
        x1="1"
        x2="15"
        y1="5"
        y2="5"
        stroke={color}
        strokeWidth={2}
        strokeLinecap="round"
        strokeDasharray={shape === 'dashed' ? '3 3' : undefined}
      />
    </svg>
  );
}

/**
 * The hover card for a chart. Positioned by the chart in pixels from its own top-left;
 * it flips to the left of the pointer in the right half so it never leaves the card.
 */
export function ChartTooltip({
  x,
  y,
  containerWidth,
  title,
  children,
}: {
  x: number;
  y: number;
  containerWidth: number;
  title: ReactNode;
  children: ReactNode;
}) {
  const flip = x > containerWidth / 2;
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute z-10 min-w-40 rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-pop"
      style={{
        top: Math.max(0, y),
        left: flip ? undefined : x + 12,
        right: flip ? containerWidth - x + 12 : undefined,
      }}
    >
      <p className="mb-1 font-medium text-fg">{title}</p>
      <div className="space-y-0.5 text-muted">{children}</div>
    </div>
  );
}

/** One line of a tooltip: the series key, its name and its value, aligned in columns. */
export function TooltipRow({ label, value, color, shape }: { label: string; value: ReactNode } & Partial<LegendEntry>) {
  return (
    <p className="flex items-center justify-between gap-4">
      <span className="inline-flex items-center gap-1.5">
        {color && <LegendKey label={label} color={color} shape={shape} />}
        {label}
      </span>
      <span className="font-medium text-fg tabular-nums">{value}</span>
    </p>
  );
}

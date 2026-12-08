import { useId, useState, type KeyboardEvent, type ReactNode } from 'react';
import { ChartLegend, ChartTooltip, TooltipRow } from './ChartParts';
import { columnPath, labelIndexes, niceTicks, useElementWidth } from './chartUtils';

export interface ColumnPoint {
  key: string;
  label: string;
  value: number | null;
  /** The figure the column is measured against (e.g. the contract energy), drawn as a tick. */
  target: number | null;
  /** Extra tooltip lines. */
  detail?: ReactNode;
}

const MARGIN = { top: 12, right: 8, bottom: 28, left: 56 };
const VALUE_COLOR = 'var(--c-series-1)';
const TARGET_COLOR = 'var(--c-fg)';

/**
 * Columns for one measure per period, each with its target as a short tick across the band,
 * so a shortfall reads as a column stopping under its tick. One y-axis from zero; hover,
 * touch or arrow keys read a period; a hidden table carries the figures for screen readers.
 */
export function ColumnChart({
  points,
  valueLabel,
  targetLabel,
  formatValue,
  formatTick,
  caption,
  height = 220,
}: {
  points: ColumnPoint[];
  valueLabel: string;
  targetLabel: string;
  formatValue: (n: number) => string;
  formatTick: (n: number) => string;
  caption: string;
  height?: number;
}) {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const titleId = useId();

  const plotW = Math.max(40, width - MARGIN.left - MARGIN.right);
  const plotH = height - MARGIN.top - MARGIN.bottom;
  const max = Math.max(0, ...points.flatMap((p) => [p.value ?? 0, p.target ?? 0]));
  const ticks = niceTicks(max);
  const top = ticks[ticks.length - 1];
  const band = plotW / Math.max(1, points.length);
  // Columns never fill their slot: capped at 24px and 2px of air on each side at the least
  const colW = Math.max(2, Math.min(24, band * 0.62, band - 4));
  const x = (i: number) => MARGIN.left + i * band + (band - colW) / 2;
  const y = (v: number) => MARGIN.top + plotH - (v / top) * plotH;
  const base = MARGIN.top + plotH;
  const shown = labelIndexes(points.length, Math.max(2, Math.floor(plotW / 72)));

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const step = e.key === 'ArrowRight' ? 1 : -1;
    setActive((i) => Math.min(points.length - 1, Math.max(0, (i ?? (step > 0 ? -1 : points.length)) + step)));
  };

  const current = active === null ? null : points[active];

  return (
    <figure className="m-0">
      <ChartLegend
        className="mb-3"
        entries={[
          { label: valueLabel, color: VALUE_COLOR, shape: 'swatch' },
          { label: targetLabel, color: TARGET_COLOR, shape: 'tick' },
        ]}
      />
      <div
        ref={ref}
        className="relative rounded-md focus-visible:outline-2 focus-visible:outline-offset-4"
        tabIndex={0}
        role="group"
        aria-labelledby={titleId}
        aria-describedby={`${titleId}-hint`}
        onKeyDown={onKey}
        onBlur={() => setActive(null)}
        onPointerLeave={() => setActive(null)}
      >
        <svg width={width} height={height} className="block overflow-visible" aria-hidden="true">
          {ticks.map((t) => (
            <g key={t}>
              <line
                x1={MARGIN.left}
                x2={MARGIN.left + plotW}
                y1={y(t)}
                y2={y(t)}
                stroke={t === 0 ? 'var(--c-line-strong)' : 'var(--c-line)'}
                strokeWidth={1}
                shapeRendering="crispEdges"
              />
              <text x={MARGIN.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted text-[11px] tabular-nums">
                {formatTick(t)}
              </text>
            </g>
          ))}

          {points.map((p, i) => {
            const dim = active !== null && active !== i;
            return (
              <g key={p.key} opacity={dim ? 0.45 : 1}>
                {p.value !== null && p.value > 0 && (
                  <path d={columnPath(x(i), y(p.value), colW, base - y(p.value))} fill={VALUE_COLOR} />
                )}
                {p.target !== null && (
                  <line
                    x1={x(i) - 2}
                    x2={x(i) + colW + 2}
                    y1={y(p.target)}
                    y2={y(p.target)}
                    stroke={TARGET_COLOR}
                    strokeWidth={2}
                    strokeLinecap="round"
                  />
                )}
                {shown.has(i) && (
                  <text x={x(i) + colW / 2} y={height - 8} textAnchor="middle" className="fill-muted text-[11px]">
                    {p.label}
                  </text>
                )}
                {/* Hit target: the whole band, taller than the mark */}
                <rect
                  x={MARGIN.left + i * band}
                  y={MARGIN.top}
                  width={band}
                  height={plotH}
                  fill="transparent"
                  onPointerEnter={() => setActive(i)}
                  onPointerDown={() => setActive(i)}
                />
              </g>
            );
          })}
        </svg>

        {current && active !== null && (
          <ChartTooltip x={x(active) + colW / 2} y={MARGIN.top} containerWidth={width} title={current.label}>
            <TooltipRow
              label={valueLabel}
              color={VALUE_COLOR}
              shape="swatch"
              value={current.value === null ? '—' : formatValue(current.value)}
            />
            <TooltipRow
              label={targetLabel}
              color={TARGET_COLOR}
              shape="tick"
              value={current.target === null ? '—' : formatValue(current.target)}
            />
            {current.detail}
          </ChartTooltip>
        )}
      </div>
      <figcaption id={titleId} className="sr-only">
        {caption}
      </figcaption>
      <p id={`${titleId}-hint`} className="sr-only">
        Use the left and right arrow keys to read each period.
      </p>
      <table className="sr-only">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Period</th>
            <th scope="col">{valueLabel}</th>
            <th scope="col">{targetLabel}</th>
          </tr>
        </thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.key}>
              <th scope="row">{p.label}</th>
              <td>{p.value === null ? '—' : formatValue(p.value)}</td>
              <td>{p.target === null ? '—' : formatValue(p.target)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

import { useId, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { ChartLegend, ChartTooltip, TooltipRow } from './ChartParts';
import { labelIndexes, niceTicks, useElementWidth } from './chartUtils';

export interface LineSeries {
  key: string;
  label: string;
  /** A CSS colour, normally a series token such as var(--c-series-1). */
  color: string;
  values: (number | null)[];
  dashed?: boolean;
}

const MARGIN = { top: 12, right: 12, bottom: 28, left: 64 };

/**
 * Lines over evenly spaced periods on one y-axis from zero. Hover, touch or the arrow keys
 * move a crosshair that reads every series at that period; a hidden table carries the same
 * figures for screen readers. One series gets a light area wash; two or more get a legend.
 */
export function LineChart({
  periods,
  periodTitles,
  series,
  formatValue,
  formatTick,
  caption,
  marker,
  height = 240,
}: {
  /** One short axis label per point, e.g. "Ashad 82/83". */
  periods: string[];
  /** Full names for the tooltip and table, when the axis labels are abbreviated. */
  periodTitles?: string[];
  series: LineSeries[];
  /** Full value for the tooltip and table. */
  formatValue: (n: number) => string;
  /** Short value for the axis. */
  formatTick: (n: number) => string;
  caption: string;
  /** A vertical reference at one period, e.g. today's quarter. */
  marker?: { index: number; label: string };
  height?: number;
}) {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const titleId = useId();

  const plotW = Math.max(40, width - MARGIN.left - MARGIN.right);
  const plotH = height - MARGIN.top - MARGIN.bottom;
  const max = Math.max(0, ...series.flatMap((s) => s.values.map((v) => v ?? 0)));
  const ticks = niceTicks(max);
  const top = ticks[ticks.length - 1];
  const x = (i: number) => MARGIN.left + (periods.length <= 1 ? plotW / 2 : (i / (periods.length - 1)) * plotW);
  const y = (v: number) => MARGIN.top + plotH - (v / top) * plotH;
  const shown = labelIndexes(periods.length, Math.max(2, Math.floor(plotW / 96)));

  const path = (values: (number | null)[]) => {
    let d = '';
    let pen = false;
    values.forEach((v, i) => {
      if (v === null) {
        pen = false;
        return;
      }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };

  const onPointer = (e: PointerEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const ratio = (e.clientX - box.left) / box.width;
    setActive(Math.round(Math.min(1, Math.max(0, ratio)) * (periods.length - 1)));
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const step = e.key === 'ArrowRight' ? 1 : -1;
    setActive((i) => Math.min(periods.length - 1, Math.max(0, (i ?? (step > 0 ? -1 : periods.length)) + step)));
  };

  const single = series.length === 1 ? series[0] : null;
  const areaBase = MARGIN.top + plotH;

  return (
    <figure className="m-0">
      {series.length > 1 && (
        <ChartLegend
          className="mb-3"
          entries={series.map((s) => ({ label: s.label, color: s.color, shape: s.dashed ? 'dashed' : 'line' }))}
        />
      )}
      <div
        ref={ref}
        className="relative rounded-md focus-visible:outline-2 focus-visible:outline-offset-4"
        tabIndex={0}
        role="group"
        aria-labelledby={titleId}
        aria-describedby={`${titleId}-hint`}
        onKeyDown={onKey}
        onBlur={() => setActive(null)}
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
              <text
                x={MARGIN.left - 8}
                y={y(t)}
                dy="0.32em"
                textAnchor="end"
                className="fill-muted text-[11px] tabular-nums"
              >
                {formatTick(t)}
              </text>
            </g>
          ))}
          {periods.map((p, i) =>
            shown.has(i) ? (
              <text
                key={i}
                x={x(i)}
                y={height - 8}
                textAnchor={i === 0 && periods.length > 1 ? 'start' : i === periods.length - 1 && periods.length > 1 ? 'end' : 'middle'}
                className="fill-muted text-[11px]"
              >
                {p}
              </text>
            ) : null,
          )}

          {marker && marker.index >= 0 && marker.index < periods.length && (
            <g>
              <line
                x1={x(marker.index)}
                x2={x(marker.index)}
                y1={MARGIN.top}
                y2={areaBase}
                stroke="var(--c-line-strong)"
                strokeDasharray="3 3"
              />
              <text
                x={x(marker.index) + 4}
                y={MARGIN.top + 10}
                className="fill-muted text-[11px]"
              >
                {marker.label}
              </text>
            </g>
          )}

          {single && (
            <path
              d={`${path(single.values)}V${areaBase}H${x(single.values.findIndex((v) => v !== null))}Z`}
              fill={single.color}
              opacity={0.1}
            />
          )}
          {series.map((s) => (
            <path
              key={s.key}
              d={path(s.values)}
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray={s.dashed ? '5 4' : undefined}
            />
          ))}

          {active !== null && (
            <g>
              <line
                x1={x(active)}
                x2={x(active)}
                y1={MARGIN.top}
                y2={areaBase}
                stroke="var(--c-muted)"
                strokeWidth={1}
                shapeRendering="crispEdges"
              />
              {series.map((s) =>
                s.values[active] === null || s.values[active] === undefined ? null : (
                  <circle
                    key={s.key}
                    cx={x(active)}
                    cy={y(s.values[active] as number)}
                    r={4}
                    fill={s.color}
                    stroke="var(--c-surface)"
                    strokeWidth={2}
                  />
                ),
              )}
            </g>
          )}

          <rect
            x={MARGIN.left}
            y={MARGIN.top}
            width={plotW}
            height={plotH}
            fill="transparent"
            onPointerMove={onPointer}
            onPointerDown={onPointer}
            onPointerLeave={() => setActive(null)}
          />
        </svg>

        {active !== null && (
          <ChartTooltip x={x(active)} y={MARGIN.top} containerWidth={width} title={(periodTitles ?? periods)[active]}>
            {series.map((s) => (
              <TooltipRow
                key={s.key}
                label={s.label}
                color={s.color}
                shape={s.dashed ? 'dashed' : 'line'}
                value={s.values[active] === null ? '—' : formatValue(s.values[active] as number)}
              />
            ))}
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
            {series.map((s) => (
              <th key={s.key} scope="col">
                {s.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {periods.map((p, i) => (
            <tr key={i}>
              <th scope="row">{periodTitles?.[i] ?? p}</th>
              {series.map((s) => (
                <td key={s.key}>{s.values[i] === null ? '—' : formatValue(s.values[i] as number)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

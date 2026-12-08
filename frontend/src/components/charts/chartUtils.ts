import { useEffect, useRef, useState } from 'react';

/**
 * Clean axis ticks from zero: 0 / 500 / 1,000 / 1,500 rather than 0 / 437 / 874.
 * Returns the ticks; the last one is the top of the scale.
 */
export function niceTicks(max: number, count = 4): number[] {
  if (!Number.isFinite(max) || max <= 0) return [0, 1];
  const rough = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rough) ?? 10 * magnitude;
  const ticks: number[] = [];
  for (let t = 0; t < max + step / 2; t += step) ticks.push(Number(t.toFixed(10)));
  if (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

/** Indexes of the x labels to print so they never crowd: at most `max`, always the first and last. */
export function labelIndexes(length: number, max: number): Set<number> {
  if (length <= max) return new Set(Array.from({ length }, (_, i) => i));
  const step = Math.ceil((length - 1) / (max - 1));
  const picked = new Set<number>();
  for (let i = 0; i < length; i += step) picked.add(i);
  // Drop the label just before the last one if the two would touch
  if (length - 1 - Math.max(...picked) < step / 2) picked.delete(Math.max(...picked));
  picked.add(length - 1);
  return picked;
}

/** Width of an element, kept current as it resizes. Falls back to `fallback` where ResizeObserver is missing (tests). */
export function useElementWidth<T extends HTMLElement>(fallback = 640) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      const next = Math.round(entry.contentRect.width);
      if (next > 0) setWidth(next);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** A column with a 4px rounded data end and a square baseline (the chart mark spec). */
export function columnPath(x: number, y: number, width: number, height: number, radius = 4): string {
  if (height <= 0) return '';
  const r = Math.min(radius, width / 2, height);
  return [
    `M${x},${y + height}`,
    `V${y + r}`,
    `Q${x},${y} ${x + r},${y}`,
    `H${x + width - r}`,
    `Q${x + width},${y} ${x + width},${y + r}`,
    `V${y + height}`,
    'Z',
  ].join(' ');
}

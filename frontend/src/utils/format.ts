import type { Language } from '@/store/useUIStore';

const locale = (language: Language) => (language === 'ne' ? 'ne-NP' : 'en-IN');

/** Parses a Decimal-as-string API value; null for missing or malformed values. */
export function toNumber(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null;
  const n = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

/** Compact figure for stat tiles: 1,284 / 12.9K / 4.2M. */
export function formatCompact(value: number | null, language: Language = 'en'): string {
  if (value === null) return '—';
  return new Intl.NumberFormat(locale(language), {
    notation: Math.abs(value) >= 10_000 ? 'compact' : 'standard',
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatNumber(
  value: string | number | null | undefined,
  language: Language = 'en',
  maximumFractionDigits = 2,
): string {
  const n = toNumber(value);
  if (n === null) return '—';
  return new Intl.NumberFormat(locale(language), { maximumFractionDigits }).format(n);
}

export function formatMW(value: string | number | null | undefined, language: Language = 'en') {
  const n = toNumber(value);
  return n === null ? '—' : `${formatNumber(n, language, 2)} MW`;
}

/** Nepali rupees with lakh/crore grouping (en-IN / ne-NP). */
export function formatNPR(value: string | number | null | undefined, language: Language = 'en') {
  const n = toNumber(value);
  if (n === null) return '—';
  return new Intl.NumberFormat(locale(language), {
    style: 'currency',
    currency: 'NPR',
    maximumFractionDigits: 0,
  }).format(n);
}

const CRORE = 10_000_000;
const LAKH = 100_000;

/**
 * Rupees in crore (or lakh, below a crore), the unit Nepali credit teams read: "NPR 1,835 Cr".
 * One decimal under 100 crore, none above; `bare` drops the currency for axis ticks.
 */
export function formatCrore(
  value: string | number | null | undefined,
  language: Language = 'en',
  { bare = false }: { bare?: boolean } = {},
): string {
  const n = toNumber(value);
  if (n === null) return '—';
  const [unit, size] =
    Math.abs(n) >= CRORE || n === 0
      ? [language === 'ne' ? 'करोड' : 'Cr', CRORE]
      : [language === 'ne' ? 'लाख' : 'L', LAKH];
  const scaled = n / size;
  const digits = Math.abs(scaled) >= 100 || n === 0 ? 0 : 1;
  const figure = new Intl.NumberFormat(locale(language), {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(scaled);
  return bare ? `${figure} ${unit}` : `NPR ${figure} ${unit}`;
}

export function formatPercent(
  value: string | number | null | undefined,
  language: Language = 'en',
) {
  const n = toNumber(value);
  return n === null ? '—' : `${formatNumber(n, language, 2)}%`;
}

export function formatDate(value: string | null | undefined, language: Language = 'en'): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(locale(language), { dateStyle: 'medium' }).format(date);
}

/** Fiscal quarter label from the API, "2082-83-Q4" -> "FY 2082/83 Q4". Anything else is shown as it is. */
export function formatFiscalQuarter(label: string | null | undefined): string {
  if (!label) return '—';
  const match = /^(\d{4})-(\d{2})-Q([1-4])$/.exec(label);
  return match ? `FY ${match[1]}/${match[2]} Q${match[3]}` : label;
}

/** "under_review" -> "Under review" */
export function humanize(value: string | null | undefined): string {
  if (!value) return '—';
  const text = value.replace(/[_-]+/g, ' ').trim().toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const FIELD_ACRONYMS: Record<string, string> = {
  cod: 'COD', ppa: 'PPA', dscr: 'DSCR', icr: 'ICR', ltv: 'LTV', npr: 'NPR', cbs: 'CBS', cif: 'CIF',
  esg: 'ESG', esia: 'ESIA', mw: 'MW', gwh: 'GWh', ttm: 'TTM', id: 'ID', emi: 'EMI', ebitda: 'EBITDA',
};
const FIELD_UNITS: Record<string, string> = { ad: 'AD', bs: 'BS', pct: '%', npr: 'NPR', mw: 'MW', gwh: 'GWh' };

/** A database field name as a reader would say it: `forecast_cod_ad` → "Forecast COD (AD)". */
export function fieldLabel(field: string | null | undefined): string {
  if (!field) return '—';
  const words = field.split(/[_-]+/).filter(Boolean).map((w) => w.toLowerCase());
  const last = words.length > 1 ? words[words.length - 1] : undefined;
  const unit = last ? FIELD_UNITS[last] : undefined;
  if (unit) words.pop();
  const text = words.map((w) => FIELD_ACRONYMS[w] ?? w).join(' ');
  const label = text.charAt(0).toUpperCase() + text.slice(1);
  return unit ? `${label} (${unit})` : label;
}

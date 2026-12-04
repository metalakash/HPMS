/** How the project profile shows the bank's fields: labels in the app's sentence case, values by type and unit. */
import type { FieldDefinition, FieldValue } from '@/services/profile';
import type { Language } from '@/store/useUIStore';
import { formatDate, formatNPR, formatNumber, formatPercent, humanize } from '@/utils/format';

/** The bank's Title Case labels in the app's sentence case, keeping acronyms; the unit moves to the value. */
export function displayLabel(field: FieldDefinition, language: Language): string {
  if (language === 'ne' && field.label_np) return field.label_np;
  let label = field.label_en;
  if (field.unit && field.input_type === 'number') label = label.replace(/\s*\([^)]*\)\s*$/, '');
  return label
    .split(' ')
    .map((word, i) => (i > 0 && /^\(?[A-Z][a-z]+\)?$/.test(word) ? word.toLowerCase() : word))
    .join(' ');
}

function optionLabel(field: FieldDefinition, code: string, language: Language): string {
  const option = field.options?.find((o) => o.code === code);
  if (!option) return code;
  return language === 'ne' && option.label_np ? option.label_np : option.label_en;
}

export const isEmpty = (value: FieldValue | undefined) =>
  value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0);

export function formatValue(field: FieldDefinition, value: FieldValue | undefined, language: Language): string {
  if (isEmpty(value)) return '—';
  switch (field.input_type) {
    case 'number': {
      if (field.unit === '%') return formatPercent(value as string, language);
      if (field.unit === 'NPR') return formatNPR(value as string, language);
      const number = formatNumber(value as string, language, field.decimals ?? 2);
      if (field.unit === 'NPR Mn') return `NPR ${number} Mn`;
      if (field.unit === 'NPR Mn/MW') return `NPR ${number} Mn/MW`;
      return field.unit ? `${number} ${field.unit}` : number;
    }
    case 'date':
      return formatDate(value as string, language);
    case 'toggle':
      return value ? 'Yes' : 'No';
    case 'select':
    case 'radio':
      return field.options ? optionLabel(field, String(value), language) : humanize(String(value));
    case 'multi_select':
      return (value as string[]).map((code) => optionLabel(field, code, language)).join(', ');
    default:
      return String(value);
  }
}

/** Whether a field applies, given the other fields' values (the server's rule, so the form shows what it will accept). */
export function conditionMet(condition: FieldDefinition['condition'], values: Record<string, FieldValue | undefined>): boolean {
  if (!condition || !('field' in condition)) return true;
  const value = values[condition.field];
  if (condition.in) return condition.in.includes(value as never);
  return value === condition.equals;
}

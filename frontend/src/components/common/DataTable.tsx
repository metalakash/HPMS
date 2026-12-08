import type { ReactNode } from 'react';
import { cn } from '@/utils/cn';
import { Skeleton } from './Skeleton';

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  align?: 'left' | 'right';
  /** Hide below the md breakpoint to keep tables readable on tablets/phones. */
  hideOnMobile?: boolean;
}

// Varied skeleton widths read as rows of data rather than a grey block.
const SKELETON_WIDTHS = ['max-w-40', 'max-w-28', 'max-w-36', 'max-w-24', 'max-w-32'];

export function DataTable<T>({
  caption,
  columns,
  rows,
  rowKey,
  loading = false,
  empty,
  onRowClick,
}: {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  loading?: boolean;
  empty?: ReactNode;
  onRowClick?: (row: T) => void;
}) {
  const cellClass = (column: Column<T>) =>
    cn(
      'px-3 align-middle first:pl-4 last:pr-4',
      column.align === 'right' && 'text-right tabular-nums',
      column.hideOnMobile && 'hidden md:table-cell',
    );

  if (!loading && rows.length === 0 && empty) return <>{empty}</>;

  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[13px] leading-5">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line bg-surface-2 text-left text-muted">
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                className={cn(cellClass(column), 'h-8 whitespace-nowrap py-1.5 text-2xs font-semibold uppercase tracking-wider')}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {loading
            ? Array.from({ length: 5 }, (_, i) => (
                <tr key={i} className="border-b border-line last:border-0">
                  {columns.map((column, c) => (
                    <td key={column.key} className={cn(cellClass(column), 'py-2.5')}>
                      <Skeleton
                        className={cn(
                          'h-4 w-full',
                          SKELETON_WIDTHS[(i + c) % SKELETON_WIDTHS.length],
                          column.align === 'right' && 'ml-auto',
                        )}
                      />
                    </td>
                  ))}
                </tr>
              ))
            : rows.map((row) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={cn(
                    'border-b border-line transition-colors duration-100 last:border-0',
                    onRowClick ? 'cursor-pointer hover:bg-surface-2' : 'hover:bg-surface-2/50',
                  )}
                >
                  {columns.map((column) => (
                    <td key={column.key} className={cn(cellClass(column), 'py-2')}>
                      {column.render(row)}
                    </td>
                  ))}
                </tr>
              ))}
        </tbody>
      </table>
    </div>
  );
}

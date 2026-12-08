import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '@/utils/cn';

export function Card({ className, ...props }: HTMLAttributes<HTMLElement>) {
  return (
    <section
      className={cn('rounded-lg border border-line bg-surface shadow-card', className)}
      {...props}
    />
  );
}

export function CardHeader({
  title,
  description,
  actions,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    // A tinted band separates a panel's title from its figures, as in a printed ledger.
    <header className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-t-[inherit] border-b border-line bg-surface-2 px-4 py-2.5">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold leading-5">{title}</h2>
        {description && <p className="text-xs leading-4 text-muted">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

export function CardBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('p-4', className)} {...props} />;
}

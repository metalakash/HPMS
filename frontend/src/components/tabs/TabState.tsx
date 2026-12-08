import type { ReactNode } from 'react';
import type { UseQueryResult } from '@tanstack/react-query';
import { Card } from '@/components/common/Card';
import { Skeleton } from '@/components/common/Skeleton';
import { ErrorState } from '@/components/common/States';

/** Loading and error handling shared by the project tabs; renders `children` once data is there. */
export function TabState<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.isError) {
    return (
      <Card>
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      </Card>
    );
  }
  if (!query.data) return <TabSkeleton />;
  return <div className="flex flex-col gap-6">{children(query.data)}</div>;
}

/** Placeholder in the shape of a tab's first card: a header, a row of figures and a few table lines. */
export function TabSkeleton() {
  return (
    <Card aria-hidden="true">
      <div className="border-b border-line px-4 py-3">
        <Skeleton className="h-5 w-48" />
        <Skeleton className="mt-2 h-4 w-72 max-w-full" />
      </div>
      <div className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-16 rounded-md" />
        ))}
      </div>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {Array.from({ length: 3 }, (_, i) => (
          <Skeleton key={i} className="h-4 w-full" />
        ))}
      </div>
    </Card>
  );
}

export function Figure({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-md bg-surface-2 p-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 font-semibold break-words">{value}</dd>
    </div>
  );
}

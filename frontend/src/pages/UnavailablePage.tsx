import { Construction } from 'lucide-react';
import { Card } from '@/components/common/Card';
import { EmptyState } from '@/components/common/States';
import { PageHeader } from '@/components/layout/PageHeader';

/**
 * Placeholder for Task 6.2 screens whose backend modules (backend/app/compliance,
 * backend/app/analytics) exist but are not yet exposed as REST routes.
 */
export default function UnavailablePage({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Card className="border-dashed">
        <EmptyState
          icon={
            <span className="flex size-12 items-center justify-center rounded-full bg-warning-soft text-warning">
              <Construction className="size-6" />
            </span>
          }
          title="Coming in Task 6.2"
          description="This screen needs API endpoints that the backend does not expose yet."
        />
      </Card>
    </>
  );
}

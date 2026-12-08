import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { BulkImportModal } from '@/components/modals/BulkImportModal';
import { Card } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Select } from '@/components/common/Field';
import { Pagination } from '@/components/common/Pagination';
import { EmptyState, ErrorState } from '@/components/common/States';
import { PageHeader } from '@/components/layout/PageHeader';
import { useLoanAccounts } from '@/hooks/queries';
import { useAuthStore } from '@/store/useAuthStore';
import { useUIStore } from '@/store/useUIStore';
import type { LoanAccountListItem } from '@/types/api';
import { formatDate, formatNPR, formatPercent, humanize } from '@/utils/format';
import { statusTone } from '@/utils/status';

const PAGE_SIZE = 20;

/** Currency fields the list carries beyond the shared type (RFP FUNC B.3). */
type Loan = LoanAccountListItem & {
  currency_code?: string;
  sanctioned_amount_npr?: string | null;
  outstanding_principal_npr?: string | null;
  fx_rate_to_npr?: string | null;
  fx_rate_date?: string | null;
};

/** An amount in the facility's own currency; a foreign one also shows its NPR equivalent at today's rate. */
function Amount({ loan, value, npr, language }: { loan: Loan; value: string | null; npr?: string | null; language: 'en' | 'ne' }) {
  const currency = loan.currency_code ?? 'NPR';
  if (currency === 'NPR') return <span className="whitespace-nowrap">{formatNPR(value, language)}</span>;
  const own = value === null ? '—' : `${currency} ${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
  return (
    <span>
      {own}
      {npr !== undefined && (
        <span className="block text-xs text-muted" title={loan.fx_rate_to_npr ? `At ${loan.fx_rate_to_npr} NPR per ${currency}, from ${loan.fx_rate_date}` : undefined}>
          {npr === null ? `No ${currency} rate on file` : `≈ ${formatNPR(npr, language)}`}
        </span>
      )}
    </span>
  );
}
const SYNC_STATUSES = ['pending', 'success', 'failed'];

export default function LoansPage() {
  const language = useUIStore((s) => s.language);
  // The exposure import endpoint is admin only
  const isAdmin = useAuthStore((s) => s.user?.roles.includes('admin') ?? false);
  const [importing, setImporting] = useState(false);
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get('page')) || 1);
  const status = params.get('status') ?? '';

  const query = useLoanAccounts({ page, page_size: PAGE_SIZE, status });

  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== 'page') next.delete('page');
    setParams(next);
  };

  const columns: Column<LoanAccountListItem>[] = [
    {
      key: 'project',
      header: 'Project',
      render: (l) => (
        <div>
          <p className="font-medium tabular-nums">{l.project_code}</p>
          <p className="text-xs text-muted">{humanize(l.facility_type)}</p>
        </div>
      ),
    },
    {
      key: 'sanctioned',
      header: 'Sanctioned',
      align: 'right',
      render: (l) => <Amount loan={l} value={l.sanctioned_amount} npr={(l as Loan).sanctioned_amount_npr} language={language} />,
    },
    {
      key: 'disbursed',
      header: 'Disbursed',
      align: 'right',
      hideOnMobile: true,
      render: (l) => <Amount loan={l} value={l.disbursed_amount} language={language} />,
    },
    {
      key: 'outstanding',
      header: 'Outstanding',
      align: 'right',
      hideOnMobile: true,
      render: (l) => <Amount loan={l} value={l.outstanding_principal} npr={(l as Loan).outstanding_principal_npr} language={language} />,
    },
    {
      key: 'rate',
      header: 'Rate',
      align: 'right',
      render: (l) => formatPercent(l.current_rate_pct, language),
    },
    {
      key: 'maturity',
      header: 'Maturity',
      hideOnMobile: true,
      render: (l) => <span className="whitespace-nowrap tabular-nums">{formatDate(l.maturity_ad, language)}</span>,
    },
    {
      key: 'sync',
      header: 'CBS sync',
      render: (l) => <Badge tone={statusTone(l.sync_status)}>{humanize(l.sync_status)}</Badge>,
    },
  ];

  return (
    <>
      <PageHeader
        title="Loan accounts"
        description="Facilities synced from the core banking system"
        actions={
          isAdmin && (
            <Button variant="secondary" onClick={() => setImporting(true)}>
              Import exposures
            </Button>
          )
        }
      />
      <BulkImportModal isOpen={importing} onClose={() => setImporting(false)} />

      <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3 xl:max-w-4xl">
        <Select
          label="CBS sync status"
          value={status}
          onChange={(e) => update('status', e.target.value)}
          placeholder="All"
          options={SYNC_STATUSES.map((s) => ({ value: s, label: humanize(s) }))}
        />
      </div>

      <Card>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : (
          <>
            <DataTable
              caption="Loan accounts"
              columns={columns}
              rows={query.data?.data ?? []}
              rowKey={(l) => l.id}
              loading={query.isLoading}
              empty={
                <EmptyState
                  title={status ? 'No loan accounts with this status' : 'No loan accounts yet'}
                />
              }
            />
            {(query.data?.meta.total_count ?? 0) > 0 && (
              <Pagination
                page={page}
                pageSize={PAGE_SIZE}
                totalCount={query.data?.meta.total_count ?? 0}
                onPageChange={(p) => update('page', String(p))}
              />
            )}
          </>
        )}
      </Card>
    </>
  );
}

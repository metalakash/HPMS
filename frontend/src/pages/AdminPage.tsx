import { useState } from 'react';
import { Link2, ShieldCheck, Users } from 'lucide-react';
import { BankImportCard } from '@/components/admin/BankImportCard';
import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardBody, CardHeader } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Input, Select } from '@/components/common/Field';
import { Skeleton } from '@/components/common/Skeleton';
import { StatCard } from '@/components/common/StatCard';
import { EmptyState, ErrorState } from '@/components/common/States';
import { PageHeader } from '@/components/layout/PageHeader';
import { BaseModal } from '@/components/modals/BaseModal';
import { ConfirmationModal } from '@/components/modals/ConfirmationModal';
import { useAuditChain, useCbsStatus, useUsers } from '@/hooks/queries';
import { getErrorMessage } from '@/services/api';
import { useDemoResetEnabled, useResetDemoData } from '@/services/demoReset';
import { type AccountAdminFields, ROLES, useUserChange } from '@/services/userAdmin';
import { useAuthStore } from '@/store/useAuthStore';
import type { UserAccount } from '@/types/api';
import { formatDate, humanize } from '@/utils/format';

const CBS_SOURCES: Record<string, string> = {
  mock: 'Sample data (not connected)',
  stub: 'Disabled',
  file: 'End-of-day extract',
  http: 'Live inquiry',
};

type Account = UserAccount & AccountAdminFields;

const USER_COLUMNS: Column<UserAccount>[] = [
  {
    key: 'name',
    header: 'User',
    render: (user) => (
      <>
        <span className="font-medium">{user.full_name || user.username}</span>
        <span className="block text-xs text-muted">{user.username}</span>
      </>
    ),
  },
  { key: 'email', header: 'Email', hideOnMobile: true, render: (user) => user.email },
  {
    key: 'role',
    header: 'Role',
    render: (user) => (
      <>
        <Badge tone="info">{humanize(user.role)}</Badge>
        {(user as Account).role_override && (
          <span className="block text-xs text-muted">Set in HPMS; directory says {humanize((user as Account).directory_role)}</span>
        )}
      </>
    ),
  },
  {
    key: 'source',
    header: 'Source',
    hideOnMobile: true,
    render: (user) => (user.directory_synced ? 'Directory' : 'Local'),
  },
  {
    key: 'status',
    header: 'Status',
    render: (user) => (
      <>
        <Badge tone={user.is_active ? 'success' : 'danger'}>{user.is_active ? 'Active' : 'Blocked'}</Badge>
        {!user.is_active && (user as Account).status_reason && (
          <span className="block text-xs text-muted">{(user as Account).status_reason}</span>
        )}
      </>
    ),
  },
  { key: 'login', header: 'Last sign-in', hideOnMobile: true, render: (user) => formatDate(user.last_login_at) },
];

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-line py-2 last:border-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-right text-sm font-medium">{children}</dd>
    </div>
  );
}

type Editing = { account: Account; kind: 'status' | 'role' };

/** Block or unblock an account, or set the role HPMS uses for it. Every change needs a reason and is audited. */
function UserChangeModal({ editing, onClose }: { editing: Editing; onClose: () => void }) {
  const { account, kind } = editing;
  const change = useUserChange();
  const [reason, setReason] = useState('');
  const [role, setRole] = useState(account.role_override ?? '');
  const blocking = kind === 'status' && account.is_active;
  const title =
    kind === 'role' ? `Role of ${account.username}` : `${blocking ? 'Block' : 'Unblock'} ${account.username}`;
  const submit = () =>
    change.mutate(
      kind === 'role'
        ? { kind: 'role', userId: account.id, role: role || null, reason: reason.trim() }
        : { kind: blocking ? 'block' : 'unblock', userId: account.id, reason: reason.trim() },
      { onSuccess: onClose },
    );
  return (
    <BaseModal
      isOpen
      onClose={onClose}
      title={title}
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant={blocking ? 'danger' : 'primary'} disabled={reason.trim().length < 3} loading={change.isPending} onClick={submit}>
            {kind === 'role' ? 'Save role' : blocking ? 'Block account' : 'Unblock account'}
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        {kind === 'role' ? (
          <>
            <Select
              label="Role in HPMS"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              options={[
                { value: '', label: `As in the directory (${humanize(account.directory_role ?? account.role)})` },
                ...ROLES.map((r) => ({ value: r, label: humanize(r) })),
              ]}
            />
            <p className="text-sm text-muted">Takes effect the next time {account.username} signs in.</p>
          </>
        ) : (
          <p className="text-sm">
            {blocking
              ? `${account.username} will be signed out at once and cannot sign in until unblocked.`
              : `${account.username} will be able to sign in again.`}
          </p>
        )}
        <Input label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        {change.error ? <p role="alert" className="rounded-md bg-danger-soft p-3 text-sm text-danger">{getErrorMessage(change.error)}</p> : null}
      </div>
    </BaseModal>
  );
}

/** Hosted demo only: put the portfolio back to the synthetic one before a presentation. */
function DemoDataCard() {
  const enabled = useDemoResetEnabled();
  const reset = useResetDemoData();
  const [confirming, setConfirming] = useState(false);
  if (!enabled.data) return null;

  return (
    <Card>
      <CardHeader title="Demo data" />
      <CardBody>
        <p className="text-sm">
          Replaces every project, loan, record and change request with the synthetic demo portfolio. User accounts
          and the audit log are kept.
        </p>
        <Button className="mt-3" variant="danger" onClick={() => setConfirming(true)} disabled={reset.isPending}>
          {reset.isPending ? 'Resetting…' : 'Reset demo data'}
        </Button>
        {reset.isSuccess && (
          <p role="status" className="mt-3 text-sm text-success">
            Demo data reset: {reset.data.projects} projects and {reset.data.change_requests} change requests, in{' '}
            {reset.data.duration_seconds} seconds.
          </p>
        )}
        {reset.isError && (
          <p role="alert" className="mt-3 rounded-md bg-danger-soft p-3 text-sm text-danger">
            {getErrorMessage(reset.error)}
          </p>
        )}
      </CardBody>
      <ConfirmationModal
        isOpen={confirming}
        onClose={() => setConfirming(false)}
        title="Reset demo data?"
        message="Everything anyone has entered on this demo (projects, figures, records, change requests) is replaced with the synthetic portfolio. This takes up to a minute and cannot be undone."
        confirmText="Reset demo data"
        isDangerous
        onConfirm={() => {
          setConfirming(false);
          reset.mutate();
        }}
      />
    </Card>
  );
}

export default function AdminPage() {
  const users = useUsers();
  const cbs = useCbsStatus();
  const chain = useAuditChain();
  const accounts = users.data ?? [];
  const me = useAuthStore((state) => state.user?.username);
  const [editing, setEditing] = useState<Editing | null>(null);
  const columns: Column<UserAccount>[] = [
    ...USER_COLUMNS,
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (user) =>
        user.username === me ? (
          <span className="text-xs text-muted">You</span>
        ) : (
          <span className="flex justify-end gap-1 whitespace-nowrap">
            <Button variant="ghost" size="sm" onClick={() => setEditing({ account: user, kind: 'role' })}>Role</Button>
            <Button variant="ghost" size="sm" onClick={() => setEditing({ account: user, kind: 'status' })}>
              {user.is_active ? 'Block' : 'Unblock'}
            </Button>
          </span>
        ),
    },
  ];

  return (
    <>
      <PageHeader title="Admin" description="User accounts, core banking connection and audit log integrity" />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="User accounts"
          icon={<Users className="size-4" />}
          value={accounts.length}
          hint={`${accounts.filter((u) => u.is_active).length} active`}
          loading={users.isLoading}
        />
        <StatCard
          label="Core banking source"
          icon={<Link2 className="size-4" />}
          value={cbs.data ? (CBS_SOURCES[cbs.data.adapter] ?? cbs.data.adapter) : '—'}
          loading={cbs.isLoading}
        />
        <StatCard
          label="Audit log"
          icon={<ShieldCheck className="size-4" />}
          value={chain.data ? (chain.data.ok ? 'Chain intact' : <span className="text-danger">Chain broken</span>) : '—'}
          hint={chain.data?.ok ? `${chain.data.rows_checked} entries verified` : undefined}
          loading={chain.isLoading}
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="User accounts" description="Everyone who has signed in or been provisioned. Changes are audited." />
          {users.isError ? (
            <ErrorState error={users.error} onRetry={() => void users.refetch()} />
          ) : users.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-48 w-full" />
            </div>
          ) : (
            <DataTable
              caption="User accounts"
              columns={columns}
              rows={accounts}
              rowKey={(user) => user.id}
              empty={<EmptyState title="No users" />}
            />
          )}
        </Card>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader title="Core banking connection" />
            <CardBody>
              {cbs.isError ? (
                <ErrorState error={cbs.error} onRetry={() => void cbs.refetch()} />
              ) : !cbs.data ? (
                <Skeleton className="h-24 w-full" />
              ) : (
                <dl>
                  <Fact label="Source">{CBS_SOURCES[cbs.data.adapter] ?? cbs.data.adapter}</Fact>
                  {cbs.data.mapping && <Fact label="Mapping">{cbs.data.mapping}</Fact>}
                  {cbs.data.latest_file && (
                    <Fact label="Latest extract">
                      {cbs.data.latest_file}
                      <span className="block text-xs font-normal text-muted">
                        {cbs.data.latest_file_age_hours} hours old
                      </span>
                    </Fact>
                  )}
                  {cbs.data.problem && <Fact label="Problem">{cbs.data.problem}</Fact>}
                  <Fact label="Circuit breaker">{humanize(cbs.data.circuit_breaker.state.toLowerCase())}</Fact>
                  <Fact label="Calls today">
                    {cbs.data.rate_limiter.calls_used_today} of {cbs.data.rate_limiter.max_calls_per_day}
                  </Fact>
                </dl>
              )}
              {cbs.data?.adapter === 'mock' && (
                <p className="mt-3 text-xs text-muted">
                  Loan balances are compared with a built-in sample record and never changed. Connect the bank's
                  end-of-day extract to sync real balances.
                </p>
              )}
            </CardBody>
          </Card>

          <DemoDataCard />

          <Card>
            <CardHeader title="Audit log integrity" />
            <CardBody>
              {chain.isError ? (
                <ErrorState error={chain.error} onRetry={() => void chain.refetch()} />
              ) : !chain.data ? (
                <Skeleton className="h-16 w-full" />
              ) : chain.data.ok ? (
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge tone="success">Intact</Badge>
                  <span>
                    All {chain.data.rows_checked} entries link to the one before them.
                  </span>
                </p>
              ) : (
                <p className="flex flex-wrap items-center gap-2 text-sm" role="alert">
                  <Badge tone="danger">Broken</Badge>
                  <span>{chain.data.problem}</span>
                </p>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
      <BankImportCard />
      {editing && <UserChangeModal editing={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import { AxiosError } from 'axios';
import { ArrowLeft } from 'lucide-react';
import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { CBSSyncButton } from '@/components/CBSSyncButton';
import { ProposeChangeModal } from '@/components/ProposeChangeModal';
import { ProposeFiguresModal, ProposeTermsModal } from '@/components/covenants/CovenantInputModals';
import {
  BudgetTab, CommunityTab, DocumentsTab, ESGTab, EsiaTab, GenerationPPATab, HydrologyTab, InsuranceTab, LandGovernanceTab, MilestonesTab, ProfileTab, RisksTab,
} from '@/components/tabs';
import { MilestoneGantt } from '@/components/MilestoneGantt';
import { Card, CardBody, CardHeader } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Skeleton } from '@/components/common/Skeleton';
import { EmptyState, ErrorState } from '@/components/common/States';
import { PageHeader } from '@/components/layout/PageHeader';
import { LoanPositionCard, ProjectProjectionCard } from '@/components/portfolio/ProjectCharts';
import {
  useProject,
  useProjectDisbursements,
  useProjectLoans,
  useProjectMilestones,
  useProjectRisks,
} from '@/hooks/queries';
import { useAuthStore } from '@/store/useAuthStore';
import { useUIStore } from '@/store/useUIStore';
import type {
  CodHistoryEntry,
  DisbursementTrancheItem,
  LoanAccountListItem,
  RepaymentItem,
  RiskItem,
} from '@/types/api';
import { formatDate, formatMW, formatNPR, formatPercent, humanize } from '@/utils/format';
import { cn } from '@/utils/cn';
import { projectName, statusTone } from '@/utils/status';

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'profile', label: 'Profile' },
  { id: 'generation', label: 'Generation & PPA' },
  { id: 'hydrology', label: 'Hydrology' },
  { id: 'land', label: 'Land & governance' },
  { id: 'esg', label: 'ESG' },
  { id: 'budget', label: 'Budget' },
  { id: 'documents', label: 'Documents' },
  { id: 'insurance', label: 'Insurance' },
  { id: 'esia', label: 'ESIA monitoring' },
  { id: 'community', label: 'Community & grievances' },
  { id: 'milestones', label: 'Milestones' },
  { id: 'risks', label: 'Risk register' },
] as const;
type TabId = (typeof TABS)[number]['id'];

export default function ProjectDetailPage() {
  const { id = '' } = useParams();
  const language = useUIStore((s) => s.language);
  const roles = useAuthStore((s) => s.user?.roles) ?? [];
  // Only makers and admins may propose changes or sync; the server enforces the same rule
  const canPropose = roles.some((r) => r === 'maker' || r === 'admin');
  const [params, setParams] = useSearchParams();
  const tab: TabId = TABS.find((t) => t.id === params.get('tab'))?.id ?? 'overview';
  const [proposing, setProposing] = useState(false);
  const [covenantInput, setCovenantInput] = useState<'figures' | 'terms' | null>(null);
  const [covenantNotice, setCovenantNotice] = useState<string | null>(null);
  const CovenantInputModal = covenantInput === 'terms' ? ProposeTermsModal : ProposeFiguresModal;
  const [submitted, setSubmitted] = useState(false);
  const project = useProject(id);
  const loans = useProjectLoans(id);
  const disbursements = useProjectDisbursements(id);
  const milestones = useProjectMilestones(id);
  const risks = useProjectRisks(id);

  const back = (
    <Link
      to="/projects"
      className="mb-4 inline-flex items-center gap-1 text-sm text-primary hover:underline"
    >
      <ArrowLeft className="size-4" aria-hidden="true" /> All projects
    </Link>
  );

  if (project.isError) {
    const notFound = project.error instanceof AxiosError && project.error.response?.status === 404;
    return (
      <>
        {back}
        <Card>
          {notFound ? (
            <EmptyState title="Project not found" description="It may have been removed." />
          ) : (
            <ErrorState error={project.error} onRetry={() => void project.refetch()} />
          )}
        </Card>
      </>
    );
  }

  const p = project.data?.data;

  const codColumns: Column<CodHistoryEntry>[] = [
    { key: 'type', header: 'Type', render: (c) => humanize(c.cod_type) },
    { key: 'ad', header: 'Date (AD)', render: (c) => formatDate(c.date_ad, language) },
    { key: 'bs', header: 'Date (BS)', render: (c) => c.date_bs ?? '—' },
    { key: 'version', header: 'Version', align: 'right', render: (c) => c.version },
    { key: 'source', header: 'Source', hideOnMobile: true, render: (c) => humanize(c.source) },
  ];

  const loanColumns: Column<LoanAccountListItem>[] = [
    { key: 'facility', header: 'Facility', render: (l) => humanize(l.facility_type) },
    {
      key: 'sanctioned',
      header: 'Sanctioned',
      align: 'right',
      render: (l) => formatNPR(l.sanctioned_amount, language),
    },
    {
      key: 'outstanding',
      header: 'Outstanding',
      align: 'right',
      hideOnMobile: true,
      render: (l) => formatNPR(l.outstanding_principal, language),
    },
    {
      key: 'rate',
      header: 'Rate',
      align: 'right',
      render: (l) => formatPercent(l.current_rate_pct, language),
    },
    {
      key: 'sync',
      header: 'CBS sync',
      render: (l) => <Badge tone={statusTone(l.sync_status)}>{humanize(l.sync_status)}</Badge>,
    },
  ];

  const trancheColumns: Column<DisbursementTrancheItem>[] = [
    { key: 'tranche', header: 'Tranche', render: (t) => `#${t.tranche_no ?? '—'}` },
    {
      key: 'facility',
      header: 'Facility',
      hideOnMobile: true,
      render: (t) => humanize(t.facility_type),
    },
    {
      key: 'planned',
      header: 'Planned',
      align: 'right',
      render: (t) => formatNPR(t.planned_amount, language),
    },
    {
      key: 'actual',
      header: 'Actual',
      align: 'right',
      render: (t) => formatNPR(t.actual_amount, language),
    },
    {
      key: 'date',
      header: 'Date',
      render: (t) => formatDate(t.actual_date_ad ?? t.planned_date_ad, language),
    },
  ];

  const severityTone = {
    low: 'neutral',
    medium: 'warning',
    high: 'danger',
    critical: 'danger',
  } as const;
  const riskColumns: Column<RiskItem>[] = [
    { key: 'title', header: 'Risk', render: (r) => r.title },
    { key: 'type', header: 'Type', hideOnMobile: true, render: (r) => humanize(r.risk_type) },
    {
      key: 'severity',
      header: 'Severity',
      render: (r) => <Badge tone={severityTone[r.severity]}>{humanize(r.severity)}</Badge>,
    },
    {
      key: 'mitigation',
      header: 'Mitigation',
      render: (r) => (
        <Badge tone={statusTone(r.mitigation_status)}>{humanize(r.mitigation_status)}</Badge>
      ),
    },
    {
      key: 'source',
      header: 'Source',
      hideOnMobile: true,
      render: (r) => humanize(r.trigger_source ?? 'manual'),
    },
  ];

  const ganttMilestones = (milestones.data?.data ?? []).map((m) => ({
    id: m.id,
    name: m.name,
    originalDate: m.planned_date_ad,
    currentDate: m.actual_date_ad ?? m.forecast_date_ad ?? m.planned_date_ad,
    status: 'ontime' as const,
  }));

  const repaymentColumns: Column<RepaymentItem>[] = [
    { key: 'due', header: 'Due date', render: (r) => formatDate(r.due_date_ad, language) },
    {
      key: 'principal',
      header: 'Principal due',
      align: 'right',
      render: (r) => formatNPR(r.principal_due, language),
    },
    {
      key: 'interest',
      header: 'Interest due',
      align: 'right',
      hideOnMobile: true,
      render: (r) => formatNPR(r.interest_due, language),
    },
    {
      key: 'paid',
      header: 'Paid date',
      hideOnMobile: true,
      render: (r) => formatDate(r.paid_date_ad, language),
    },
    {
      key: 'status',
      header: 'Status',
      render: (r) => <Badge tone={statusTone(r.status)}>{humanize(r.status)}</Badge>,
    },
  ];

  return (
    <>
      {back}
      {p ? (
        <PageHeader
          title={projectName(p, language)}
          description={[
            p.project_code,
            [p.location.district, p.location.province].filter(Boolean).join(', '),
          ]
            .filter(Boolean)
            .join(' · ')}
          actions={
            <>
              <Badge tone={statusTone(p.pipeline_status)}>{humanize(p.pipeline_status)}</Badge>
              {canPropose && (
                <Button variant="secondary" size="sm" onClick={() => setProposing(true)}>
                  Propose change
                </Button>
              )}
              {canPropose && (
                <Button variant="secondary" size="sm" onClick={() => setCovenantInput('figures')}>
                  Record covenant figures
                </Button>
              )}
              {roles.includes('admin') && (
                <Button variant="secondary" size="sm" onClick={() => setCovenantInput('terms')}>
                  Sanction terms
                </Button>
              )}
            </>
          }
        />
      ) : (
        <div className="mb-6 flex flex-col gap-2">
          <Skeleton className="h-9 w-72" />
          <Skeleton className="h-5 w-48" />
        </div>
      )}

      {/* The figures an officer looks for first, kept in view on every tab */}
      {p && (
        <dl className="-mt-3 mb-6 flex flex-wrap gap-x-6 gap-y-1 text-sm">
          <HeaderFact label="Capacity" value={formatMW(p.installed_capacity_mw, language)} />
          <HeaderFact label="Stage" value={humanize(p.project_stage)} />
          <HeaderFact label="Loan accounts" value={p.loan_accounts_count} />
        </dl>
      )}

      {submitted && (
        <p role="status" className="mb-4 rounded-md bg-success-soft p-3 text-sm text-success">
          Change request submitted. It takes effect once two checkers approve it.{' '}
          <Link to="/approvals" className="font-medium underline">
            View approvals
          </Link>
        </p>
      )}

      {covenantNotice && (
        <p role="status" className="mb-4 rounded-md bg-success-soft p-3 text-sm text-success">
          {covenantNotice}{' '}
          <Link to="/approvals" className="font-medium underline">
            View approvals
          </Link>
        </p>
      )}

      {covenantInput && p && (
        <CovenantInputModal
          projectId={p.id}
          projectName={p.name_en}
          onClose={() => setCovenantInput(null)}
          onSubmitted={(message) => {
            setCovenantNotice(message);
            setCovenantInput(null);
          }}
        />
      )}

      {proposing && p && (
        <ProposeChangeModal
          project={p}
          onClose={() => setProposing(false)}
          onSubmitted={() => setSubmitted(true)}
        />
      )}

      <SectionTabs active={tab} onSelect={(t) => setParams(t === 'overview' ? {} : { tab: t }, { replace: true })} />

      <div id="project-tabpanel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === 'profile' && <ProfileTab projectId={id} canEdit={canPropose} />}
        {tab === 'generation' && <GenerationPPATab projectId={id} />}
        {tab === 'hydrology' && <HydrologyTab projectId={id} />}
        {tab === 'land' && <LandGovernanceTab projectId={id} />}
        {tab === 'esg' && <ESGTab projectId={id} />}
        {tab === 'budget' && <BudgetTab projectId={id} />}
        {tab === 'documents' && <DocumentsTab projectId={id} stage={p?.project_stage} />}
        {tab === 'insurance' && <InsuranceTab projectId={id} />}
        {tab === 'esia' && <EsiaTab projectId={id} />}
        {tab === 'community' && <CommunityTab projectId={id} />}
        {tab === 'milestones' && <MilestonesTab projectId={id} />}
        {tab === 'risks' && <RisksTab projectId={id} />}

        {tab === 'overview' && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader title="Details" />
              <CardBody>
                {p ? (
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                    <Detail
                      label="Installed capacity"
                      value={formatMW(p.installed_capacity_mw, language)}
                    />
                    <Detail label="Stage" value={humanize(p.project_stage)} />
                    <Detail label="Local level" value={p.location.local_level ?? '—'} />
                    <Detail label="Documents" value={p.documents_count} />
                    <Detail label="Loan accounts" value={p.loan_accounts_count} />
                    <Detail label="Updated" value={formatDate(p.updated_at, language)} />
                    {p.drop_reason && <Detail label="Drop reason" value={p.drop_reason} wide />}
                  </dl>
                ) : (
                  <Skeleton className="h-40 w-full" />
                )}
              </CardBody>
            </Card>

            <Card className="lg:col-span-2">
              <CardHeader title="Commercial operation date history" />
              <DataTable
                caption="COD history"
                columns={codColumns}
                rows={p?.cod_history ?? []}
                rowKey={(c) => `${c.cod_type}-${c.version}`}
                loading={project.isLoading}
                empty={<EmptyState title="No COD dates recorded" />}
              />
            </Card>

            <LoanPositionCard projectId={id} />
            <ProjectProjectionCard projectId={id} className="lg:col-span-2" />

            <div className="lg:col-span-3">
              {milestones.isError ? (
                <Card>
                  <CardHeader title="Project timeline & milestones" />
                  <ErrorState error={milestones.error} onRetry={() => void milestones.refetch()} />
                </Card>
              ) : ganttMilestones.length > 0 ? (
                <MilestoneGantt
                  projectName={p ? projectName(p, language) : ''}
                  milestones={ganttMilestones}
                />
              ) : (
                <Card>
                  <CardHeader title="Project timeline & milestones" />
                  {milestones.isLoading ? (
                    <Skeleton className="m-4 h-24" />
                  ) : (
                    <EmptyState title="No milestones recorded" />
                  )}
                </Card>
              )}
            </div>

            <Card className="lg:col-span-3">
              <CardHeader title="Risk register" />
              {risks.isError ? (
                <ErrorState error={risks.error} onRetry={() => void risks.refetch()} />
              ) : (
                <DataTable
                  caption="Risk register"
                  columns={riskColumns}
                  rows={risks.data?.data ?? []}
                  rowKey={(r) => r.id}
                  loading={risks.isLoading}
                  empty={<EmptyState title="No risks recorded" />}
                />
              )}
            </Card>

            <Card className="lg:col-span-3">
              <CardHeader title="Loan accounts" />
              {loans.isError ? (
                <ErrorState error={loans.error} onRetry={() => void loans.refetch()} />
              ) : (
                <DataTable
                  caption="Loan accounts for this project"
                  columns={loanColumns}
                  rows={loans.data?.data ?? []}
                  rowKey={(l) => l.id}
                  loading={loans.isLoading}
                  empty={<EmptyState title="No loan accounts linked" />}
                />
              )}
              {canPropose &&
                (loans.data?.data ?? []).map((loan) => (
                  <div key={loan.id} className="border-t border-line px-4 py-3">
                    <p className="mb-2 text-sm text-muted">
                      {humanize(loan.facility_type)}: compare with the core banking system
                    </p>
                    <CBSSyncButton projectId={id} loanId={loan.id} />
                  </div>
                ))}
            </Card>

            <Card className="lg:col-span-3">
              <CardHeader title="Disbursement tranches" />
              {disbursements.isError ? (
                <ErrorState
                  error={disbursements.error}
                  onRetry={() => void disbursements.refetch()}
                />
              ) : (
                <DataTable
                  caption="Disbursement tranches"
                  columns={trancheColumns}
                  rows={disbursements.data?.data.tranches ?? []}
                  rowKey={(t) => t.id}
                  loading={disbursements.isLoading}
                  empty={<EmptyState title="No disbursements recorded" />}
                />
              )}
            </Card>

            <Card className="lg:col-span-3">
              <CardHeader title="Repayment schedule" />
              {disbursements.isError ? (
                <ErrorState
                  error={disbursements.error}
                  onRetry={() => void disbursements.refetch()}
                />
              ) : (
                <DataTable
                  caption="Repayment schedule"
                  columns={repaymentColumns}
                  rows={disbursements.data?.data.repayments ?? []}
                  rowKey={(r) => r.id}
                  loading={disbursements.isLoading}
                  empty={<EmptyState title="No repayments scheduled" />}
                />
              )}
            </Card>
          </div>
        )}
      </div>
    </>
  );
}

/** One row of section tabs that scrolls sideways when it does not fit, with a fade marking more to the right. */
function SectionTabs({ active, onSelect }: { active: TabId; onSelect: (tab: TabId) => void }) {
  const list = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);

  useEffect(() => {
    const el = list.current;
    if (!el) return;
    const measure = () => setMore(el.scrollLeft + el.clientWidth < el.scrollWidth - 1);
    measure();
    el.addEventListener('scroll', measure, { passive: true });
    window.addEventListener('resize', measure);
    return () => {
      el.removeEventListener('scroll', measure);
      window.removeEventListener('resize', measure);
    };
  }, []);

  // A tab opened from a link may sit past the visible edge
  useEffect(() => {
    const el = list.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    el?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
  }, [active]);

  return (
    <div className="relative mb-6">
      <div
        ref={list}
        role="tablist"
        aria-label="Project sections"
        className="flex gap-1 overflow-x-auto shadow-[inset_0_-1px_0_var(--color-line)] [scrollbar-width:none]"
      >
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={active === t.id}
            aria-controls="project-tabpanel"
            onClick={() => onSelect(t.id)}
            className={cn(
              'shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors',
              active === t.id
                ? 'border-primary text-primary'
                : 'border-transparent text-muted hover:text-fg',
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      {more && (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 right-0 w-10 bg-linear-to-l from-bg to-transparent"
        />
      )}
    </div>
  );
}

function HeaderFact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <dt className="text-muted">{label}</dt>
      <dd className="font-medium tabular-nums">{value}</dd>
    </div>
  );
}

function Detail({ label, value, wide }: { label: string; value: ReactNode; wide?: boolean }) {
  return (
    <div className={wide ? 'col-span-2' : undefined}>
      <dt className="text-muted">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

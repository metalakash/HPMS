import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { useAuthStore } from '@/store/useAuthStore';
import { envelope, makeLoan, makeProject, projectDetail, tokenResponse } from './fixtures';

const STAGE_TOTALS: Record<string, number> = { feasibility: 4, construction: 7, operation: 12 };

/** Default happy-path handlers; override per test with server.use(...). */
export const handlers = [
  http.get('*/api/v1/health', () => HttpResponse.json({ status: 'healthy' })),
  http.post('*/api/v1/auth/login', async ({ request }) => {
    const body = (await request.json()) as { username: string; password: string };
    if (body.password !== 'correct') {
      return HttpResponse.json({ detail: 'Invalid username or password' }, { status: 401 });
    }
    return HttpResponse.json(tokenResponse);
  }),
  http.post('*/api/v1/auth/logout', () => HttpResponse.json({ message: 'ok' })),
  // Like the real endpoint, answers for whoever the bearer token belongs to.
  http.get('*/api/v1/auth/me', () => {
    const user = useAuthStore.getState().user;
    return user
      ? HttpResponse.json(user)
      : HttpResponse.json({ detail: 'Not authenticated' }, { status: 401 });
  }),

  http.get('*/api/v1/projects', ({ request }) => {
    const url = new URL(request.url);
    const stage = url.searchParams.get('stage');
    const pageSize = Number(url.searchParams.get('page_size') ?? 20);
    // Two of the operating projects are settled facilities
    const total = url.searchParams.get('status') === 'settled' ? 2 : stage ? (STAGE_TOTALS[stage] ?? 0) : 23;
    const rows = [
      makeProject(),
      makeProject({
        id: 'p-2',
        project_code: 'SBL-HPP-0002',
        name_en: 'Kali Gandaki B',
        name_np: 'कालीगण्डकी बी',
        installed_capacity_mw: '144.0000',
      }),
    ];
    return HttpResponse.json(
      envelope(rows.slice(0, pageSize), { page: 1, page_size: pageSize, total_count: total }),
    );
  }),
  // Declared before the :id route, which would otherwise take "catalog" for an id
  http.get('*/api/v1/projects/catalog', ({ request }) => {
    const q = (new URL(request.url).searchParams.get('q') ?? '').toLowerCase();
    const rows = [
      {
        id: 'c-1',
        project_code: 'HPM-GAN-0101',
        name_en: 'Seti Catalog Hydro',
        name_np: 'सेती क्याटलग',
        province: 'Gandaki',
        district: 'Kaski',
        local_level: null,
        installed_capacity_mw: '30.0000',
        project_stage: 'feasibility',
        pipeline_status: 'proposal_under_pipeline',
        river_basin: 'Gandaki',
        license_number: 'DoED-GEN-2075-014',
        license_status: 'active',
      },
      {
        id: 'c-2',
        project_code: 'HPM-KOS-0102',
        name_en: 'Tamor Reference Hydro',
        name_np: 'तमोर',
        province: 'Koshi',
        district: 'Taplejung',
        local_level: null,
        installed_capacity_mw: '45.0000',
        project_stage: 'feasibility',
        pipeline_status: 'proposal_under_pipeline',
        river_basin: null,
        license_number: null,
        license_status: null,
      },
    ].filter((r) => !q || r.name_en.toLowerCase().includes(q));
    return HttpResponse.json(envelope(rows, { page: 1, page_size: 20, total_count: rows.length }));
  }),
  http.post('*/api/v1/projects/:id/originate', () =>
    HttpResponse.json(
      envelope({ approval_request_id: 'ar-1', current_state: 'submitted' }),
      { status: 202 },
    ),
  ),
  http.get('*/api/v1/projects/:id', ({ params }) =>
    params.id === 'p-1'
      ? HttpResponse.json(envelope(projectDetail))
      : HttpResponse.json({ detail: 'Project not found' }, { status: 404 }),
  ),
  http.get('*/api/v1/projects/:id/loan-accounts', () => HttpResponse.json(envelope([makeLoan()]))),

  http.get('*/api/v1/projects/:id/milestones', () =>
    HttpResponse.json(
      envelope([
        {
          id: 'm-1',
          project_id: 'p-1',
          name: 'Headworks complete',
          category: 'CIVIL',
          sequence: 1,
          planned_date_ad: '2026-01-01',
          planned_date_bs: '2082-09-17',
          forecast_date_ad: '2026-03-15',
          actual_date_ad: null,
          status: 'delayed',
          percent_complete: '60.00',
        },
      ]),
    ),
  ),
  http.get('*/api/v1/projects/:id/risks', () =>
    HttpResponse.json(
      envelope([
        {
          id: 'r-1',
          project_id: 'p-1',
          title: 'Milestone delay: Headworks complete',
          risk_type: 'technical',
          likelihood: 3,
          impact: 3,
          severity: 'medium',
          mitigation_status: 'open',
          mitigation_owner: null,
          trigger_source: 'milestone_delay',
        },
      ]),
    ),
  ),

  http.get('*/api/v1/loan-accounts', ({ request }) => {
    const pageSize = Number(new URL(request.url).searchParams.get('page_size') ?? 20);
    return HttpResponse.json(
      envelope([makeLoan()], { page: 1, page_size: pageSize, total_count: 31 }),
    );
  }),

  // Invented figures, so the dashboard charts have something to draw
  http.get('*/api/v1/analytics/portfolio/breakdown', () =>
    HttpResponse.json(
      envelope({
        totals: group(null, 3, '210.0000', '6000000000.00', '3600000000.00', '3000000000.00'),
        by_status: [
          group('yet_to_start_drawdown', 1, '30.0000', '1000000000.00', '0.00', '0.00'),
          group('under_construction', 1, '144.0000', '3000000000.00', '1800000000.00', '1800000000.00'),
          group('under_operation', 1, '36.0000', '2000000000.00', '1800000000.00', '1200000000.00'),
        ],
        by_province: [
          group('Gandaki', 2, '180.0000', '5000000000.00', '3600000000.00', '3000000000.00'),
          group(null, 1, '30.0000', '1000000000.00', '0.00', '0.00'),
        ],
        top_exposures: [
          {
            project_id: 'p-2',
            project_code: 'SBL-HPP-0002',
            name_en: 'Kali Gandaki B',
            name_np: 'कालीगण्डकी बी',
            pipeline_status: 'under_construction',
            installed_capacity_mw: '144.0000',
            sanctioned_amount: '3000000000.00',
            disbursed_amount: '1800000000.00',
            outstanding_principal: '1800000000.00',
          },
        ],
      }),
    ),
  ),
  http.get('*/api/v1/analytics/position', () =>
    HttpResponse.json(
      envelope({
        as_of: '2026-12-08',
        data_as_of: '2026-12-07T18:00:00Z',
        projects: 3,
        figures: [
          positionFigure('exposure', 'Outstanding exposure', '3000000000.00', 'npr', null),
          positionFigure('asset_quality', 'Non-performing loans', '6.0', 'pct', 'red'),
          positionFigure('covenants', 'Exposure in covenant breach', null, 'npr', null),
        ],
      }),
    ),
  ),
  http.get('*/api/v1/loans/projection', () => HttpResponse.json(envelope({ quarters: [], projects: [] }))),
];

function group(
  key: string | null,
  projects: number,
  capacity_mw: string,
  sanctioned_amount: string,
  disbursed_amount: string,
  outstanding_principal: string,
) {
  return { key, projects, capacity_mw, sanctioned_amount, disbursed_amount, outstanding_principal };
}

export const server = setupServer(...handlers);

function positionFigure(
  key: string,
  label: string,
  value: string | null,
  unit: string,
  status: string | null,
) {
  return {
    key,
    label,
    value,
    unit,
    status,
    thresholds: status ? { amber: '3', red: '5' } : null,
    definition: `How ${label.toLowerCase()} is worked out.`,
    details: [{ label: 'Overdue', value: '25000000.00', unit: 'npr' }],
    coverage: { covered: value === null ? 0 : 2, of: 3, exposure_pct: value === null ? null : '80.0', note: null },
  };
}

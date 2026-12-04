import { test, expect } from './fixtures/auth';
import { fetchProjects, loadedRows, tableByCaption } from './utils/helpers';

/**
 * The project profile against the real backend: the field registry drives the sections, and what the page
 * shows is what /profile returns. Needs the field registry and the demo profiles (seed_field_registry and
 * seed_demo_profiles; the demo reset runs both).
 */

interface ProfileBody {
  values: Record<string, unknown>;
  groups: { collateral: unknown[] };
  completeness: { filled: number; applicable: number; verified: number };
}

interface QueueItem {
  id: string;
  justification: string;
}

test.describe('15. Project profile', () => {
  test('shows the sections of the registry with the values, sources and rows the API returns', async ({
    authenticatedPage: page,
    api,
  }) => {
    const { rows } = await fetchProjects(api, { status: 'under_construction', page_size: 20 });
    const sections = (await (await api.get('/api/v1/field-schema?module=profile')).json()).data as {
      section: string;
      title: string;
    }[];
    expect(sections.length, 'the field registry is loaded').toBeGreaterThan(5);

    let project = rows[0];
    let profile: ProfileBody | null = null;
    for (const candidate of rows) {
      const body = (await (await api.get(`/api/v1/projects/${candidate.id}/profile`)).json()).data as ProfileBody;
      if (body.values.company_name && body.groups.collateral.length) {
        project = candidate;
        profile = body;
        break;
      }
    }
    expect(profile, 'a demo project under construction has a profile with collateral').not.toBeNull();

    await page.goto(`/projects/${project.id}`);
    await page.getByRole('tab', { name: 'Profile' }).click();
    await expect(page).toHaveURL(/[?&]tab=profile/);

    for (const s of sections.filter((s) => s.section !== 'banner')) {
      await expect(page.getByRole('heading', { name: `${s.section}. ${s.title}` })).toBeVisible();
    }
    await expect(page.getByText(String(profile!.values.company_name)).first()).toBeVisible();
    const c = profile!.completeness;
    await expect(page.getByText(`${c.filled} of ${c.applicable} received · ${c.verified} verified`)).toBeVisible();
    await expect(await loadedRows(tableByCaption(page, 'Collateral'))).toHaveCount(profile!.groups.collateral.length);
    await expect(page.getByRole('navigation', { name: 'Profile sections' })).toBeVisible();
  });

  test('a profile change proposed on screen is stored, verified, once two checkers approve it', async ({
    authenticatedPage: page,
    api,
    apiAs,
  }) => {
    const { rows } = await fetchProjects(api, { status: 'under_construction', page_size: 1 });
    const project = rows[0];
    const head = (300 + (Date.now() % 9000) / 100).toFixed(2); // a value no earlier run left behind
    const reason = `Revised design head from the consultant (e2e ${Date.now().toString(36)})`;

    await page.goto(`/projects/${project.id}?tab=profile`);
    await page.getByRole('button', { name: 'Edit Technical design' }).click();
    await page.getByLabel('Gross head (m)').fill(head);
    await page.getByLabel('Source of these values').fill("Consultant's DPR revision (e2e)");
    await page.getByLabel('Justification').fill(reason);
    await page.getByRole('button', { name: 'Submit for approval' }).click();
    await expect(page.getByText(/Changes to technical design submitted for approval/)).toBeVisible();

    const queue = (await (await api.get('/api/v1/mutations/approval-queue?entity_type=PROFILE')).json()).data;
    const request = (queue.approvals as QueueItem[]).find((a) => a.justification === reason);
    expect(request, 'the request is in the queue').toBeTruthy();
    for (const checker of ['approver', 'admin2']) {
      const response = await (await apiAs(checker)).post('/api/v1/mutations/approve', {
        data: { approval_request_id: request!.id },
      });
      expect(response.status(), await response.text()).toBe(200);
    }

    const profile = (await (await api.get(`/api/v1/projects/${project.id}/profile`)).json()).data;
    expect(Number(profile.values.gross_head_m)).toBe(Number(head));
    expect(profile.provenance.gross_head_m.status).toBe('verified');

    await page.reload();
    const grossHead = page.locator('dt', { hasText: 'Gross head' }).locator('..');
    await expect(grossHead).toContainText(`${Number(head).toLocaleString('en-IN', { maximumFractionDigits: 2 })} m`);
    await expect(grossHead.getByLabel('Verified')).toBeVisible();
  });
});

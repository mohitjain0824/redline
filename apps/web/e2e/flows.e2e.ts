import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { API, ROOT, expectAccessible, load, save, signIn, token } from './support';

const CONTRACT = resolve(ROOT, 'data/contracts/dev/contract-02.pdf');

test.describe.serial('Redline workbench', () => {
  test('an Analyst uploads a contract and reviews it', async ({ page }) => {
    await signIn(page, 'analyst');
    const filename = `e2e-${Date.now()}-contract-02.pdf`;
    await page.locator('app-contract-upload input[type=file]').setInputFiles({
      name: filename,
      mimeType: 'application/pdf',
      buffer: readFileSync(CONTRACT),
    });
    const row = page.getByRole('row').filter({ hasText: filename });
    await expect(row).toBeVisible();
    await expect(row.getByText('Ready', { exact: true })).toBeVisible({ timeout: 120_000 });

    await expectAccessible(page);
    await row.getByRole('button', { name: 'Start review' }).click();
    await expect(page).toHaveURL(/\/review\/[0-9a-f-]+\/activity$/);
    const reviewId = page.url().split('/review/')[1].split('/')[0];
    save({ reviewId, filename });
    await expectAccessible(page);

    await page.goto(`/review/${reviewId}`);
    const status = page.locator('.metrics .status');
    await expect(async () => {
      await page.reload();
      await expect(status).toHaveText('awaiting approval', { timeout: 5_000 });
    }).toPass({ timeout: 180_000, intervals: [5_000] });
    await expect(page.getByRole('heading', { name: filename })).toBeVisible();
    await expect(page.getByText('Waiting for a Manager').first()).toBeVisible();
    await expectAccessible(page);
  });

  test('a Manager approves a high-risk item', async ({ page }) => {
    const { reviewId, filename } = load();
    await signIn(page, 'manager');
    await page.getByRole('link', { name: 'Approvals' }).click();
    const group = page.getByRole('region', { name: filename });
    await expect(group).toBeVisible();
    const items = group.getByRole('listitem');
    const before = await items.count();
    expect(before).toBeGreaterThan(0);
    await expectAccessible(page);

    await items.first().getByRole('button', { name: 'Decide' }).click();
    const dialog = page.locator('app-decision-dialog');
    await expectAccessible(page);
    await dialog.getByRole('radio', { name: /Approve/ }).check();
    await dialog.getByLabel('Comment (optional)').fill('e2e: approved');
    // The queue drops the item before the server answers: leaving then would cancel the request.
    const saved = page.waitForResponse(
      (r) => r.url().endsWith('/approval') && r.request().method() === 'POST',
    );
    await dialog.getByRole('button', { name: 'Confirm' }).click();
    expect((await saved).ok()).toBe(true);
    await expect(dialog).toBeHidden();
    if (before > 1) await expect(items).toHaveCount(before - 1);
    else await expect(group).toBeHidden();

    await page.goto(`/review/${reviewId}`);
    await expect(page.getByText(/Manager: approve by priya/)).toBeVisible();
  });

  test('an Analyst is blocked from approving', async ({ page }) => {
    const { reviewId } = load();
    await signIn(page, 'analyst');
    await expect(page.getByRole('link', { name: 'Approvals' })).toHaveCount(0);

    await page.goto('/approvals');
    await expect(page).toHaveURL(/\/inbox$/);

    await page.goto(`/review/${reviewId}`);
    await expect(page.locator('.metrics .status')).toBeVisible();
    await expect(page.getByRole('link', { name: 'approval queue' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: /Approve|Decide/ })).toHaveCount(0);

    const headers = { Authorization: `Bearer ${await token(page)}` };
    const review = await (await page.request.get(`${API}/reviews/${reviewId}`, { headers })).json();
    const queue = await page.request.get(`${API}/approvals`, { headers });
    expect(queue.status()).toBe(403);
    type Finding = { id: string; risk_level: string };
    const high = (review.findings as Finding[]).find((f) =>
      ['high', 'critical'].includes(f.risk_level),
    );
    const target = (review.pending_approvals as string[])[0] ?? high?.id;
    expect(target).toBeTruthy();
    const decided = await page.request.post(
      `${API}/reviews/${reviewId}/findings/${target}/approval`,
      {
        headers,
        data: { decision: 'approve' },
      },
    );
    expect(decided.status()).toBe(403);
  });
});

import AxeBuilder from '@axe-core/playwright';
import { type Page, expect } from '@playwright/test';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';

export const API = process.env['E2E_API_URL'] ?? 'http://localhost:8000';
export const ROOT = resolve(__dirname, '../../..');
/** What one flow leaves for the next (the review it made). */
const STATE = resolve(ROOT, '.cache/e2e/state.json');

/** The stack's local-only defaults (docker-compose.yml), unless the environment overrides them. */
const USERS = {
  analyst: { name: 'arun', password: process.env['DEMO_ANALYST_PASSWORD'] || 'analyst-local-only' },
  manager: {
    name: 'priya',
    password: process.env['DEMO_MANAGER_PASSWORD'] || 'manager-local-only',
  },
} as const;

export type Role = keyof typeof USERS;

export async function signIn(page: Page, role: Role): Promise<void> {
  const user = USERS[role];
  await page.goto('/login');
  await page.getByLabel('User').selectOption(user.name);
  await page.getByLabel('Password').fill(user.password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/inbox$/);
  await expect(page.locator('app-signed-in-user')).toContainText(user.name);
}

/** The signed-in user's bearer token, as the app keeps it. */
export async function token(page: Page): Promise<string> {
  const session = await page.evaluate(() => sessionStorage.getItem('redline.session'));
  return (JSON.parse(session ?? '{}') as { token?: string }).token ?? '';
}

export interface Shared {
  reviewId: string;
  filename: string;
}

export function save(state: Shared): void {
  mkdirSync(dirname(STATE), { recursive: true });
  writeFileSync(STATE, JSON.stringify(state));
}

export function load(): Shared {
  return JSON.parse(readFileSync(STATE, 'utf-8')) as Shared;
}

/** No serious or critical accessibility violation (axe, WCAG 2 A and AA) on the page as it is now. */
export async function expectAccessible(page: Page): Promise<void> {
  const found = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  const serious = found.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`);
  expect(serious, `on ${page.url()}`).toEqual([]);
}

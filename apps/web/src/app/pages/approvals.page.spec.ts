import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideApiConfiguration } from '../api';
import type { ApprovalItem } from '../api';
import { DevUser } from '../core/dev-user';
import { REVIEW_FIXTURE } from '../review/review.fixture';
import { ApprovalsPage } from './approvals.page';

const RISKY = REVIEW_FIXTURE.detail.findings.find((f) => f.redline?.proposed_text)!;

function item(id: string, clause: number): ApprovalItem {
  return {
    review_id: 'r1',
    contract_id: 'k1',
    filename: 'acme.pdf',
    requested_by: 'arun',
    started_at: '2026-12-18T09:00:00Z',
    finding: { ...RISKY, id, clause_ordinal: clause, risk_level: 'critical' },
  };
}

async function settle(fixture: { detectChanges(): void }) {
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
}

async function render(role: 'analyst' | 'manager') {
  localStorage.clear();
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(),
      provideHttpClientTesting(),
      provideRouter([]),
      provideApiConfiguration('http://api.test'),
    ],
  });
  TestBed.inject(DevUser).use(role);
  const fixture = TestBed.createComponent(ApprovalsPage);
  const backend = TestBed.inject(HttpTestingController);
  backend.expectOne('http://api.test/approvals').flush([item('a', 1), item('b', 2)]);
  await settle(fixture);
  const el = fixture.nativeElement as HTMLElement;
  return { fixture, el, backend };
}

const dialog = () => document.querySelector('.cdk-overlay-container app-decision-dialog');

function open(el: HTMLElement, fixture: { detectChanges(): void }) {
  (el.querySelector('li button') as HTMLButtonElement).click();
  fixture.detectChanges();
  return dialog() as HTMLElement;
}

describe('ApprovalsPage', () => {
  it('lists the waiting items by contract, and only a Manager may decide them', async () => {
    const { el } = await render('analyst');
    expect(el.querySelectorAll('section').length).toBe(1);
    expect(el.querySelectorAll('li').length).toBe(2);
    expect((el.querySelector('li button') as HTMLButtonElement).disabled).toBe(true);
    expect(el.textContent).toContain('Only a Manager can decide');
  });

  it('sends the decision from the dialog and drops the item from the queue', async () => {
    const { fixture, el, backend } = await render('manager');
    const modal = open(el, fixture);
    const confirm = modal.querySelector('.confirm') as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    (modal.querySelector('input[value="edit"]') as HTMLInputElement).click();
    await settle(fixture);
    const [wording, comment] = Array.from(modal.querySelectorAll('textarea'));
    expect(wording.value).toBe(RISKY.redline!.proposed_text);
    comment.value = ' tighten ';
    comment.dispatchEvent(new Event('input'));
    await settle(fixture);
    confirm.click();
    await settle(fixture);

    const request = backend.expectOne('http://api.test/reviews/r1/findings/a/approval');
    expect(request.request.body).toEqual({
      decision: 'edit',
      edited_text: RISKY.redline!.proposed_text,
      comment: 'tighten',
    });
    expect(el.querySelectorAll('li').length).toBe(1);
    expect(dialog()).toBeNull();
    request.flush({});
  });

  it('reloads the queue and says why when the server refuses', async () => {
    const { fixture, el, backend } = await render('manager');
    const modal = open(el, fixture);
    (modal.querySelector('input[value="reject"]') as HTMLInputElement).click();
    await settle(fixture);
    (modal.querySelector('.confirm') as HTMLButtonElement).click();
    await settle(fixture);

    backend
      .expectOne('http://api.test/reviews/r1/findings/a/approval')
      .flush({ detail: 'already decided' }, { status: 409, statusText: 'Conflict' });
    await settle(fixture);
    backend.expectOne('http://api.test/approvals').flush([item('b', 2)]);
    await settle(fixture);

    expect(el.querySelectorAll('li').length).toBe(1);
    expect(el.querySelector('[role="alert"]')?.textContent).toBe('already decided');
  });
});

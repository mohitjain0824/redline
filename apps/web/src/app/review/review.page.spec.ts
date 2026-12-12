import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideApiConfiguration } from '../api';
import type { ClauseOut, FindingOut, RedlineOut, RuleOut } from '../api';
import { EVENT_SOURCE } from '../core/sse.service';
import { FakeStreams, event } from '../core/event-stream.fake';
import { REVIEW_FIXTURE } from './review.fixture';
import type { ReviewView } from './review.model';
import { ReviewPage } from './review.page';

function clause(ordinal: number, heading: string): ClauseOut {
  return {
    id: `c${ordinal}`,
    ordinal,
    heading,
    text: `${heading} text`,
    clause_type: null,
    page: 1,
  };
}

const RULE: RuleOut = {
  rule_id: 'LOL-01',
  title: 'Liability cap of at least 12 months',
  risk_level: 'high',
  standard_position: 'Twelve months of fees.',
  acceptable_fallback: 'Six months of fees.',
  unacceptable_position: 'Below six months.',
  source: 'Vendor Contract Playbook',
};

const REDLINE: RedlineOut = {
  id: 'r1',
  rule_id: 'LOL-01',
  original_text: 'cap of one month',
  proposed_text: 'cap of twelve months',
  change_summary: 'Raised the cap to twelve months.',
  diff: [],
  rounds: 2,
  verified: true,
  verifier_risk_level: 'low',
  verifier_notes: null,
  model: 'm',
  prompt_version: 'redline_v1',
  verifier_model: 'm',
  verifier_prompt_version: 'verifier_v1',
  error: null,
  decision: null,
  edited_text: null,
  decided_by: null,
  decided_at: null,
};

function finding(
  clause_ordinal: number,
  risk_level: string,
  rule_id: string | null,
  extra: Partial<FindingOut> = {},
): FindingOut {
  return {
    id: `f${clause_ordinal}`,
    clause_id: null,
    clause_ordinal,
    clause_type: rule_id ? 'limitation_of_liability' : 'other',
    risk_level,
    rule_id,
    rationale: `Rationale ${clause_ordinal}`,
    retrieved_rule_ids: rule_id ? [rule_id] : [],
    citation_valid: true,
    error: null,
    model: 'm',
    prompt_version: 'compliance_v1',
    rule: null,
    redline: null,
    ...extra,
  };
}

const REVIEW: ReviewView = {
  contract: {
    ...REVIEW_FIXTURE.contract,
    filename: 'sample.pdf',
    clauses: [
      clause(1, '1. Notices'),
      clause(2, '2. Liability'),
      clause(3, '3. Data'),
      clause(4, '4. Fees'),
    ],
  },
  detail: {
    ...REVIEW_FIXTURE.detail,
    findings: [
      finding(1, 'low', null),
      finding(2, 'high', 'LOL-01', { rule: RULE, redline: REDLINE }),
      finding(3, 'critical', 'DPR-01'),
      finding(4, 'medium', 'PAY-01'),
    ],
  },
};

function render(review: ReviewView | null = REVIEW) {
  const streams = new FakeStreams();
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(),
      provideHttpClientTesting(),
      provideRouter([]),
      provideApiConfiguration('http://api.test'),
      { provide: EVENT_SOURCE, useValue: streams.create },
    ],
  });
  const fixture = TestBed.createComponent(ReviewPage);
  fixture.componentRef.setInput('id', 'r1');
  fixture.detectChanges();
  if (review) {
    fixture.componentInstance.review.set(review);
    fixture.detectChanges();
  }
  const el = fixture.nativeElement as HTMLElement;
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, el, backend, streams };
}

/** Let the store's promises run, then render. */
async function settle(fixture: { detectChanges(): void }) {
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
}

const text = (nodes: NodeListOf<Element>) => Array.from(nodes, (n) => n.textContent?.trim() ?? '');

describe('ReviewPage', () => {
  it('colours every clause by its finding and counts findings by risk', () => {
    const { el } = render();
    const clauses = el.querySelectorAll('.document .clause');
    expect(clauses.length).toBe(4);
    expect(Array.from(clauses, (c) => c.classList.contains('high'))).toEqual([
      false,
      true,
      false,
      false,
    ]);
    expect(clauses[2].classList).toContain('critical');
    expect(text(el.querySelectorAll('.counts li'))).toEqual([
      'Critical 1',
      'High 1',
      'Medium 1',
      'Low 1',
    ]);
  });

  it('lists risky findings first by severity, with rule IDs, hiding compliant ones until asked', () => {
    const { fixture, el } = render();
    expect(text(el.querySelectorAll('.findings .rule'))).toEqual(['DPR-01', 'LOL-01', 'PAY-01']);

    (el.querySelector('.toggle input') as HTMLInputElement).click();
    fixture.detectChanges();
    expect(text(el.querySelectorAll('.findings .rule'))).toEqual([
      'DPR-01',
      'LOL-01',
      'PAY-01',
      'No rule',
    ]);
  });

  it('selecting a finding highlights its clause, and selecting a clause highlights its finding', () => {
    const { fixture, el } = render();
    (el.querySelector('.finding[data-ordinal="2"] .select') as HTMLButtonElement).click();
    fixture.detectChanges();
    const selected = el.querySelectorAll('.selected');
    expect(Array.from(selected, (s) => s.getAttribute('data-ordinal'))).toEqual(['2', '2']);
    expect(el.querySelector('.clause[data-ordinal="2"]')?.getAttribute('aria-pressed')).toBe(
      'true',
    );
    expect(el.querySelector('.finding[data-ordinal="2"] details')?.hasAttribute('open')).toBe(true);

    (el.querySelector('.clause[data-ordinal="1"]') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(el.querySelector('.finding[data-ordinal="1"]')?.classList).toContain('selected');
  });

  it('shows a redline under each risky finding with its re-check result and an inline diff', () => {
    const { el } = render();
    const redline = el.querySelector('.finding[data-ordinal="2"] .redline') as HTMLElement;
    expect(redline.querySelector('summary')?.textContent).toContain('re-check passed (2 rounds)');
    expect(redline.querySelector('del')?.textContent).toContain('one month');
    expect(redline.querySelector('ins')?.textContent).toContain('twelve months');
    expect(redline.textContent).toContain('Raised the cap to twelve months.');
    expect(el.querySelector('.finding[data-ordinal="3"] .redline')).toBeNull();
  });

  it('shows the cited rule text in a popover from the rule ID', () => {
    const { fixture, el } = render();
    (el.querySelector('.finding[data-ordinal="2"] .rule') as HTMLButtonElement).click();
    fixture.detectChanges();
    const popover = document.querySelector('.cdk-overlay-container [role="dialog"]');
    expect(popover?.textContent).toContain('Liability cap of at least 12 months');
    expect(popover?.textContent).toContain('Six months of fees.');
    // a finding without rule text still shows its ID, as plain text
    expect(el.querySelector('.finding[data-ordinal="3"] button.rule')).toBeNull();
    expect(el.querySelector('.finding[data-ordinal="3"] .rule')?.textContent).toBe('DPR-01');
  });

  it('flags a redline that failed its re-check or could not be drafted', () => {
    const { fixture, el } = render();
    const failed = { ...REDLINE, verified: false, verifier_notes: 'Cap is below twelve months.' };
    const broken = { ...REDLINE, proposed_text: null, error: 'InvalidOutputError: bad JSON' };
    fixture.componentInstance.review.set({
      ...REVIEW,
      detail: {
        ...REVIEW.detail,
        findings: [
          finding(2, 'high', 'LOL-01', { redline: failed }),
          finding(3, 'critical', 'DPR-01', { redline: broken }),
        ],
      },
    });
    fixture.detectChanges();
    const first = el.querySelector('.finding[data-ordinal="2"] .redline') as HTMLElement;
    expect(first.querySelector('.verdict')?.textContent).toContain(
      're-check failed after 2 rounds',
    );
    expect(first.textContent).toContain('Verifier: Cap is below twelve months.');
    const second = el.querySelector('.finding[data-ordinal="3"] .redline') as HTMLElement;
    expect(second.querySelector('.verdict')?.textContent).toContain('no redline');
    expect(second.querySelector('app-redline-diff')).toBeNull();
  });

  const MEDIUM: ReviewView = {
    ...REVIEW,
    detail: {
      ...REVIEW.detail,
      status: 'awaiting_approval',
      findings: [finding(4, 'medium', 'PAY-01', { redline: REDLINE })],
    },
  };
  const URL = 'http://api.test/reviews/r1/findings/f4/redline';
  const button = (el: HTMLElement, name: string) =>
    el.querySelector<HTMLButtonElement>(`app-redline-actions .${name}`)!;

  it('loads the review and its contract, then follows the event stream until it is done', async () => {
    const { fixture, el, backend, streams } = render(null);
    const detail = { ...REVIEW.detail, contract_id: 'k1', status: 'running' as const };
    backend.expectOne('http://api.test/reviews/r1').flush(detail);
    await settle(fixture);
    backend.expectOne('http://api.test/contracts/k1').flush(REVIEW.contract);
    await settle(fixture);
    expect(el.querySelector('h2')?.textContent).toBe('sample.pdf');
    expect(el.querySelector('.metrics')?.textContent).toContain('running');

    streams.last.send(event(1, 'llm.call'), event(2, 'review.done'));
    await settle(fixture);
    backend.expectOne('http://api.test/reviews/r1').flush({ ...detail, status: 'done' });
    await settle(fixture);
    expect(el.querySelector('.metrics .status')?.textContent).toBe('done');
    expect(streams.last.closed).toBe(true);
  });

  it('says so when there is no such review', async () => {
    const { fixture, el, backend } = render(null);
    backend.expectOne('http://api.test/reviews/r1').flush({}, { status: 404, statusText: 'no' });
    await settle(fixture);
    expect(el.querySelector('[role="alert"]')?.textContent).toContain('no review');
  });

  it('offers decisions only on findings the Analyst decides', () => {
    const { el } = render({
      ...MEDIUM,
      detail: {
        ...MEDIUM.detail,
        findings: [
          finding(2, 'high', 'LOL-01', { redline: REDLINE }),
          finding(4, 'medium', 'PAY-01', { redline: REDLINE }),
        ],
      },
    });
    expect(el.querySelectorAll('app-redline-actions').length).toBe(1);
    expect(el.querySelector('.finding[data-ordinal="2"] .approval')?.textContent).toContain(
      'Waiting for a Manager',
    );
  });

  it('shows a decision at once and keeps it when the server agrees', async () => {
    const { fixture, el, backend } = render(MEDIUM);
    button(el, 'accept').click();
    fixture.detectChanges();
    expect(el.querySelector('.decided')?.textContent).toContain('Accepted');

    const request = backend.expectOne(URL);
    expect(request.request.body).toEqual({
      decision: 'accepted',
      edited_text: null,
      expected_decided_at: null,
    });
    const redline = { ...REDLINE, decision: 'accepted' as const, decided_by: 'arun' };
    request.flush({ ...MEDIUM.detail.findings[0], redline });
    await settle(fixture);
    expect(el.querySelector('.decided')?.textContent).toContain('Accepted by arun');
  });

  it('sends edited wording and shows it as the diff', async () => {
    const { fixture, el, backend } = render(MEDIUM);
    button(el, 'edit').click();
    fixture.detectChanges();
    const box = el.querySelector('textarea')!;
    expect(box.value).toBe('cap of twelve months');
    box.value = 'cap of eighteen months';
    box.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    (el.querySelector('app-redline-actions button') as HTMLButtonElement).click();
    fixture.detectChanges();

    expect(backend.expectOne(URL).request.body.edited_text).toBe('cap of eighteen months');
    expect(el.querySelector('.redline ins')?.textContent).toContain('eighteen');
  });

  it("on a conflict shows the other person's decision and says what happened", async () => {
    const { fixture, el, backend } = render(MEDIUM);
    button(el, 'accept').click();
    const theirs = {
      ...REDLINE,
      decision: 'rejected' as const,
      decided_by: 'meera',
      decided_at: '2026-12-18T10:00:00Z',
    };
    backend
      .expectOne(URL)
      .flush(
        { detail: 'meera has changed this decision', redline: theirs },
        { status: 409, statusText: 'Conflict' },
      );
    await settle(fixture);
    expect(el.querySelector('.decided')?.textContent).toContain('Rejected by meera');
    expect(el.querySelector('.notice')?.textContent).toContain('meera has changed');

    button(el, 'accept').click();
    expect(backend.expectOne(URL).request.body.expected_decided_at).toBe(theirs.decided_at);
  });

  it('rolls a decision back when it cannot be saved', async () => {
    const { fixture, el, backend } = render(MEDIUM);
    button(el, 'reject').click();
    backend.expectOne(URL).error(new ProgressEvent('offline'));
    await settle(fixture);
    expect(el.querySelector('.decided')).toBeNull();
    expect(el.querySelector('.notice')?.textContent).toContain('Nothing was changed');
  });

  it('moves between findings with the keyboard', () => {
    const { fixture, el } = render();
    const press = (key: string) => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key }));
      fixture.detectChanges();
      return el.querySelector('.finding.selected')?.getAttribute('data-ordinal') ?? null;
    };
    expect(press('j')).toBe('3');
    expect(press('ArrowDown')).toBe('2');
    expect(press('k')).toBe('3');
    expect(press('Escape')).toBeNull();
  });

  it('ships a fixture from a real dev review: rule text for every risky finding, verified redlines', () => {
    const risky = REVIEW_FIXTURE.detail.findings.filter((f) =>
      ['medium', 'high', 'critical'].includes(f.risk_level),
    );
    expect(REVIEW_FIXTURE.contract.clauses.length).toBe(REVIEW_FIXTURE.detail.findings.length);
    expect(risky.length).toBeGreaterThan(0);
    expect(risky.every((f) => f.rule_id && f.retrieved_rule_ids.includes(f.rule_id))).toBe(true);
    expect(risky.every((f) => f.rule?.rule_id === f.rule_id)).toBe(true);
    expect(risky.every((f) => f.redline?.proposed_text)).toBe(true);
  });
});

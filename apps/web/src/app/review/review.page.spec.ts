import { TestBed } from '@angular/core/testing';
import type { ClauseOut } from '../api';
import { REVIEW_FIXTURE } from './review.fixture';
import type { FindingView, ReviewView } from './review.model';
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

function finding(
  clause_ordinal: number,
  risk_level: FindingView['risk_level'],
  rule_id: string | null,
) {
  return {
    clause_ordinal,
    clause_type: rule_id ? 'limitation_of_liability' : 'other',
    risk_level,
    rule_id,
    rationale: `Rationale ${clause_ordinal}`,
    retrieved_rule_ids: rule_id ? [rule_id] : [],
    citation_valid: true,
  } satisfies FindingView;
}

const REVIEW: ReviewView = {
  ...REVIEW_FIXTURE,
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
  findings: [
    finding(1, 'low', null),
    finding(2, 'high', 'LOL-01'),
    finding(3, 'critical', 'DPR-01'),
    finding(4, 'medium', 'PAY-01'),
  ],
};

function render() {
  const fixture = TestBed.createComponent(ReviewPage);
  fixture.componentRef.setInput('id', 'r1');
  fixture.componentInstance.review.set(REVIEW);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  return { fixture, el };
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
    (el.querySelector('.finding[data-ordinal="2"]') as HTMLButtonElement).click();
    fixture.detectChanges();
    const selected = el.querySelectorAll('.selected');
    expect(Array.from(selected, (s) => s.getAttribute('data-ordinal'))).toEqual(['2', '2']);
    expect(el.querySelector('.clause[data-ordinal="2"]')?.getAttribute('aria-pressed')).toBe(
      'true',
    );

    (el.querySelector('.clause[data-ordinal="1"]') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(el.querySelector('.finding[data-ordinal="1"]')?.classList).toContain('selected');
  });

  it('ships a fixture from a real dev review with a cited rule for every risky finding', () => {
    const risky = REVIEW_FIXTURE.findings.filter((f) =>
      ['medium', 'high', 'critical'].includes(f.risk_level),
    );
    expect(REVIEW_FIXTURE.contract.clauses.length).toBe(REVIEW_FIXTURE.findings.length);
    expect(risky.length).toBeGreaterThan(0);
    expect(risky.every((f) => f.rule_id && f.retrieved_rule_ids.includes(f.rule_id))).toBe(true);
  });
});

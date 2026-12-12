import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';
import type { FindingOut } from '../api';
import { RedlineDiff } from './redline-diff';
import { REVIEW_FIXTURE } from './review.fixture';
import { RISK_LABELS, RISK_ORDER, type ReviewView, type RiskLevel, riskLevel } from './review.model';
import { RuleCitation } from './rule-citation';

/** Split-screen review: the document on the left, coloured by risk; findings on the right. */
@Component({
  selector: 'app-review-page',
  imports: [RedlineDiff, RuleCitation],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header class="head">
      <div>
        <h2>{{ review().contract.filename }}</h2>
        <p class="meta">
          {{ review().contract.doc_type ?? 'Contract' }} ·
          {{ review().contract.clauses.length }} clauses · {{ review().detail.model }} ({{
            review().detail.prompt_version
          }}), retrieval {{ review().detail.retrieval_mode }}
        </p>
      </div>
      <ul class="counts" aria-label="Findings by risk level">
        @for (c of counts(); track c.level) {
          <li class="chip" [class]="c.level">{{ c.label }} {{ c.count }}</li>
        }
      </ul>
    </header>
    <p class="fixture-note" role="note">
      Fixture data from <code>make review</code> on dev contract-01 (review {{ id() }}). Live
      reviews arrive in M06.
    </p>

    <div class="split">
      <section class="document" aria-label="Contract text">
        @for (clause of review().contract.clauses; track clause.id) {
          @let risk = riskOf(clause.ordinal);
          <button
            type="button"
            class="clause"
            [class]="risk"
            [class.selected]="selected() === clause.ordinal"
            [attr.aria-pressed]="selected() === clause.ordinal"
            [attr.data-ordinal]="clause.ordinal"
            (click)="select(clause.ordinal)"
          >
            <span class="clause-head">
              <strong>{{ clause.heading }}</strong>
              @if (risk !== 'low') {
                <span class="chip" [class]="risk">{{ label(risk) }}</span>
              }
            </span>
            <span class="clause-text">{{ clause.text }}</span>
          </button>
        }
      </section>

      <section class="findings" aria-label="Findings">
        <label class="toggle">
          <input type="checkbox" [checked]="showLow()" (change)="showLow.set(!showLow())" />
          Show compliant clauses ({{ lowCount() }})
        </label>
        <ol>
          @for (f of visibleFindings(); track f.clause_ordinal) {
            @let level = riskOf(f.clause_ordinal);
            <li
              class="finding"
              [class]="level"
              [class.selected]="selected() === f.clause_ordinal"
              [attr.data-ordinal]="f.clause_ordinal"
            >
              <div class="finding-head">
                <button
                  type="button"
                  class="select"
                  [attr.aria-pressed]="selected() === f.clause_ordinal"
                  (click)="select(f.clause_ordinal)"
                >
                  <span class="chip" [class]="level">{{ label(level) }}</span>
                  <span class="clause-ref">{{ headingOf(f.clause_ordinal) }}</span>
                </button>
                <app-rule-citation [ruleId]="f.rule_id" [rule]="f.rule" />
              </div>
              <p class="rationale">{{ f.rationale }}</p>
              @if (!f.citation_valid) {
                <p class="warn">Cited rule was not retrieved</p>
              }
              @let red = f.redline;
              @if (red) {
                <details class="redline" [open]="selected() === f.clause_ordinal">
                  <summary>
                    Proposed redline ·
                    @if (red.error) {
                      <span class="verdict bad">no redline ({{ red.error }})</span>
                    } @else if (red.verified) {
                      <span class="verdict ok"
                        >re-check passed ({{ red.rounds }} {{ red.rounds === 1 ? 'round' : 'rounds' }})</span
                      >
                    } @else {
                      <span class="verdict bad">re-check failed after {{ red.rounds }} rounds</span>
                    }
                  </summary>
                  @if (red.proposed_text) {
                    <app-redline-diff [original]="red.original_text" [proposed]="red.proposed_text" />
                    @if (red.change_summary) {
                      <p class="summary">{{ red.change_summary }}</p>
                    }
                  }
                  @if (!red.verified && red.verifier_notes) {
                    <p class="warn">Verifier: {{ red.verifier_notes }}</p>
                  }
                </details>
              }
            </li>
          } @empty {
            <li class="placeholder">No risky clauses.</li>
          }
        </ol>
      </section>
    </div>
  `,
  styles: `
    :host {
      display: grid;
      gap: 0.75rem;
    }
    h2 {
      margin: 0;
    }
    .head {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 1rem;
      flex-wrap: wrap;
    }
    .meta,
    .fixture-note {
      margin: 0.2rem 0 0;
      color: #5b6475;
      font-size: 0.85rem;
    }
    .counts {
      display: flex;
      gap: 0.4rem;
      list-style: none;
      margin: 0;
      padding: 0;
    }
    .split {
      display: grid;
      grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
      gap: 1rem;
      align-items: start;
    }
    .document,
    .findings {
      background: #fff;
      border-radius: 8px;
      padding: 0.75rem;
      max-height: calc(100vh - 13rem);
      overflow-y: auto;
    }
    .document {
      display: grid;
      gap: 0.4rem;
    }
    button {
      font: inherit;
      color: inherit;
      text-align: left;
      width: 100%;
      background: none;
      border: 0;
      border-left: 4px solid transparent;
      border-radius: 4px;
      padding: 0.5rem 0.65rem;
      cursor: pointer;
      display: grid;
      gap: 0.3rem;
    }
    button:hover {
      background: #f2f4f8;
    }
    .finding {
      display: grid;
      gap: 0.3rem;
      border-left: 4px solid transparent;
      border-radius: 4px;
      padding: 0.4rem 0.65rem;
    }
    .finding.selected {
      background: #e9efff;
      box-shadow: inset 0 0 0 1px #2f5bd3;
    }
    .finding-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
    }
    .finding-head .select {
      display: flex;
      gap: 0.5rem;
      align-items: center;
      width: auto;
      padding: 0.15rem 0.3rem;
    }
    .finding .rationale,
    .finding .warn,
    .finding .summary {
      margin: 0;
    }
    .redline {
      font-size: 0.85rem;
      border-top: 1px solid #e3e6ee;
      padding-top: 0.4rem;
      display: grid;
      gap: 0.4rem;
    }
    .redline summary {
      cursor: pointer;
      font-weight: 600;
    }
    .summary {
      color: #5b6475;
    }
    .verdict.ok {
      color: #14573a;
    }
    .verdict.bad {
      color: #b42318;
    }
    button:focus-visible {
      outline: 2px solid #2f5bd3;
      outline-offset: 1px;
    }
    button.selected {
      background: #e9efff;
      box-shadow: inset 0 0 0 1px #2f5bd3;
    }
    .clause-head,
    .finding-head {
      display: flex;
      gap: 0.5rem;
      align-items: center;
      flex-wrap: wrap;
    }
    .clause-text,
    .rationale {
      font-size: 0.9rem;
      line-height: 1.45;
    }
    .rule {
      font-family: ui-monospace, monospace;
      font-weight: 600;
    }
    .clause-ref {
      color: #5b6475;
      font-size: 0.85rem;
    }
    .warn {
      color: #b42318;
      font-size: 0.8rem;
    }
    .toggle {
      display: flex;
      gap: 0.4rem;
      font-size: 0.85rem;
      color: #5b6475;
      margin-bottom: 0.5rem;
    }
    ol {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.4rem;
    }
    .chip {
      display: inline-block;
      font-size: 0.75rem;
      font-weight: 600;
      padding: 0.1rem 0.5rem;
      border-radius: 999px;
    }
    .critical {
      border-left-color: #b42318;
    }
    .high {
      border-left-color: #c4320a;
    }
    .medium {
      border-left-color: #b54708;
    }
    .unassessed {
      border-left-color: #5b6475;
    }
    .chip.critical {
      background: #fde8e7;
      color: #912018;
    }
    .chip.high {
      background: #ffeadb;
      color: #93370d;
    }
    .chip.medium {
      background: #fef3d6;
      color: #7a2e0e;
    }
    .chip.low {
      background: #e3f4ea;
      color: #14573a;
    }
    .chip.unassessed {
      background: #e3e6ee;
      color: #1c2333;
    }
    @media (max-width: 900px) {
      .split {
        grid-template-columns: 1fr;
      }
    }
  `,
})
export class ReviewPage {
  readonly id = input.required<string>();
  readonly review = signal<ReviewView>(REVIEW_FIXTURE);
  readonly findings = computed(() => this.review().detail.findings);
  readonly selected = signal<number | null>(null);
  readonly showLow = signal(false);

  private readonly byOrdinal = computed(
    () => new Map(this.findings().map((f) => [f.clause_ordinal, f] as const)),
  );
  private readonly headings = computed(
    () =>
      new Map(
        this.review().contract.clauses.map((c) => [c.ordinal, c.heading ?? `Clause ${c.ordinal}`]),
      ),
  );

  readonly counts = computed(() =>
    RISK_ORDER.map((level) => ({
      level,
      label: RISK_LABELS[level],
      count: this.findings().filter((f) => riskLevel(f.risk_level) === level).length,
    })).filter((c) => c.count > 0),
  );
  readonly lowCount = computed(
    () => this.findings().filter((f) => f.risk_level === 'low').length,
  );
  readonly visibleFindings = computed<FindingOut[]>(() =>
    this.findings()
      .filter((f) => this.showLow() || f.risk_level !== 'low')
      .sort(
        (a, b) =>
          RISK_ORDER.indexOf(riskLevel(a.risk_level)) -
            RISK_ORDER.indexOf(riskLevel(b.risk_level)) || a.clause_ordinal - b.clause_ordinal,
      ),
  );

  riskOf(ordinal: number): RiskLevel {
    const finding = this.byOrdinal().get(ordinal);
    return finding ? riskLevel(finding.risk_level) : 'low';
  }

  headingOf(ordinal: number): string {
    return this.headings().get(ordinal) ?? `Clause ${ordinal}`;
  }

  label(level: RiskLevel): string {
    return RISK_LABELS[level];
  }

  select(ordinal: number): void {
    this.selected.set(this.selected() === ordinal ? null : ordinal);
    if (this.selected() === null) return;
    if (this.riskOf(ordinal) === 'low') this.showLow.set(true);
    queueMicrotask(() => {
      for (const el of document.querySelectorAll<HTMLElement>(`[data-ordinal="${ordinal}"]`)) {
        el.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
      }
    });
  }
}

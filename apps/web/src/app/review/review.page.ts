import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';
import { REVIEW_FIXTURE } from './review.fixture';
import {
  type FindingView,
  RISK_LABELS,
  RISK_ORDER,
  type RiskLevel,
  type ReviewView,
} from './review.model';

/** Split-screen review: the document on the left, coloured by risk; findings on the right. */
@Component({
  selector: 'app-review-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header class="head">
      <div>
        <h2>{{ review().contract.filename }}</h2>
        <p class="meta">
          {{ review().contract.doc_type ?? 'Contract' }} ·
          {{ review().contract.clauses.length }} clauses · {{ review().model }} ({{
            review().prompt_version
          }}), retrieval {{ review().retrieval_mode }}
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
            <li>
              <button
                type="button"
                class="finding"
                [class]="f.risk_level"
                [class.selected]="selected() === f.clause_ordinal"
                [attr.aria-pressed]="selected() === f.clause_ordinal"
                [attr.data-ordinal]="f.clause_ordinal"
                (click)="select(f.clause_ordinal)"
              >
                <span class="finding-head">
                  <span class="chip" [class]="f.risk_level">{{ label(f.risk_level) }}</span>
                  <span class="rule">{{ f.rule_id ?? 'No rule' }}</span>
                  <span class="clause-ref">{{ headingOf(f.clause_ordinal) }}</span>
                </span>
                <span class="rationale">{{ f.rationale }}</span>
                @if (!f.citation_valid) {
                  <span class="warn">Cited rule was not retrieved</span>
                }
              </button>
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
  readonly selected = signal<number | null>(null);
  readonly showLow = signal(false);

  private readonly byOrdinal = computed(
    () => new Map(this.review().findings.map((f) => [f.clause_ordinal, f] as const)),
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
      count: this.review().findings.filter((f) => f.risk_level === level).length,
    })).filter((c) => c.count > 0),
  );
  readonly lowCount = computed(
    () => this.review().findings.filter((f) => f.risk_level === 'low').length,
  );
  readonly visibleFindings = computed<FindingView[]>(() =>
    this.review()
      .findings.filter((f) => this.showLow() || f.risk_level !== 'low')
      .sort(
        (a, b) =>
          RISK_ORDER.indexOf(a.risk_level) - RISK_ORDER.indexOf(b.risk_level) ||
          a.clause_ordinal - b.clause_ordinal,
      ),
  );

  riskOf(ordinal: number): RiskLevel {
    return this.byOrdinal().get(ordinal)?.risk_level ?? 'low';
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

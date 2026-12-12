import { DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import type { FindingOut } from '../api';
import { Auth } from '../auth/auth.service';
import { ReviewEventsStore } from '../core/sse-review.store';
import { ChatPanel } from './chat-panel';
import { MemoPanel } from './memo-panel';
import { RedlineActions } from './redline-actions';
import { RedlineDiff } from './redline-diff';
import { RISK_LABELS, RISK_ORDER, type RiskLevel, riskLevel } from './review.model';
import { APPROVAL_RISKS, ReviewStore } from './review.store';
import { RuleCitation } from './rule-citation';

/** Split-screen review: the document on the left, coloured by risk; findings on the right. */
@Component({
  selector: 'app-review-page',
  imports: [
    ChatPanel,
    DecimalPipe,
    MemoPanel,
    RedlineActions,
    RedlineDiff,
    RouterLink,
    RuleCitation,
  ],
  providers: [ReviewEventsStore, ReviewStore],
  host: { '(document:keydown)': 'onKey($event)' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (store.error(); as message) {
      <p class="error" role="alert">{{ message }}</p>
    }
    @let current = review();
    @if (current) {
      <header class="head">
        <div>
          <h2>{{ current.contract.filename }}</h2>
          <p class="meta">
            {{ current.contract.doc_type ?? 'Contract' }} ·
            {{ current.contract.clauses.length }} clauses · {{ current.detail.model }} ({{
              current.detail.prompt_version
            }}), retrieval {{ current.detail.retrieval_mode }} ·
            <a [routerLink]="['/review', id(), 'activity']">activity</a>
          </p>
          <p class="meta metrics" aria-label="Review metrics">
            <strong class="status">{{ statusLabel() }}</strong> ·
            {{ current.detail.prompt_tokens + current.detail.completion_tokens | number }} tokens ·
            USD {{ current.detail.cost_usd ?? 0 | number: '1.4-4' }}
            @if (current.detail.latency_ms; as ms) {
              · {{ ms / 1000 | number: '1.0-0' }} s
            }
          </p>
        </div>
        <button type="button" class="ask" [attr.aria-expanded]="chatOpen()" (click)="toggleChat()">
          Ask about this contract
        </button>
        <ul class="counts" aria-label="Findings by risk level">
          @for (c of counts(); track c.level) {
            <li class="chip" [class]="c.level">{{ c.label }} {{ c.count }}</li>
          }
        </ul>
      </header>
      <p class="keys">Keys: j / k or ↓ / ↑ move between findings, Esc clears.</p>
      @if (current.detail.status === 'done') {
        <app-memo-panel
          [reviewId]="id()"
          [filename]="current.contract.filename"
          [memo]="current.detail.memo"
        />
      }
      @if (chatStarted()) {
        <app-chat-panel
          [reviewId]="id()"
          [hidden]="!chatOpen()"
          (clause)="showClause($event)"
          (closed)="chatOpen.set(false)"
        />
      }

      <div class="split">
        <section class="document" aria-label="Contract text">
          @for (clause of current.contract.clauses; track clause.id) {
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
                          >re-check passed ({{ red.rounds }}
                          {{ red.rounds === 1 ? 'round' : 'rounds' }})</span
                        >
                      } @else {
                        <span class="verdict bad"
                          >re-check failed after {{ red.rounds }} rounds</span
                        >
                      }
                    </summary>
                    @let wording = red.decision === 'edited' ? red.edited_text : red.proposed_text;
                    @if (wording) {
                      <app-redline-diff [original]="red.original_text" [proposed]="wording" />
                      @if (red.change_summary && red.decision !== 'edited') {
                        <p class="summary">{{ red.change_summary }}</p>
                      }
                    }
                    @if (!red.verified && red.verifier_notes) {
                      <p class="warn">Verifier: {{ red.verifier_notes }}</p>
                    }
                    @if (store.decidable(f)) {
                      <app-redline-actions
                        [redline]="red"
                        [busy]="store.busy(f.id)"
                        (decide)="store.decide(f.id, $event.decision, $event.text)"
                      />
                    }
                  </details>
                }
                @if (store.notices()[f.id]; as notice) {
                  <p class="warn notice" role="alert">{{ notice }}</p>
                }
                @if (approvalRisk(f)) {
                  @if (f.approval; as approval) {
                    <p class="approval">
                      Manager: {{ approval.decision }} by {{ approval.decided_by
                      }}{{ approval.comment ? ' – ' + approval.comment : '' }}
                    </p>
                  } @else {
                    <p class="approval">
                      Waiting for a Manager
                      @if (auth.isManager()) {
                        · <a routerLink="/approvals">approval queue</a>
                      }
                    </p>
                  }
                }
              </li>
            } @empty {
              <li class="placeholder">No risky clauses.</li>
            }
          </ol>
        </section>
      </div>
    } @else if (!store.error()) {
      <p class="meta" role="status">Loading the review…</p>
    }
  `,
  styles: `
    :host {
      display: grid;
      gap: 0.75rem;
    }
    h2 {
      margin: 0;
    }
    .ask {
      width: auto;
      border: 1px solid #c3c9d8;
      background: #fff;
    }
    .keys {
      margin: 0;
      color: #5b6475;
      font-size: 0.75rem;
    }
    .status {
      color: #1c2333;
    }
    .approval {
      margin: 0;
      font-size: 0.85rem;
      color: #5b6475;
    }
    .error {
      color: #b42318;
    }
    .head {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 1rem;
      flex-wrap: wrap;
    }
    .meta {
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
  readonly store = inject(ReviewStore);
  protected readonly auth = inject(Auth);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  /** What the server said; the template reads it with the pending decisions laid over it. */
  readonly review = this.store.data;
  readonly findings = computed(() => this.store.view()?.detail.findings ?? []);
  readonly selected = signal<number | null>(null);
  readonly showLow = signal(false);
  /** The panel is kept once opened, so closing it does not lose the conversation. */
  readonly chatStarted = signal(false);
  readonly chatOpen = signal(false);
  readonly statusLabel = computed(() => (this.review()?.detail.status ?? '').replace('_', ' '));

  private readonly byOrdinal = computed(
    () => new Map(this.findings().map((f) => [f.clause_ordinal, f] as const)),
  );
  private readonly headings = computed(
    () =>
      new Map(
        this.review()?.contract.clauses.map((c) => [c.ordinal, c.heading ?? `Clause ${c.ordinal}`]),
      ),
  );

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => {
        this.selected.set(null);
        this.chatStarted.set(false);
        this.chatOpen.set(false);
        this.store.open(id);
      });
    });
  }

  readonly counts = computed(() =>
    RISK_ORDER.map((level) => ({
      level,
      label: RISK_LABELS[level],
      count: this.findings().filter((f) => riskLevel(f.risk_level) === level).length,
    })).filter((c) => c.count > 0),
  );
  readonly lowCount = computed(() => this.findings().filter((f) => f.risk_level === 'low').length);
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

  toggleChat(): void {
    this.chatStarted.set(true);
    this.chatOpen.update((open) => !open);
  }

  /** From a chat citation: select it, without toggling off a clause already selected. */
  showClause(ordinal: number): void {
    this.selected.set(null);
    this.select(ordinal);
  }

  approvalRisk(finding: FindingOut): boolean {
    return APPROVAL_RISKS.has(finding.risk_level);
  }

  onKey(event: KeyboardEvent): void {
    const target = event.target as HTMLElement | null;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (target?.closest?.('input, textarea, select, app-chat-panel, [role="dialog"]')) return;
    if (event.key === 'Escape') {
      this.selected.set(null);
      return;
    }
    const step = { j: 1, ArrowDown: 1, k: -1, ArrowUp: -1 }[event.key];
    const list = this.visibleFindings();
    if (!step || !list.length) return;
    event.preventDefault();
    const at = list.findIndex((f) => f.clause_ordinal === this.selected());
    const next = list[at < 0 ? 0 : Math.min(list.length - 1, Math.max(0, at + step))];
    if (next.clause_ordinal !== this.selected()) this.select(next.clause_ordinal);
    this.host.nativeElement
      .querySelector<HTMLElement>(`.finding[data-ordinal="${next.clause_ordinal}"] .select`)
      ?.focus({ preventScroll: true });
  }

  select(ordinal: number): void {
    this.selected.set(this.selected() === ordinal ? null : ordinal);
    if (this.selected() === null) return;
    if (this.riskOf(ordinal) === 'low') this.showLow.set(true);
    queueMicrotask(() => {
      const root = this.host.nativeElement;
      for (const el of root.querySelectorAll<HTMLElement>(`[data-ordinal="${ordinal}"]`)) {
        el.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
      }
    });
  }
}

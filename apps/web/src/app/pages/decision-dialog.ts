import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import type { ApprovalDecision, ApprovalItem, ApprovalRequest } from '../api';
import { RedlineDiff } from '../review/redline-diff';
import { RISK_LABELS, riskLevel } from '../review/review.model';
import { RuleCitation } from '../review/rule-citation';

const CHOICES: { value: ApprovalDecision; label: string; hint: string }[] = [
  { value: 'approve', label: 'Approve', hint: 'The proposed redline replaces the clause.' },
  { value: 'edit', label: 'Edit', hint: 'Your wording replaces the clause.' },
  { value: 'reject', label: 'Reject', hint: "The vendor's clause stays; the risk remains." },
];

/** One high or critical item, and the Manager's decision on it. Closes with the request to send. */
@Component({
  selector: 'app-decision-dialog',
  imports: [RedlineDiff, RuleCitation],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let f = item.finding;
    <h3 id="decision-title">
      Clause {{ f.clause_ordinal }} · {{ label }} risk ·
      <app-rule-citation [ruleId]="f.rule_id" [rule]="f.rule" />
    </h3>
    <p class="file">{{ item.filename }}</p>
    <p>{{ f.rationale }}</p>
    @if (f.redline?.proposed_text; as proposed) {
      <app-redline-diff [original]="f.redline!.original_text" [proposed]="proposed" />
      @if (!f.redline?.verified) {
        <p class="warn">The redline did not pass the automatic re-check.</p>
      }
    } @else {
      <p class="warn">No redline was drafted for this clause.</p>
    }

    <fieldset>
      <legend>Decision</legend>
      @for (c of choices; track c.value) {
        <label class="choice">
          <input
            type="radio"
            name="decision"
            [value]="c.value"
            [checked]="decision() === c.value"
            (change)="choose(c.value)"
          />
          <strong>{{ c.label }}</strong> <span>{{ c.hint }}</span>
        </label>
      }
    </fieldset>
    @if (decision() === 'edit') {
      <label>
        Replacement wording
        <textarea rows="5" [value]="text()" (input)="text.set(value($event))"></textarea>
      </label>
    }
    <label>
      Comment (optional)
      <textarea rows="2" maxlength="2000" (input)="comment.set(value($event))"></textarea>
    </label>
    <div class="buttons">
      <button type="button" class="confirm" [disabled]="!ready()" (click)="confirm()">
        Confirm
      </button>
      <button type="button" (click)="ref.close()">Cancel</button>
    </div>
  `,
  styles: `
    :host {
      display: grid;
      gap: 0.6rem;
      width: min(42rem, 92vw);
      max-height: 88vh;
      overflow-y: auto;
      box-sizing: border-box;
      background: #fff;
      border-radius: 10px;
      padding: 1.25rem 1.5rem;
      font-size: 0.9rem;
      box-shadow: 0 10px 40px rgb(16 24 40 / 35%);
    }
    h3,
    p {
      margin: 0;
    }
    .file {
      color: #5b6475;
    }
    .warn {
      color: #b42318;
    }
    fieldset {
      display: grid;
      gap: 0.3rem;
      border: 1px solid #e3e6ee;
      border-radius: 6px;
    }
    .choice {
      display: flex;
      gap: 0.4rem;
      align-items: baseline;
    }
    .choice span {
      color: #5b6475;
    }
    label:not(.choice) {
      display: grid;
      gap: 0.25rem;
    }
    textarea {
      font: inherit;
      padding: 0.4rem;
    }
    .buttons {
      display: flex;
      gap: 0.5rem;
    }
    button {
      font: inherit;
      padding: 0.3rem 0.9rem;
      border: 1px solid #c3c9d8;
      border-radius: 4px;
      background: #fff;
      cursor: pointer;
    }
    .confirm {
      background: #1f2a44;
      color: #fff;
    }
    button:disabled {
      opacity: 0.5;
      cursor: default;
    }
  `,
})
export class DecisionDialog {
  protected readonly item = inject<ApprovalItem>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<ApprovalRequest>>(DialogRef);
  protected readonly choices = CHOICES;
  protected readonly label = RISK_LABELS[riskLevel(this.item.finding.risk_level)];
  protected readonly decision = signal<ApprovalDecision | null>(null);
  protected readonly text = signal('');
  protected readonly comment = signal('');
  protected readonly ready = computed(
    () => !!this.decision() && (this.decision() !== 'edit' || !!this.text().trim()),
  );

  protected choose(decision: ApprovalDecision): void {
    this.decision.set(decision);
    const redline = this.item.finding.redline;
    if (decision === 'edit' && !this.text()) {
      this.text.set(redline?.proposed_text ?? redline?.original_text ?? '');
    }
  }

  protected confirm(): void {
    const decision = this.decision();
    if (!decision || !this.ready()) return;
    this.ref.close({
      decision,
      edited_text: decision === 'edit' ? this.text().trim() : null,
      comment: this.comment().trim() || null,
    });
  }

  protected value(event: Event): string {
    return (event.target as HTMLTextAreaElement).value;
  }
}

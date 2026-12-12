import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import type { RedlineDecision, RedlineOut } from '../api';

export interface RedlineChoice {
  decision: RedlineDecision;
  text: string | null;
}

const DECIDED: Record<RedlineDecision, string> = {
  accepted: 'Accepted',
  edited: 'Edited',
  rejected: 'Rejected',
};

/** The Analyst's buttons under a redline: accept it, write other wording, or reject it. */
@Component({
  selector: 'app-redline-actions',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let r = redline();
    @if (r.decision) {
      <p class="decided" [class]="r.decision" role="status">
        {{ label() }}{{ r.decided_by ? ' by ' + r.decided_by : '' }}{{ busy() ? ' (saving…)' : '' }}
      </p>
    }
    @if (editing()) {
      <label>
        Replacement wording
        <textarea rows="5" [value]="draft()" (input)="draft.set(value($event))"></textarea>
      </label>
      <div class="buttons">
        <button type="button" [disabled]="busy() || !draft().trim()" (click)="save()">Save</button>
        <button type="button" (click)="editing.set(false)">Cancel</button>
      </div>
    } @else {
      <div class="buttons">
        <button
          type="button"
          class="accept"
          [disabled]="busy() || !r.proposed_text || r.decision === 'accepted'"
          (click)="decide.emit({ decision: 'accepted', text: null })"
        >
          Accept
        </button>
        <button type="button" class="edit" [disabled]="busy()" (click)="edit()">Edit</button>
        <button
          type="button"
          class="reject"
          [disabled]="busy() || r.decision === 'rejected'"
          (click)="decide.emit({ decision: 'rejected', text: null })"
        >
          Reject
        </button>
      </div>
    }
  `,
  styles: `
    :host,
    label {
      display: grid;
      gap: 0.35rem;
    }
    .decided {
      margin: 0;
      font-weight: 600;
    }
    .decided.rejected {
      color: #912018;
    }
    .decided.accepted,
    .decided.edited {
      color: #14573a;
    }
    textarea {
      font: inherit;
      padding: 0.4rem;
    }
    .buttons {
      display: flex;
      gap: 0.4rem;
    }
    button {
      font: inherit;
      padding: 0.2rem 0.7rem;
      border: 1px solid #c3c9d8;
      border-radius: 4px;
      background: #fff;
      cursor: pointer;
    }
    button:disabled {
      opacity: 0.5;
      cursor: default;
    }
  `,
})
export class RedlineActions {
  readonly redline = input.required<RedlineOut>();
  readonly busy = input(false);
  readonly decide = output<RedlineChoice>();
  protected readonly editing = signal(false);
  protected readonly draft = signal('');
  protected readonly label = computed(() => {
    const decision = this.redline().decision;
    return decision ? DECIDED[decision] : '';
  });

  protected edit(): void {
    const r = this.redline();
    this.draft.set(r.edited_text ?? r.proposed_text ?? r.original_text);
    this.editing.set(true);
  }

  protected save(): void {
    this.decide.emit({ decision: 'edited', text: this.draft().trim() });
    this.editing.set(false);
  }

  protected value(event: Event): string {
    return (event.target as HTMLTextAreaElement).value;
  }
}

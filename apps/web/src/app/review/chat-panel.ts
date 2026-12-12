import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import type { ChatAnswer } from '../api';
import { ChatStream } from '../core/chat-stream';
import { RuleCitation } from './rule-citation';

export interface ChatMessage {
  question: string;
  steps: string[];
  answer: ChatAnswer | null;
  error: string | null;
}

const STEPS: Record<string, string> = {
  search_contract: 'Searched the contract',
  search_playbook: 'Searched the playbook',
  get_findings: 'Read the findings',
};
const HISTORY = 6;

/** Ask about the contract: the searches as they happen, then an answer with its sources. */
@Component({
  selector: 'app-chat-panel',
  imports: [RuleCitation],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header>
      <h3>Ask about this contract</h3>
      <button type="button" aria-label="Close chat" (click)="closed.emit()">✕</button>
    </header>
    <ol aria-live="polite">
      @for (m of messages(); track $index) {
        <li>
          <p class="question">{{ m.question }}</p>
          @for (step of m.steps; track $index) {
            <p class="step">{{ step }}</p>
          }
          @if (m.answer; as a) {
            <p class="answer">{{ a.answer }}</p>
            <ul class="citations" aria-label="Sources">
              @for (c of a.citations; track c.kind + c.ref) {
                <li>
                  @if (c.kind === 'clause') {
                    <button type="button" class="cite" [title]="c.quote" (click)="pick(c.ref)">
                      Clause {{ c.ref }}
                    </button>
                  } @else {
                    <app-rule-citation [ruleId]="c.ref" [rule]="c.rule ?? null" />
                  }
                </li>
              }
            </ul>
          } @else if (m.error) {
            <p class="error" role="alert">{{ m.error }}</p>
          } @else {
            <p class="step" role="status">Working…</p>
          }
        </li>
      } @empty {
        <li class="hint">For example: “What is the termination notice period?”</li>
      }
    </ol>
    <form (submit)="send($event)">
      <label>
        <span class="sr">Question</span>
        <input
          type="text"
          maxlength="1000"
          placeholder="Ask a question"
          [value]="draft()"
          (input)="draft.set(value($event))"
        />
      </label>
      <button type="submit" [disabled]="busy() || !draft().trim()">Ask</button>
    </form>
  `,
  styles: `
    :host {
      position: fixed;
      right: 1rem;
      bottom: 1rem;
      top: 4.5rem;
      width: min(24rem, calc(100vw - 2rem));
      display: grid;
      grid-template-rows: auto minmax(0, 1fr) auto;
      gap: 0.5rem;
      background: #fff;
      border: 1px solid #c3c9d8;
      border-radius: 10px;
      padding: 0.75rem;
      box-shadow: 0 8px 30px rgb(16 24 40 / 25%);
      font-size: 0.9rem;
      z-index: 10;
    }
    :host([hidden]) {
      display: none;
    }
    header,
    form {
      display: flex;
      justify-content: space-between;
      gap: 0.5rem;
    }
    h3,
    p {
      margin: 0;
    }
    ol,
    ul {
      list-style: none;
      margin: 0;
      padding: 0;
    }
    ol {
      overflow-y: auto;
      display: grid;
      align-content: start;
      gap: 0.75rem;
    }
    ol > li {
      display: grid;
      gap: 0.3rem;
    }
    .question {
      font-weight: 600;
    }
    .step,
    .hint {
      color: #5b6475;
      font-size: 0.8rem;
    }
    .error {
      color: #b42318;
    }
    .citations {
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
    }
    .cite {
      font-size: 0.8rem;
      border-radius: 999px;
      background: #e9efff;
      border: 1px solid #2f5bd3;
      color: #2f5bd3;
    }
    label {
      flex: 1;
    }
    input {
      width: 100%;
      box-sizing: border-box;
      font: inherit;
      padding: 0.35rem 0.5rem;
    }
    button {
      font: inherit;
      cursor: pointer;
      border: 1px solid #c3c9d8;
      border-radius: 4px;
      background: #fff;
    }
    button:disabled {
      opacity: 0.5;
      cursor: default;
    }
    .sr {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
    }
  `,
})
export class ChatPanel {
  private readonly chat = inject(ChatStream);
  private readonly abort = new AbortController();
  readonly reviewId = input.required<string>();
  /** A cited clause number the reader wants to see. */
  readonly clause = output<number>();
  readonly closed = output<void>();
  readonly messages = signal<ChatMessage[]>([]);
  protected readonly draft = signal('');
  protected readonly busy = signal(false);

  constructor() {
    inject(DestroyRef).onDestroy(() => this.abort.abort());
  }

  protected pick(ref: string): void {
    this.clause.emit(Number(ref));
  }

  protected value(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  async send(event?: Event): Promise<void> {
    event?.preventDefault();
    const question = this.draft().trim();
    if (!question || this.busy()) return;
    const history = this.messages()
      .filter((m) => m.answer)
      .slice(-HISTORY)
      .map((m) => ({ question: m.question, answer: m.answer!.answer.slice(0, 4000) }));
    const at = this.messages().length;
    this.messages.update((list) => [...list, { question, steps: [], answer: null, error: null }]);
    const patch = (change: (m: ChatMessage) => Partial<ChatMessage>) =>
      this.messages.update((list) => list.map((m, i) => (i === at ? { ...m, ...change(m) } : m)));
    this.draft.set('');
    this.busy.set(true);
    try {
      await this.chat.ask(
        this.reviewId(),
        { question, history },
        (e) => {
          if (e.tool) {
            const { name, query } = e.tool;
            patch((m) => ({ steps: [...m.steps, `${STEPS[name] ?? name}: ${query}`] }));
          }
          if (e.answer) patch(() => ({ answer: e.answer }));
          if (e.error) patch(() => ({ error: e.error }));
        },
        this.abort.signal,
      );
      patch((m) => (m.answer || m.error ? {} : { error: 'No answer came back. Try again.' }));
    } catch {
      patch(() => ({ error: 'Could not reach the chat. Is the API running?' }));
    } finally {
      this.busy.set(false);
    }
  }
}

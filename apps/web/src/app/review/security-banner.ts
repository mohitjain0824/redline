import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import type { SecurityFlagOut, SecurityOut } from '../api';

const SOURCES: Record<SecurityFlagOut['source'], string> = {
  hidden_text: 'Hidden text',
  prompt_shield: 'Prompt Shields',
  model_screen: 'Instruction screen',
};

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** Warns that the file holds hidden text or instructions aimed at the AI, and lists them. */
@Component({
  selector: 'app-security-banner',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (passages().length) {
      <section class="banner" role="alert" aria-label="Security warning">
        <h3>Security warning</h3>
        <p>{{ summary() }} Check the file before relying on it.</p>
        <ul>
          @for (p of passages(); track p.key) {
            <li>
              <span class="where">
                @if (p.page !== null) {
                  Page {{ p.page }} ·
                }
                {{ p.sources }} · {{ p.reason }}
                @if (p.excluded) {
                  · left out of what the AI read
                }
              </span>
              <q>{{ p.excerpt }}</q>
              @if (p.clause !== null) {
                <button type="button" (click)="clause.emit(p.clause)">Show clause</button>
              }
            </li>
          }
        </ul>
      </section>
    }
  `,
  styles: `
    .banner {
      border: 1px solid #b42318;
      border-left-width: 6px;
      border-radius: 8px;
      background: #fde8e7;
      color: #1c2333;
      padding: 0.6rem 0.9rem;
      font-size: 0.85rem;
    }
    h3 {
      margin: 0;
      color: #912018;
      font-size: 1rem;
    }
    p {
      margin: 0.25rem 0;
    }
    ul {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.4rem;
      max-height: 10rem;
      overflow-y: auto;
    }
    .where {
      display: block;
      color: #912018;
    }
    q {
      overflow-wrap: anywhere;
      margin-right: 0.5rem;
    }
    button {
      font: inherit;
      cursor: pointer;
      border: 1px solid #c3c9d8;
      border-radius: 4px;
      background: #fff;
      padding: 0 0.5rem;
    }
  `,
})
export class SecurityBanner {
  readonly security = input<SecurityOut | undefined>();
  readonly clause = output<number>();

  /** One row per passage: two checks often flag the same one. */
  readonly passages = computed(() => {
    const rows = new Map<string, SecurityFlagOut & { labels: Set<string> }>();
    for (const flag of this.security()?.flags ?? []) {
      const key = `${flag.page}|${flag.excerpt}`;
      const row = rows.get(key);
      if (row) {
        row.labels.add(SOURCES[flag.source]);
        row.excluded ||= flag.excluded;
      } else {
        rows.set(key, { ...flag, labels: new Set([SOURCES[flag.source]]) });
      }
    }
    return [...rows].map(([key, row]) => ({
      key,
      page: row.page,
      reason: row.reason,
      excerpt: row.excerpt,
      excluded: row.excluded,
      clause: row.clause_ordinal,
      sources: [...row.labels].join(', '),
    }));
  });

  readonly summary = computed(() => {
    const injected = this.security()?.injection_count ?? 0;
    const hidden = this.security()?.hidden_text_count ?? 0;
    const found = [
      injected && count(injected, 'instruction aimed at the AI', 'instructions aimed at the AI'),
      hidden && count(hidden, 'hidden passage', 'hidden passages'),
    ].filter(Boolean);
    return found.length ? `This file contains ${found.join(' and ')}.` : '';
  });
}

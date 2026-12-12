import { Dialog } from '@angular/cdk/dialog';
import { DatePipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  PendingTasks,
  computed,
  inject,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, decideFinding, listApprovals } from '../api';
import type { ApprovalItem, ApprovalRequest } from '../api';
import { DevUser } from '../core/dev-user';
import { RISK_LABELS, riskLevel } from '../review/review.model';
import { DecisionDialog } from './decision-dialog';

/** Every high and critical item waiting for a Manager, grouped by contract. */
@Component({
  selector: 'app-approvals-page',
  imports: [DatePipe, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>Approval queue</h2>
    @if (!isManager()) {
      <p class="hint" role="note">Only a Manager can decide. Switch user in the header to act.</p>
    }
    @if (error(); as message) {
      <p class="error" role="alert">{{ message }}</p>
    }
    @for (group of groups(); track group.reviewId) {
      <section [attr.aria-label]="group.filename">
        <h3>
          <a [routerLink]="['/review', group.reviewId]">{{ group.filename }}</a>
        </h3>
        <p class="meta">
          Requested by {{ group.requestedBy ?? 'unknown' }} ·
          {{ group.startedAt | date: 'd MMM y, HH:mm' }}
        </p>
        <ul>
          @for (item of group.items; track item.finding.id) {
            <li [class]="item.finding.risk_level">
              <span class="chip" [class]="item.finding.risk_level">{{
                label(item.finding.risk_level)
              }}</span>
              <span class="what">
                <strong>Clause {{ item.finding.clause_ordinal }}</strong>
                {{ item.finding.rule_id ?? 'No rule' }} – {{ item.finding.rationale }}
              </span>
              <button type="button" [disabled]="!isManager()" (click)="decide(item)">Decide</button>
            </li>
          }
        </ul>
      </section>
    } @empty {
      @if (loaded()) {
        <p class="placeholder">Nothing is waiting for approval.</p>
      }
    }
  `,
  styles: `
    :host {
      display: grid;
      gap: 0.75rem;
      max-width: 960px;
    }
    h2,
    h3,
    p {
      margin: 0;
    }
    section {
      background: #fff;
      border-radius: 8px;
      padding: 0.75rem 1rem;
      display: grid;
      gap: 0.4rem;
    }
    .meta,
    .hint {
      color: #5b6475;
      font-size: 0.85rem;
    }
    .error {
      color: #b42318;
    }
    ul {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.4rem;
    }
    li {
      display: flex;
      gap: 0.6rem;
      align-items: center;
      border-left: 4px solid #c4320a;
      padding: 0.35rem 0.6rem;
    }
    li.critical {
      border-left-color: #b42318;
    }
    .what {
      flex: 1;
      font-size: 0.9rem;
    }
    .chip {
      font-size: 0.75rem;
      font-weight: 600;
      padding: 0.1rem 0.5rem;
      border-radius: 999px;
      background: #ffeadb;
      color: #93370d;
    }
    .chip.critical {
      background: #fde8e7;
      color: #912018;
    }
    button {
      font: inherit;
      padding: 0.25rem 0.8rem;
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
export class ApprovalsPage {
  private readonly api = inject(Api);
  private readonly dialog = inject(Dialog);
  private readonly user = inject(DevUser);
  private readonly pendingTasks = inject(PendingTasks);

  readonly items = signal<ApprovalItem[]>([]);
  readonly loaded = signal(false);
  readonly error = signal<string | null>(null);
  readonly isManager = computed(() => this.user.role() === 'manager');
  readonly groups = computed(() => {
    const groups = new Map<string, ApprovalItem[]>();
    for (const item of this.items()) {
      groups.set(item.review_id, [...(groups.get(item.review_id) ?? []), item]);
    }
    return [...groups].map(([reviewId, items]) => ({
      reviewId,
      items,
      filename: items[0].filename,
      requestedBy: items[0].requested_by,
      startedAt: items[0].started_at,
    }));
  });

  constructor() {
    void this.pendingTasks.run(() => this.load());
  }

  label(level: string): string {
    return RISK_LABELS[riskLevel(level)];
  }

  decide(item: ApprovalItem): void {
    const ref = this.dialog.open<ApprovalRequest>(DecisionDialog, {
      data: item,
      ariaLabelledBy: 'decision-title',
    });
    ref.closed.subscribe((request) => {
      if (request) void this.send(item, request);
    });
  }

  /** The item leaves the queue at once, and comes back if the server refuses. */
  async send(item: ApprovalItem, request: ApprovalRequest): Promise<void> {
    this.error.set(null);
    this.items.update((list) => list.filter((i) => i.finding.id !== item.finding.id));
    try {
      await this.api.invoke(decideFinding, {
        review_id: item.review_id,
        finding_id: item.finding.id,
        body: request,
      });
    } catch (error) {
      const { error: body } = error as { error?: { detail?: string } };
      await this.load(); // someone else may have decided it: show the queue as it is
      this.error.set(body?.detail ?? 'Could not save the decision.');
    }
  }

  private async load(): Promise<void> {
    try {
      this.items.set(await this.api.invoke(listApprovals));
      this.error.set(null);
    } catch {
      this.error.set('Could not load the queue. Is the API running?');
    } finally {
      this.loaded.set(true);
    }
  }
}

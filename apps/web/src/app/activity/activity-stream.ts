import {
  CdkFixedSizeVirtualScroll,
  CdkVirtualForOf,
  CdkVirtualScrollViewport,
} from '@angular/cdk/scrolling';
import { DatePipe, DecimalPipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  PendingTasks,
  afterRenderEffect,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, getReview } from '../api';
import { ReviewEventsStore } from '../core/sse-review.store';
import type { ConnectionState } from '../core/sse.service';
import { type ActivityRow, toRow } from './activity-row';

const CONNECTION_LABELS: Record<ConnectionState, string> = {
  connecting: 'Connecting',
  live: 'Live',
  reconnecting: 'Reconnecting…',
  offline: 'Offline',
  closed: 'Finished',
};

/** How close to the end, in pixels, still counts as following the newest events. */
const FOLLOW_PX = 48;

/** A review's live timeline: who did what, with which model, for how many tokens. */
@Component({
  selector: 'app-activity-stream',
  imports: [
    CdkFixedSizeVirtualScroll,
    CdkVirtualForOf,
    CdkVirtualScrollViewport,
    DatePipe,
    DecimalPipe,
    RouterLink,
  ],
  providers: [ReviewEventsStore],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header class="head">
      <div>
        <h2>Activity</h2>
        <p class="meta">
          Review <code>{{ id() }}</code> · <a [routerLink]="['/review', id()]">open the review</a> ·
          <a routerLink="/inbox">back to the inbox</a>
        </p>
      </div>
      @if (!notFound()) {
        <span class="badge" [class]="store.connectionState()" role="status">{{
          connectionLabel()
        }}</span>
      }
    </header>

    <!-- Recycled rows would be read out again, so only the review's phase is announced. -->
    <p class="visually-hidden" aria-live="polite">
      {{ store.phase() ? 'Review ' + store.phase() : '' }}
    </p>

    @if (notFound()) {
      <p class="error" role="alert">There is no review with this id.</p>
    } @else {
      <p class="totals">
        {{ rows().length }} events · {{ store.totals().calls }} model calls ·
        {{ store.totals().tokens | number }} tokens · USD
        {{ store.totals().costUsd | number: '1.4-4' }}
        @if (store.phase(); as phase) {
          · review <strong class="phase">{{ phase }}</strong>
        }
      </p>
      <div class="row columns" aria-hidden="true">
        <span>Time</span><span>Agent</span><span>Step</span><span class="tool">Model or tool</span>
        <span class="num">Tokens</span><span class="num">Latency</span><span class="num">Cost</span>
      </div>
      <cdk-virtual-scroll-viewport
        itemSize="32"
        minBufferPx="320"
        maxBufferPx="640"
        role="log"
        aria-label="Review activity"
        aria-live="off"
        tabindex="0"
        (scroll)="onScroll()"
      >
        <div class="row" *cdkVirtualFor="let row of rows(); trackBy: seq" [class]="row.tone">
          <span>{{ row.at | date: 'HH:mm:ss' }}</span>
          <span>{{ row.agent }}</span>
          <span class="step" [attr.title]="row.step">{{ row.step }}</span>
          <span class="tool">{{ row.tool }}</span>
          <span class="num">{{ row.tokens === null ? '' : (row.tokens | number) }}</span>
          <span class="num">{{
            row.latencyMs === null ? '' : (row.latencyMs / 1000 | number: '1.1-1') + ' s'
          }}</span>
          <span class="num">{{ row.costUsd === null ? '' : (row.costUsd | number: '1.4-4') }}</span>
        </div>
      </cdk-virtual-scroll-viewport>
    }
  `,
  styles: `
    :host {
      display: grid;
      gap: 0.75rem;
    }
    h2,
    p {
      margin: 0;
    }
    .head {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 1rem;
    }
    .meta,
    .totals {
      color: #5b6475;
      font-size: 0.85rem;
    }
    .phase {
      color: #1c2333;
    }
    .badge {
      font-size: 0.8rem;
      padding: 0.2rem 0.6rem;
      border-radius: 999px;
      background: #e3e6ee;
    }
    .badge.live {
      background: #d7f0e3;
      color: #14573a;
    }
    .badge.reconnecting,
    .badge.offline {
      background: #fef3d6;
      color: #7a2e0e;
    }
    cdk-virtual-scroll-viewport {
      height: calc(100vh - 16rem);
      min-height: 12rem;
      background: #fff;
      border-radius: 8px;
    }
    .row {
      display: grid;
      grid-template-columns: 5rem 7rem minmax(0, 1fr) 11rem 4.5rem 4.5rem 4.5rem;
      gap: 0.5rem;
      align-items: center;
      height: 32px;
      box-sizing: border-box;
      padding: 0 0.75rem;
      border-bottom: 1px solid #eef0f5;
      font-size: 0.85rem;
      white-space: nowrap;
    }
    .row span {
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .columns {
      font-size: 0.75rem;
      font-weight: 600;
      color: #5b6475;
      text-transform: uppercase;
    }
    .num {
      text-align: right;
      font-variant-numeric: tabular-nums;
    }
    .row.ok .step {
      color: #14573a;
    }
    .row.warn .step {
      color: #93370d;
      font-weight: 600;
    }
    .row.error .step,
    .error {
      color: #b42318;
    }
    @media (max-width: 900px) {
      .row {
        grid-template-columns: 5rem 6rem minmax(0, 1fr) 4.5rem 4.5rem 4.5rem;
      }
      .tool {
        display: none;
      }
    }
  `,
})
export class ActivityStream {
  readonly id = input.required<string>();
  readonly store = inject(ReviewEventsStore);
  private readonly api = inject(Api);
  private readonly pendingTasks = inject(PendingTasks);
  private readonly viewport = viewChild(CdkVirtualScrollViewport);
  private following = true;

  readonly notFound = signal(false);
  readonly rows = computed<ActivityRow[]>(() => this.store.events().map(toRow));
  readonly connectionLabel = computed(() => CONNECTION_LABELS[this.store.connectionState()]);

  constructor() {
    effect(() => {
      const id = this.id();
      untracked(() => {
        this.following = true;
        this.notFound.set(false);
        this.store.open(id);
        this.pendingTasks.run(() => this.checkExists(id));
      });
    });
    afterRenderEffect(() => {
      const count = this.rows().length;
      if (count && this.following) this.viewport()?.scrollToIndex(count - 1);
    });
  }

  seq(_: number, row: ActivityRow): number {
    return row.seq;
  }

  onScroll(): void {
    const viewport = this.viewport();
    if (viewport) this.following = viewport.measureScrollOffset('bottom') < FOLLOW_PX;
  }

  /** The event stream can't say why it failed, so ask once whether the review exists. */
  private async checkExists(id: string): Promise<void> {
    try {
      await this.api.invoke(getReview, { review_id: id });
    } catch (error) {
      const status = (error as { status?: number }).status;
      if (id === this.id() && (status === 404 || status === 422)) {
        this.notFound.set(true);
        this.store.close();
      }
    }
  }
}

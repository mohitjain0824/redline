import { DestroyRef, Injectable, computed, inject, signal } from '@angular/core';
import { ApiConfiguration, streamReviewEvents } from '../api';
import type { ReviewEvent } from '../api';
import { type ConnectionState, type SseConnection, SseService } from './sse.service';

export type ReviewPhase = 'queued' | 'running' | 'paused' | 'done' | 'failed' | 'cancelled';

const PHASES: Record<string, ReviewPhase> = {
  'review.queued': 'queued',
  'review.started': 'running',
  'review.paused': 'paused',
  'review.resumed': 'running',
  'review.done': 'done',
  'review.failed': 'failed',
  'review.cancelled': 'cancelled',
};
const FINAL: ReadonlySet<ReviewPhase> = new Set<ReviewPhase>(['done', 'failed', 'cancelled']);

/** The live events of one review, in `seq` order with no repeats. Provide one per view. */
@Injectable()
export class ReviewEventsStore {
  private readonly sse = inject(SseService);
  private readonly config = inject(ApiConfiguration);
  private connection: SseConnection | null = null;

  readonly events = signal<ReviewEvent[]>([]);
  readonly connectionState = signal<ConnectionState>('connecting');
  readonly lastSeq = computed(() => this.events().at(-1)?.seq ?? 0);
  readonly phase = computed<ReviewPhase | null>(() => {
    const events = this.events();
    for (let i = events.length - 1; i >= 0; i--) {
      const phase = PHASES[events[i].type];
      if (phase) return phase;
    }
    return null;
  });
  readonly totals = computed(() => {
    let calls = 0;
    let tokens = 0;
    let costUsd = 0;
    for (const { type, data } of this.events()) {
      if (type !== 'llm.call') continue;
      calls += 1;
      tokens += (data['prompt_tokens'] ?? 0) + (data['completion_tokens'] ?? 0);
      costUsd += data['cost_usd'] ?? 0;
    }
    return { calls, tokens, costUsd };
  });

  constructor() {
    inject(DestroyRef).onDestroy(() => this.close());
  }

  /** Call outside a reactive context: it reads the signals it writes. */
  open(reviewId: string): void {
    this.close();
    this.events.set([]);
    const path = streamReviewEvents.PATH.replace('{review_id}', encodeURIComponent(reviewId));
    this.connection = this.sse.connect({
      url: () => `${this.config.rootUrl}${path}?last_event_id=${this.lastSeq()}`,
      message: (data) => this.receive(data),
      state: (state) => this.connectionState.set(state),
    });
  }

  close(): void {
    this.connection?.close();
    this.connection = null;
  }

  private receive(data: string): void {
    const event = JSON.parse(data) as ReviewEvent;
    if (event.seq <= this.lastSeq()) return;
    this.events.update((events) => [...events, event]);
    // The server ends the stream here; closing first keeps that from looking like a drop.
    if (FINAL.has(PHASES[event.type])) this.close();
  }
}

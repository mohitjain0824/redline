import {
  DestroyRef,
  Injectable,
  PendingTasks,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { Api, decideRedline, getContract, getReview } from '../api';
import type { FindingOut, RedlineDecision, RedlineOut } from '../api';
import { ReviewEventsStore } from '../core/sse-review.store';
import type { ReviewView } from './review.model';

const LIVE: ReadonlySet<string> = new Set(['queued', 'running', 'awaiting_approval']);
const DECIDABLE: ReadonlySet<string> = new Set(['awaiting_approval', 'done']);
/** Findings a Manager decides; the Analyst decides the rest. Mirrors app/policy.py. */
export const APPROVAL_RISKS: ReadonlySet<string> = new Set(['critical', 'high', 'unassessed']);

interface Pending {
  decision: RedlineDecision;
  edited_text: string | null;
}

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([k]) => k !== key));
}

/**
 * One review and its contract, kept current from the event stream, with the Analyst's redline
 * decisions shown before the server has answered. Provide one per view, with ReviewEventsStore.
 */
@Injectable()
export class ReviewStore {
  private readonly api = inject(Api);
  private readonly live = inject(ReviewEventsStore);
  private readonly pendingTasks = inject(PendingTasks);
  private reviewId = '';
  private loading = false;
  private stale = false;

  /** What the server last said. */
  readonly data = signal<ReviewView | null>(null);
  readonly error = signal<string | null>(null);
  /** A message under a finding, such as a conflict with someone else's decision. */
  readonly notices = signal<Record<string, string>>({});
  private readonly pending = signal<Record<string, Pending>>({});

  /** The server's data with the decisions still on their way laid over it. */
  readonly view = computed<ReviewView | null>(() => {
    const data = this.data();
    const pending = this.pending();
    if (!data || !Object.keys(pending).length) return data;
    const findings = data.detail.findings.map((f) =>
      pending[f.id] && f.redline ? { ...f, redline: { ...f.redline, ...pending[f.id] } } : f,
    );
    return { ...data, detail: { ...data.detail, findings } };
  });

  constructor() {
    inject(DestroyRef).onDestroy(() => (this.reviewId = ''));
    effect(() => {
      // Token counts change nothing shown here; any other event may.
      const latest = this.live.events().filter((e) => e.type !== 'llm.call').length;
      if (latest) untracked(() => void this.refresh());
    });
  }

  open(reviewId: string): void {
    this.reviewId = reviewId;
    this.live.close();
    this.data.set(null);
    this.error.set(null);
    this.notices.set({});
    this.pending.set({});
    void this.refresh().then(() => {
      const status = this.data()?.detail.status;
      if (this.reviewId === reviewId && status && LIVE.has(status)) this.live.open(reviewId);
    });
  }

  /** Reload; calls made while one is running add up to a single further reload. */
  refresh(): Promise<void> {
    if (this.loading) {
      this.stale = true;
      return Promise.resolve();
    }
    this.loading = true;
    return new Promise((resolve) =>
      this.pendingTasks.run(async () => {
        try {
          do {
            this.stale = false;
            await this.load(this.reviewId);
          } while (this.stale);
        } finally {
          this.loading = false;
          resolve();
        }
      }),
    );
  }

  decidable(finding: FindingOut): boolean {
    const status = this.data()?.detail.status ?? '';
    return !!finding.redline && !APPROVAL_RISKS.has(finding.risk_level) && DECIDABLE.has(status);
  }

  busy(findingId: string): boolean {
    return findingId in this.pending();
  }

  async decide(findingId: string, decision: RedlineDecision, editedText: string | null = null) {
    const review = this.reviewId;
    const stored = this.data()?.detail.findings.find((f) => f.id === findingId);
    if (!stored?.redline || this.busy(findingId)) return;
    this.note(findingId, null);
    this.pending.update((p) => ({ ...p, [findingId]: { decision, edited_text: editedText } }));
    try {
      const finding = await this.api.invoke(decideRedline, {
        review_id: review,
        finding_id: findingId,
        body: {
          decision,
          edited_text: editedText,
          expected_decided_at: stored.redline.decided_at,
        },
      });
      this.replace(review, findingId, () => finding);
    } catch (error) {
      const { status, error: body } = error as {
        status?: number;
        error?: { detail?: string; redline?: RedlineOut };
      };
      const current = status === 409 ? body?.redline : undefined;
      if (current) this.replace(review, findingId, (f) => ({ ...f, redline: current }));
      this.note(findingId, body?.detail ?? 'Could not save the decision. Nothing was changed.');
    } finally {
      this.pending.update((p) => without(p, findingId));
    }
  }

  private note(findingId: string, message: string | null): void {
    this.notices.update((notices) =>
      message ? { ...notices, [findingId]: message } : without(notices, findingId),
    );
  }

  private replace(review: string, findingId: string, next: (f: FindingOut) => FindingOut): void {
    const data = this.data();
    if (!data || review !== this.reviewId) return;
    const findings = data.detail.findings.map((f) => (f.id === findingId ? next(f) : f));
    this.data.set({ ...data, detail: { ...data.detail, findings } });
  }

  private async load(reviewId: string): Promise<void> {
    if (!reviewId) return;
    try {
      const detail = await this.api.invoke(getReview, { review_id: reviewId });
      // The clauses do not change once they are there.
      const known = this.data()?.contract;
      const contract = known?.clauses.length
        ? known
        : await this.api.invoke(getContract, { contract_id: detail.contract_id });
      if (reviewId !== this.reviewId) return;
      this.data.set({ contract, detail });
      this.error.set(null);
    } catch (error) {
      if (reviewId !== this.reviewId) return;
      const { status } = error as { status?: number };
      this.error.set(
        status === 404 || status === 422
          ? 'There is no review with this id.'
          : 'Could not load the review. Is the API running?',
      );
    }
  }
}

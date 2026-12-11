import { DatePipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  InjectionToken,
  PendingTasks,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Api, listContracts } from '../api';
import type { ContractStatus, ContractSummary } from '../api';
import { ContractUpload } from './contract-upload';

/** How often the inbox refreshes while a contract is still being processed (SSE replaces this in M05). */
export const INBOX_POLL_MS = new InjectionToken<number>('INBOX_POLL_MS', { factory: () => 2000 });

const TERMINAL: ReadonlySet<ContractStatus> = new Set<ContractStatus>(['ready', 'failed']);

const STATUS_LABELS: Record<ContractStatus, string> = {
  uploaded: 'Uploaded',
  ingesting: 'Reading',
  extracting: 'Extracting',
  ready: 'Ready',
  failed: 'Failed',
};

@Component({
  selector: 'app-inbox-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ContractUpload, DatePipe],
  template: `
    <h2>Contract inbox</h2>
    <app-contract-upload (uploaded)="onUploaded($event)" />

    @if (loadError(); as message) {
      <p class="error" role="alert">{{ message }}</p>
    }

    @if (contracts().length) {
      <table>
        <caption class="visually-hidden">
          Uploaded contracts
        </caption>
        <thead>
          <tr>
            <th scope="col">Contract</th>
            <th scope="col">Type</th>
            <th scope="col">Status</th>
            <th scope="col">Uploaded</th>
          </tr>
        </thead>
        <tbody>
          @for (c of contracts(); track c.id) {
            <tr>
              <td>{{ c.filename }}</td>
              <td>{{ c.doc_type ?? '–' }}</td>
              <td>
                <span class="status" [class]="c.status" [attr.title]="c.error ?? null">{{
                  label(c.status)
                }}</span>
                @if (c.error) {
                  <div class="detail">{{ c.error }}</div>
                }
              </td>
              <td>{{ c.created_at | date: 'd MMM y, HH:mm' }}</td>
            </tr>
          }
        </tbody>
      </table>
    } @else if (loaded()) {
      <p class="placeholder">No contracts yet. Upload one to start.</p>
    }
    @if (processing()) {
      <p class="hint" role="status">
        Refreshing while {{ processing() }} contract(s) are processed…
      </p>
    }
  `,
  styles: `
    :host {
      display: grid;
      gap: 1rem;
      max-width: 960px;
    }
    h2 {
      margin: 0;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      background: #fff;
      border-radius: 8px;
      overflow: hidden;
    }
    th,
    td {
      text-align: left;
      padding: 0.6rem 0.8rem;
      border-bottom: 1px solid #e3e6ee;
      vertical-align: top;
    }
    th {
      font-size: 0.8rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: #5b6475;
    }
    .status {
      display: inline-block;
      font-size: 0.8rem;
      padding: 0.15rem 0.55rem;
      border-radius: 999px;
      background: #e3e6ee;
      color: #1c2333;
    }
    .status.ready {
      background: #d7f0e3;
      color: #14573a;
    }
    .status.failed {
      background: #fbdedc;
      color: #8c1d18;
    }
    .status.ingesting,
    .status.extracting {
      background: #dfe7fb;
      color: #1f3f99;
    }
    .detail {
      margin-top: 0.25rem;
      font-size: 0.8rem;
      color: #8c1d18;
    }
    .hint {
      font-size: 0.85rem;
      color: #5b6475;
      margin: 0;
    }
    .error {
      color: #b3261e;
    }
    .visually-hidden {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip: rect(0 0 0 0);
    }
  `,
})
export class InboxPage {
  private readonly api = inject(Api);
  private readonly pollMs = inject(INBOX_POLL_MS);
  private readonly pendingTasks = inject(PendingTasks);
  private timer: ReturnType<typeof setTimeout> | undefined;
  private destroyed = false;

  readonly contracts = signal<ContractSummary[]>([]);
  readonly loaded = signal(false);
  readonly loadError = signal<string | null>(null);
  readonly processing = computed(
    () => this.contracts().filter((c) => !TERMINAL.has(c.status)).length,
  );

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      this.destroyed = true;
      clearTimeout(this.timer);
    });
    this.refresh();
  }

  label(status: ContractStatus): string {
    return STATUS_LABELS[status];
  }

  onUploaded(created: ContractSummary): void {
    this.contracts.update((list) => [created, ...list.filter((c) => c.id !== created.id)]);
    this.refresh();
  }

  /** Loads the list; the request counts as pending work so the app is only stable once it lands. */
  refresh(): void {
    clearTimeout(this.timer);
    this.pendingTasks.run(() => this.load());
  }

  private async load(): Promise<void> {
    try {
      this.contracts.set(await this.api.invoke(listContracts));
      this.loadError.set(null);
    } catch {
      this.loadError.set('Could not load contracts. Is the API running?');
    } finally {
      this.loaded.set(true);
    }
    if (!this.destroyed && this.processing() > 0) {
      this.timer = setTimeout(() => this.refresh(), this.pollMs);
    }
  }
}

import {
  ChangeDetectionStrategy,
  Component,
  PendingTasks,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Api, getHealth } from '../api';

type Status = 'checking' | 'ok' | 'down';

const LABELS: Record<Status, string> = { checking: 'API checking', ok: 'API ok', down: 'API down' };

@Component({
  selector: 'app-api-status',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<span class="badge" [class]="status()" role="status">{{ label() }}</span>`,
  styles: `
    .badge {
      font-size: 0.8rem;
      padding: 0.2rem 0.6rem;
      border-radius: 999px;
      background: #3a4566;
    }
    .ok {
      background: #1f7a4d;
    }
    .down {
      background: #b3261e;
    }
  `,
})
export class ApiStatus {
  private readonly api = inject(Api);
  readonly status = signal<Status>('checking');
  readonly label = computed(() => LABELS[this.status()]);

  constructor() {
    void inject(PendingTasks).run(() => this.check());
  }

  async check(): Promise<void> {
    try {
      const health = await this.api.invoke(getHealth);
      this.status.set(health.status === 'ok' ? 'ok' : 'down');
    } catch {
      this.status.set('down');
    }
  }
}

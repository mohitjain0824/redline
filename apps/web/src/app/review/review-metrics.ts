import { DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import type { ReviewDetail } from '../api';

/** What one review cost: status, tokens, money, model calls and time, with a per-step table. */
@Component({
  selector: 'app-review-metrics',
  imports: [DecimalPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let d = detail();
    <p class="metrics" aria-label="Review metrics">
      <strong class="status">{{ status() }}</strong> ·
      <span class="tokens"
        >{{ d.prompt_tokens + d.completion_tokens | number }} tokens ({{
          d.prompt_tokens | number
        }}
        in, {{ d.completion_tokens | number }} out)</span
      >
      ·
      <span class="cost">
        @if (d.cost_usd !== null) {
          USD {{ d.cost_usd | number: '1.4-4' }}
        } @else {
          cost not known
        }
      </span>
      @if (calls()) {
        · <span class="calls">{{ calls() }} model calls</span>
      }
      @if (d.latency_ms; as ms) {
        ·
        <span class="latency" title="From the start to the first pause, or to the end"
          >{{ ms / 1000 | number: '1.0-0' }} s</span
        >
      }
    </p>
    @if (steps().length) {
      <details>
        <summary>Tokens and cost by step</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">Step</th>
              <th scope="col">Calls</th>
              <th scope="col">Tokens in</th>
              <th scope="col">Tokens out</th>
              <th scope="col">USD</th>
              <th scope="col">Model</th>
            </tr>
          </thead>
          <tbody>
            @for (s of steps(); track s.name) {
              <tr>
                <th scope="row">{{ s.name }}</th>
                <td>{{ s.calls }}</td>
                <td>{{ s.prompt_tokens | number }}</td>
                <td>{{ s.completion_tokens | number }}</td>
                <td>{{ s.cost_usd === null ? '–' : (s.cost_usd | number: '1.4-4') }}</td>
                <td>{{ s.models.join(', ') }}</td>
              </tr>
            }
          </tbody>
        </table>
      </details>
    }
  `,
  styles: `
    .metrics {
      margin: 0.2rem 0 0;
      color: #5b6475;
      font-size: 0.85rem;
    }
    .status {
      color: #1c2333;
    }
    details {
      font-size: 0.8rem;
      color: #5b6475;
    }
    summary {
      cursor: pointer;
    }
    table {
      border-collapse: collapse;
      margin-top: 0.3rem;
    }
    th,
    td {
      text-align: left;
      padding: 0.1rem 0.75rem 0.1rem 0;
      font-weight: normal;
    }
    thead th {
      font-weight: 600;
    }
  `,
})
export class ReviewMetrics {
  readonly detail = input.required<ReviewDetail>();
  readonly status = input.required<string>();

  readonly steps = computed(() =>
    Object.entries(this.detail().usage).map(([name, usage]) => ({ name, ...usage })),
  );
  readonly calls = computed(() => this.steps().reduce((sum, s) => sum + s.calls, 0));
}

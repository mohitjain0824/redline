import { ChangeDetectionStrategy, Component, inject, input, signal } from '@angular/core';
import { Api, exportReviewDocx } from '../api';
import type { Memo } from '../api';

/** The risk memo of a finished review, and the Word document with tracked changes. */
@Component({
  selector: 'app-memo-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <details open>
      <summary>Risk memo</summary>
      @if (memo(); as m) {
        <p class="headline">{{ m.headline }}</p>
        <p>{{ m.summary }}</p>
        @if (m.key_risks.length) {
          <table>
            <thead>
              <tr>
                <th scope="col">Clause</th>
                <th scope="col">Risk</th>
                <th scope="col">Issue</th>
                <th scope="col">Resolution</th>
              </tr>
            </thead>
            <tbody>
              @for (risk of m.key_risks; track risk.clause) {
                <tr>
                  <td>{{ risk.heading ?? 'Clause ' + risk.clause }}</td>
                  <td>{{ risk.risk_level }} {{ risk.rule_id }}</td>
                  <td>{{ risk.issue }}</td>
                  <td>{{ risk.resolution }}</td>
                </tr>
              }
            </tbody>
          </table>
        }
        <p><strong>Recommendation:</strong> {{ m.recommendation }}</p>
        @if (m.open_items.length) {
          <p><strong>Open items</strong></p>
          <ul>
            @for (item of m.open_items; track item) {
              <li>{{ item }}</li>
            }
          </ul>
        }
        <p class="note">
          Written when the review finished; later redline decisions are in the Word document.
        </p>
      } @else {
        <p>No memo was written for this review.</p>
      }
      <button type="button" [disabled]="downloading()" (click)="download()">Download DOCX</button>
      @if (error()) {
        <p class="error" role="alert">{{ error() }}</p>
      }
    </details>
  `,
  styles: `
    :host {
      display: block;
      background: #fff;
      border-radius: 8px;
      padding: 0.75rem 1rem;
      font-size: 0.9rem;
    }
    summary {
      cursor: pointer;
      font-weight: 600;
    }
    p {
      margin: 0.5rem 0;
    }
    .headline {
      font-weight: 600;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.85rem;
    }
    th,
    td {
      text-align: left;
      vertical-align: top;
      padding: 0.3rem 0.5rem;
      border-bottom: 1px solid #e3e6ee;
    }
    .note {
      color: #5b6475;
      font-size: 0.8rem;
    }
    .error {
      color: #b42318;
    }
    button {
      font: inherit;
      padding: 0.3rem 0.9rem;
      border: 0;
      border-radius: 4px;
      background: #1f2a44;
      color: #fff;
      cursor: pointer;
    }
  `,
})
export class MemoPanel {
  private readonly api = inject(Api);
  readonly reviewId = input.required<string>();
  readonly filename = input.required<string>();
  readonly memo = input<Memo | null | undefined>(null);
  protected readonly downloading = signal(false);
  protected readonly error = signal<string | null>(null);

  /** Through HttpClient, not a link, so the request carries who is asking. */
  protected async download(): Promise<void> {
    this.downloading.set(true);
    this.error.set(null);
    try {
      const blob = await this.api.invoke(exportReviewDocx, { review_id: this.reviewId() });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${this.filename().replace(/\.[^.]+$/, '')}-redlines.docx`;
      link.click();
      URL.revokeObjectURL(url);
    } catch {
      this.error.set('Could not download the document.');
    } finally {
      this.downloading.set(false);
    }
  }
}

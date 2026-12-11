import { ChangeDetectionStrategy, Component, inject, output, signal } from '@angular/core';
import { Api, uploadContract } from '../api';
import type { ContractSummary } from '../api';

const ACCEPTED = ['.pdf', '.docx'];
/** Document Intelligence F0 accepts files up to 4 MB; the API enforces the same limit. */
export const MAX_UPLOAD_BYTES = 4 * 1024 * 1024;

export function uploadProblem(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!ACCEPTED.some((ext) => name.endsWith(ext))) {
    return `${file.name}: upload a PDF or DOCX file.`;
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `${file.name}: files are limited to 4 MB.`;
  }
  return null;
}

@Component({
  selector: 'app-contract-upload',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div
      class="dropzone"
      [class.over]="dragOver()"
      (dragover)="onDragOver($event)"
      (dragleave)="dragOver.set(false)"
      (drop)="onDrop($event)"
    >
      <p>
        Drop a contract here, or
        <label class="pick">
          choose a file
          <input
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            (change)="onPick($event)"
            [disabled]="busy()"
          />
        </label>
      </p>
      <p class="hint">PDF or DOCX, up to 4 MB and 2 pages for PDFs.</p>
      @if (busy()) {
        <p class="busy" role="status">Uploading…</p>
      }
      @if (error(); as message) {
        <p class="error" role="alert">{{ message }}</p>
      }
    </div>
  `,
  styles: `
    .dropzone {
      border: 2px dashed #9aa3b8;
      border-radius: 10px;
      padding: 1.25rem;
      text-align: center;
      background: #fff;
      transition:
        border-color 0.15s,
        background 0.15s;
    }
    .dropzone.over {
      border-color: #2f5bd3;
      background: #eef2fd;
    }
    p {
      margin: 0.25rem 0;
    }
    .pick {
      color: #2f5bd3;
      text-decoration: underline;
      cursor: pointer;
    }
    .pick input {
      position: absolute;
      width: 1px;
      height: 1px;
      opacity: 0;
    }
    .pick:focus-within {
      outline: 2px solid #2f5bd3;
      outline-offset: 2px;
    }
    .hint {
      font-size: 0.85rem;
      color: #5b6475;
    }
    .error {
      color: #b3261e;
    }
  `,
})
export class ContractUpload {
  private readonly api = inject(Api);
  readonly uploaded = output<ContractSummary>();
  readonly dragOver = signal(false);
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.dragOver.set(true);
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.dragOver.set(false);
    const file = event.dataTransfer?.files?.[0];
    if (file) {
      void this.upload(file);
    }
  }

  onPick(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (file) {
      void this.upload(file);
    }
  }

  async upload(file: File): Promise<void> {
    const problem = uploadProblem(file);
    this.error.set(problem);
    if (problem || this.busy()) {
      return;
    }
    this.busy.set(true);
    try {
      const created = await this.api.invoke(uploadContract, { body: { file } });
      this.uploaded.emit(created);
    } catch (err: unknown) {
      const detail = (err as { error?: { detail?: unknown } })?.error?.detail;
      this.error.set(typeof detail === 'string' ? detail : `${file.name}: upload failed.`);
    } finally {
      this.busy.set(false);
    }
  }
}

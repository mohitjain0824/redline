import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { diffWordsWithSpace } from 'diff';

interface Part {
  value: string;
  added?: boolean;
  removed?: boolean;
}

/** One delete and one insert per change: whitespace alone between two changes joins them. */
export function mergeChanges(raw: Part[]): Part[] {
  const out: Part[] = [];
  let del = '';
  let ins = '';
  const flush = () => {
    if (del) out.push({ value: del, removed: true });
    if (ins) out.push({ value: ins, added: true });
    del = ins = '';
  };
  raw.forEach((p, i) => {
    const changed = p.added || p.removed;
    const joinsChanges =
      !changed &&
      !p.value.trim() &&
      i > 0 &&
      i < raw.length - 1 &&
      (raw[i - 1].added || raw[i - 1].removed) &&
      (raw[i + 1].added || raw[i + 1].removed);
    if (joinsChanges) {
      del += p.value;
      ins += p.value;
    } else if (p.removed) {
      del += p.value;
    } else if (p.added) {
      ins += p.value;
    } else {
      flush();
      out.push({ value: p.value });
    }
  });
  flush();
  return out;
}

/** Word-level inline diff: deletions struck through, insertions underlined. */
@Component({
  selector: 'app-redline-diff',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p class="diff" aria-label="Proposed change to the clause">
      @for (part of parts(); track $index) {
        @if (part.removed) {
          <del><span class="sr">deleted: </span>{{ part.value }}</del>
        } @else if (part.added) {
          <ins><span class="sr">inserted: </span>{{ part.value }}</ins>
        } @else {
          <span>{{ part.value }}</span>
        }
      }
    </p>
  `,
  styles: `
    .diff {
      margin: 0;
      font-size: 0.9rem;
      line-height: 1.5;
      white-space: pre-wrap;
    }
    del {
      background: #fde8e7;
      color: #912018;
      text-decoration: line-through;
    }
    ins {
      background: #e3f4ea;
      color: #14573a;
      text-decoration: underline;
    }
    .sr {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
    }
  `,
})
export class RedlineDiff {
  readonly original = input.required<string>();
  readonly proposed = input.required<string>();

  readonly parts = computed(() =>
    mergeChanges(diffWordsWithSpace(this.original(), this.proposed())),
  );
}

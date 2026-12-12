import type { ReviewEvent } from '../api';
import type { EventStream } from './sse.service';

/** Test double for EventSource: the test decides when it opens, sends and fails. */
export class FakeStream implements EventStream {
  onopen: EventSource['onopen'] = null;
  onmessage: EventSource['onmessage'] = null;
  onerror: EventSource['onerror'] = null;
  closed = false;

  constructor(readonly url: string) {}

  close(): void {
    this.closed = true;
  }

  open(): void {
    this.onopen?.call(this as unknown as EventSource, new Event('open'));
  }

  send(...events: ReviewEvent[]): void {
    for (const event of events) {
      if (this.closed) return;
      const message = new MessageEvent('message', { data: JSON.stringify(event) });
      this.onmessage?.call(this as unknown as EventSource, message);
    }
  }

  fail(): void {
    this.onerror?.call(this as unknown as EventSource, new Event('error'));
  }
}

export class FakeStreams {
  readonly all: FakeStream[] = [];

  readonly create = (url: string): FakeStream => {
    const stream = new FakeStream(url);
    this.all.push(stream);
    return stream;
  };

  get last(): FakeStream {
    return this.all[this.all.length - 1];
  }
}

export function event(seq: number, type: string, data: ReviewEvent['data'] = {}): ReviewEvent {
  return { seq, type, at: '2026-12-16T10:00:00Z', data };
}

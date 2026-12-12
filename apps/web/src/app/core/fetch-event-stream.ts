import { InjectionToken } from '@angular/core';
import type { EventStream } from './sse.service';

export const FETCH = new InjectionToken<typeof fetch>('FETCH', {
  factory: () => (input, init) => fetch(input, init),
});

/**
 * A Server-Sent Events reader on fetch, shaped like EventSource for SseService. EventSource cannot
 * send an Authorization header, so the review stream is read this way. Like EventSource, it reports
 * an error (and SseService reconnects) when the stream ends, drops or is refused.
 */
export class FetchEventStream implements EventStream {
  onopen: EventSource['onopen'] = null;
  onmessage: EventSource['onmessage'] = null;
  onerror: EventSource['onerror'] = null;
  private readonly abort = new AbortController();

  constructor(
    url: string,
    headers: Record<string, string>,
    fetchFn: typeof fetch,
    private readonly onStatus: (status: number) => void = () => undefined,
  ) {
    void this.read(url, headers, fetchFn);
  }

  close(): void {
    this.abort.abort();
  }

  private emit(handler: 'onopen' | 'onerror', event: Event): void {
    if (!this.abort.signal.aborted) this[handler]?.call(this as unknown as EventSource, event);
  }

  private async read(url: string, headers: Record<string, string>, fetchFn: typeof fetch) {
    try {
      const response = await fetchFn(url, {
        headers: { Accept: 'text/event-stream', ...headers },
        cache: 'no-store',
        signal: this.abort.signal,
      });
      if (!response.ok || response.status === 204 || !response.body) {
        this.onStatus(response.status);
        this.emit('onerror', new Event('error'));
        return;
      }
      this.emit('onopen', new Event('open'));
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done }).replace(/\r\n?/g, '\n');
        const blocks = buffer.split('\n\n');
        buffer = blocks.pop() ?? '';
        for (const block of blocks) this.dispatch(block);
        if (done) break;
      }
      this.emit('onerror', new Event('error')); // the server ended the stream
    } catch {
      this.emit('onerror', new Event('error'));
    }
  }

  private dispatch(block: string): void {
    const data = block
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).replace(/^ /, ''));
    if (!data.length || this.abort.signal.aborted) return;
    const message = new MessageEvent('message', { data: data.join('\n') });
    this.onmessage?.call(this as unknown as EventSource, message);
  }
}

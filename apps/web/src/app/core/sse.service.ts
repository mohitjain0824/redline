import { Injectable, InjectionToken, inject } from '@angular/core';

export type ConnectionState = 'connecting' | 'live' | 'reconnecting' | 'offline' | 'closed';

export type EventStream = Pick<EventSource, 'onopen' | 'onmessage' | 'onerror' | 'close'>;

export const EVENT_SOURCE = new InjectionToken<(url: string) => EventStream>('EVENT_SOURCE', {
  factory: () => (url: string) => new EventSource(url),
});

/** How long to wait before each reconnect attempt; the last one repeats. */
export const SSE_RETRY_MS = new InjectionToken<readonly number[]>('SSE_RETRY_MS', {
  factory: () => [1000, 2000, 5000, 10000],
});

export interface SseHandlers {
  /** Asked before every attempt, so a reconnect can say where to resume from. */
  url: () => string;
  message: (data: string) => void;
  state: (state: ConnectionState) => void;
}

export interface SseConnection {
  close(): void;
}

/**
 * Keeps one Server-Sent Events stream open. EventSource's own retry is not used: it resends the
 * header of its last message only, waits a fixed time, and gives up on an error status.
 */
@Injectable({ providedIn: 'root' })
export class SseService {
  private readonly create = inject(EVENT_SOURCE);
  private readonly delays = inject(SSE_RETRY_MS);

  connect(handlers: SseHandlers): SseConnection {
    let source: EventStream | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;

    const drop = () => {
      clearTimeout(timer);
      source?.close();
      source = null;
    };
    const open = () => {
      drop();
      const current = this.create(handlers.url());
      source = current;
      current.onopen = () => {
        attempt = 0;
        handlers.state('live');
      };
      current.onmessage = (message) => handlers.message(message.data);
      current.onerror = () => {
        if (source !== current) return;
        drop();
        handlers.state('reconnecting');
        timer = setTimeout(open, this.delays[Math.min(attempt++, this.delays.length - 1)]);
      };
    };
    const offline = () => {
      drop();
      handlers.state('offline');
    };
    // Reopen even if the old stream looks alive: after a network change it may be half open.
    const online = () => {
      attempt = 0;
      handlers.state('reconnecting');
      open();
    };
    window.addEventListener('offline', offline);
    window.addEventListener('online', online);

    handlers.state('connecting');
    open();

    return {
      close: () => {
        drop();
        window.removeEventListener('offline', offline);
        window.removeEventListener('online', online);
        handlers.state('closed');
      },
    };
  }
}

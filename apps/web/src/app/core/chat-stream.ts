import { Injectable, InjectionToken, inject } from '@angular/core';
import { ApiConfiguration, askReview } from '../api';
import type { ChatEvent, ChatRequest } from '../api';
import { DevUser } from './dev-user';

export const FETCH = new InjectionToken<typeof fetch>('FETCH', {
  factory: () => (input, init) => fetch(input, init),
});

/**
 * Reads the chat answer as it is produced. It is a POST, so neither EventSource nor HttpClient
 * (which hands over the body at the end) will do.
 */
@Injectable({ providedIn: 'root' })
export class ChatStream {
  private readonly fetch = inject(FETCH);
  private readonly config = inject(ApiConfiguration);
  private readonly user = inject(DevUser);

  async ask(
    reviewId: string,
    body: ChatRequest,
    onEvent: (event: ChatEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const path = askReview.PATH.replace('{review_id}', encodeURIComponent(reviewId));
    const response = await this.fetch(`${this.config.rootUrl}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...this.user.headers() },
      body: JSON.stringify(body),
      signal,
    });
    if (!response.ok || !response.body) throw new Error(`chat failed: ${response.status}`);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    for (;;) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() ?? '';
      for (const block of blocks) {
        if (block.startsWith('data: ')) onEvent(JSON.parse(block.slice(6)) as ChatEvent);
      }
      if (done) return;
    }
  }
}

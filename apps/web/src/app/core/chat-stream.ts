import { Injectable, inject } from '@angular/core';
import { ApiConfiguration, askReview } from '../api';
import type { ChatEvent, ChatRequest } from '../api';
import { Auth } from '../auth/auth.service';
import { FETCH } from './fetch-event-stream';

export { FETCH } from './fetch-event-stream';

/**
 * Reads the chat answer as it is produced. It is a POST, so neither EventSource nor HttpClient
 * (which hands over the body at the end) will do.
 */
@Injectable({ providedIn: 'root' })
export class ChatStream {
  private readonly fetch = inject(FETCH);
  private readonly config = inject(ApiConfiguration);
  private readonly auth = inject(Auth);

  async ask(
    reviewId: string,
    body: ChatRequest,
    onEvent: (event: ChatEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const path = askReview.PATH.replace('{review_id}', encodeURIComponent(reviewId));
    const response = await this.fetch(`${this.config.rootUrl}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...this.auth.headers() },
      body: JSON.stringify(body),
      signal,
    });
    if (response.status === 401) this.auth.signOut(true);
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

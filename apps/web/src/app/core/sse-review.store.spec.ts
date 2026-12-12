import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { provideApiConfiguration } from '../api';
import { FakeStreams, event } from './event-stream.fake';
import { ReviewEventsStore } from './sse-review.store';
import { EVENT_SOURCE, SSE_RETRY_MS } from './sse.service';

const URL = 'http://api.test/reviews/r1/events?last_event_id=';
const tick = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

describe('ReviewEventsStore', () => {
  let streams: FakeStreams;
  let store: ReviewEventsStore;

  beforeEach(() => {
    streams = new FakeStreams();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideApiConfiguration('http://api.test'),
        { provide: EVENT_SOURCE, useValue: streams.create },
        { provide: SSE_RETRY_MS, useValue: [5] },
        ReviewEventsStore,
      ],
    });
    store = TestBed.inject(ReviewEventsStore);
  });

  afterEach(() => store.close());

  it('collects events in order and says it is live', () => {
    store.open('r1');
    expect(streams.last.url).toBe(`${URL}0`);
    expect(store.connectionState()).toBe('connecting');
    streams.last.open();
    streams.last.send(event(1, 'review.queued'), event(2, 'review.started'));
    expect(store.connectionState()).toBe('live');
    expect(store.events().map((e) => e.seq)).toEqual([1, 2]);
    expect(store.phase()).toBe('running');
  });

  it('resumes after the last seq it saw, with no gap and no repeat', async () => {
    store.open('r1');
    streams.last.open();
    streams.last.send(event(1, 'review.queued'), event(2, 'review.started'));
    streams.last.fail();
    expect(store.connectionState()).toBe('reconnecting');

    await tick(20);
    expect(streams.all).toHaveLength(2);
    expect(streams.all[0].closed).toBe(true);
    expect(streams.last.url).toBe(`${URL}2`);
    streams.last.open();
    streams.last.send(event(2, 'review.started'), event(3, 'review.paused', { pending: ['a'] }));
    expect(store.events().map((e) => e.seq)).toEqual([1, 2, 3]);
    expect(store.phase()).toBe('paused');
  });

  it('closes on the final event and does not reconnect', async () => {
    store.open('r1');
    streams.last.send(event(1, 'review.done'));
    expect(streams.last.closed).toBe(true);
    expect(store.connectionState()).toBe('closed');
    await tick(20);
    expect(streams.all).toHaveLength(1);
  });

  it('waits while the browser is offline and resumes when it is back', () => {
    store.open('r1');
    streams.last.send(event(1, 'review.queued'));
    window.dispatchEvent(new Event('offline'));
    expect(store.connectionState()).toBe('offline');
    expect(streams.last.closed).toBe(true);

    window.dispatchEvent(new Event('online'));
    expect(streams.last.url).toBe(`${URL}1`);
    expect(streams.last.closed).toBe(false);
  });

  it('adds up the model calls', () => {
    store.open('r1');
    const call = { prompt_tokens: 100, completion_tokens: 20, cost_usd: 0.001 };
    streams.last.send(
      event(1, 'llm.call', call),
      event(2, 'llm.call', { ...call, cost_usd: null }),
    );
    expect(store.totals()).toEqual({ calls: 2, tokens: 240, costUsd: 0.001 });
  });

  it('starts empty for another review', () => {
    store.open('r1');
    streams.last.send(event(1, 'review.queued'));
    store.open('r2');
    expect(streams.all[0].closed).toBe(true);
    expect(store.events()).toEqual([]);
    expect(streams.last.url).toContain('/reviews/r2/events?last_event_id=0');
  });
});

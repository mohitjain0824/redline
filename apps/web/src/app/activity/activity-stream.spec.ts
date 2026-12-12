import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideApiConfiguration } from '../api';
import { FakeStreams, event } from '../core/event-stream.fake';
import { EVENT_SOURCE } from '../core/sse.service';
import { toRow } from './activity-row';
import { ActivityStream } from './activity-stream';

const tick = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

describe('toRow', () => {
  it('shows a model call with its agent, model, tokens, latency and cost', () => {
    const row = toRow(
      event(4, 'llm.call', {
        agent: 'compliance',
        step: 'compliance_v2',
        model: 'main-model',
        prompt_tokens: 900,
        completion_tokens: 100,
        latency_ms: 1500,
        cost_usd: 0.002,
      }),
    );
    expect(row).toMatchObject({
      seq: 4,
      agent: 'compliance',
      step: 'compliance_v2',
      tool: 'main-model',
      tokens: 1000,
      latencyMs: 1500,
      costUsd: 0.002,
    });
  });

  it('describes workflow events and flags the ones that need attention', () => {
    expect(toRow(event(1, 'review.paused', { pending: ['a', 'b'] }))).toMatchObject({
      step: 'paused: 2 items for a Manager',
      tone: 'warn',
    });
    expect(
      toRow(event(2, 'clause.assessed', { clause: 7, risk_level: 'high', rule_id: 'SLA-02' })),
    ).toMatchObject({ agent: 'compliance', step: 'clause 7: high (SLA-02)', tone: 'warn' });
    expect(
      toRow(event(3, 'approval.decided', { clause: 7, decision: 'edit', by: 'mo', remaining: 1 })),
    ).toMatchObject({ agent: 'mo', step: 'clause 7: edit, 1 item left' });
    expect(toRow(event(5, 'something.new')).step).toBe('something.new');
  });
});

describe('ActivityStream', () => {
  let streams: FakeStreams;
  let http: HttpTestingController;

  beforeEach(() => {
    streams = new FakeStreams();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        provideApiConfiguration('http://api.test'),
        { provide: EVENT_SOURCE, useValue: streams.create },
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  function render() {
    const fixture = TestBed.createComponent(ActivityStream);
    fixture.componentRef.setInput('id', 'r1');
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  it('lists events as they arrive and shows the connection state', async () => {
    const { fixture, el } = render();
    http.expectOne('http://api.test/reviews/r1').flush({});
    expect(el.querySelector('[role=status]')?.textContent?.trim()).toBe('Connecting');

    streams.last.open();
    streams.last.send(
      event(1, 'review.queued'),
      event(2, 'llm.call', { agent: 'compliance', step: 'compliance_v2', prompt_tokens: 1200 }),
    );
    fixture.detectChanges();
    await tick(20);
    fixture.detectChanges();

    expect(el.querySelector('[role=status]')?.textContent?.trim()).toBe('Live');
    const totals = el.querySelector('.totals')?.textContent?.replace(/\s+/g, ' ');
    expect(totals).toContain('2 events · 1 model calls · 1,200 tokens');
    expect(totals).toContain('review queued');
    expect(el.querySelector('[role=log]')?.textContent).toContain('review queued');
  });

  it('says when there is no such review and stops listening', async () => {
    const { fixture, el } = render();
    http
      .expectOne('http://api.test/reviews/r1')
      .flush({ detail: 'Review not found' }, { status: 404, statusText: 'Not Found' });
    await fixture.whenStable();
    expect(el.querySelector('[role=alert]')?.textContent).toContain('no review with this id');
    expect(streams.last.closed).toBe(true);
  });
});

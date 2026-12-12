import { TestBed } from '@angular/core/testing';
import type { ReviewDetail } from '../api';
import { REVIEW_FIXTURE } from './review.fixture';
import { ReviewMetrics } from './review-metrics';

function render(extra: Partial<ReviewDetail> = {}) {
  const fixture = TestBed.createComponent(ReviewMetrics);
  fixture.componentRef.setInput('detail', { ...REVIEW_FIXTURE.detail, ...extra });
  fixture.componentRef.setInput('status', 'done');
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  return { el, text: (sel: string) => el.querySelector(sel)?.textContent?.trim() };
}

describe('ReviewMetrics', () => {
  it('shows tokens, cost, calls and time, with one table row per step', () => {
    const { el, text } = render();
    const usage = Object.values(REVIEW_FIXTURE.detail.usage);
    expect(text('.status')).toBe('done');
    expect(text('.tokens')).toContain('14,300 tokens');
    expect(text('.tokens')).toContain('12,763');
    expect(text('.cost')).toBe('USD 0.0084');
    expect(text('.calls')).toBe(`${usage.reduce((n, u) => n + u.calls, 0)} model calls`);
    expect(text('.latency')).toBe('43 s');
    expect(el.querySelectorAll('tbody tr').length).toBe(usage.length);
  });

  it('leaves out what is not known', () => {
    const { el, text } = render({ cost_usd: null, latency_ms: null, usage: {} });
    expect(text('.cost')).toBe('cost not known');
    expect(el.querySelector('.latency')).toBeNull();
    expect(el.querySelector('.calls')).toBeNull();
    expect(el.querySelector('details')).toBeNull();
  });
});

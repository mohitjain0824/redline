import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideApiConfiguration } from '../api';
import type { Memo } from '../api';
import { MemoPanel } from './memo-panel';

const MEMO: Memo = {
  headline: 'Not ready to sign: one-month liability cap',
  highest_risk: 'high',
  summary: 'The cap is too low.',
  recommendation: 'Send the redline.',
  ready_to_sign: false,
  model: 'm',
  prompt_version: 'summary_v1',
  open_items: ['Clause 11: the high risk remains.'],
  key_risks: [
    {
      clause: 11,
      heading: '11. Limits on Liability',
      rule_id: 'LOL-01',
      rule_title: 'Cap',
      risk_level: 'high',
      issue: 'One month of fees.',
      resolution: 'Approved.',
    },
  ],
};

function render(memo: Memo | null) {
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(),
      provideHttpClientTesting(),
      provideApiConfiguration('http://api.test'),
    ],
  });
  const fixture = TestBed.createComponent(MemoPanel);
  fixture.componentRef.setInput('reviewId', 'r1');
  fixture.componentRef.setInput('filename', 'acme.pdf');
  fixture.componentRef.setInput('memo', memo);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  return { fixture, el, backend: TestBed.inject(HttpTestingController) };
}

async function settle(fixture: { detectChanges(): void }) {
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
}

describe('MemoPanel', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows the memo with its risks and open items', () => {
    const { el } = render(MEMO);
    expect(el.querySelector('.headline')?.textContent).toBe(MEMO.headline);
    expect(el.querySelector('tbody td')?.textContent).toBe('11. Limits on Liability');
    expect(el.querySelector('ul li')?.textContent).toBe(MEMO.open_items[0]);
  });

  it('downloads the Word document under the contract name', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x');
    URL.revokeObjectURL = vi.fn();
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      names.push(this.download);
    });
    const { fixture, el, backend } = render(null);

    el.querySelector('button')!.click();
    backend.expectOne('http://api.test/reviews/r1/export.docx').flush(new Blob(['docx']));
    await settle(fixture);

    expect(names).toEqual(['acme-redlines.docx']);
  });

  it('says so when the download fails', async () => {
    const { fixture, el, backend } = render(null);
    el.querySelector('button')!.click();
    backend.expectOne('http://api.test/reviews/r1/export.docx').error(new ProgressEvent('x'));
    await settle(fixture);
    expect(el.querySelector('[role="alert"]')?.textContent).toContain('Could not download');
  });
});

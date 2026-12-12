import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { provideApiConfiguration } from '../api';
import type { ContractStatus, ContractSummary } from '../api';
import { INBOX_POLL_MS, InboxPage } from './inbox.page';

const LIST = 'http://api.test/contracts';

function contract(
  id: string,
  status: ContractStatus,
  extra: Partial<ContractSummary> = {},
): ContractSummary {
  return {
    id,
    filename: `${id}.pdf`,
    doc_type: status === 'ready' ? 'MSA' : null,
    status,
    error: null,
    size_bytes: 10,
    uploaded_by: 'analyst',
    created_at: '2026-12-13T10:00:00Z',
    updated_at: '2026-12-13T10:00:00Z',
    ...extra,
  };
}

const tick = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

describe('InboxPage', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideApiConfiguration('http://api.test'),
        { provide: INBOX_POLL_MS, useValue: 5 },
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  async function render(first: ContractSummary[]) {
    const fixture = TestBed.createComponent(InboxPage);
    fixture.detectChanges();
    http.expectOne({ method: 'GET', url: LIST }).flush(first);
    await fixture.whenStable();
    return fixture;
  }

  it('lists contracts with type and status', async () => {
    const fixture = await render([
      contract('a', 'ready'),
      contract('b', 'failed', { error: 'contract-11.pdf: 3 pages; this tier reads at most 2' }),
    ]);
    const rows = Array.from(fixture.nativeElement.querySelectorAll('tbody tr')) as HTMLElement[];
    expect(rows.map((r) => r.querySelector('td')?.textContent)).toEqual(['a.pdf', 'b.pdf']);
    expect(rows[0].textContent).toContain('MSA');
    expect(rows[0].querySelector('.status')?.textContent).toBe('Ready');
    expect(rows[1].querySelector('.status')?.classList).toContain('failed');
    expect(rows[1].textContent).toContain('at most 2');
  });

  it('shows an empty state', async () => {
    const fixture = await render([]);
    expect(fixture.nativeElement.textContent).toContain('No contracts yet');
  });

  it('polls while a contract is processing and stops when all are done', async () => {
    const fixture = await render([contract('a', 'extracting')]);
    expect(fixture.nativeElement.querySelector('.status')?.textContent).toBe('Extracting');

    await tick(20);
    http.expectOne(LIST).flush([contract('a', 'ready')]);
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.status')?.textContent).toBe('Ready');

    await tick(20);
    http.expectNone(LIST);
  });

  it('does not poll when everything is finished', async () => {
    await render([contract('a', 'ready')]);
    await tick(20);
    http.expectNone(LIST);
  });

  it('adds an uploaded contract at the top and refreshes', async () => {
    const fixture = await render([contract('a', 'ready')]);
    fixture.componentInstance.onUploaded(contract('new', 'uploaded'));
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('tbody td')?.textContent).toBe('new.pdf');
    http.expectOne(LIST).flush([contract('new', 'ready'), contract('a', 'ready')]);
    await fixture.whenStable();
  });

  it('starts a review of a ready contract and opens its activity', async () => {
    const fixture = await render([contract('a', 'ready'), contract('b', 'failed')]);
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const buttons = fixture.nativeElement.querySelectorAll('tbody button');
    expect(buttons).toHaveLength(1);

    buttons[0].click();
    const request = http.expectOne({ method: 'POST', url: 'http://api.test/reviews' });
    expect(request.request.body).toEqual({ contract_id: 'a' });
    request.flush({ id: 'r1', contract_id: 'a', status: 'queued' });
    await fixture.whenStable();
    expect(navigate).toHaveBeenCalledWith(['/review', 'r1', 'activity']);
  });

  it('opens the review that is already running', async () => {
    const fixture = await render([contract('a', 'ready')]);
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const running = '0f8fad5b-d9cb-469f-a165-70867728950e';

    const done = fixture.componentInstance.startReview(contract('a', 'ready'));
    http
      .expectOne('http://api.test/reviews')
      .flush(
        { detail: `Review ${running} of this contract is not finished` },
        { status: 409, statusText: 'Conflict' },
      );
    await done;
    expect(navigate).toHaveBeenCalledWith(['/review', running, 'activity']);
  });

  it('says when the API cannot be reached', async () => {
    const fixture = TestBed.createComponent(InboxPage);
    fixture.detectChanges();
    http.expectOne(LIST).flush('down', { status: 502, statusText: 'Bad Gateway' });
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('[role=alert]')?.textContent).toContain(
      'Could not load',
    );
  });
});

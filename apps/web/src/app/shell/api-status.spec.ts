import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideApiConfiguration } from '../api';
import { ApiStatus } from './api-status';

describe('ApiStatus', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideApiConfiguration('http://api.test'),
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  async function render(respond: (req: ReturnType<HttpTestingController['expectOne']>) => void) {
    const fixture = TestBed.createComponent(ApiStatus);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('API checking');
    respond(http.expectOne({ method: 'GET', url: 'http://api.test/health' }));
    await fixture.whenStable();
    return fixture.nativeElement as HTMLElement;
  }

  it('shows "API ok" when /health answers ok', async () => {
    const el = await render((req) => req.flush({ status: 'ok' }));
    expect(el.textContent).toContain('API ok');
    expect(el.querySelector('.badge')?.classList).toContain('ok');
  });

  it('shows "API down" when the request fails', async () => {
    const el = await render((req) =>
      req.flush('boom', { status: 500, statusText: 'Server Error' }),
    );
    expect(el.textContent).toContain('API down');
  });
});

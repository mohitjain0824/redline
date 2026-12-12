import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { provideApiConfiguration } from '../api';
import { authInterceptor } from './auth.interceptor';
import { Auth } from './auth.service';
import { LoginPage } from './login.page';
import { signInAs } from './testing';

function setup() {
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(withInterceptors([authInterceptor])),
      provideHttpClientTesting(),
      provideApiConfiguration('http://api.test'),
      provideRouter([]),
    ],
  });
  return {
    auth: TestBed.inject(Auth),
    http: TestBed.inject(HttpClient),
    backend: TestBed.inject(HttpTestingController),
  };
}

const LOGIN = {
  access_token: 'tok',
  token_type: 'bearer',
  expires_at: new Date(Date.now() + 3_600_000).toISOString(),
  user: { name: 'priya', role: 'manager' },
};

describe('Auth', () => {
  beforeEach(() => sessionStorage.clear());

  it('signs in through the API and keeps the session for this tab', async () => {
    const { auth, backend } = setup();
    const done = auth.signIn('priya', 'pw');
    const request = backend.expectOne('http://api.test/auth/login');
    expect(request.request.body).toEqual({ username: 'priya', password: 'pw' });
    expect(request.request.headers.has('Authorization')).toBe(false);
    request.flush(LOGIN);
    await done;

    expect(auth.user()).toEqual({ name: 'priya', role: 'manager' });
    expect(auth.isManager()).toBe(true);
    expect(JSON.parse(sessionStorage.getItem('redline.session')!).token).toBe('tok');
    expect(JSON.stringify(localStorage)).not.toContain('tok');
  });

  it('sends the token to the API only', () => {
    const { http, backend } = setup();
    signInAs('analyst');
    http.get('http://api.test/contracts').subscribe();
    http.get('http://elsewhere.test/x').subscribe();

    expect(
      backend.expectOne('http://api.test/contracts').request.headers.get('Authorization'),
    ).toBe('Bearer test-analyst');
    expect(backend.expectOne('http://elsewhere.test/x').request.headers.has('Authorization')).toBe(
      false,
    );
  });

  it('ends the session on a 401 and asks to sign in again', async () => {
    const { auth, http, backend } = setup();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    signInAs('manager');
    http.get('http://api.test/approvals').subscribe({ error: () => undefined });
    backend.expectOne('http://api.test/approvals').flush('no', { status: 401, statusText: 'No' });

    expect(auth.signedIn()).toBe(false);
    expect(sessionStorage.getItem('redline.session')).toBeNull();
    expect(navigate).toHaveBeenCalledWith(['/login'], expect.objectContaining({}));
  });

  it('drops an expired session instead of sending it', () => {
    const { auth, http, backend } = setup();
    vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    auth.use({ token: 'old', name: 'arun', role: 'analyst', expiresAt: Date.now() + 60_000 });
    vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 120_000);
    http.get('http://api.test/contracts').subscribe();

    expect(
      backend.expectOne('http://api.test/contracts').request.headers.has('Authorization'),
    ).toBe(false);
    expect(auth.signedIn()).toBe(false);
    vi.restoreAllMocks();
  });
});

describe('LoginPage', () => {
  beforeEach(() => sessionStorage.clear());

  async function render() {
    const { backend, auth } = setup();
    const router = TestBed.inject(Router);
    const go = vi.spyOn(router, 'navigateByUrl').mockResolvedValue(true);
    const fixture = TestBed.createComponent(LoginPage);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const type = (value: string) => {
      const input = el.querySelector('input[type=password]') as HTMLInputElement;
      input.value = value;
      input.dispatchEvent(new Event('input'));
      fixture.detectChanges();
    };
    return { fixture, el, backend, auth, go, type };
  }

  it('signs in as the chosen user and goes where the user was headed', async () => {
    const { fixture, el, backend, auth, go, type } = await render();
    fixture.componentRef.setInput('next', '/review/r1');
    const select = el.querySelector('select') as HTMLSelectElement;
    select.value = 'priya';
    select.dispatchEvent(new Event('change'));
    type('pw');

    const done = fixture.componentInstance.submit();
    backend.expectOne('http://api.test/auth/login').flush(LOGIN);
    await done;

    expect(auth.isManager()).toBe(true);
    expect(go).toHaveBeenCalledWith('/review/r1');
    expect(fixture.componentInstance.password()).toBe('');
  });

  it('says why sign-in failed, and never follows an off-site next', async () => {
    const { fixture, el, backend, go, type } = await render();
    fixture.componentRef.setInput('next', '//evil.test');
    type('wrong');

    let done = fixture.componentInstance.submit();
    backend
      .expectOne('http://api.test/auth/login')
      .flush({ detail: 'x' }, { status: 401, statusText: 'No' });
    await done;
    fixture.detectChanges();
    expect(el.querySelector('[role=alert]')?.textContent).toContain('Wrong user or password');

    done = fixture.componentInstance.submit();
    backend.expectOne('http://api.test/auth/login').flush(LOGIN);
    await done;
    expect(go).toHaveBeenCalledWith('/inbox');
  });
});

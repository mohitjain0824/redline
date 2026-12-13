import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { App } from './app';
import { LoginPage } from './auth/login.page';
import { Auth } from './auth/auth.service';
import { signInAs } from './auth/testing';
import { routes } from './app.routes';
import { ApprovalsPage } from './pages/approvals.page';
import { InboxPage } from './inbox/inbox.page';
import { ReviewPage } from './review/review.page';

describe('App shell', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes, withComponentInputBinding()),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
  });

  beforeEach(() => sessionStorage.clear());

  it('renders the product name, the bank and the main navigation', async () => {
    signInAs('manager');
    const fixture = TestBed.createComponent(App);
    TestBed.inject(HttpTestingController).expectOne('/health').flush({ status: 'ok' });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[role=status]')?.textContent).toBe('API ok');
    expect(el.querySelector('h1')?.textContent).toBe('Redline');
    expect(el.querySelector('.org')?.textContent).toBe('Meridian Bank');
    const links = Array.from(el.querySelectorAll('nav a')).map((a) => a.getAttribute('href'));
    expect(links).toEqual(['/inbox', '/approvals']);
    expect(el.querySelector('app-signed-in-user')?.textContent).toContain('priya');
  });

  it('shows an Analyst no approval queue, and no navigation before sign-in', async () => {
    const fixture = TestBed.createComponent(App);
    TestBed.inject(HttpTestingController).expectOne('/health').flush({ status: 'ok' });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('nav a').length).toBe(0);

    signInAs('analyst');
    await fixture.whenStable();
    const links = Array.from(el.querySelectorAll('nav a')).map((a) => a.getAttribute('href'));
    expect(links).toEqual(['/inbox']);
  });

  it('lets a keyboard user skip the header', async () => {
    const fixture = TestBed.createComponent(App);
    TestBed.inject(HttpTestingController).expectOne('/health').flush({ status: 'ok' });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    document.body.appendChild(el);
    el.querySelector<HTMLAnchorElement>('a.skip')!.click();
    expect(document.activeElement).toBe(el.querySelector('main'));
    el.remove();
  });

  it('runs without zone.js', () => {
    expect((globalThis as { Zone?: unknown }).Zone).toBeUndefined();
  });
});

describe('routes', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes, withComponentInputBinding()),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    sessionStorage.clear();
    signInAs('manager');
  });

  it('redirects the root to the inbox', async () => {
    const harness = await RouterTestingHarness.create();
    expect(await harness.navigateByUrl('/', InboxPage)).toBeInstanceOf(InboxPage);
  });

  it('opens a review with its id bound as an input', async () => {
    const harness = await RouterTestingHarness.create();
    const page = await harness.navigateByUrl('/review/contract-01', ReviewPage);
    expect(page.id()).toBe('contract-01');
    TestBed.inject(HttpTestingController).expectOne('/reviews/contract-01');
    expect(harness.routeNativeElement?.textContent).toContain('Loading the review');
  });

  it('opens the approval queue and sends unknown paths to the inbox', async () => {
    const harness = await RouterTestingHarness.create();
    expect(await harness.navigateByUrl('/approvals', ApprovalsPage)).toBeInstanceOf(ApprovalsPage);
    expect(await harness.navigateByUrl('/nowhere', InboxPage)).toBeInstanceOf(InboxPage);
  });

  it('sends an Analyst away from the approval queue', async () => {
    signInAs('analyst');
    const harness = await RouterTestingHarness.create();
    expect(await harness.navigateByUrl('/approvals', InboxPage)).toBeInstanceOf(InboxPage);
  });

  it('sends a signed-out user to sign in, remembering where they were going', async () => {
    TestBed.inject(Auth).use(null);
    const harness = await RouterTestingHarness.create();
    const page = await harness.navigateByUrl('/review/r1', LoginPage);
    expect(page.next()).toBe('/review/r1');
  });
});

import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideApiConfiguration } from '../api';
import { DevUser, devUserInterceptor } from './dev-user';

describe('DevUser', () => {
  beforeEach(() => localStorage.clear());

  it('sends the chosen role to the API and nowhere else, and remembers it', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([devUserInterceptor])),
        provideHttpClientTesting(),
        provideApiConfiguration('http://api.test'),
      ],
    });
    const http = TestBed.inject(HttpClient);
    const backend = TestBed.inject(HttpTestingController);
    expect(TestBed.inject(DevUser).role()).toBe('analyst');

    TestBed.inject(DevUser).use('manager');
    http.get('http://api.test/approvals').subscribe();
    http.get('http://elsewhere.test/x').subscribe();

    const api = backend.expectOne('http://api.test/approvals').request.headers;
    expect([api.get('X-Dev-User'), api.get('X-Dev-Role')]).toEqual(['priya', 'manager']);
    expect(backend.expectOne('http://elsewhere.test/x').request.headers.has('X-Dev-Role')).toBe(
      false,
    );
    expect(localStorage.getItem('redline.role')).toBe('manager');
  });
});

import { HttpInterceptorFn } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { ApiConfiguration } from '../api';

export type Role = 'analyst' | 'manager';

/** Who the demo acts as, until Entra ID sign-in (M07). The API reads it only with dev auth on. */
export const DEV_USERS: Record<Role, { name: string; label: string }> = {
  analyst: { name: 'arun', label: 'Arun (Analyst)' },
  manager: { name: 'priya', label: 'Priya (Manager)' },
};

const KEY = 'redline.role';

@Injectable({ providedIn: 'root' })
export class DevUser {
  readonly role = signal<Role>(localStorage.getItem(KEY) === 'manager' ? 'manager' : 'analyst');

  use(role: Role): void {
    this.role.set(role);
    localStorage.setItem(KEY, role);
  }

  headers(): Record<string, string> {
    const role = this.role();
    return { 'X-Dev-User': DEV_USERS[role].name, 'X-Dev-Role': role };
  }
}

/** Sends the dev headers to the API only. */
export const devUserInterceptor: HttpInterceptorFn = (request, next) => {
  const user = inject(DevUser);
  const api = inject(ApiConfiguration).rootUrl;
  return next(
    request.url.startsWith(api) ? request.clone({ setHeaders: user.headers() }) : request,
  );
};

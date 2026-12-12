import { TestBed } from '@angular/core/testing';
import { Auth, type Role } from './auth.service';

/** Sign in without the API, for component tests. */
export function signInAs(role: Role): void {
  TestBed.inject(Auth).use({
    token: `test-${role}`,
    name: role === 'manager' ? 'priya' : 'arun',
    role,
    expiresAt: Date.now() + 3_600_000,
  });
}

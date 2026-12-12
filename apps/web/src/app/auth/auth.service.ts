import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Api, login } from '../api';
import type { LoginResult } from '../api';

export type Role = LoginResult['user']['role'];

export interface Session {
  token: string;
  name: string;
  role: Role;
  /** Epoch milliseconds. */
  expiresAt: number;
}

const KEY = 'redline.session';

/** The two seeded demo users (ADR-005); their passwords are not in the app. */
export const DEMO_USERS: readonly { name: string; label: string }[] = [
  { name: 'arun', label: 'Arun (Analyst)' },
  { name: 'priya', label: 'Priya (Manager)' },
];

function stored(): Session | null {
  try {
    const session = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Session | null;
    return session && session.expiresAt > Date.now() ? session : null;
  } catch {
    return null;
  }
}

/**
 * Who is signed in. The token lives in sessionStorage (this tab only) and is dropped when it expires.
 * The server checks every request; the role here only decides what the UI offers.
 */
@Injectable({ providedIn: 'root' })
export class Auth {
  private readonly api = inject(Api);
  private readonly router = inject(Router);
  private readonly session = signal<Session | null>(null);
  private timer: ReturnType<typeof setTimeout> | undefined;

  readonly user = computed(() => {
    const s = this.session();
    return s ? { name: s.name, role: s.role } : null;
  });
  readonly signedIn = computed(() => this.session() !== null);
  readonly isManager = computed(() => this.session()?.role === 'manager');

  constructor() {
    this.use(stored());
  }

  async signIn(username: string, password: string): Promise<void> {
    const result = await this.api.invoke(login, { body: { username, password } });
    this.use({
      token: result.access_token,
      name: result.user.name,
      role: result.user.role,
      expiresAt: Date.parse(result.expires_at),
    });
  }

  /** Forget the session; with `expired`, go to the sign-in page and come back here afterwards. */
  signOut(expired = false): void {
    const wasSignedIn = this.signedIn();
    this.use(null);
    if (expired && wasSignedIn) {
      void this.router.navigate(['/login'], { queryParams: { next: this.router.url, expired: 1 } });
    } else if (!expired) {
      void this.router.navigate(['/login']);
    }
  }

  token(): string | null {
    const s = this.session();
    if (s && s.expiresAt <= Date.now()) {
      this.signOut(true);
      return null;
    }
    return s?.token ?? null;
  }

  headers(): Record<string, string> {
    const token = this.token();
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  /** Set (or clear) the session; tests use it to sign in without the API. */
  use(session: Session | null): void {
    clearTimeout(this.timer);
    this.session.set(session);
    if (session) {
      sessionStorage.setItem(KEY, JSON.stringify(session));
      const left = Math.min(session.expiresAt - Date.now(), 2 ** 31 - 1);
      this.timer = setTimeout(() => this.signOut(true), Math.max(left, 0));
    } else {
      sessionStorage.removeItem(KEY);
    }
  }
}

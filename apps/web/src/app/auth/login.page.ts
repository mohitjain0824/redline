import { ChangeDetectionStrategy, Component, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { Auth, DEMO_USERS } from './auth.service';

/** Demo sign-in for the two seeded users (the M07 fallback for Entra ID, ADR-005). */
@Component({
  selector: 'app-login-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <form (submit)="submit($event)" aria-labelledby="login-title">
      <h2 id="login-title">Sign in</h2>
      @if (expired()) {
        <p class="hint" role="status">Your session ended. Sign in again.</p>
      }
      <label>
        User
        <select name="username" [value]="username()" (change)="username.set(value($event))">
          @for (user of users; track user.name) {
            <option [value]="user.name">{{ user.label }}</option>
          }
        </select>
      </label>
      <label>
        Password
        <input
          name="password"
          type="password"
          autocomplete="current-password"
          required
          [value]="password()"
          (input)="password.set(value($event))"
        />
      </label>
      @if (error(); as message) {
        <p class="error" role="alert">{{ message }}</p>
      }
      <button type="submit" [disabled]="busy() || !password()">
        {{ busy() ? 'Signing in…' : 'Sign in' }}
      </button>
      <p class="note">Demo users only. Passwords are set in the stack's environment.</p>
    </form>
  `,
  styles: `
    form {
      max-width: 22rem;
      margin: 3rem auto;
      display: grid;
      gap: 0.9rem;
      padding: 1.5rem;
      border: 1px solid #d0d7de;
      border-radius: 8px;
      background: #fff;
    }
    h2 {
      margin: 0;
    }
    label {
      display: grid;
      gap: 0.3rem;
      font-size: 0.9rem;
    }
    input,
    select,
    button {
      font: inherit;
      padding: 0.4rem 0.5rem;
    }
    .error {
      color: #b42318;
      margin: 0;
    }
    .hint,
    .note {
      margin: 0;
      font-size: 0.8rem;
      color: #57606a;
    }
  `,
})
export class LoginPage {
  private readonly auth = inject(Auth);
  private readonly router = inject(Router);

  /** Where to go afterwards (query parameter). */
  readonly next = input<string>();
  readonly expired = input<string>();

  protected readonly users = DEMO_USERS;
  readonly username = signal(DEMO_USERS[0].name);
  readonly password = signal('');
  readonly busy = signal(false);
  readonly error = signal<string | null>(null);

  protected value(event: Event): string {
    return (event.target as HTMLInputElement | HTMLSelectElement).value;
  }

  async submit(event?: Event): Promise<void> {
    event?.preventDefault();
    this.busy.set(true);
    this.error.set(null);
    try {
      await this.auth.signIn(this.username(), this.password());
      this.password.set('');
      const next = this.next();
      await this.router.navigateByUrl(
        next && next.startsWith('/') && !next.startsWith('//') ? next : '/inbox',
      );
    } catch (error) {
      const status = (error as { status?: number }).status;
      this.error.set(
        status === 401
          ? 'Wrong user or password.'
          : status === 429
            ? 'Too many failed attempts. Wait a few minutes.'
            : 'Could not sign in. Is the API running?',
      );
    } finally {
      this.busy.set(false);
    }
  }
}

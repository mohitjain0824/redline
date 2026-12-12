import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { Auth } from '../auth/auth.service';

const ROLE_LABELS = { analyst: 'Analyst', manager: 'Manager' } as const;

/** Who is signed in, and a way out. */
@Component({
  selector: 'app-signed-in-user',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (auth.user(); as user) {
      <span class="who">
        {{ user.name }} <span class="role">{{ roles[user.role] }}</span>
      </span>
      <button type="button" (click)="auth.signOut()">Sign out</button>
    }
  `,
  styles: `
    :host {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      font-size: 0.8rem;
    }
    .role {
      padding: 0.1rem 0.4rem;
      border-radius: 999px;
      background: #3a4566;
    }
    button {
      font: inherit;
      border: 0;
      border-radius: 4px;
      padding: 0.15rem 0.5rem;
      cursor: pointer;
    }
  `,
})
export class SignedInUser {
  protected readonly auth = inject(Auth);
  protected readonly roles = ROLE_LABELS;
}

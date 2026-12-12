import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { DEV_USERS, DevUser, type Role } from '../core/dev-user';

/** Demo sign-in: pick who you are. Replaced by Entra ID in M07. */
@Component({
  selector: 'app-user-switcher',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <label>
      Signed in as
      <select (change)="choose($event)">
        @for (role of roles; track role) {
          <option [value]="role" [selected]="role === user.role()">{{ users[role].label }}</option>
        }
      </select>
    </label>
  `,
  styles: `
    label {
      display: flex;
      align-items: center;
      gap: 0.4rem;
      font-size: 0.8rem;
    }
    select {
      font: inherit;
      border-radius: 4px;
      border: 0;
      padding: 0.15rem 0.3rem;
    }
  `,
})
export class UserSwitcher {
  protected readonly user = inject(DevUser);
  protected readonly users = DEV_USERS;
  protected readonly roles: Role[] = ['analyst', 'manager'];

  protected choose(event: Event): void {
    this.user.use((event.target as HTMLSelectElement).value as Role);
  }
}

import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { Auth } from './auth.service';

/** Signed-in users only; others go to the sign-in page and come back afterwards. */
export const authGuard: CanActivateFn = (_route, state) => {
  const auth = inject(Auth);
  return auth.token()
    ? true
    : inject(Router).createUrlTree(['/login'], { queryParams: { next: state.url } });
};

/** Managers only (the API refuses others anyway); an Analyst is sent to the inbox. */
export const managerGuard: CanActivateFn = () =>
  inject(Auth).isManager() ? true : inject(Router).createUrlTree(['/inbox']);

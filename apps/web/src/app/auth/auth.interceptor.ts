import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, throwError } from 'rxjs';
import { ApiConfiguration, login } from '../api';
import { Auth } from './auth.service';

/** Sends the bearer token to the API only; a 401 from the API ends the session. */
export const authInterceptor: HttpInterceptorFn = (request, next) => {
  const auth = inject(Auth);
  const api = inject(ApiConfiguration).rootUrl;
  if (!request.url.startsWith(api)) return next(request);
  const signingIn = request.url === `${api}${login.PATH}`;
  const headers = signingIn ? {} : auth.headers();
  return next(request.clone({ setHeaders: headers })).pipe(
    catchError((error: unknown) => {
      if (!signingIn && error instanceof HttpErrorResponse && error.status === 401) {
        auth.signOut(true);
      }
      return throwError(() => error);
    }),
  );
};

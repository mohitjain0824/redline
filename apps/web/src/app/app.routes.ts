import { Routes } from '@angular/router';
import { authGuard, managerGuard } from './auth/guards';
import { LoginPage } from './auth/login.page';

export const routes: Routes = [
  { path: 'login', component: LoginPage, title: 'Sign in | Redline' },
  {
    path: '',
    canActivateChild: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'inbox' },
      {
        path: 'inbox',
        loadComponent: () => import('./inbox/inbox.page').then((m) => m.InboxPage),
        title: 'Inbox | Redline',
      },
      {
        path: 'review/:id',
        loadComponent: () => import('./review/review.page').then((m) => m.ReviewPage),
        title: 'Review | Redline',
      },
      {
        path: 'review/:id/activity',
        loadComponent: () => import('./activity/activity-stream').then((m) => m.ActivityStream),
        title: 'Activity | Redline',
      },
      {
        path: 'approvals',
        loadComponent: () => import('./pages/approvals.page').then((m) => m.ApprovalsPage),
        canActivate: [managerGuard],
        title: 'Approvals | Redline',
      },
    ],
  },
  { path: '**', redirectTo: 'inbox' },
];

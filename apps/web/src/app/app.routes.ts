import { Routes } from '@angular/router';
import { ActivityStream } from './activity/activity-stream';
import { authGuard, managerGuard } from './auth/guards';
import { LoginPage } from './auth/login.page';
import { ApprovalsPage } from './pages/approvals.page';
import { InboxPage } from './inbox/inbox.page';
import { ReviewPage } from './review/review.page';

export const routes: Routes = [
  { path: 'login', component: LoginPage, title: 'Sign in | Redline' },
  {
    path: '',
    canActivateChild: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'inbox' },
      { path: 'inbox', component: InboxPage, title: 'Inbox | Redline' },
      { path: 'review/:id', component: ReviewPage, title: 'Review | Redline' },
      { path: 'review/:id/activity', component: ActivityStream, title: 'Activity | Redline' },
      {
        path: 'approvals',
        component: ApprovalsPage,
        canActivate: [managerGuard],
        title: 'Approvals | Redline',
      },
    ],
  },
  { path: '**', redirectTo: 'inbox' },
];

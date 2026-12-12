import { Routes } from '@angular/router';
import { ActivityStream } from './activity/activity-stream';
import { ApprovalsPage } from './pages/approvals.page';
import { InboxPage } from './inbox/inbox.page';
import { ReviewPage } from './review/review.page';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'inbox' },
  { path: 'inbox', component: InboxPage, title: 'Inbox | Redline' },
  { path: 'review/:id', component: ReviewPage, title: 'Review | Redline' },
  { path: 'review/:id/activity', component: ActivityStream, title: 'Activity | Redline' },
  { path: 'approvals', component: ApprovalsPage, title: 'Approvals | Redline' },
  { path: '**', redirectTo: 'inbox' },
];

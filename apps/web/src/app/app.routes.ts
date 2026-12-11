import { Routes } from '@angular/router';
import { ApprovalsPage } from './pages/approvals.page';
import { InboxPage } from './pages/inbox.page';
import { ReviewPage } from './pages/review.page';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'inbox' },
  { path: 'inbox', component: InboxPage, title: 'Inbox | Redline' },
  { path: 'review/:id', component: ReviewPage, title: 'Review | Redline' },
  { path: 'approvals', component: ApprovalsPage, title: 'Approvals | Redline' },
  { path: '**', redirectTo: 'inbox' },
];

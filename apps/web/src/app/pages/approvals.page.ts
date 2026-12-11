import { ChangeDetectionStrategy, Component } from '@angular/core';

@Component({
  selector: 'app-approvals-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>Approval queue</h2>
    <p class="placeholder">High and critical items awaiting a Manager will appear here (M05).</p>
  `,
})
export class ApprovalsPage {}

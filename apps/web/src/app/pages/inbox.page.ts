import { ChangeDetectionStrategy, Component } from '@angular/core';

@Component({
  selector: 'app-inbox-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>Contract inbox</h2>
    <p class="placeholder">Uploaded contracts will be listed here (M02).</p>
  `,
})
export class InboxPage {}

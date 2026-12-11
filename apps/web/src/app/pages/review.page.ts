import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'app-review-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>Review {{ id() }}</h2>
    <p class="placeholder">The split-screen review will appear here (M03).</p>
  `,
})
export class ReviewPage {
  readonly id = input.required<string>();
}

import { OverlayModule } from '@angular/cdk/overlay';
import { ChangeDetectionStrategy, Component, input, signal } from '@angular/core';
import type { RuleOut } from '../api';

/** A cited rule ID; when the rule text is known, a button that opens a popover with the rule. */
@Component({
  selector: 'app-rule-citation',
  imports: [OverlayModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @let r = rule();
    @if (r) {
      <button
        type="button"
        class="rule"
        cdkOverlayOrigin
        #origin="cdkOverlayOrigin"
        aria-haspopup="dialog"
        [attr.aria-expanded]="open()"
        (click)="open.set(!open())"
        (keydown.escape)="open.set(false)"
      >
        {{ r.rule_id }}
      </button>
      <ng-template
        cdkConnectedOverlay
        [cdkConnectedOverlayOrigin]="origin"
        [cdkConnectedOverlayOpen]="open()"
        (overlayOutsideClick)="onOutside($event, origin.elementRef.nativeElement)"
        (overlayKeydown)="onKey($event)"
        (detach)="open.set(false)"
      >
        <div class="popover" role="dialog" [attr.aria-label]="'Playbook rule ' + r.rule_id">
          <h4>
            <span class="id">{{ r.rule_id }}</span> {{ r.title }}
          </h4>
          <dl>
            <dt>Standard</dt>
            <dd>{{ r.standard_position }}</dd>
            <dt>Acceptable fallback</dt>
            <dd>{{ r.acceptable_fallback }}</dd>
            <dt>Unacceptable</dt>
            <dd>{{ r.unacceptable_position }}</dd>
          </dl>
          <p class="foot">Risk if breached: {{ r.risk_level }} · {{ r.source }}</p>
        </div>
      </ng-template>
    } @else {
      <span class="rule plain">{{ ruleId() ?? 'No rule' }}</span>
    }
  `,
  styles: `
    .rule {
      font: inherit;
      font-family: ui-monospace, monospace;
      font-weight: 600;
      color: #2f5bd3;
      background: none;
      border: 0;
      padding: 0.1rem 0.25rem;
      border-radius: 4px;
      text-decoration: underline dotted;
      cursor: pointer;
    }
    .rule.plain {
      color: inherit;
      text-decoration: none;
      cursor: default;
    }
    .rule:focus-visible {
      outline: 2px solid #2f5bd3;
    }
    .popover {
      max-width: 26rem;
      background: #fff;
      color: #1c2333;
      border-radius: 8px;
      padding: 0.75rem 1rem;
      box-shadow: 0 6px 24px rgb(16 24 40 / 25%);
      font-size: 0.85rem;
      line-height: 1.45;
    }
    h4 {
      margin: 0 0 0.4rem;
    }
    .id {
      font-family: ui-monospace, monospace;
    }
    dl {
      margin: 0;
    }
    dt {
      font-weight: 600;
      margin-top: 0.4rem;
    }
    dd {
      margin: 0;
    }
    .foot {
      margin: 0.6rem 0 0;
      color: #5b6475;
    }
  `,
})
export class RuleCitation {
  readonly ruleId = input<string | null>(null);
  readonly rule = input<RuleOut | null>(null);
  protected readonly open = signal(false);

  protected onKey(event: KeyboardEvent): void {
    if (event.key === 'Escape') this.open.set(false);
  }

  /** A click on the button itself toggles; only clicks elsewhere close. */
  protected onOutside(event: MouseEvent, origin: HTMLElement): void {
    if (!origin.contains(event.target as Node)) this.open.set(false);
  }
}

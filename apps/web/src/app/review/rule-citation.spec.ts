import { TestBed } from '@angular/core/testing';
import type { RuleOut } from '../api';
import { RuleCitation } from './rule-citation';

const RULE: RuleOut = {
  rule_id: 'LOL-01',
  title: "Vendor liability cap of at least 12 months' fees",
  risk_level: 'high',
  standard_position: 'Capped at no less than twelve months of fees.',
  acceptable_fallback: 'No less than six months of fees.',
  unacceptable_position: 'Below six months of fees.',
  source: 'Vendor Contract Playbook',
};

function render(rule: RuleOut | null, ruleId: string | null = 'LOL-01') {
  const fixture = TestBed.createComponent(RuleCitation);
  fixture.componentRef.setInput('ruleId', ruleId);
  fixture.componentRef.setInput('rule', rule);
  fixture.detectChanges();
  return fixture;
}

const popover = () => document.querySelector('.cdk-overlay-container [role="dialog"]');

describe('RuleCitation', () => {
  afterEach(() => {
    document.querySelector('.cdk-overlay-container')?.replaceChildren();
  });

  it('opens a popover with the rule text on click and closes on a second click', () => {
    const fixture = render(RULE);
    const button = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    expect(button.textContent?.trim()).toBe('LOL-01');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(popover()).toBeNull();

    button.click();
    fixture.detectChanges();
    expect(button.getAttribute('aria-expanded')).toBe('true');
    const text = popover()?.textContent ?? '';
    expect(text).toContain("Vendor liability cap of at least 12 months' fees");
    expect(text).toContain('Capped at no less than twelve months of fees.');
    expect(text).toContain('No less than six months of fees.');
    expect(text).toContain('Below six months of fees.');
    expect(popover()?.getAttribute('aria-label')).toBe('Playbook rule LOL-01');

    button.click();
    fixture.detectChanges();
    expect(popover()).toBeNull();
  });

  it('closes on Escape', () => {
    const fixture = render(RULE);
    const button = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    button.click();
    fixture.detectChanges();
    expect(popover()).not.toBeNull();

    button.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(popover()).toBeNull();
    expect(button.getAttribute('aria-expanded')).toBe('false');
  });

  it('shows plain text when the rule text is not available, and "No rule" without an ID', () => {
    const noText = render(null);
    expect(noText.nativeElement.querySelector('button')).toBeNull();
    expect(noText.nativeElement.textContent.trim()).toBe('LOL-01');

    const none = render(null, null);
    expect(none.nativeElement.textContent.trim()).toBe('No rule');
  });
});

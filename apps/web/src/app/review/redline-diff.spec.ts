import { TestBed } from '@angular/core/testing';
import { RedlineDiff } from './redline-diff';

function render(original: string, proposed: string) {
  const fixture = TestBed.createComponent(RedlineDiff);
  fixture.componentRef.setInput('original', original);
  fixture.componentRef.setInput('proposed', proposed);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

const texts = (el: HTMLElement, tag: string) =>
  Array.from(el.querySelectorAll(tag), (n) =>
    n.textContent?.replace(/^(deleted|inserted): /, '').trim(),
  );

describe('RedlineDiff', () => {
  it('strikes deleted words and underlines inserted ones, keeping unchanged words', () => {
    const el = render(
      'liability is capped at one month of fees',
      'liability is capped at twelve months of fees',
    );
    expect(texts(el, 'del')).toEqual(['one month']);
    expect(texts(el, 'ins')).toEqual(['twelve months']);
    expect(el.textContent).toContain('liability is capped at');
    expect(el.textContent).toContain('of fees');
  });

  it('shows no markup for identical text', () => {
    const el = render('same text', 'same text');
    expect(el.querySelectorAll('del, ins').length).toBe(0);
    expect(el.textContent?.trim()).toBe('same text');
  });

  it('marks changes for screen readers', () => {
    const el = render('ten days', 'ninety days');
    expect(el.querySelector('del .sr')?.textContent).toBe('deleted: ');
    expect(el.querySelector('ins .sr')?.textContent).toBe('inserted: ');
  });

  it('recomputes when the proposed text changes (an analyst edit)', () => {
    const fixture = TestBed.createComponent(RedlineDiff);
    fixture.componentRef.setInput('original', 'a b c');
    fixture.componentRef.setInput('proposed', 'a x c');
    fixture.detectChanges();
    fixture.componentRef.setInput('proposed', 'a b c d');
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('del').length).toBe(0);
    expect(texts(el, 'ins')).toEqual(['d']);
  });
});

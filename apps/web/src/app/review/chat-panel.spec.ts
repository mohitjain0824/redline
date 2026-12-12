import { TestBed } from '@angular/core/testing';
import { provideApiConfiguration } from '../api';
import type { ChatEvent } from '../api';
import { signInAs } from '../auth/testing';
import { FETCH } from '../core/chat-stream';
import { ChatPanel } from './chat-panel';

/** A response that arrives in two pieces, split in the middle of an event. */
function sse(...events: ChatEvent[]): Response {
  const text = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');
  const bytes = new TextEncoder().encode(text);
  const half = Math.floor(bytes.length / 2);
  return new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(bytes.slice(0, half));
        controller.enqueue(bytes.slice(half));
        controller.close();
      },
    }),
  );
}

const ANSWER: ChatEvent = {
  type: 'answer',
  answer: {
    answer: 'Ninety days.',
    answerable: true,
    model: 'm',
    prompt_version: 'qa_v1',
    citations: [{ kind: 'clause', ref: '12', quote: 'ninety (90) days' }],
  },
};

function render(...responses: Response[]) {
  const sent: RequestInit[] = [];
  TestBed.configureTestingModule({
    providers: [
      provideApiConfiguration('http://api.test'),
      {
        provide: FETCH,
        useValue: (_url: string, init: RequestInit) => {
          sent.push(init);
          return Promise.resolve(responses.shift()!);
        },
      },
    ],
  });
  signInAs('analyst');
  const fixture = TestBed.createComponent(ChatPanel);
  fixture.componentRef.setInput('reviewId', 'r1');
  const clauses: number[] = [];
  fixture.componentInstance.clause.subscribe((n) => clauses.push(n));
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const ask = async (question: string) => {
    const input = el.querySelector('input')!;
    input.value = question;
    input.dispatchEvent(new Event('input'));
    await fixture.componentInstance.send();
    fixture.detectChanges();
  };
  return { el, ask, sent, clauses };
}

describe('ChatPanel', () => {
  it('shows the searches and the cited answer, and sends the history next time', async () => {
    const tool: ChatEvent = { type: 'tool', tool: { name: 'search_contract', query: 'notice' } };
    const { el, ask, sent, clauses } = render(sse(tool, ANSWER), sse(ANSWER));

    await ask('What is the termination notice period?');

    expect(el.querySelector('.step')?.textContent).toBe('Searched the contract: notice');
    expect(el.querySelector('.answer')?.textContent).toBe('Ninety days.');
    (el.querySelector('.cite') as HTMLButtonElement).click();
    expect(clauses).toEqual([12]);

    await ask('And for the vendor?');
    expect(JSON.parse(sent[1].body as string)).toEqual({
      question: 'And for the vendor?',
      history: [{ question: 'What is the termination notice period?', answer: 'Ninety days.' }],
    });
    expect((sent[1].headers as Record<string, string>)['Authorization']).toBe(
      'Bearer test-analyst',
    );
  });

  it('says so when the answer fails', async () => {
    const { el, ask } = render(
      sse({ type: 'error', error: 'The question could not be answered.' }),
      new Response('no', { status: 500 }),
    );

    await ask('one');
    await ask('two');

    const errors = Array.from(el.querySelectorAll('.error'), (e) => e.textContent);
    expect(errors).toEqual([
      'The question could not be answered.',
      'Could not reach the chat. Is the API running?',
    ]);
  });
});

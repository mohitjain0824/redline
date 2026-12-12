import { FetchEventStream } from './fetch-event-stream';

function streamOf(...chunks: string[]): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
}

function open(response: Response, onStatus?: (status: number) => void) {
  const calls: { url: string; init: RequestInit }[] = [];
  const log: string[] = [];
  const fetchFn = ((url: string, init: RequestInit) => {
    calls.push({ url, init });
    return Promise.resolve(response);
  }) as unknown as typeof fetch;
  const stream = new FetchEventStream(
    'http://api.test/reviews/r1/events?last_event_id=3',
    { Authorization: 'Bearer t' },
    fetchFn,
    onStatus,
  );
  stream.onopen = () => log.push('open');
  stream.onmessage = (m) => log.push(`message ${m.data}`);
  stream.onerror = () => log.push('error');
  const settled = () => new Promise((resolve) => setTimeout(resolve, 10));
  return { stream, calls, log, settled };
}

describe('FetchEventStream', () => {
  it('sends the token and reads events split across chunks', async () => {
    const { calls, log, settled } = open(
      streamOf(
        'retry: 2000\n\nid: 4\ndata: {"seq"',
        ':4}\n\n: keep-alive\n\nid: 5\r\ndata: {"seq":5}\r\n\r\n',
      ),
    );
    await settled();

    expect((calls[0].init.headers as Record<string, string>)['Authorization']).toBe('Bearer t');
    expect(calls[0].url).toContain('last_event_id=3');
    // Like EventSource, the end of the stream is an error, so SseService reconnects.
    expect(log).toEqual(['open', 'message {"seq":4}', 'message {"seq":5}', 'error']);
  });

  it('reports a refused or finished stream as an error, with its status', async () => {
    const statuses: number[] = [];
    const { log, settled } = open(new Response('no', { status: 401 }), (s) => statuses.push(s));
    await settled();

    expect(log).toEqual(['error']);
    expect(statuses).toEqual([401]);
  });

  it('is silent once closed', async () => {
    const { stream, log, settled } = open(streamOf('data: {"seq":1}\n\n'));
    stream.close();
    await settled();

    expect(log).toEqual([]);
  });
});

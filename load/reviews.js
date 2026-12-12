// make load (scripts/k6.py): 10 reviews at once through the API and worker.
//
// setup() signs in and uploads the dev contracts; then one virtual user per contract starts its review,
// reads the event log until the review ends and approves the paused items as the Manager.
//   first_event_ms   from POST /reviews until the review's first event can be read
//   review_seconds   from POST /reviews until the review is done, approvals included
//   errors           share of failed requests and failed reviews (threshold below 1%)
// Stock k6 cannot read a stream as it arrives, so events are polled; scripts/load.py times the
// real SSE stream and checks reconnects.
import http from 'k6/http';
import { sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const API = __ENV.API;
const FILES = __ENV.FILES.split(',');
const TIMEOUT_SECONDS = 45 * 60;
const TYPES = {
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
};
const ENDED = ['review.done', 'review.failed', 'review.cancelled'];

// Binary files can only be opened while the script loads.
const CONTENTS = FILES.map((name) => open(`/contracts/${name}`, 'b'));

const errors = new Rate('errors');
const reviewsDone = new Counter('reviews_done');
const firstEvent = new Trend('first_event_ms', true);
const reviewSeconds = new Trend('review_seconds');

export const options = {
  scenarios: {
    reviews: {
      executor: 'per-vu-iterations',
      vus: FILES.length,
      iterations: 1,
      maxDuration: '45m',
    },
  },
  setupTimeout: '20m',
  summaryTrendStats: ['min', 'med', 'p(95)', 'max'],
  thresholds: {
    errors: ['rate<0.01'],
    first_event_ms: ['p(50)<2000'],
    reviews_done: [`count>=${FILES.length}`],
  },
};

function check(response) {
  const failed = response.status === 0 || response.status >= 400;
  errors.add(failed);
  if (failed) {
    const what = `${response.request.method} ${response.request.url}`;
    throw new Error(`${what}: ${response.status} ${String(response.body).slice(0, 200)}`);
  }
  return response.json();
}

const bearer = (token) => ({ headers: { Authorization: `Bearer ${token}` } });
const json = (token) => ({
  headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
});

function signIn(username, password) {
  const body = JSON.stringify({ username, password });
  const headers = { 'Content-Type': 'application/json' };
  return check(http.post(`${API}/auth/login`, body, { headers })).access_token;
}

export function setup() {
  const analyst = signIn('arun', __ENV.DEMO_ANALYST_PASSWORD || 'analyst-local-only');
  const manager = signIn('priya', __ENV.DEMO_MANAGER_PASSWORD || 'manager-local-only');
  const contracts = FILES.map((name, i) => {
    const file = http.file(CONTENTS[i], name, TYPES[name.split('.').pop()]);
    return check(http.post(`${API}/contracts`, { file }, bearer(analyst))).id;
  });
  const deadline = Date.now() + 15 * 60 * 1000;
  contracts.forEach((id, i) => {
    let contract = check(http.get(`${API}/contracts/${id}`, bearer(analyst)));
    while (contract.status !== 'ready') {
      if (contract.status === 'failed' || Date.now() > deadline) {
        errors.add(true);
        throw new Error(`${FILES[i]} was not processed (${contract.status}): is the worker up?`);
      }
      sleep(2);
      contract = check(http.get(`${API}/contracts/${id}`, bearer(analyst)));
    }
  });
  return { analyst, manager, contracts };
}

function approve(reviewId, data) {
  const review = check(http.get(`${API}/reviews/${reviewId}`, bearer(data.analyst)));
  for (const finding of review.pending_approvals) {
    const url = `${API}/reviews/${reviewId}/findings/${finding}/approval`;
    const body = JSON.stringify({ decision: 'approve' });
    check(http.post(url, body, { ...json(data.manager), tags: { name: 'approval' } }));
  }
}

export default function (data) {
  const name = FILES[__VU - 1];
  const contract = data.contracts[__VU - 1];
  const started = Date.now();
  let ended = null;
  try {
    const body = JSON.stringify({ contract_id: contract });
    const reviewId = check(http.post(`${API}/reviews`, body, json(data.analyst))).id;
    let seen = 0;
    while (!ended && Date.now() - started < TIMEOUT_SECONDS * 1000) {
      const url = `${API}/reviews/${reviewId}/events/log?after=${seen}`;
      const events = check(http.get(url, { ...bearer(data.analyst), tags: { name: 'events' } }));
      if (seen === 0 && events.length) firstEvent.add(Date.now() - started);
      for (const event of events) {
        seen = event.seq;
        if (event.type === 'review.paused') approve(reviewId, data);
        if (ENDED.includes(event.type)) ended = event.type;
      }
      if (!ended) sleep(seen === 0 ? 0.1 : 1);
    }
  } catch (error) {
    console.error(`${name}: ${error.message}`);
  }
  const done = ended === 'review.done';
  errors.add(!done);
  const seconds = (Date.now() - started) / 1000;
  if (done) {
    reviewsDone.add(1);
    reviewSeconds.add(seconds);
  }
  console.log(`${name}: ${ended || 'not finished'} after ${seconds.toFixed(0)} s`);
}

export function handleSummary(data) {
  const value = (metric, stat) => (data.metrics[metric] ? data.metrics[metric].values[stat] : NaN);
  const lines = [
    `reviews done       ${value('reviews_done', 'count') || 0} of ${FILES.length}`,
    `error rate         ${(value('errors', 'rate') * 100).toFixed(2)}% (limit 1%)`,
    `review time        p50 ${value('review_seconds', 'med')} s, p95 ${value('review_seconds', 'p(95)')} s`,
    `first event        p50 ${value('first_event_ms', 'med')} ms, max ${value('first_event_ms', 'max')} ms`,
  ];
  return {
    stdout: `\n${lines.join('\n')}\n`,
    '/results/summary.json': JSON.stringify(data, null, 2),
  };
}

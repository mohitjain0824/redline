import type { ReviewEvent } from '../api';

export interface ActivityRow {
  seq: number;
  at: string;
  agent: string;
  step: string;
  tool: string | null;
  tokens: number | null;
  latencyMs: number | null;
  costUsd: number | null;
  tone: 'info' | 'ok' | 'warn' | 'error';
}

type Text = Pick<ActivityRow, 'agent' | 'step'> & Partial<ActivityRow>;

const items = (n: number) => `${n} ${n === 1 ? 'item' : 'items'}`;

function describe(type: string, data: ReviewEvent['data']): Text {
  switch (type) {
    case 'llm.call':
      return {
        agent: data['agent'],
        step: data['step'],
        tool: data['model'],
        tokens: (data['prompt_tokens'] ?? 0) + (data['completion_tokens'] ?? 0),
        latencyMs: data['latency_ms'] ?? null,
        costUsd: data['cost_usd'] ?? null,
      };
    case 'step.started':
      return { agent: 'workflow', step: `${data['step']} started` };
    case 'step.finished':
      return { agent: 'workflow', step: `${data['step']} finished` };
    case 'security.warning':
      return {
        agent: 'guardrails',
        step: `security warning: ${data['injection']} injected, ${data['hidden_text']} hidden`,
        tone: 'warn',
      };
    case 'clause.assessed':
      return {
        agent: 'compliance',
        step: `clause ${data['clause']}: ${data['risk_level']}${data['rule_id'] ? ` (${data['rule_id']})` : ''}`,
        tone: ['high', 'critical', 'unassessed'].includes(data['risk_level']) ? 'warn' : 'info',
      };
    case 'redline.drafted':
      return { agent: 'redline', step: `clause ${data['clause']} drafted, round ${data['round']}` };
    case 'redline.verified':
      return {
        agent: 'verifier',
        step: `clause ${data['clause']} ${data['passed'] ? 'passed' : 'failed'}, round ${data['round']}`,
        tone: data['passed'] ? 'ok' : 'warn',
      };
    case 'review.queued':
      return { agent: 'workflow', step: 'review queued' };
    case 'review.started':
      return { agent: 'workflow', step: 'review started' };
    case 'review.paused':
      return {
        agent: 'workflow',
        step: `paused: ${items(data['pending']?.length ?? 0)} for a Manager`,
        tone: 'warn',
      };
    case 'approval.decided':
      return {
        agent: data['by'],
        step: `clause ${data['clause']}: ${data['decision']}, ${items(data['remaining'])} left`,
        tone: 'ok',
      };
    case 'redline.decided':
      return { agent: 'analyst', step: `Clause ${data['clause']}: redline ${data['decision']}` };
    case 'review.resumed':
      return { agent: 'workflow', step: 'review resumed' };
    case 'summary.done':
      return { agent: 'summary', step: 'memo written' };
    case 'review.done':
      return { agent: 'workflow', step: 'review done', tone: 'ok' };
    case 'review.failed':
      return { agent: 'workflow', step: `review failed: ${data['error']}`, tone: 'error' };
    case 'review.cancelled':
      return { agent: 'workflow', step: `cancelled by ${data['by']}`, tone: 'error' };
    default:
      return { agent: 'workflow', step: type };
  }
}

export function toRow(event: ReviewEvent): ActivityRow {
  return {
    seq: event.seq,
    at: event.at,
    tool: null,
    tokens: null,
    latencyMs: null,
    costUsd: null,
    tone: 'info',
    ...describe(event.type, event.data),
  };
}

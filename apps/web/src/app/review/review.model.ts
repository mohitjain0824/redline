import type { ContractDetail, ReviewDetail } from '../api';

/**
 * What the review page shows: the contract with its clauses and the review with its findings, both
 * generated API types. M06 loads them from GET /contracts/{id} and GET /reviews/{id}; until then the
 * page uses a fixture of the same shape.
 */
export interface ReviewView {
  contract: ContractDetail;
  detail: ReviewDetail;
}

export type RiskLevel = 'critical' | 'high' | 'medium' | 'low' | 'unassessed';

export const RISK_ORDER: readonly RiskLevel[] = ['critical', 'high', 'medium', 'low', 'unassessed'];

export const RISK_LABELS: Record<RiskLevel, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  unassessed: 'Not assessed',
};

/** The API sends the risk level as a plain string; anything unknown is shown as not assessed. */
export function riskLevel(value: string): RiskLevel {
  return (RISK_ORDER as readonly string[]).includes(value) ? (value as RiskLevel) : 'unassessed';
}

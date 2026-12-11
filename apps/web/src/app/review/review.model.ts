import type { ContractDetail } from '../api';

/**
 * UI view model of one review. The contract and its clauses use the generated API type; findings have
 * no API endpoint until M06 (GET /contracts/{id}/review), so they are a view model here, shaped like
 * the backend's `findings` table. M06 replaces FindingView with the generated type.
 */
export type RiskLevel = 'critical' | 'high' | 'medium' | 'low' | 'unassessed';

export const RISK_ORDER: readonly RiskLevel[] = ['critical', 'high', 'medium', 'low', 'unassessed'];

export const RISK_LABELS: Record<RiskLevel, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  unassessed: 'Not assessed',
};

export interface FindingView {
  clause_ordinal: number;
  clause_type: string | null;
  risk_level: RiskLevel;
  rule_id: string | null;
  rationale: string;
  retrieved_rule_ids: string[];
  citation_valid: boolean;
}

export interface ReviewView {
  contract: ContractDetail;
  findings: FindingView[];
  model: string;
  prompt_version: string;
  retrieval_mode: string;
}

"""Governance rules shared by the API and the workflow."""

# Findings a Manager must decide before a review can finish. An unassessed clause counts: its risk is
# unknown, so it fails closed (ADR-004).
APPROVAL_RISKS = frozenset({"critical", "high", "unassessed"})


def needs_approval(risk_level: str) -> bool:
    return risk_level in APPROVAL_RISKS

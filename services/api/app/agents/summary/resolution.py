"""What happens to a flagged clause, from the Manager's decision (used by the memo and the DOCX)."""

from app.db.models import ApprovalDecision, Finding, RedlineDecision


def decided_text(finding: Finding) -> str | None:
    """The replacement the decision settles on; None when the original clause stays or none exists."""
    approval = finding.approval
    if approval is not None:
        if approval.decision == ApprovalDecision.edit:
            return approval.edited_text
        if approval.decision == ApprovalDecision.reject:
            return None
    redline = finding.redline
    if redline is None:
        return None
    if approval is None and redline.decision == RedlineDecision.edited:
        return redline.edited_text
    if approval is None and redline.decision == RedlineDecision.rejected:
        return None
    return redline.proposed_text


def resolution(finding: Finding) -> str:
    approval = finding.approval
    drafted = bool(finding.redline and finding.redline.proposed_text)
    if approval is None:
        match finding.redline and finding.redline.decision:
            case RedlineDecision.accepted:
                return f"Redline accepted by {finding.redline.decided_by}."
            case RedlineDecision.edited:
                return f"Replaced with wording from {finding.redline.decided_by}."
            case RedlineDecision.rejected:
                return f"Redline rejected by {finding.redline.decided_by}: the vendor's clause stays."
        if not drafted:
            return "No redline drafted: the Analyst decides."
        return "Redline proposed: the Analyst accepts or edits it."
    by = approval.decided_by
    match approval.decision:
        case ApprovalDecision.edit:
            text = f"Replaced with wording from {by}."
        case ApprovalDecision.reject:
            text = f"Redline rejected by {by}: the vendor's clause stays."
        case _ if drafted:
            text = f"Approved by {by}: the redline replaces the clause."
        case _:
            text = f"Approved by {by}: no redline was drafted, so the clause stays."
    return f"{text} Comment: {approval.comment}" if approval.comment else text


def open_item(finding: Finding) -> str | None:
    """A reason this clause still needs attention, if there is one."""
    clause = f"Clause {finding.clause_ordinal}"
    approval = finding.approval
    if finding.risk_level == "unassessed":
        return f"{clause} could not be assessed automatically: read it."
    if approval is None:
        if finding.risk_level != "medium":
            return None
        match finding.redline and finding.redline.decision:
            case RedlineDecision.rejected:
                return f"{clause}: the medium risk remains, as the redline was rejected."
            case RedlineDecision.accepted | RedlineDecision.edited:
                return None
        return f"{clause}: the proposed redline awaits the Analyst."
    if approval.decision == ApprovalDecision.reject:
        return f"{clause}: the {finding.risk_level} risk remains, as the redline was rejected."
    if approval.decision == ApprovalDecision.approve:
        if finding.redline is None or not finding.redline.proposed_text:
            return f"{clause}: approved without a replacement, so the {finding.risk_level} risk remains."
        if not finding.redline.verified:
            return f"{clause}: the approved redline did not pass the automatic re-check."
    return None

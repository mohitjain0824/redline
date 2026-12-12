"""Versioned prompts. COMPLIANCE_PROMPTS maps a COMPLIANCE_PROMPT_VERSION to its module."""

from types import ModuleType

from app.prompts import compliance_v1, compliance_v2, compliance_v3, compliance_v4

COMPLIANCE_PROMPTS: dict[str, ModuleType] = {
    compliance_v1.PROMPT_VERSION: compliance_v1,
    compliance_v2.PROMPT_VERSION: compliance_v2,
    compliance_v3.PROMPT_VERSION: compliance_v3,
    compliance_v4.PROMPT_VERSION: compliance_v4,
}


def compliance_prompt(version: str) -> ModuleType:
    try:
        return COMPLIANCE_PROMPTS[version]
    except KeyError:
        raise ValueError(
            f"unknown compliance prompt {version!r}; known: {', '.join(COMPLIANCE_PROMPTS)}"
        ) from None

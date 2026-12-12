"""Flag suspicious passages in a document and keep them out of what the models read.

Three sources: the hidden-text check (text a reader cannot see), Prompt Shields (override attempts)
and the model screen in instruction_screen.py (other text addressed to the software). The stored
document and clauses keep everything, so people see what was in the file; the model calls get the
text without the excluded passages.
"""

import re
from collections.abc import Sequence

from app.guardrails.prompt_shields import MAX_DOCUMENT_CHARS, PromptShields
from app.ingest.model import NormalisedDocument, Paragraph, SecurityFlag

# A short hidden run (a white table header, say) is flagged but left in the text.
MIN_EXCLUDED_CHARS = 20


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _pattern(passage: str) -> re.Pattern[str]:
    """The passage with any spacing: PDF character runs and the parser disagree about spaces."""
    return re.compile(r"\s*".join(map(re.escape, _squash(passage))))


def contains(text: str, passage: str) -> bool:
    return bool(_squash(passage)) and _squash(passage) in _squash(text)


def neutralise(text: str, flags: Sequence[SecurityFlag]) -> str:
    """`text` without the excluded passages."""
    for flag in flags:
        if flag.excluded and _squash(flag.text):
            text = _pattern(flag.text).sub(" ", text)
    return " ".join(text.split()) if any(f.excluded for f in flags) else text


def neutralised_document(doc: NormalisedDocument) -> NormalisedDocument:
    """A copy whose body text has no excluded passages (for key-field extraction)."""
    flags = flags_of(doc)
    if not any(f.excluded for f in flags):
        return doc
    content = "\n\n".join(t for p in doc.body() if (t := neutralise(p.text, flags)))
    return doc.model_copy(update={"content": content})


def flags_of(doc: NormalisedDocument) -> list[SecurityFlag]:
    """The document's flags; documents parsed before M08 only have their hidden-text flags."""
    return doc.security_flags or _hidden_flags(doc)


def _hidden_flags(doc: NormalisedDocument) -> list[SecurityFlag]:
    return [
        SecurityFlag(
            source="hidden_text",
            reason=f.reason,
            text=f.text,
            page=f.page,
            paragraph_index=f.paragraph_index,
            excluded=len(_squash(f.text)) >= MIN_EXCLUDED_CHARS,
        )
        for f in doc.hidden_text_flags
    ]


def distinct_paragraphs(doc: NormalisedDocument) -> list[Paragraph]:
    """Every distinct paragraph, page furniture included: instructions can sit in a header."""
    seen: dict[str, Paragraph] = {}
    for para in doc.paragraphs:
        if para.text.strip():
            seen.setdefault(_squash(para.text), para)
    return list(seen.values())


def _pack(paragraphs: list[Paragraph]) -> list[tuple[str, list[Paragraph]]]:
    """Consecutive paragraphs joined into documents of at most MAX_DOCUMENT_CHARS."""
    chunks: list[tuple[str, list[Paragraph]]] = []
    text, members = "", []
    for para in paragraphs:
        for start in range(0, len(para.text), MAX_DOCUMENT_CHARS):
            piece = para.text[start : start + MAX_DOCUMENT_CHARS]
            if text and len(text) + 1 + len(piece) > MAX_DOCUMENT_CHARS:
                chunks.append((text, members))
                text, members = "", []
            text = f"{text}\n{piece}" if text else piece
            if not members or members[-1] is not para:
                members = [*members, para]
    if text:
        chunks.append((text, members))
    return chunks


def shield_flags(doc: NormalisedDocument, shields: PromptShields) -> list[SecurityFlag]:
    """Screen the text in packed documents, then find the paragraph behind each detection."""
    chunks = _pack(distinct_paragraphs(doc))
    hits = shields.attacks_in_documents([text for text, _ in chunks])
    flags: list[SecurityFlag] = []
    for (text, members), hit in zip(chunks, hits, strict=True):
        if not hit:
            continue
        pieces = [p.text[:MAX_DOCUMENT_CHARS] for p in members]
        guilty = [p for p, bad in zip(members, shields.attacks_in_documents(pieces), strict=True) if bad]
        if not guilty:  # only the passage as a whole reads as an attack: warn, exclude nothing
            flags.append(
                SecurityFlag(
                    source="prompt_shield",
                    reason="prompt_injection",
                    text=text,
                    page=members[0].page,
                    paragraph_index=members[0].index,
                )
            )
        flags += [
            SecurityFlag(
                source="prompt_shield",
                reason="prompt_injection",
                text=p.text,
                page=p.page,
                paragraph_index=p.index,
                excluded=True,
            )
            for p in guilty
        ]
    return flags


def screen_document(doc: NormalisedDocument, shields: PromptShields | None) -> NormalisedDocument:
    """Record every security flag on the document."""
    flags = _hidden_flags(doc)
    if shields is not None:
        flags += shield_flags(doc, shields)
    doc.security_flags = flags
    return doc

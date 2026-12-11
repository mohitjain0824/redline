"""Word-level diff of a clause and its redline, for the API, the UI and (later) the DOCX export."""

import difflib
import re
from typing import Literal, TypedDict

Op = Literal["equal", "insert", "delete"]
# Words and the whitespace after them are separate tokens, so joining the ops gives back both texts.
TOKEN = re.compile(r"\s+|[^\s]+")


class DiffOp(TypedDict):
    op: Op
    text: str


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text)


def word_diff(original: str, proposed: str) -> list[DiffOp]:
    """Ops that turn `original` into `proposed`: equal and delete ops join to the original, equal and
    insert ops to the proposed text. A change is one delete then one insert; whitespace alone between
    two changes joins them ("one month" -> "twelve months", not word by word)."""
    a, b = tokens(original), tokens(proposed)
    raw: list[tuple[str, str, str]] = []  # (tag, original part, proposed part)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        raw.append((tag, "".join(a[i1:i2]), "".join(b[j1:j2])))

    ops: list[DiffOp] = []
    deleted: list[str] = []
    inserted: list[str] = []

    def flush() -> None:
        for op, parts in (("delete", deleted), ("insert", inserted)):
            if text := "".join(parts):
                ops.append({"op": op, "text": text})  # type: ignore[typeddict-item]
            parts.clear()

    for n, (tag, old, new) in enumerate(raw):
        between_changes = 0 < n < len(raw) - 1 and raw[n - 1][0] != "equal" and raw[n + 1][0] != "equal"
        if tag == "equal" and not (between_changes and not old.strip()):
            flush()
            if old:
                ops.append({"op": "equal", "text": old})
        else:
            deleted.append(old)
            inserted.append(new)
    flush()
    return ops


def side(ops: list[DiffOp], which: Literal["original", "proposed"]) -> str:
    skip = "insert" if which == "original" else "delete"
    return "".join(o["text"] for o in ops if o["op"] != skip)

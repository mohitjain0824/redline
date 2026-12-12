import pytest

from app.agents.redline.diff import side, word_diff


@pytest.mark.parametrize(
    ("original", "proposed"),
    [
        ("capped at one month's fees.", "capped at twelve (12) months' fees."),
        ("Thirty (30) days' notice.", "Ninety (90) days'  notice, in writing."),
        ("", "New clause text."),
        ("Old clause text.", ""),
        ("same text", "same text"),
        ("line one\nline two", "line one\nline 2\n"),
    ],
)
def test_ops_join_back_to_both_texts(original: str, proposed: str) -> None:
    ops = word_diff(original, proposed)
    assert side(ops, "original") == original
    assert side(ops, "proposed") == proposed


def test_word_level_ops_keep_unchanged_words() -> None:
    ops = word_diff(
        "liability is capped at one month of fees", "liability is capped at twelve months of fees"
    )
    assert ops == [
        {"op": "equal", "text": "liability is capped at "},
        {"op": "delete", "text": "one month"},
        {"op": "insert", "text": "twelve months"},
        {"op": "equal", "text": " of fees"},
    ]


def test_identical_texts_are_one_equal_op_and_empty_is_no_ops() -> None:
    assert word_diff("a b", "a b") == [{"op": "equal", "text": "a b"}]
    assert word_diff("", "") == []

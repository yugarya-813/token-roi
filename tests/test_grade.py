import pytest

from questions.grade import CANNOT_ANSWER, format_gold, grade, parse_gold


@pytest.mark.parametrize("answer,ok", [(100, True), (100.0, True), ("100", True), (101, False),
                                       (99, False), (100.4, False), (None, False), (True, False)])
def test_count_exact(answer, ok):
    assert grade(answer, 100, "count") is ok


@pytest.mark.parametrize("t", ["sum", "average"])
def test_sum_and_average_within_0_1_percent(t):
    assert grade(1000.9, 1000.0, t)
    assert grade(999.1, 1000.0, t)
    assert not grade(1001.1, 1000.0, t)
    assert not grade(998.9, 1000.0, t)
    assert grade(-1000.5, -1000.0, t)
    assert not grade("abc", 1000.0, t)
    assert not grade(float("nan"), 1000.0, t)


def test_zero_gold_needs_exact_zero():
    assert grade(0, 0.0, "sum")
    assert not grade(0.01, 0.0, "sum")


def test_list_order_and_normalization():
    assert grade(["Claim_Status", " billing"], ["claim_status", "billing"], "list")
    assert grade([55, 208.0], ["55", "208"], "list")
    assert not grade(["billing", "claim_status"], ["claim_status", "billing"], "list")
    assert not grade(["claim_status"], ["claim_status", "billing"], "list")
    assert not grade("claim_status, billing", ["claim_status", "billing"], "list")


def test_cannot_answer():
    assert grade(CANNOT_ANSWER, CANNOT_ANSWER, "cannot_answer")
    assert grade(" Cannot_Answer ", CANNOT_ANSWER, "cannot_answer")
    assert not grade(0, CANNOT_ANSWER, "cannot_answer")
    assert not grade(None, CANNOT_ANSWER, "cannot_answer")
    assert not grade(CANNOT_ANSWER, 42, "count")  # declining an answerable question is wrong


def test_unknown_type():
    with pytest.raises(ValueError):
        grade(1, 1, "median")


@pytest.mark.parametrize("value,t", [(145647, "count"), (1860805566.6, "sum"), (3.49, "average"),
                                     ([55, 208, 234], "list")])
def test_format_parse_round_trip(value, t):
    parsed = parse_gold(format_gold(value, t), t)
    assert grade(value, parsed, t, rel_tol=0)


def test_parse_gold_rejects_empty():
    with pytest.raises(ValueError):
        parse_gold("", "count")
    assert parse_gold("", "cannot_answer") == CANNOT_ANSWER

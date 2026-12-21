import pytest

from roi.verdict import GREEN, RED, YELLOW, Setup, fmt_usd, verdict

A = Setup("basic", 0.70, 1000, 0.0003)


def test_claude_md_example_is_green():
    v = verdict(A, Setup("rich", 0.90, 3000, 0.0009))
    assert v.color == GREEN and v.label == "Worth it"
    assert v.extra_right_per_100 == pytest.approx(20)
    assert v.cost_per_extra_right == pytest.approx(0.003)
    assert v.tokens_per_extra_right == pytest.approx(10_000)
    assert v.sentence == ("Out of 100 questions like this, basic gets 70 right for $0.03 and rich gets 90 right "
                          "for $0.09. The extra $0.06 buys 20 more right answers ($0.003 each). Worth it.")


@pytest.mark.parametrize("acc_b", [0.70, 0.60])
def test_equal_or_lower_accuracy_is_red(acc_b):
    v = verdict(A, Setup("rich", acc_b, 3000, 0.0009))
    assert v.color == RED and "More tokens didn't help" in v.sentence
    assert v.cost_per_extra_right is None and v.tokens_per_extra_right is None


def test_zero_extra_cost_is_green():
    v = verdict(A, Setup("rich", 0.80, 1000, 0.0003))
    assert v.color == GREEN and v.cost_per_extra_right == 0 and "costs no more" in v.sentence


def test_yellow_within_20_percent():
    # 10 more right per 100 for $0.10 per question extra -> $1.00 each = value
    v = verdict(A, Setup("rich", 0.80, 5000, 0.1003))
    assert v.color == YELLOW and v.label == "Close call"
    assert v.cost_per_extra_right == pytest.approx(1.0)


@pytest.mark.parametrize("per,color", [(0.79, GREEN), (0.80, YELLOW), (1.20, YELLOW), (1.21, RED)])
def test_boundaries(per, color):
    b = Setup("rich", 0.80, 2000, 0.0003 + per * 0.10)
    assert verdict(A, b, value=1.0).color == color


def test_value_setting_changes_verdict():
    b = Setup("rich", 0.80, 5000, 0.0503)  # $0.50 per extra right
    assert verdict(A, b, value=1.00).color == GREEN
    assert verdict(A, b, value=0.25).color == RED


def test_predicted_accuracy_says_about_with_range():
    b = Setup("rich", 0.90, 3000, 0.0009, predicted=True, acc_low=0.82, acc_high=0.95)
    assert "rich gets about 90 (range 82-95) right" in verdict(A, b).sentence


@pytest.mark.parametrize("x,s", [(0, "$0"), (1.2, "$1.20"), (0.03, "$0.03"), (0.0012, "$0.0012"),
                                 (0.00093, "$0.00093"), (0.003, "$0.003"), (-0.06, "-$0.06")])
def test_fmt_usd(x, s):
    assert fmt_usd(x) == s


@pytest.mark.parametrize("acc_b, expect", [
    (0.9672, "buys less than 1 more right answer per 100 ("),  # +0.3 pts: rounds to 0, must not say "0 more"
    (0.9729, "buys less than 1 more right answer per 100 ("),  # +0.9 pts: rounds to 1, still under one
    (0.9743, "buys 1 more right answer ("),                    # exactly +1 pt
])
def test_gain_under_one_per_100_says_less_than_1(acc_b, expect):
    a = Setup("L2", 0.9643, 3492, 0.0012916)
    b = Setup("L3", acc_b, 3834, 0.0013843)
    v = verdict(a, b)
    assert expect in v.sentence
    assert "buys 0 more" not in v.sentence


def test_zero_cost_gain_under_one_per_100():
    v = verdict(Setup("A", 0.50, 1000, 0.002), Setup("B", 0.503, 1000, 0.002))
    assert "It costs no more and gets less than 1 more right answer per 100." in v.sentence

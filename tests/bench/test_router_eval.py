from __future__ import annotations

from bench.router_eval import Features, choose_tau, cross_validate, score_rule


def row(cos: float, agree: bool, correct: bool, cat: str = "fact") -> Features:
    return Features("q", cat, cos, 0.1, agree, correct)


ROWS = [
    row(0.9, True, True),
    row(0.8, True, True),
    row(0.7, True, False),
    row(0.95, False, False),  # disagreeing branches never stop
    row(0.6, True, False, "out_of_scope"),
]


def test_tau_is_the_loosest_threshold_meeting_the_wrong_stop_cap() -> None:
    assert choose_tau(ROWS, 0.0) == 0.8
    assert choose_tau(ROWS, 0.5) == 0.6
    assert choose_tau([row(0.5, True, False)], 0.0) is None


def test_score_rule_reports_stop_and_wrong_stop_rates() -> None:
    result = score_rule(ROWS, 0.8)
    assert result["stops"] == 2 and result["wrong_stops"] == 0
    assert result["stop_rate"] == 2 / 5
    assert score_rule(ROWS, None)["stops"] == 0


def test_cross_validation_is_deterministic_and_bounded() -> None:
    rows = [row(0.5 + i / 100, True, i % 5 != 0) for i in range(60)]
    first = cross_validate(rows, 0.1, repeats=10)
    assert first == cross_validate(rows, 0.1, repeats=10)
    assert 0.0 <= first["mean_stop_rate"] <= 1.0

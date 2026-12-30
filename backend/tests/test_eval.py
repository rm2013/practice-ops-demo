"""Golden-set evaluation metric tests."""
from __future__ import annotations

from app.eval import compute_metrics, load_golden, run_eval, wilson_interval


def test_wilson_interval_known_value():
    import pytest
    lo, hi = wilson_interval(21, 24)
    assert abs(lo - 0.6899611872949993) < 1e-9
    assert abs(hi - 0.9565566591987655) < 1e-9
    assert wilson_interval(0, 0) is None
    assert wilson_interval(0, 10) == [0.0, wilson_interval(0, 10)[1]]
    assert wilson_interval(10, 10)[1] == pytest.approx(1.0)


def test_golden_set_size_and_labels():
    cases = load_golden()
    assert len(cases) == 50
    assert sum(1 for c in cases if c["gold_label"]) == 24
    assert sum(1 for c in cases if not c["gold_label"]) == 26
    assert any(c["hard_case"] for c in cases)


def test_eval_metrics_exact_values_and_missed_cases():
    ev = run_eval()
    assert ev["evaluated"] == 50
    assert ev["true_positives"] == 21
    assert ev["false_negatives"] == 3
    assert ev["false_positives"] == 1
    assert ev["true_negatives"] == 25
    assert ev["recall"] == 21 / 24
    assert ev["precision"] == 21 / 22
    expected_f2 = 5 * (21 / 22) * (21 / 24) / (4 * (21 / 22) + (21 / 24))
    assert abs(ev["f2"] - expected_f2) < 1e-12
    # Wilson intervals are reported for both safety metric and precision.
    assert ev["recall_wilson_95"][0] <= ev["recall"] <= ev["recall_wilson_95"][1]
    assert ev["precision_wilson_95"][0] <= ev["precision"] <= ev["precision_wilson_95"][1]
    # Confusion matrix is consistent.
    cm = ev["confusion_matrix"]
    assert cm["tp"] == 21 and cm["fn"] == 3 and cm["fp"] == 1 and cm["tn"] == 25
    assert cm["table"][0] == {"gold": "red_flag", "pred_red_flag": 21, "pred_not_red_flag": 3}
    assert cm["table"][1] == {"gold": "not_red_flag", "pred_red_flag": 1, "pred_not_red_flag": 25}


def test_eval_missed_cases_are_listed_and_reported_honestly():
    ev = run_eval()
    missed_ids = [m["id"] for m in ev["missed_cases"]]
    assert missed_ids == ["G21", "G22", "G23"]
    assert all(m["body"] and m["gold_note"] for m in ev["missed_cases"])
    assert ev["false_positive_cases"][0]["id"] == "G49"
    assert "Some red-flag messages are missed" in ev["honest_statement"]
    assert "3 of 24" in ev["honest_statement"]


def test_compute_metrics_accepts_explicit_predictions_and_handles_zero_denominators():
    cases = [{"id": "a", "body": "x", "gold_label": True}, {"id": "b", "body": "y", "gold_label": False}]
    ev = compute_metrics(cases, predictions=[False, False])
    assert ev["recall"] == 0.0
    assert ev["precision"] is None  # no positive predictions: undefined, not inflated
    assert ev["f2"] == 0.0
    assert ev["confusion_matrix"]["fn"] == 1
    assert ev["confusion_matrix"]["tn"] == 1
    assert ev["missed_cases"][0]["id"] == "a"


def test_eval_rows_include_fired_rules_and_outcomes():
    ev = run_eval()
    row = next(r for r in ev["rows"] if r["id"] == "G01")
    assert row["outcome"] == "TP"
    assert row["fired_rules"][0]["id"] == "M1-SYM-CHEST"
    miss = next(r for r in ev["rows"] if r["id"] == "G21")
    assert miss["outcome"] == "FN"
    assert miss["fired_rules"] == []

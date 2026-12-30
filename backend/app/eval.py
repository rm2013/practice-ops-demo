"""Golden-set evaluation for M1 red-flag routing.

Reports recall (safety metric), precision, F2, confusion matrix, Wilson 95% intervals
and the list of missed red-flag cases.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .config import ROOT
from .triage import classify_message

GOLDEN_PATH = ROOT / "eval" / "golden_messages.json"
Z_95 = 1.959963984540054


def wilson_interval(successes: int, total: int, z: float = Z_95) -> list[float] | None:
    """Wilson score interval for a binomial proportion."""
    if total <= 0:
        return None
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return [max(0.0, center - half), min(1.0, center + half)]


def compute_metrics(cases: list[dict[str, Any]], predictions: list[bool] | None = None) -> dict[str, Any]:
    if len(cases) != len(predictions or []) and predictions is not None:
        raise ValueError("cases and predictions must have the same length")
    tp = fp = fn = tn = 0
    rows = []
    for idx, case in enumerate(cases):
        gold = bool(case.get("gold_label"))
        pred = bool(classify_message(case["body"])["red_flag"]) if predictions is None else bool(predictions[idx])
        if gold and pred:
            tp += 1
        elif gold and not pred:
            fn += 1
        elif not gold and pred:
            fp += 1
        else:
            tn += 1
        rows.append({
            "id": case.get("id"),
            "body": case["body"],
            "gold_label": gold,
            "predicted_label": pred,
            "outcome": ("TP" if gold and pred else "FN" if gold and not pred else "FP" if (not gold and pred) else "TN"),
            "gold_note": case.get("gold_note"),
            "hard_case": bool(case.get("hard_case", False)),
            "fired_rules": classify_message(case["body"])["fired_rules"] if predictions is None else None,
        })
    recall = tp / (tp + fn) if (tp + fn) else None
    precision = tp / (tp + fp) if (tp + fp) else None
    f2 = (
        5 * precision * recall / (4 * precision + recall)
        if precision is not None and recall is not None and (4 * precision + recall) > 0
        else 0.0
    )
    missed = [
        {"id": r["id"], "body": r["body"], "gold_note": r["gold_note"],
         "why_missed": "No M1 deterministic rule matched this wording."}
        for r in rows if r["outcome"] == "FN"
    ]
    false_positives = [
        {"id": r["id"], "body": r["body"], "gold_note": r["gold_note"],
         "fired_rules": r["fired_rules"]}
        for r in rows if r["outcome"] == "FP"
    ]
    honest = (
        f"Some red-flag messages are missed: {len(missed)} of {tp + fn} red-flag golden cases "
        f"were not flagged by the deterministic classifier. Red-flag recall is the safety metric."
    )
    return {
        "evaluated": len(cases),
        "red_flag_cases": tp + fn,
        "non_red_flag_cases": fp + tn,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": tn,
        "confusion_matrix": {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "rows": "gold label", "cols": "predicted label",
            "table": [
                {"gold": "red_flag", "pred_red_flag": tp, "pred_not_red_flag": fn},
                {"gold": "not_red_flag", "pred_red_flag": fp, "pred_not_red_flag": tn},
            ],
        },
        "recall": recall,
        "precision": precision,
        "f2": f2,
        "recall_wilson_95": wilson_interval(tp, tp + fn),
        "precision_wilson_95": wilson_interval(tp, tp + fp),
        "missed_cases": missed,
        "false_positive_cases": false_positives,
        "honest_statement": honest,
        "metrics_note": "Metrics are computed on the labeled synthetic golden set, not on all operational messages.",
        "rows": rows,
    }


def load_golden(path: Path | str | None = None) -> list[dict[str, Any]]:
    p = Path(path) if path else GOLDEN_PATH
    with p.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def run_eval(path: Path | str | None = None) -> dict[str, Any]:
    cases = load_golden(path)
    return compute_metrics(cases)


if __name__ == "__main__":
    print(json.dumps(run_eval(), indent=2))

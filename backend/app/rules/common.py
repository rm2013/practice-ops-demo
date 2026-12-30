"""Shared result shape for deterministic rules."""
from __future__ import annotations

from typing import Any

from ..config import UNAPPROVED_LABEL

PASS = "PASS"
REVIEW = "REVIEW"
FAIL = "FAIL"
BLOCKED = "BLOCKED"
NOT_APPLICABLE = "NOT_APPLICABLE"
NOT_REQUIRED = "NOT_REQUIRED"
WARNING = "WARNING"
DUE = "DUE"
OVERDUE = "OVERDUE"
PENDING = "PENDING"
ROUTE_TO_MANAGER = "ROUTE_TO_MANAGER"
FLAGGED = "FLAGGED"


def result(
    rule_id: str,
    status: str,
    plain_english: str,
    *,
    message: str | None = None,
    evidence: Any = None,
    config_value: Any = None,
    inputs: Any = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "rule_id": rule_id,
        "status": status,
        "message": message or plain_english,
        "plain_english": plain_english,
        "evidence": evidence,
        "config_value": config_value,
        "config_label": UNAPPROVED_LABEL,
    }
    if inputs is not None:
        out["inputs"] = inputs
    if extra:
        out.update(extra)
    return out

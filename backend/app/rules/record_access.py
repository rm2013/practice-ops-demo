"""T3 - Record access timer.

15 calendar days, plus one optional 30-day extension if a written reason is recorded
within the first 15 days (day 15 inclusive). Sample values in config/demo.yaml.
UNAPPROVED: dietitian or attorney to confirm.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..config import CONFIG
from ..utils import iso, parse_date
from .common import BLOCKED, FAIL, PASS, PENDING, result


def evaluate_record_access(
    *,
    requested_on: Any,
    as_of: Any = None,
    extension_requested_on: Any = None,
    extension_written_reason: str | None = None,
    extensions_used: int = 0,
    fulfilled_on: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["record_access"]
    as_of_d = parse_date(as_of) or parse_date(data["demo"]["date"])
    req_d = parse_date(requested_on)
    if req_d is None:
        raise ValueError("requested_on is required")
    base_due: date = req_d + timedelta(days=int(conf["response_days"]))
    ext_d = parse_date(extension_requested_on)
    fulfilled_d = parse_date(fulfilled_on)
    config_value = {
        "response_days": conf["response_days"],
        "extension_days": conf["extension_days"],
        "max_extensions": conf["max_extensions"],
        "extension_reason_required": conf["extension_reason_required"],
    }
    inputs = {
        "requested_on": iso(req_d),
        "as_of": iso(as_of_d),
        "extension_requested_on": iso(ext_d),
        "extension_written_reason": extension_written_reason,
        "extensions_used": extensions_used,
        "fulfilled_on": iso(fulfilled_d),
    }
    due = base_due
    extension_status = "none"
    extension_reason = None
    extension_denied_reason = None

    if ext_d is not None:
        if extensions_used >= conf["max_extensions"]:
            extension_status = "denied"
            extension_denied_reason = "Only one extension is allowed."
            status = BLOCKED
        elif ext_d > base_due:
            extension_status = "denied"
            extension_denied_reason = (
                f"Extension was recorded on {iso(ext_d)}, after day {conf['response_days']} "
                f"(deadline {iso(base_due)})."
            )
            status = BLOCKED
        elif conf["extension_reason_required"] and not (extension_written_reason or "").strip():
            extension_status = "denied"
            extension_denied_reason = "Extension requires a written reason."
            status = BLOCKED
        else:
            extension_status = "granted"
            due = base_due + timedelta(days=int(conf["extension_days"]))
            extension_reason = extension_written_reason
            status = None
        if status == BLOCKED:
            # Extension denied; original deadline still governs.
            overdue = fulfilled_d is not None and fulfilled_d > due
            late_now = fulfilled_d is None and as_of_d > due
            return result(
                "T3", BLOCKED, "Record access: extension denied; the original 15-day deadline still applies.",
                message=extension_denied_reason,
                evidence={"requested_on": iso(req_d), "original_due_on": iso(base_due),
                          "effective_due_on": iso(due), "extension_status": extension_status,
                          "extension_denied_reason": extension_denied_reason,
                          "overdue": overdue or late_now},
                config_value=config_value, inputs=inputs,
                extra={"original_due_on": iso(base_due), "due_on": iso(due),
                       "extension_status": extension_status,
                       "extension_allowed": False,
                       "extension_denied_reason": extension_denied_reason},
            )

    if fulfilled_d is not None:
        if fulfilled_d <= due:
            return result(
                "T3", PASS, "Record access: records were provided by the deadline.",
                message=f"Fulfilled {iso(fulfilled_d)}; due {iso(due)}.",
                evidence={"requested_on": iso(req_d), "original_due_on": iso(base_due),
                          "effective_due_on": iso(due), "fulfilled_on": iso(fulfilled_d),
                          "extension_status": extension_status, "extension_reason": extension_reason},
                config_value=config_value, inputs=inputs,
                extra={"original_due_on": iso(base_due), "due_on": iso(due),
                       "extension_status": extension_status, "extension_allowed": extension_status != "denied"},
            )
        return result(
            "T3", FAIL, "Record access: records were provided after the deadline.",
            message=f"Fulfilled {iso(fulfilled_d)}; deadline was {iso(due)}.",
            evidence={"requested_on": iso(req_d), "original_due_on": iso(base_due),
                      "effective_due_on": iso(due), "fulfilled_on": iso(fulfilled_d),
                      "extension_status": extension_status, "extension_reason": extension_reason},
            config_value=config_value, inputs=inputs,
            extra={"original_due_on": iso(base_due), "due_on": iso(due),
                   "extension_status": extension_status, "overdue": True},
        )

    overdue = as_of_d > due
    return result(
        "T3",
        FAIL if overdue else (PENDING if as_of_d <= due else PASS),
        "Record access: records must be provided within 15 calendar days (plus one optional 30-day extension).",
        message=(
            f"Overdue: records were due {iso(due)} (as of {iso(as_of_d)})."
            if overdue else
            f"Pending: records due {iso(due)} (as of {iso(as_of_d)}); "
            f"{'extended' if extension_status == 'granted' else 'no extension'}."
        ),
        evidence={"requested_on": iso(req_d), "original_due_on": iso(base_due),
                  "effective_due_on": iso(due), "extension_status": extension_status,
                  "extension_reason": extension_reason, "overdue": overdue},
        config_value=config_value, inputs=inputs,
        extra={"original_due_on": iso(base_due), "due_on": iso(due),
               "extension_status": extension_status, "overdue": overdue,
               "extension_allowed": extension_status in ("granted", "none")},
    )

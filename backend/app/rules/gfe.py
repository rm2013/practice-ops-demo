"""T1 - Good Faith Estimate (GFE) timing for self-pay / uninsured patients.

Sample values live in config/demo.yaml (gfe.*).
UNAPPROVED: dietitian or attorney to confirm.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from ..config import CONFIG, UNAPPROVED_LABEL
from ..utils import add_business_days, business_days_between, holidays_from_cfg, iso, parse_date
from .common import FAIL, NOT_APPLICABLE, NOT_REQUIRED, PASS, PENDING, result

DEFAULT_INSURANCE_TYPES = ["uninsured", "self_pay"]


def evaluate_gfe(
    *,
    patient: dict[str, Any],
    booking_date: Any = None,
    scheduled_date: Any = None,
    request_date: Any = None,
    gfe_provided_on: Any = None,
    as_of: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["gfe"]
    holidays = holidays_from_cfg(data)
    insurance = str(patient.get("insurance_type") or "").lower()
    applies = conf.get("applies_to_insurance_types", DEFAULT_INSURANCE_TYPES)
    as_of_d = parse_date(as_of) or parse_date(data["demo"]["date"])
    booking = parse_date(booking_date)
    scheduled = parse_date(scheduled_date)
    requested = parse_date(request_date)
    provided = parse_date(gfe_provided_on)
    config_value = {
        "ahead_min_business_days": conf["ahead_min_business_days"],
        "ahead_max_business_days": conf["ahead_max_business_days"],
        "short_notice_business_days": conf["short_notice_business_days"],
        "long_notice_business_days": conf["long_notice_business_days"],
        "request_business_days": conf["request_business_days"],
        "short_notice_policy": conf["short_notice_policy"],
    }
    inputs = {
        "insurance_type": insurance,
        "booking_date": iso(booking),
        "scheduled_date": iso(scheduled),
        "request_date": iso(requested),
        "gfe_provided_on": iso(provided),
        "as_of": iso(as_of_d),
    }
    if insurance not in [x.lower() for x in applies]:
        return result(
            "T1", NOT_APPLICABLE, "GFE rule: n/a for insured visits (T1 applies to uninsured/self-pay patients only).",
            message="n/a", evidence={"insurance_type": insurance}, config_value=config_value,
            inputs=inputs, extra={"required": False, "due_on": None},
        )

    required = False
    due: date | None = None
    basis = ""
    message = ""

    if booking and scheduled:
        ahead = business_days_between(booking, scheduled, holidays)
        if ahead < conf["ahead_min_business_days"]:
            if requested:
                required = True
                due = add_business_days(requested, conf["request_business_days"], holidays)
                basis = "request_within_short_notice"
                message = f"GFE requested; due {iso(due)} ({conf['request_business_days']} business days from request date)."
            else:
                return result(
                    "T1", NOT_REQUIRED, "GFE timing: short-notice self-pay booking.",
                    message=conf["short_notice_message"], evidence={
                        "business_days_ahead": ahead,
                        "short_notice_policy": conf["short_notice_policy"],
                    },
                    config_value=config_value, inputs=inputs,
                    extra={"required": False, "due_on": None, "business_days_ahead": ahead},
                )
        elif ahead <= conf["ahead_max_business_days"]:
            required = True
            due = add_business_days(booking, conf["short_notice_business_days"], holidays)
            basis = "booked_3_to_9_business_days_ahead"
            message = f"GFE due {iso(due)} ({conf['short_notice_business_days']} business day from scheduling date; visit {ahead} business days ahead)."
        else:
            required = True
            due = add_business_days(booking, conf["long_notice_business_days"], holidays)
            basis = "booked_10_plus_business_days_ahead"
            message = f"GFE due {iso(due)} ({conf['long_notice_business_days']} business days from scheduling date; visit {ahead} business days ahead)."
    else:
        # Plain request without a booking.
        req = requested or booking or as_of_d
        required = True
        due = add_business_days(req, conf["request_business_days"], holidays)
        basis = "plain_request"
        message = f"GFE due {iso(due)} ({conf['request_business_days']} business days from request date)."

    if due is None:
        return result("T1", NOT_REQUIRED, "GFE timing: not required.", message=conf["short_notice_message"],
                      config_value=config_value, inputs=inputs, extra={"required": False, "due_on": None})

    if provided is not None:
        if provided <= due:
            return result(
                "T1", PASS, "GFE timing: GFE was provided by the due date.",
                message=f"GFE provided {iso(provided)}; due {iso(due)}.",
                evidence={"provided_on": iso(provided), "due_on": iso(due), "basis": basis},
                config_value=config_value, inputs=inputs,
                extra={"required": True, "due_on": iso(due), "basis": basis, "overdue": False},
            )
        return result(
            "T1", FAIL, "GFE timing: GFE was provided late.",
            message=f"GFE provided {iso(provided)} after the due date {iso(due)}.",
            evidence={"provided_on": iso(provided), "due_on": iso(due), "basis": basis},
            config_value=config_value, inputs=inputs,
            extra={"required": True, "due_on": iso(due), "basis": basis, "overdue": True},
        )

    status = FAIL if as_of_d > due else (PENDING if as_of_d <= due else PASS)
    overdue = as_of_d > due
    if overdue:
        message = f"GFE overdue: was due {iso(due)}; not yet provided as of {iso(as_of_d)}."
    else:
        message = f"GFE pending; due {iso(due)} (as of {iso(as_of_d)})."
    return result(
        "T1", status, "GFE timing: GFE must be provided within the configured business-day deadline.",
        message=message, evidence={"due_on": iso(due), "basis": basis, "business_days_ahead": (
            business_days_between(booking, scheduled, holidays) if booking and scheduled else None
        )},
        config_value=config_value, inputs=inputs,
        extra={"required": required, "due_on": iso(due), "basis": basis, "overdue": overdue},
    )

"""T2 - Medicare nutrition-therapy (MNT) hours counter and referral expiry alerts.

Sample values in config/demo.yaml (medicare_mnt.*).
UNAPPROVED: dietitian or attorney to confirm.
"""
from __future__ import annotations

from typing import Any

from ..config import CONFIG
from ..utils import iso, parse_date
from .common import BLOCKED, PASS, REVIEW, WARNING, result


def evaluate_medicare_mnt(
    *,
    first_session_year: int,
    service_year: int,
    used_minutes: int,
    session_minutes: int,
    referral_expires_on: Any = None,
    as_of: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["medicare_mnt"]
    as_of_d = parse_date(as_of) or parse_date(data["demo"]["date"])
    is_first_year = int(service_year) == int(first_session_year)
    allowance_hours = conf["first_year_hours"] if is_first_year else conf["later_year_hours"]
    allowance_minutes = int(allowance_hours * 60)
    remaining_before = allowance_minutes - int(used_minutes)
    remaining_after = remaining_before - int(session_minutes)
    referral_exp = parse_date(referral_expires_on)
    alert_days = int(conf["referral_expiry_alert_days"])
    if referral_exp is None:
        referral_status = "missing"
        referral_alert = "Referral expiry date is missing; obtain a current referral."
    else:
        days = (referral_exp - as_of_d).days
        if days < 0:
            referral_status = "expired"
            referral_alert = f"Referral expired on {iso(referral_exp)} (as of {iso(as_of_d)})."
        elif days <= alert_days:
            referral_status = "expiring_soon"
            referral_alert = f"Referral expires on {iso(referral_exp)} ({days} days)."
        else:
            referral_status = "ok"
            referral_alert = None
    config_value = {
        "first_year_hours": conf["first_year_hours"],
        "later_year_hours": conf["later_year_hours"],
        "first_year_basis": conf["first_year_basis"],
        "warning_remaining_minutes": conf["warning_remaining_minutes"],
        "referral_expiry_alert_days": conf["referral_expiry_alert_days"],
    }
    inputs = {
        "first_session_year": first_session_year,
        "service_year": service_year,
        "used_minutes": used_minutes,
        "session_minutes": session_minutes,
        "referral_expires_on": iso(referral_exp),
        "as_of": iso(as_of_d),
    }
    evidence = {
        "is_first_year": is_first_year,
        "allowance_hours": allowance_hours,
        "allowance_minutes": allowance_minutes,
        "used_minutes": used_minutes,
        "remaining_before_minutes": remaining_before,
        "remaining_after_minutes": remaining_after,
        "referral_status": referral_status,
        "referral_alert": referral_alert,
    }
    if remaining_after < 0:
        return result(
            "T2", BLOCKED,
            "Medicare MNT: session would exceed the remaining therapy allowance for this calendar year.",
            message=f"Blocked: requested {session_minutes} min but only {max(remaining_before, 0)} min remain "
                    f"({allowance_hours}h allowance in {service_year}; used {used_minutes} min).",
            evidence=evidence, config_value=config_value, inputs=inputs,
            extra={"allowance_hours": allowance_hours, "remaining_minutes": remaining_before,
                   "remaining_after_minutes": remaining_after, "referral_status": referral_status},
        )
    referral_expired = referral_status in ("expired", "missing")
    if referral_expired:
        return result(
            "T2", REVIEW,
            "Medicare MNT: referral is missing or expired; review before scheduling.",
            message=referral_alert, evidence=evidence, config_value=config_value, inputs=inputs,
            extra={"allowance_hours": allowance_hours, "remaining_minutes": remaining_before,
                   "remaining_after_minutes": remaining_after, "referral_status": referral_status},
        )
    warning_reasons = []
    if remaining_after == 0:
        warning_reasons.append("Allowance exhausted after this session")
    elif remaining_after <= conf["warning_remaining_minutes"]:
        warning_reasons.append(f"Only {remaining_after} min remain after this session")
    if referral_status == "expiring_soon":
        warning_reasons.append(referral_alert)
    if warning_reasons:
        return result(
            "T2", WARNING, "Medicare MNT: allowance or referral expiry warning.",
            message="; ".join(warning_reasons) + ".",
            evidence=evidence, config_value=config_value, inputs=inputs,
            extra={"allowance_hours": allowance_hours, "remaining_minutes": remaining_before,
                   "remaining_after_minutes": remaining_after, "referral_status": referral_status,
                   "warnings": warning_reasons},
        )
    return result(
        "T2", PASS, "Medicare MNT: within allowance and referral is current.",
        message=f"Within allowance: {remaining_after} min remain after this session "
                f"({allowance_hours}h allowance; used {used_minutes} min).",
        evidence=evidence, config_value=config_value, inputs=inputs,
        extra={"allowance_hours": allowance_hours, "remaining_minutes": remaining_before,
               "remaining_after_minutes": remaining_after, "referral_status": referral_status},
    )

"""T4 - Unsigned notes older than 24 hours and message acknowledgement SLAs.

Sample values in config/demo.yaml (notes.*, message_sla.*).
UNAPPROVED: dietitian or attorney to confirm.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..config import CONFIG
from ..utils import add_business_days, holidays_from_cfg, iso, parse_datetime
from .common import FAIL, PASS, PENDING, result


def evaluate_unsigned_note(
    *,
    appointment_at: Any,
    note_signed_at: Any = None,
    now: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["notes"]
    now_dt = parse_datetime(now) or parse_datetime(data["demo"]["date"] + "T12:00:00Z")
    appt_dt = parse_datetime(appointment_at)
    if appt_dt is None:
        raise ValueError("appointment_at is required")
    signed_dt = parse_datetime(note_signed_at)
    config_value = {"unsigned_after_hours": conf["unsigned_after_hours"]}
    inputs = {"appointment_at": iso(appt_dt), "note_signed_at": iso(signed_dt), "now": iso(now_dt)}
    due_dt = appt_dt + timedelta(hours=float(conf["unsigned_after_hours"]))
    if signed_dt is not None:
        return result(
            "T4-NOTE", PASS, "Unsigned note: note is signed.",
            message=f"Note signed at {iso(signed_dt)}.",
            evidence={"due_at": iso(due_dt), "signed_at": iso(signed_dt)},
            config_value=config_value, inputs=inputs,
            extra={"overdue": False, "due_at": iso(due_dt)},
        )
    age_hours = (now_dt - appt_dt).total_seconds() / 3600.0
    overdue = age_hours > float(conf["unsigned_after_hours"])
    return result(
        "T4-NOTE",
        FAIL if overdue else PENDING,
        "Unsigned note: notes must be signed within 24 hours.",
        message=(
            f"Overdue: note unsigned for {age_hours:.2f} hours (limit {conf['unsigned_after_hours']}h; due {iso(due_dt)})."
            if overdue else
            f"Pending: note unsigned for {age_hours:.2f} hours (due {iso(due_dt)})."
        ),
        evidence={"age_hours": age_hours, "due_at": iso(due_dt), "signed_at": None},
        config_value=config_value, inputs=inputs,
        extra={"overdue": overdue, "due_at": iso(due_dt), "age_hours": age_hours},
    )


def evaluate_message_ack_sla(
    *,
    message_type: str,
    received_at: Any,
    acked_at: Any = None,
    as_of: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["message_sla"]
    holidays = holidays_from_cfg(data)
    mtype = (message_type or "clinical").lower()
    days = int(conf["admin_business_days"] if mtype == "admin" else conf["clinical_business_days"])
    received_dt = parse_datetime(received_at)
    if received_dt is None:
        raise ValueError("received_at is required")
    as_of_dt = parse_datetime(as_of) or parse_datetime(data["demo"]["date"] + "T23:59:59Z")
    acked_dt = parse_datetime(acked_at)
    due_date = add_business_days(received_dt.date(), days, holidays)
    config_value = {"admin_business_days": conf["admin_business_days"],
                     "clinical_business_days": conf["clinical_business_days"],
                     "message_type": mtype}
    inputs = {"message_type": mtype, "received_at": iso(received_dt), "acked_at": iso(acked_dt),
              "as_of": iso(as_of_dt)}
    if acked_dt is not None:
        ack_date = acked_dt.date()
        if ack_date <= due_date:
            return result(
                "T4-ACK", PASS, "Message acknowledgement SLA met.",
                message=f"Acknowledged {iso(ack_date)}; due {iso(due_date)} ({days} business days).",
                evidence={"due_on": iso(due_date), "acked_on": iso(ack_date), "sla_business_days": days},
                config_value=config_value, inputs=inputs,
                extra={"overdue": False, "due_on": iso(due_date)},
            )
        return result(
            "T4-ACK", FAIL, "Message acknowledgement SLA missed.",
            message=f"Acknowledged {iso(ack_date)} after the due date {iso(due_date)} ({days} business days).",
            evidence={"due_on": iso(due_date), "acked_on": iso(ack_date), "sla_business_days": days},
            config_value=config_value, inputs=inputs,
            extra={"overdue": True, "due_on": iso(due_date)},
        )
    overdue = as_of_dt.date() > due_date
    return result(
        "T4-ACK", FAIL if overdue else PENDING, "Message acknowledgement SLA pending.",
        message=(
            f"Overdue: acknowledgement was due {iso(due_date)} ({days} business days)."
            if overdue else
            f"Pending: acknowledgement due {iso(due_date)} ({days} business days)."
        ),
        evidence={"due_on": iso(due_date), "sla_business_days": days},
        config_value=config_value, inputs=inputs,
        extra={"overdue": overdue, "due_on": iso(due_date)},
    )

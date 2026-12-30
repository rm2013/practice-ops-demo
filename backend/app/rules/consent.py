"""C1 - Consent gate for notifications and the only allowed automated texts."""
from __future__ import annotations

from typing import Any

from ..config import CONFIG
from .common import BLOCKED, PASS, result

PORTAL_NOTIFICATION = CONFIG["consent"]["portal_notification"]
EMERGENCY_NOTICE = CONFIG["consent"]["emergency_notice"]


def evaluate_consent(
    *,
    consent_notifications: bool,
    opted_out: bool,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["consent"]
    config_value = {
        "require_consent_for_notification": conf["require_consent_for_notification"],
        "portal_notification": conf["portal_notification"],
        "emergency_notice": conf["emergency_notice"],
    }
    inputs = {"consent_notifications": bool(consent_notifications), "opted_out": bool(opted_out)}
    if opted_out:
        return result(
            "C1", BLOCKED, "Consent: patient has opted out; no notification may be sent.",
            message="Blocked: patient opted out. No notification sent.",
            evidence={"reason": "opted_out"}, config_value=config_value, inputs=inputs,
            extra={"can_notify": False, "notification_text": None},
        )
    if conf["require_consent_for_notification"] and not consent_notifications:
        return result(
            "C1", BLOCKED, "Consent: no consent on record; no notification may be sent.",
            message="Blocked: notification consent is not recorded. No notification sent.",
            evidence={"reason": "no_consent"}, config_value=config_value, inputs=inputs,
            extra={"can_notify": False, "notification_text": None},
        )
    return result(
        "C1", PASS, "Consent: consent is recorded and patient has not opted out.",
        message=f"Allowed fixed notification text: \"{conf['portal_notification']}\"",
        evidence={"reason": "consented"}, config_value=config_value, inputs=inputs,
        extra={"can_notify": True, "notification_text": conf["portal_notification"],
               "contains_health_information": False},
    )


def emergency_notice(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    return {
        "text": data["consent"]["emergency_notice"],
        "auto_sent": False,
        "note": "Fixed emergency notice template. It is never sent as a clinical reply; red-flag messages route to the dietitian same day (M1).",
    }

"""Role, tenant, minimum-necessary and break-glass access control."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import CONFIG

ROLES = ["platform_admin", "practice_owner", "dietitian", "practice_manager", "billing_staff"]
CLINICAL_ROLES = {"practice_owner", "dietitian"}
STAFF_ROLES = CLINICAL_ROLES | {"practice_manager", "billing_staff"}
BREAK_GLASS_SECRET = b"practice-ops-demo-break-glass-signing-key-not-a-production-secret"
BREAK_GLASS_ACTIONS = {"patient_directory", "messages", "intakes", "audit", "export"}


class AccessDenied(PermissionError):
    def __init__(self, message: str, reason: str = "denied", status_code: int = 403):
        super().__init__(message)
        self.message = message
        self.reason = reason
        self.status_code = status_code


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def issue_break_glass_token(
    *,
    tenant_id: str,
    admin_id: str,
    reason: str,
    minutes: int | None = None,
    cfg: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["break_glass"]
    reason_clean = (reason or "").strip()
    if len(reason_clean) < 3:
        raise AccessDenied("Break-glass requires a reason (at least 3 characters).", reason="reason_required", status_code=422)
    duration = int(minutes if minutes is not None else conf["default_duration_minutes"])
    if duration <= 0 or duration > int(conf["max_duration_minutes"]):
        raise AccessDenied(
            f"Break-glass duration must be between 1 and {conf['max_duration_minutes']} minutes.",
            reason="invalid_duration", status_code=422,
        )
    start = now or now_utc()
    exp = start + timedelta(minutes=duration)
    payload = {
        "typ": "break_glass",
        "tenant_id": tenant_id,
        "admin_id": admin_id,
        "reason": reason_clean,
        "issued_at": _iso_z(start),
        "expires_at": _iso_z(exp),
        "duration_minutes": duration,
        "nonce": hashlib.sha256(f"{tenant_id}|{admin_id}|{start.isoformat()}|{reason_clean}".encode()).hexdigest()[:16],
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(BREAK_GLASS_SECRET, body, hashlib.sha256).digest()
    token = f"{_b64e(body)}.{_b64e(sig)}"
    return {
        "token": token,
        "grant": payload,
        "issued_at": payload["issued_at"],
        "expires_at": payload["expires_at"],
        "remaining_seconds": int((exp - start).total_seconds()),
        "max_duration_minutes": conf["max_duration_minutes"],
    }


def verify_break_glass_token(
    token: str | None,
    *,
    tenant_id: str,
    admin_id: str,
    cfg: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    if not token:
        raise AccessDenied(
            "Platform admin has no access to patient data without a break-glass request.",
            reason="break_glass_required",
        )
    try:
        body_b64, sig_b64 = token.split(".", 1)
        body = _b64d(body_b64)
        sig = _b64d(sig_b64)
    except Exception as exc:  # noqa: BLE001
        raise AccessDenied("Invalid break-glass token.", reason="invalid_break_glass_token") from exc
    expected = hmac.new(BREAK_GLASS_SECRET, body, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        raise AccessDenied("Invalid break-glass token signature.", reason="invalid_break_glass_token")
    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise AccessDenied("Invalid break-glass token payload.", reason="invalid_break_glass_token") from exc
    if payload.get("typ") != "break_glass":
        raise AccessDenied("Invalid break-glass token type.", reason="invalid_break_glass_token")
    if payload.get("tenant_id") != tenant_id:
        raise AccessDenied("Break-glass token is for a different tenant.", reason="break_glass_tenant_mismatch")
    if payload.get("admin_id") != admin_id:
        raise AccessDenied("Break-glass token belongs to a different actor.", reason="break_glass_actor_mismatch")
    exp = datetime.fromisoformat(str(payload["expires_at"]).replace("Z", "+00:00"))
    check_now = now or now_utc()
    if exp <= check_now:
        raise AccessDenied(
            f"Break-glass access expired at {payload['expires_at']}.",
            reason="break_glass_expired",
        )
    payload = dict(payload)
    payload["remaining_seconds"] = int((exp - check_now).total_seconds())
    return payload


def resolve_identity(conn, user_id: str, role: str | None = None) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise AccessDenied("Unknown demo user.", reason="unknown_user", status_code=401)
    user = dict(row)
    user["is_owner"] = bool(user.get("is_owner"))
    if role and role != user["role"]:
        raise AccessDenied(
            f"User {user_id} has role {user['role']}, not {role}.",
            reason="role_mismatch",
        )
    return user


def authorize_tenant(
    identity: dict[str, Any],
    tenant_id: str,
    *,
    break_glass_token: str | None = None,
    allow_admin_without_break_glass: bool = False,
) -> dict[str, Any] | None:
    """Return a break-glass payload if used, else None; raise AccessDenied otherwise."""
    role = identity["role"]
    if role == "platform_admin":
        if allow_admin_without_break_glass:
            return None
        return verify_break_glass_token(
            break_glass_token, tenant_id=tenant_id, admin_id=identity["id"]
        )
    if identity.get("tenant_id") != tenant_id:
        raise AccessDenied(
            "Tenant isolation: this user belongs to a different practice tenant.",
            reason="cross_tenant_denied",
        )
    return None


def data_scope_for(role: str) -> str:
    if role in CLINICAL_ROLES or role == "platform_admin":
        return "clinical"
    if role == "practice_manager":
        return "operations_minimum_necessary"
    if role == "billing_staff":
        return "billing_minimum_necessary"
    return "none"


def scope_patient(identity: dict[str, Any], patient: dict[str, Any]) -> dict[str, Any]:
    role = identity["role"]
    if role in CLINICAL_ROLES or role == "platform_admin":
        fields = ["id", "display_name", "state", "insurance_type", "payer_id",
                  "consent_notifications", "opted_out"]
    elif role == "practice_manager":
        fields = ["id", "display_name", "state", "insurance_type", "payer_id"]
    elif role == "billing_staff":
        fields = ["id", "display_name", "insurance_type", "payer_id"]
    else:
        fields = []
    out = {f: patient.get(f) for f in fields if f in patient}
    for k in ("consent_notifications", "opted_out"):
        if k in out:
            out[k] = bool(out[k])
    return out


def scope_appointment(identity: dict[str, Any], appt: dict[str, Any]) -> dict[str, Any]:
    role = identity["role"]
    if role in CLINICAL_ROLES or role == "platform_admin":
        fields = ["id", "patient_id", "patient_display_name", "dietitian_id", "dietitian_name",
                  "scheduled_at", "booking_date", "modality", "patient_state", "insurance_type",
                  "payer_id", "payer_name", "is_self_pay", "note_signed_at", "intake_complete"]
    elif role == "practice_manager":
        fields = ["id", "patient_id", "patient_display_name", "dietitian_id", "dietitian_name",
                  "scheduled_at", "modality", "payer_name", "intake_complete", "note_signed_at"]
    elif role == "billing_staff":
        fields = ["id", "patient_id", "patient_display_name", "scheduled_at", "modality",
                  "insurance_type", "payer_id", "payer_name", "is_self_pay", "booking_date"]
    else:
        fields = []
    out = {f: appt.get(f) for f in fields if f in appt}
    if "is_self_pay" in out:
        out["is_self_pay"] = bool(out["is_self_pay"])
    if "intake_complete" in out:
        out["intake_complete"] = bool(out["intake_complete"])
    return out


def scope_message(identity: dict[str, Any], msg: dict[str, Any]) -> dict[str, Any]:
    role = identity["role"]
    if role in CLINICAL_ROLES or role == "platform_admin":
        fields = ["id", "patient_id", "patient_display_name", "received_at", "channel", "body",
                  "acked_at", "message_type", "ack_due_on", "ack_status", "ack_overdue",
                  "triage"]
    elif role == "practice_manager":
        # Minimum necessary: no message body, no triage rule detail, no clinical categories.
        fields = ["id", "patient_id", "patient_display_name", "received_at", "channel",
                  "acked_at", "message_type", "ack_due_on", "ack_status", "ack_overdue"]
    elif role == "billing_staff":
        # Billing does not need message content.
        fields = []
    else:
        fields = []
    return {f: msg.get(f) for f in fields if f in msg}


def scope_intake(identity: dict[str, Any], intake: dict[str, Any]) -> dict[str, Any]:
    role = identity["role"]
    if role in CLINICAL_ROLES or role == "platform_admin":
        fields = ["id", "patient_id", "patient_display_name", "submitted_on", "referral_expires_on",
                  "status", "needs_review", "reasons", "items", "by_field",
                  "source_quote_rule", "extraction", "source_text"]
    elif role == "practice_manager":
        # No source quotes, no extracted clinical values, no review reasons.
        fields = ["id", "patient_id", "patient_display_name", "submitted_on", "status",
                  "needs_review"]
    elif role == "billing_staff":
        # Billing does not need intake clinical status or content.
        fields = []
    else:
        fields = []
    return {f: intake.get(f) for f in fields if f in intake}


def scope_audit_event(identity: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    # Audit events are visible to the tenant owner and (with break-glass) platform admin.
    return dict(event)

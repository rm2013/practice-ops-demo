"""FastAPI application. Public deployment is read-only: no endpoint writes to SQLite."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .authz import AccessDenied, resolve_identity
from .config import CONFIG, ROOT, public_config
from .db import connect, init_schema
from .gates import evaluate_data_use_gate, evaluate_vendor_gate
from .intake import extract_intake
from .rule_pack import evaluate_rule_pack_activation
from .rules.consent import emergency_notice, evaluate_consent
from .rules.gfe import evaluate_gfe
from .rules.licensing import evaluate_licence_match, evaluate_payer_enrollment
from .rules.medicare import evaluate_medicare_mnt
from .rules.notes_sla import evaluate_message_ack_sla, evaluate_unsigned_note
from .rules.record_access import evaluate_record_access
from .services import (
    get_audit, get_break_glass, get_compliance, get_dashboard, get_eval_page, get_intakes,
    get_licence_matrix, get_messages, get_meta, get_offboarding, get_patient_directory,
    get_tenant_export, sandbox_append_audit, sandbox_break_glass, sandbox_verify_audit,
)
from .triage import classify_message
from .utils import parse_date

app = FastAPI(title="practice-ops-demo", version="1.0.0",
              description="Synthetic operations console demo. Not medical advice. Not legal advice.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AccessDenied)
async def access_denied_handler(_request: Request, exc: AccessDenied):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.message, "reason": exc.reason, "field_scope": "denied"},
    )


@app.exception_handler(ValueError)
async def value_error_handler(_request: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"error": str(exc), "reason": "invalid_input"})


def _conn():
    # Read-only SQLite connection: the public deployment never writes to the database.
    return connect(read_only=True)


def _identity(conn, request: Request) -> dict[str, Any]:
    user_id = request.headers.get("X-Demo-User")
    if not user_id:
        raise AccessDenied("Missing X-Demo-User demo identity header.", reason="identity_required", status_code=401)
    role = request.headers.get("X-Demo-Role")
    return resolve_identity(conn, user_id, role)


def _as_of(request: Request) -> date:
    raw = request.query_params.get("as_of")
    if raw:
        d = parse_date(raw)
        if d is None:
            raise ValueError("as_of must be an ISO date (YYYY-MM-DD)")
        return d
    return parse_date(CONFIG["demo"]["date"])


def _bg(request: Request) -> str | None:
    return request.headers.get("X-Break-Glass")


@app.get("/api/health")
def health():
    return {"status": "ok", "synthetic": True, "read_only": True,
            "banner": CONFIG["demo"]["banner"]}


@app.get("/api/meta")
def meta():
    conn = _conn()
    try:
        return get_meta(conn)
    finally:
        conn.close()


@app.get("/api/dashboard/{tenant_id}")
def dashboard(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_dashboard(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/patients/{tenant_id}")
def patients(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_patient_directory(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/licence-matrix/{tenant_id}")
def licence_matrix(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_licence_matrix(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/compliance/{tenant_id}")
def compliance(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_compliance(conn, identity, tenant_id)
    finally:
        conn.close()


@app.get("/api/messages/{tenant_id}")
def messages(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_messages(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/intakes/{tenant_id}")
def intakes(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_intakes(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/audit/{tenant_id}")
def audit(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_audit(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/break-glass/{tenant_id}")
def break_glass(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_break_glass(conn, identity, tenant_id)
    finally:
        conn.close()


@app.get("/api/offboarding/{tenant_id}")
def offboarding(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_offboarding(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/export/{tenant_id}")
def export(tenant_id: str, request: Request):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return get_tenant_export(conn, identity, tenant_id, _as_of(request), _bg(request))
    finally:
        conn.close()


@app.get("/api/eval")
def eval_page():
    conn = _conn()
    try:
        return get_eval_page(conn)
    finally:
        conn.close()


@app.post("/api/sandbox/break-glass")
def sandbox_bg(request: Request, payload: dict[str, Any] = Body(...)):
    conn = _conn()
    try:
        identity = _identity(conn, request)
        return sandbox_break_glass(
            conn, identity, payload.get("tenant_id"), payload.get("reason", ""),
            payload.get("minutes"),
        )
    finally:
        conn.close()


@app.post("/api/sandbox/audit/append")
def sandbox_audit_append(payload: dict[str, Any] = Body(...)):
    return sandbox_append_audit(payload)


@app.post("/api/sandbox/verify-audit")
def sandbox_audit_verify(payload: dict[str, Any] = Body(...)):
    return sandbox_verify_audit(payload.get("entries") or [])


# ---- Pure, non-persisting evaluation endpoints (sandbox rule explorers) ----

@app.post("/api/evaluate/gfe")
def eval_gfe(payload: dict[str, Any] = Body(...)):
    return evaluate_gfe(
        patient=payload.get("patient") or {},
        booking_date=payload.get("booking_date"),
        scheduled_date=payload.get("scheduled_date"),
        request_date=payload.get("request_date"),
        gfe_provided_on=payload.get("gfe_provided_on"),
        as_of=payload.get("as_of"),
    )


@app.post("/api/evaluate/licence")
def eval_licence(payload: dict[str, Any] = Body(...)):
    return evaluate_licence_match(
        modality=payload.get("modality", "video"),
        patient_state=payload.get("patient_state", ""),
        licence=payload.get("licence"),
        as_of=payload.get("as_of"),
    )


@app.post("/api/evaluate/payer")
def eval_payer(payload: dict[str, Any] = Body(...)):
    return evaluate_payer_enrollment(
        insurance_type=payload.get("insurance_type", "insured"),
        payer_id=payload.get("payer_id"),
        enrollments=payload.get("enrollments") or [],
        as_of=payload.get("as_of"),
    )


@app.post("/api/evaluate/medicare")
def eval_medicare(payload: dict[str, Any] = Body(...)):
    return evaluate_medicare_mnt(
        first_session_year=int(payload.get("first_session_year", 2026)),
        service_year=int(payload.get("service_year", 2026)),
        used_minutes=int(payload.get("used_minutes", 0)),
        session_minutes=int(payload.get("session_minutes", 60)),
        referral_expires_on=payload.get("referral_expires_on"),
        as_of=payload.get("as_of"),
    )


@app.post("/api/evaluate/record-access")
def eval_record_access(payload: dict[str, Any] = Body(...)):
    return evaluate_record_access(
        requested_on=payload.get("requested_on"),
        as_of=payload.get("as_of"),
        extension_requested_on=payload.get("extension_requested_on"),
        extension_written_reason=payload.get("extension_written_reason"),
        extensions_used=int(payload.get("extensions_used", 0)),
        fulfilled_on=payload.get("fulfilled_on"),
    )


@app.post("/api/evaluate/consent")
def eval_consent(payload: dict[str, Any] = Body(...)):
    return evaluate_consent(
        consent_notifications=bool(payload.get("consent_notifications")),
        opted_out=bool(payload.get("opted_out")),
    )


@app.post("/api/evaluate/unsigned-note")
def eval_unsigned_note(payload: dict[str, Any] = Body(...)):
    return evaluate_unsigned_note(
        appointment_at=payload.get("appointment_at"),
        note_signed_at=payload.get("note_signed_at"),
        now=payload.get("now"),
    )


@app.post("/api/evaluate/message-sla")
def eval_message_sla(payload: dict[str, Any] = Body(...)):
    return evaluate_message_ack_sla(
        message_type=payload.get("message_type", "clinical"),
        received_at=payload.get("received_at"),
        acked_at=payload.get("acked_at"),
        as_of=payload.get("as_of"),
    )


@app.post("/api/evaluate/triage")
def eval_triage(payload: dict[str, Any] = Body(...)):
    out = classify_message(payload.get("body", ""))
    out["emergency_notice"] = emergency_notice()
    out["synthetic_banner"] = CONFIG["demo"]["synthetic_banner"]
    return out


@app.post("/api/evaluate/intake")
def eval_intake(payload: dict[str, Any] = Body(...)):
    return extract_intake(
        payload.get("source_text", ""),
        claimed_values=payload.get("claimed_values"),
        as_of=payload.get("as_of"),
    )


@app.post("/api/evaluate/vendor-gate")
def eval_vendor_gate(payload: dict[str, Any] = Body(...)):
    return evaluate_vendor_gate(
        feature_name=payload.get("feature_name", "Feature"),
        vendor_name=payload.get("vendor_name", "Vendor"),
        vendor_category=payload.get("vendor_category", "cloud"),
        tenant_baa_status=payload.get("tenant_baa_status", "signed"),
        vendor_baa=payload.get("vendor_baa"),
    )


@app.post("/api/evaluate/data-use-gate")
def eval_data_use_gate(payload: dict[str, Any] = Body(...)):
    return evaluate_data_use_gate(
        purpose=payload.get("purpose", "model_improvement"),
        data_use_permission=bool(payload.get("data_use_permission")),
        deidentified=bool(payload.get("deidentified")),
    )


@app.post("/api/evaluate/rule-pack")
def eval_rule_pack(payload: dict[str, Any] = Body(...)):
    return evaluate_rule_pack_activation(
        pack=payload.get("pack") or {},
        signer=payload.get("signer"),
        owner_only_signoff=bool(payload.get("owner_only_signoff", False)),
    )


# ---- Static frontend (built Vite app) ----
FRONTEND_DIST = ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
else:
    @app.get("/")
    def root_placeholder():
        return {
            "name": "practice-ops-demo",
            "message": "Frontend build not found. Run the Vite build in frontend/ (see README).",
            "banner": CONFIG["demo"]["banner"],
            "api": "/docs",
        }

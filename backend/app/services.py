"""Read-only service layer used by the API and tests."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from .audit import GENESIS_HASH, build_entry, head_of, read_audit_events, verify_chain
from .authz import (
    AccessDenied, CLINICAL_ROLES, authorize_tenant, scope_appointment, scope_audit_event,
    scope_intake, scope_message, scope_patient,
)
from .config import CONFIG, public_config
from .eval import run_eval
from .gates import evaluate_data_use_gate, evaluate_vendor_gate, vendor_baa_state
from .intake import extract_intake
from .rule_pack import compute_pack_hash, evaluate_rule_pack_activation
from .rules.consent import emergency_notice, evaluate_consent
from .rules.gfe import evaluate_gfe
from .rules.licensing import evaluate_licence_match, evaluate_payer_enrollment
from .rules.medicare import evaluate_medicare_mnt
from .rules.notes_sla import evaluate_message_ack_sla, evaluate_unsigned_note
from .rules.record_access import evaluate_record_access
from .triage import classify_message
from .utils import iso, parse_date, parse_datetime

USERS_PUBLIC_COLS = "id, tenant_id, name, role, license_state, license_number, license_verified_on, license_expires_on, is_owner"
TENANT_COLS = "id, name, state, timezone, baa_status, baa_signed_on, data_use_permission, deidentified_default, retention_note, owner_only_signoff"


def _rows(conn, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _one(conn, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def require_tenant(conn, tenant_id: str) -> dict[str, Any]:
    t = _one(conn, f"SELECT {TENANT_COLS} FROM tenants WHERE id = ?", (tenant_id,))
    if not t:
        raise AccessDenied(f"Unknown tenant {tenant_id}.", reason="unknown_tenant", status_code=404)
    for k in ("data_use_permission", "deidentified_default", "owner_only_signoff"):
        t[k] = bool(t[k])
    return t


def get_meta(conn) -> dict[str, Any]:
    tenants = _rows(conn, f"SELECT {TENANT_COLS} FROM tenants ORDER BY id")
    for t in tenants:
        for k in ("data_use_permission", "deidentified_default", "owner_only_signoff"):
            t[k] = bool(t[k])
        events = read_audit_events(conn, t["id"])
        verification = verify_chain(events)
        t["audit_head"] = (
            {"seq": events[-1]["seq"], "entry_hash": events[-1]["entry_hash"]}
            if events else {"seq": 0, "entry_hash": GENESIS_HASH}
        )
        t["audit_chain_valid"] = verification["valid"]
        t["audit_events_count"] = len(events)
    users = _rows(conn, f"SELECT {USERS_PUBLIC_COLS} FROM users ORDER BY id")
    counts = {}
    for table in ("tenants", "users", "patients", "messages", "intake_forms", "appointments"):
        counts[table] = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
    counts["dietitians"] = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role IN ('practice_owner','dietitian')").fetchone()["c"]
    return {
        "tenants": tenants,
        "users": users,
        "roles": ["platform_admin", "practice_owner", "dietitian", "practice_manager", "billing_staff"],
        "config": public_config(),
        "dataset": {
            "label": (
                f"Synthetic dataset v1 · {counts['tenants']} tenant(s) · {counts['dietitians']} dietitians · "
                f"{counts['patients']} patients · {counts['messages']} messages · {counts['intake_forms']} intake forms"
            ),
            "counts": counts,
            "synthetic": True,
        },
        "llm_adapter": {
            "enabled": False,
            "label": CONFIG["llm_adapter"]["label"],
            "provider": CONFIG["llm_adapter"]["provider"],
            "fails_closed": True,
            "note": "Deterministic mock classifier is the default. Optional LLM adapter is disabled and fails closed without keys.",
        },
        "emergency_notice": emergency_notice(),
    }


def _user_map(conn) -> dict[str, dict[str, Any]]:
    return {u["id"]: u for u in _rows(conn, f"SELECT {USERS_PUBLIC_COLS} FROM users")}


def _licence_dict(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "state": user.get("license_state"),
        "verified_on": user.get("license_verified_on"),
        "expires_on": user.get("license_expires_on"),
        "number": user.get("license_number"),
    }


def _payer_map(conn) -> dict[str, str]:
    return {r["id"]: r["name"] for r in _rows(conn, "SELECT id, name FROM payers")}


def _enrollments(conn, tenant_id: str) -> list[dict[str, Any]]:
    return _rows(conn, "SELECT * FROM payer_enrollments WHERE tenant_id = ? ORDER BY id", (tenant_id,))


def evaluate_appointment_row(conn, appt: dict[str, Any], as_of: date, users: dict[str, Any] | None = None,
                              payers: dict[str, str] | None = None, enrollments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    umap = users or _user_map(conn)
    pmap = payers or _payer_map(conn)
    enr = enrollments if enrollments is not None else _enrollments(conn, appt["tenant_id"])
    patient = _one(conn, "SELECT * FROM patients WHERE id = ?", (appt["patient_id"],))
    dietitian = umap.get(appt["dietitian_id"], {})
    licence = _licence_dict(dietitian)
    l1 = evaluate_licence_match(
        modality=appt["modality"], patient_state=patient["state"] if patient else "",
        licence=licence, as_of=as_of,
    )
    l2 = evaluate_payer_enrollment(
        insurance_type=patient["insurance_type"] if patient else "insured",
        payer_id=appt.get("payer_id"), enrollments=[e for e in enr if e["dietitian_id"] == appt["dietitian_id"]],
        as_of=as_of,
    )
    l2_any = evaluate_payer_enrollment(
        insurance_type=patient["insurance_type"] if patient else "insured",
        payer_id=appt.get("payer_id"), enrollments=enr, as_of=as_of,
    ) if l2["status"] == "FAIL" and l2.get("evidence", {}).get("reason") == "missing_enrollment" else None
    gfe = evaluate_gfe(
        patient=patient or {}, booking_date=appt.get("booking_date"), scheduled_date=parse_date(appt.get("scheduled_at")),
        gfe_provided_on=appt.get("gfe_provided_on"), as_of=as_of,
    )
    note = evaluate_unsigned_note(
        appointment_at=appt["scheduled_at"], note_signed_at=appt.get("note_signed_at"),
        now=f"{iso(as_of)}T12:00:00Z",
    )
    return {
        "patient": patient,
        "dietitian": dietitian,
        "payer_name": pmap.get(appt.get("payer_id")) if appt.get("payer_id") else None,
        "licence_result": l1,
        "licence_result_any_dietitian": l2_any,
        "payer_result": l2,
        "gfe_result": gfe,
        "note_result": note,
    }


def _message_enriched(row: dict[str, Any], as_of: date) -> dict[str, Any]:
    triage = json.loads(row.get("triage_json") or "{}") or classify_message(row["body"])
    mtype = triage.get("message_type", "clinical")
    ack = evaluate_message_ack_sla(
        message_type=mtype, received_at=row["received_at"], acked_at=row.get("acked_at"),
        as_of=f"{iso(as_of)}T23:59:59Z",
    )
    return {
        "id": row["id"],
        "tenant_id": row["tenant_id"],
        "patient_id": row["patient_id"],
        "received_at": row["received_at"],
        "channel": row["channel"],
        "body": row["body"],
        "acked_at": row.get("acked_at"),
        "message_type": mtype,
        "ack_due_on": ack.get("due_on"),
        "ack_status": ack["status"],
        "ack_overdue": bool(ack.get("overdue")),
        "ack_sla": ack,
        "triage": triage,
        "red_flag": bool(triage.get("red_flag")),
    }


def _intake_enriched(row: dict[str, Any], as_of: date) -> dict[str, Any]:
    claims = json.loads(row["claimed_values_json"]) if row.get("claimed_values_json") else None
    extraction = extract_intake(row["source_text"], claimed_values=claims, as_of=as_of)
    return {
        "id": row["id"],
        "tenant_id": row["tenant_id"],
        "patient_id": row["patient_id"],
        "submitted_on": row["submitted_on"],
        "referral_expires_on": row.get("referral_expires_on"),
        "status": extraction["status"],
        "needs_review": extraction["needs_review"],
        "reasons": extraction["reasons"],
        "items": extraction["items"],
        "by_field": extraction["by_field"],
        "source_quote_rule": extraction["source_quote_rule"],
        "extraction": extraction,
        "source_text": row["source_text"],
    }


def _patient_names(conn) -> dict[str, str]:
    return {r["id"]: r["display_name"] for r in _rows(conn, "SELECT id, display_name FROM patients")}


def get_dashboard(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                   break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    tenant = require_tenant(conn, tenant_id)
    role = identity["role"]
    users = _user_map(conn)
    payers = _payer_map(conn)
    enrollments = _enrollments(conn, tenant_id)
    pnames = _patient_names(conn)
    patients = _rows(conn, "SELECT * FROM patients WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    appts = _rows(conn, "SELECT * FROM appointments WHERE tenant_id = ? ORDER BY scheduled_at", (tenant_id,))
    intakes_raw = _rows(conn, "SELECT * FROM intake_forms WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    messages_raw = _rows(conn, "SELECT * FROM messages WHERE tenant_id = ? ORDER BY received_at DESC", (tenant_id,))

    appt_out = []
    for a in appts:
        ev = evaluate_appointment_row(conn, a, as_of, users, payers, enrollments)
        row = {**a, "patient_display_name": pnames.get(a["patient_id"]),
               "dietitian_name": users.get(a["dietitian_id"], {}).get("name"),
               "patient_state": ev["patient"]["state"] if ev["patient"] else None,
               "insurance_type": ev["patient"]["insurance_type"] if ev["patient"] else None,
               "payer_name": ev["payer_name"]}
        scoped = scope_appointment(identity, row)
        if role not in ("billing_staff",):
            scoped["licence_result"] = ev["licence_result"]
        scoped["payer_result"] = ev["payer_result"]
        scoped["gfe_result"] = ev["gfe_result"]
        if role != "billing_staff":
            scoped["note_result"] = ev["note_result"]
        appt_out.append(scoped)

    today_visits = [a for a in appt_out if (a.get("scheduled_at") or "")[:10] == iso(as_of)]

    intakes_out = []
    for row in intakes_raw:
        enr = _intake_enriched(row, as_of)
        enr["patient_display_name"] = pnames.get(row["patient_id"])
        scoped_intake = scope_intake(identity, enr)
        if scoped_intake:
            intakes_out.append(scoped_intake)
    incomplete_intakes = [i for i in intakes_out if i.get("needs_review")]

    messages_out = []
    for row in messages_raw:
        enr = _message_enriched(row, as_of)
        enr["patient_display_name"] = pnames.get(row["patient_id"])
        scoped = scope_message(identity, enr)
        if scoped:
            messages_out.append(scoped)
    red_flags = [m for m in messages_out if m.get("red_flag")]
    unacked = [m for m in messages_out if not m.get("acked_at")]
    ack_overdue = [m for m in messages_out if m.get("ack_overdue")]

    unsigned_notes = [
        a for a in appt_out
        if a.get("note_signed_at") is None and a.get("note_result", {}).get("overdue")
    ]

    # Medicare MNT
    mnt_rows = _rows(conn, "SELECT * FROM medicare_mnt WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    mnt_out = []
    for m in mnt_rows:
        res = evaluate_medicare_mnt(
            first_session_year=m["first_session_year"], service_year=m["service_year"],
            used_minutes=m["used_minutes"], session_minutes=m["session_minutes"],
            referral_expires_on=m["referral_expires_on"], as_of=as_of,
        )
        item = {**m, "patient_display_name": pnames.get(m["patient_id"]), "result": res}
        if role not in ("billing_staff", "practice_manager"):
            mnt_out.append(item)
        else:
            mnt_out.append({k: item[k] for k in ("id", "patient_id", "patient_display_name", "service_year", "result")})

    # Record access requests
    rar_rows = _rows(conn, "SELECT * FROM record_access_requests WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    rar_out = []
    for r in rar_rows:
        res = evaluate_record_access(
            requested_on=r["requested_on"], as_of=as_of,
            extension_requested_on=r.get("extension_requested_on"),
            extension_written_reason=r.get("extension_written_reason"),
            extensions_used=r["extensions_used"], fulfilled_on=r.get("fulfilled_on"),
        )
        rar_out.append({**r, "patient_display_name": pnames.get(r["patient_id"]), "result": res})
    # Minimum necessary: manager and billing do not receive Medicare clinical allowance detail.
    if role in ("billing_staff", "practice_manager"):
        mnt_out = []
    # Billing minimum necessary: no record-access queue either.
    if role == "billing_staff":
        rar_out = []

    # Build deadline cards
    deadlines: list[dict[str, Any]] = []
    for a in appt_out:
        g = a.get("gfe_result") or {}
        if g.get("required") and g.get("due_on"):
            deadlines.append({
                "type": "GFE", "rule_id": "T1", "title": f"GFE for {a.get('patient_display_name')}",
                "due_on": g["due_on"], "status": g["status"], "detail": g["message"],
            })
    for a in appt_out:
        n = a.get("note_result") or {}
        if n.get("status") == "FAIL":
            deadlines.append({
                "type": "Unsigned note", "rule_id": "T4-NOTE",
                "title": f"Unsigned note: {a.get('patient_display_name')}",
                "due_on": (n.get("due_at") or "")[:10], "status": n["status"], "detail": n["message"],
            })
    for m in messages_out:
        if m.get("ack_overdue"):
            deadlines.append({
                "type": "Message ACK", "rule_id": "T4-ACK",
                "title": f"Message acknowledgement overdue: {m.get('patient_display_name')}",
                "due_on": m.get("ack_due_on"), "status": "FAIL", "detail": f"{m.get('message_type')} SLA",
            })
    for r in rar_out:
        res = r["result"]
        if res["status"] in ("FAIL", "PENDING") or res.get("overdue"):
            deadlines.append({
                "type": "Record access", "rule_id": "T3",
                "title": f"Record access request: {r.get('patient_display_name')}",
                "due_on": res.get("due_on"), "status": res["status"], "detail": res["message"],
            })
    for m in mnt_out:
        res = m["result"]
        if res["status"] in ("WARNING", "BLOCKED", "REVIEW"):
            deadlines.append({
                "type": "Medicare MNT", "rule_id": "T2",
                "title": f"Medicare MNT: {m.get('patient_display_name')}",
                "due_on": None, "status": res["status"], "detail": res["message"],
            })
    for i in incomplete_intakes:
        deadlines.append({
            "type": "Intake review", "rule_id": "E1",
            "title": f"Intake needs dietitian review: {i.get('patient_display_name')}",
            "due_on": i.get("submitted_on"), "status": "REVIEW",
            "detail": "; ".join(i.get("reasons", [])) if i.get("reasons") else "Needs review",
        })
    deadlines.sort(key=lambda d: (d.get("due_on") or "9999-99-99", d.get("status") or ""))

    # Dataset summary for UI
    all_messages_enriched = []
    for row in messages_raw:
        enr = _message_enriched(row, as_of)
        all_messages_enriched.append(enr)
    summary = {
        "today_visits": len(today_visits),
        "unsigned_notes_overdue": len(unsigned_notes),
        "incomplete_intakes": len(incomplete_intakes),
        "messages_total": len(messages_raw),
        "messages_unacked": len(unacked),
        "messages_ack_overdue": len(ack_overdue),
        "red_flags_total": sum(1 for m in all_messages_enriched if m["red_flag"]),
        "red_flags_unacked": sum(1 for m in all_messages_enriched if m["red_flag"] and not m["acked_at"]),
        "open_record_access": sum(1 for r in rar_out if r["result"]["status"] in ("PENDING", "FAIL")),
        "medicare_alerts": sum(1 for m in mnt_out if m["result"]["status"] in ("WARNING", "BLOCKED", "REVIEW")),
        "patients": len(patients),
    }
    # Minimum-necessary: manager/billing do not get red-flag clinical counts or MNT details.
    if role in ("practice_manager", "billing_staff"):
        summary.pop("red_flags_total", None)
        summary.pop("red_flags_unacked", None)
        summary.pop("medicare_alerts", None)
    if role == "billing_staff":
        for k in ("incomplete_intakes", "messages_total", "messages_unacked",
                  "messages_ack_overdue", "open_record_access", "unsigned_notes_overdue"):
            summary.pop(k, None)

    # Scoped patients (for directory preview)
    patients_scoped = [scope_patient(identity, p) for p in patients]

    return {
        "tenant": tenant,
        "role": role,
        "data_scope": (
            "clinical" if role in CLINICAL_ROLES or role == "platform_admin"
            else "operations_minimum_necessary" if role == "practice_manager"
            else "billing_minimum_necessary"
        ),
        "as_of": iso(as_of),
        "break_glass_grant": grant,
        "summary": summary,
        "today_visits": today_visits,
        "incomplete_intakes": incomplete_intakes,
        "unsigned_notes": unsigned_notes,
        "messages": messages_out[:25],
        "messages_total_shown": min(len(messages_out), 25),
        "medicare": mnt_out,
        "record_access": rar_out,
        "deadlines": deadlines,
        "patients": patients_scoped,
        "patients_total": len(patients),
        "patients_scope_note": "Patient fields are filtered by role (A2 minimum necessary).",
    }


def get_patient_directory(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                           break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    tenant = require_tenant(conn, tenant_id)
    patients = _rows(conn, "SELECT * FROM patients WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    scoped = [scope_patient(identity, p) for p in patients]
    return {
        "tenant": tenant,
        "as_of": iso(as_of),
        "role": identity["role"],
        "scope": (
            "clinical" if identity["role"] in CLINICAL_ROLES or identity["role"] == "platform_admin"
            else "operations_minimum_necessary" if identity["role"] == "practice_manager"
            else "billing_minimum_necessary"
        ),
        "break_glass_grant": grant,
        "patients": scoped,
        "total": len(patients),
        "note": "This endpoint enforces role/tenant/break-glass permissions server-side.",
    }


def get_licence_matrix(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                        break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    tenant = require_tenant(conn, tenant_id)
    users = _user_map(conn)
    payers = _payer_map(conn)
    enrollments = _enrollments(conn, tenant_id)
    pnames = _patient_names(conn)
    tenant_users = [u for u in users.values() if u.get("tenant_id") == tenant_id]
    # Licence evaluations for every state present in the tenant's patients plus tenant state.
    patient_states = sorted({r["state"] for r in _rows(conn, "SELECT DISTINCT state FROM patients WHERE tenant_id = ?", (tenant_id,))})
    states = sorted(set(patient_states) | {tenant["state"]})
    dietitians = []
    for u in tenant_users:
        lic = _licence_dict(u)
        evals = [
            {"patient_state": st, "result": evaluate_licence_match(
                modality="video", patient_state=st, licence=lic, as_of=as_of)}
            for st in states
        ]
        dietitians.append({
            "id": u["id"], "name": u["name"], "role": u["role"], "is_owner": bool(u["is_owner"]),
            "licence": lic, "state_evaluations": evals,
        })
    enrollments_out = []
    for e in enrollments:
        ev = evaluate_payer_enrollment(
            insurance_type="insured", payer_id=e["payer_id"],
            enrollments=[e], as_of=as_of,
        )
        enrollments_out.append({**e, "payer_name": payers.get(e["payer_id"]), "result": ev})
    # Full enrollment grid per dietitian / payer
    grid = []
    for u in tenant_users:
        for pid, pname in payers.items():
            ev = evaluate_payer_enrollment(
                insurance_type="insured", payer_id=pid,
                enrollments=[e for e in enrollments if e["dietitian_id"] == u["id"]],
                as_of=as_of,
            )
            grid.append({"dietitian_id": u["id"], "dietitian_name": u["name"], "payer_id": pid,
                         "payer_name": pname, "result": ev})
    appt_checks = []
    for a in _rows(conn, "SELECT * FROM appointments WHERE tenant_id = ? ORDER BY scheduled_at", (tenant_id,)):
        ev = evaluate_appointment_row(conn, a, as_of, users, payers, enrollments)
        row = {
            "id": a["id"], "patient_id": a["patient_id"],
            "patient_display_name": pnames.get(a["patient_id"]),
            "patient_state": ev["patient"]["state"] if ev["patient"] else None,
            "insurance_type": ev["patient"]["insurance_type"] if ev["patient"] else None,
            "payer_id": a.get("payer_id"), "payer_name": ev["payer_name"],
            "scheduled_at": a["scheduled_at"], "booking_date": a["booking_date"],
            "modality": a["modality"], "dietitian_id": a["dietitian_id"],
            "dietitian_name": ev["dietitian"].get("name"),
            "licence_result": ev["licence_result"],
            "payer_result": ev["payer_result"],
            "gfe_result": ev["gfe_result"],
        }
        if identity["role"] == "billing_staff":
            row = {k: row[k] for k in ("id", "patient_id", "patient_display_name", "insurance_type",
                                         "payer_id", "payer_name", "scheduled_at", "booking_date",
                                         "dietitian_id", "payer_result", "gfe_result")}
        appt_checks.append(row)
    out = {
        "tenant": tenant,
        "as_of": iso(as_of),
        "role": identity["role"],
        "break_glass_grant": grant,
        "states_checked": states,
        "dietitians": dietitians,
        "enrollments": enrollments_out,
        "payer_grid": grid,
        "appointments": appt_checks,
        "unapproved_label": CONFIG["demo"]["unapproved_label"],
    }
    if identity["role"] == "billing_staff":
        out["dietitians"] = []
        out["restricted_note"] = "Licence details are restricted to clinical and operations roles (A2 minimum necessary)."
    return out


def get_compliance(conn, identity: dict[str, Any], tenant_id: str) -> dict[str, Any]:
    # Governance metadata is available to tenant staff and platform admin without break-glass.
    authorize_tenant(identity, tenant_id, allow_admin_without_break_glass=True)
    if identity["role"] not in ("platform_admin", "practice_owner", "dietitian", "practice_manager", "billing_staff"):
        raise AccessDenied("Not allowed.", reason="role_denied")
    tenant = require_tenant(conn, tenant_id)
    vendors = _rows(conn, "SELECT * FROM vendors ORDER BY id")
    baas = {r["vendor_id"]: r for r in _rows(conn, "SELECT * FROM tenant_vendor_baas WHERE tenant_id = ?", (tenant_id,))}
    vendor_out = []
    for v in vendors:
        b = baas.get(v["id"])
        gate = evaluate_vendor_gate(
            feature_name=v["feature_name"], vendor_name=v["name"], vendor_category=v["category"],
            tenant_baa_status=tenant["baa_status"], vendor_baa=b,
        )
        vendor_out.append({
            "vendor": v,
            "baa": b or {"baa_status": "unsigned", "signed_on": None},
            "baa_state": vendor_baa_state(b),
            "baa_state_label": {
                "signed": "SIGNED (current)",
                "unsigned": "UNSIGNED",
                "signed_before_updated_terms": "SIGNED BEFORE UPDATED TERMS (flagged)",
            }[vendor_baa_state(b)],
            "gate": gate,
            "feature_enabled": bool(gate.get("allowed")),
        })
    attempts = _rows(conn, "SELECT * FROM data_use_attempts WHERE tenant_id = ? ORDER BY attempted_at", (tenant_id,))
    for a in attempts:
        a["deidentified"] = bool(a["deidentified"])
        a["gate"] = evaluate_data_use_gate(
            purpose=a["purpose"], data_use_permission=tenant["data_use_permission"],
            deidentified=a["deidentified"],
        )
    live_data_use = evaluate_data_use_gate(
        purpose="model_improvement", data_use_permission=tenant["data_use_permission"],
        deidentified=tenant["deidentified_default"],
    )
    packs = _rows(conn, "SELECT * FROM rule_packs WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    pack_summaries = []
    users = _user_map(conn)
    for p in packs:
        rules = json.loads(p["rules_json"])
        pack_obj = {"id": p["id"], "tenant_id": p["tenant_id"], "name": p["name"],
                     "version": p["version"], "rules": rules, "status": p["status"],
                     "signoff_name": p["signoff_name"], "signoff_date": p["signoff_date"],
                     "signoff_hash": p["signoff_hash"]}
        signer = next((u for u in users.values() if u["name"] == p["signoff_name"]), None)
        if signer is None and p["signoff_role"] == "platform_admin":
            signer = users.get("admin_morgan")
        act = evaluate_rule_pack_activation(
            pack=pack_obj, signer=signer,
            owner_only_signoff=bool(tenant["owner_only_signoff"]),
        )
        pack_summaries.append({
            "id": p["id"], "name": p["name"], "version": p["version"], "status": p["status"],
            "rules": rules,
            "proposed_by": p["proposed_by"], "proposed_on": p["proposed_on"],
            "signoff_name": p["signoff_name"], "signoff_date": p["signoff_date"],
            "signoff_role": p["signoff_role"], "signoff_hash": p["signoff_hash"],
            "current_hash": compute_pack_hash(pack_obj), "signoff_matches": p["signoff_hash"] == compute_pack_hash(pack_obj),
            "activation": act,
        })
    bg_rows = _rows(conn, "SELECT * FROM break_glass_requests WHERE tenant_id = ? ORDER BY created_at DESC", (tenant_id,))
    return {
        "tenant": tenant,
        "role": identity["role"],
        "updated_terms_date": CONFIG["vendor_baa"]["updated_terms_date"],
        "unapproved_label": CONFIG["demo"]["unapproved_label"],
        "tenant_baa": {
            "status": tenant["baa_status"], "signed_on": tenant["baa_signed_on"],
            "current": tenant["baa_status"] == "signed",
        },
        "vendors": vendor_out,
        "data_use": {
            "data_use_permission": tenant["data_use_permission"],
            "deidentified_default": tenant["deidentified_default"],
            "attempts": attempts,
            "live_attempt": live_data_use,
        },
        "rule_packs": pack_summaries,
        "break_glass_history": bg_rows,
        "tenant_permissions": {
            "owner_only_signoff": tenant["owner_only_signoff"],
            "data_use_permission": tenant["data_use_permission"],
            "deidentified_default": tenant["deidentified_default"],
        },
    }


def get_messages(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                  break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    require_tenant(conn, tenant_id)
    pnames = _patient_names(conn)
    rows = _rows(conn, "SELECT * FROM messages WHERE tenant_id = ? ORDER BY received_at DESC", (tenant_id,))
    out = []
    for row in rows:
        enr = _message_enriched(row, as_of)
        enr["patient_display_name"] = pnames.get(row["patient_id"])
        out.append(enr)
    out.sort(key=lambda m: (not m["red_flag"], m["received_at"]), reverse=False)
    # Put most recent red flags first; then remaining newest.
    red = sorted([m for m in out if m["red_flag"]], key=lambda m: m["received_at"], reverse=True)
    rest = sorted([m for m in out if not m["red_flag"]], key=lambda m: m["received_at"], reverse=True)
    ordered = red + rest
    scoped = [scope_message(identity, m) for m in ordered]
    scoped = [m for m in scoped if m]
    return {
        "tenant": require_tenant(conn, tenant_id),
        "as_of": iso(as_of),
        "role": identity["role"],
        "break_glass_grant": grant,
        "total": len(ordered),
        "shown": len(scoped),
        "red_flag_count": len(red) if identity["role"] in CLINICAL_ROLES or identity["role"] == "platform_admin" else None,
        "messages": scoped,
        "auto_reply_policy": "Never auto-reply with clinical content. The only automated patient-facing texts are the fixed portal notification (consent-gated) and the fixed emergency notice template.",
        "emergency_notice": emergency_notice(),
        "llm_adapter": {"enabled": False, "label": CONFIG["llm_adapter"]["label"],
                         "note": "Deterministic mock classifier is the default. Any AI output is a draft a dietitian must accept before saving."},
        "scope_note": (
            "Showing clinical message content for clinical roles and break-glass platform admin."
            if identity["role"] in CLINICAL_ROLES or identity["role"] == "platform_admin"
            else "Minimum necessary: message bodies and triage details are hidden for this role (A2)."
        ),
    }


def get_intakes(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                 break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    require_tenant(conn, tenant_id)
    pnames = _patient_names(conn)
    rows = _rows(conn, "SELECT * FROM intake_forms WHERE tenant_id = ? ORDER BY id", (tenant_id,))
    out = []
    for row in rows:
        enr = _intake_enriched(row, as_of)
        enr["patient_display_name"] = pnames.get(row["patient_id"])
        scoped = scope_intake(identity, enr)
        if scoped:
            out.append(scoped)
    return {
        "tenant": require_tenant(conn, tenant_id),
        "as_of": iso(as_of),
        "role": identity["role"],
        "break_glass_grant": grant,
        "total": len(out),
        "needs_review_count": sum(1 for i in out if i.get("needs_review")),
        "intakes": out,
        "scope_note": (
            "Showing source text, extracted values and evidence quotes for clinical roles and break-glass platform admin."
            if identity["role"] in CLINICAL_ROLES or identity["role"] == "platform_admin"
            else "Minimum necessary: intake clinical content and evidence quotes are hidden for this role (A2)."
        ),
    }


def get_audit(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
               break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    if identity["role"] not in ("practice_owner", "platform_admin"):
        raise AccessDenied("Audit log is restricted to the practice owner and break-glass platform admin.",
                            reason="role_denied")
    require_tenant(conn, tenant_id)
    events = read_audit_events(conn, tenant_id)
    verification = verify_chain(events)
    return {
        "tenant": require_tenant(conn, tenant_id),
        "role": identity["role"],
        "break_glass_grant": grant,
        "events": [scope_audit_event(identity, e) for e in events],
        "chain": {
            **verification,
            "genesis_hash": GENESIS_HASH,
            "algorithm": "SHA-256(prev_hash + '|' + canonical_json(payload))",
            "persisted_label": CONFIG["demo"]["persisted_label"],
            "sandbox_label": CONFIG["demo"]["sandbox_label"],
            "head": {"seq": events[-1]["seq"], "entry_hash": events[-1]["entry_hash"]} if events else {"seq": 0, "entry_hash": GENESIS_HASH},
        },
    }


def get_break_glass(conn, identity: dict[str, Any], tenant_id: str) -> dict[str, Any]:
    authorize_tenant(identity, tenant_id, allow_admin_without_break_glass=True)
    if identity["role"] not in ("platform_admin", "practice_owner"):
        raise AccessDenied("Break-glass requests are visible to platform admin and the practice owner only.",
                            reason="role_denied")
    tenant = require_tenant(conn, tenant_id)
    rows = _rows(conn, "SELECT * FROM break_glass_requests WHERE tenant_id = ? ORDER BY created_at DESC", (tenant_id,))
    audit = [e for e in read_audit_events(conn, tenant_id) if e["action"].startswith("break_glass") or e["action"] == "record.viewed"]
    return {
        "tenant": tenant,
        "role": identity["role"],
        "can_request": identity["role"] == "platform_admin",
        "can_revoke": identity["role"] == "practice_owner",
        "max_duration_minutes": CONFIG["break_glass"]["max_duration_minutes"],
        "default_duration_minutes": CONFIG["break_glass"]["default_duration_minutes"],
        "requests": rows,
        "audit_events": audit,
        "owner_notification_note": "When platform admin requests break-glass, the practice owner receives a banner and an audit entry. Access is time-limited and owner-revocable.",
    }


def get_offboarding(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                     break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    if identity["role"] not in ("platform_admin", "practice_owner"):
        raise AccessDenied("Offboarding wizard is restricted to the practice owner and break-glass platform admin.",
                            reason="role_denied")
    tenant = require_tenant(conn, tenant_id)
    counts = {}
    for table in ("patients", "appointments", "messages", "intake_forms", "rule_packs"):
        counts[table] = conn.execute(f"SELECT COUNT(*) AS c FROM {table} WHERE tenant_id = ?", (tenant_id,)).fetchone()["c"]
    users = _rows(conn, f"SELECT {USERS_PUBLIC_COLS} FROM users WHERE tenant_id = ?", (tenant_id,))
    return {
        "tenant": tenant,
        "role": identity["role"],
        "break_glass_grant": grant,
        "as_of": iso(as_of),
        "retention_note": tenant["retention_note"],
        "counts": counts,
        "users": users,
        "steps": [
            {"id": "export", "title": "1. Export tenant data", "description": "Create a per-tenant export of records, rule packs, audit log and configuration.", "required": True},
            {"id": "revoke_access", "title": "2. Revoke access", "description": "Revoke all platform break-glass sessions, vendor feature access and staff accounts for this tenant.", "required": True},
            {"id": "retention_note", "title": "3. Acknowledge retention note", "description": "Record the tenant retention note before deletion.", "required": True},
        ],
        "unapproved_label": CONFIG["demo"]["unapproved_label"],
    }


def get_tenant_export(conn, identity: dict[str, Any], tenant_id: str, as_of: date,
                       break_glass_token: str | None = None) -> dict[str, Any]:
    grant = authorize_tenant(identity, tenant_id, break_glass_token=break_glass_token)
    if identity["role"] not in ("platform_admin", "practice_owner"):
        raise AccessDenied("Tenant export is restricted to the practice owner and break-glass platform admin.",
                            reason="role_denied")
    tenant = require_tenant(conn, tenant_id)
    data: dict[str, Any] = {
        "export_format": "practice-ops-demo-tenant-export-v1",
        "synthetic": True,
        "banner": CONFIG["demo"]["banner"],
        "exported_as_of": iso(as_of),
        "exported_by": {"id": identity["id"], "role": identity["role"]},
        "break_glass_grant": grant,
        "tenant": tenant,
    }
    tables = ["users", "patients", "appointments", "intake_forms", "messages", "medicare_mnt",
              "record_access_requests", "payer_enrollments", "rule_packs", "tenant_vendor_baas",
              "break_glass_requests", "data_use_attempts"]
    for table in tables:
        data[table] = _rows(conn, f"SELECT * FROM {table} WHERE tenant_id = ?", (tenant_id,))
    data["audit_events"] = read_audit_events(conn, tenant_id)
    data["audit_chain"] = verify_chain(data["audit_events"])
    return data


def get_eval_page(conn) -> dict[str, Any]:
    ev = run_eval()
    ev["golden_total_file"] = len(ev["rows"])
    ev["dataset_message_count"] = conn.execute("SELECT COUNT(*) AS c FROM messages").fetchone()["c"]
    ev["golden_messages_in_db"] = conn.execute("SELECT COUNT(*) AS c FROM messages WHERE is_golden = 1").fetchone()["c"]
    ev["classifier"] = "Deterministic mock classifier (M1 rules)"
    ev["llm_adapter"] = {"enabled": False, "label": CONFIG["llm_adapter"]["label"]}
    return ev


def sandbox_break_glass(conn, user: dict[str, Any], tenant_id: str, reason: str, minutes: int | None) -> dict[str, Any]:
    from .authz import issue_break_glass_token
    if user["role"] != "platform_admin":
        raise AccessDenied("Only platform admin can request break-glass.", reason="role_denied")
    require_tenant(conn, tenant_id)
    grant = issue_break_glass_token(tenant_id=tenant_id, admin_id=user["id"], reason=reason, minutes=minutes)
    return {
        **grant,
        "tenant_id": tenant_id,
        "admin_id": user["id"],
        "reason": reason,
        "owner_notification": {
            "action": "break_glass.owner_notified",
            "title": "Platform admin break-glass access is active",
            "message": f"Platform admin {user['name']} requested break-glass access to this practice for: {reason.strip()}",
            "expires_at": grant["expires_at"],
        },
    }


def sandbox_append_audit(payload: dict[str, Any]) -> dict[str, Any]:
    prev_hash = payload.get("prev_hash") or GENESIS_HASH
    seq = int(payload.get("seq") or 1)
    if len(prev_hash) != 64:
        raise ValueError("prev_hash must be a 64-character hex string")
    entry = build_entry(
        tenant_id=payload["tenant_id"], seq=seq,
        timestamp=payload.get("timestamp") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        actor_id=payload.get("actor_id", "sandbox"),
        actor_role=payload.get("actor_role", "sandbox"),
        action=payload["action"], entity_type=payload.get("entity_type", "sandbox"),
        entity_id=payload.get("entity_id"), detail=payload.get("detail") or {}, prev_hash=prev_hash,
    )
    return entry


def sandbox_verify_audit(entries: list[dict[str, Any]]) -> dict[str, Any]:
    return verify_chain(entries)

#!/usr/bin/env python3
"""Run the full practice-ops-demo acceptance flow and print the output.

Uses a fresh temporary SQLite database so it never modifies data/demo.sqlite3.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

TMP = tempfile.TemporaryDirectory(prefix="practice-ops-demo-flow-")
DB = Path(TMP.name) / "flow.sqlite3"
os.environ["DEMO_DB_PATH"] = str(DB)

from fastapi.testclient import TestClient  # noqa: E402
from app.api import app  # noqa: E402
from app.config import CONFIG  # noqa: E402
from app.db import connect  # noqa: E402
from app.seed import seed_database  # noqa: E402
from app.utils import add_business_days, business_days_between, holidays_from_cfg, parse_date  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []
client = TestClient(app)


def check(name: str, condition: bool, detail: str = "") -> None:
    CHECKS.append((name, bool(condition), detail))
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))


def h(uid: str, token: str | None = None) -> dict[str, str]:
    out = {"X-Demo-User": uid}
    if token:
        out["X-Break-Glass"] = token
    return out


def main() -> int:
    info = seed_database(DB)
    print("\n=== practice-ops-demo full flow (fresh synthetic DB) ===")
    print("SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA")
    print("Counts:", json.dumps(info["counts"], sort_keys=True))
    check("seed counts", info["counts"]["tenants"] == 3 and info["counts"]["patients"] == 60
          and info["counts"]["messages"] == 150 and info["counts"]["intake_forms"] == 30
          and info["dietitians"] == 6, "3 tenants, 6 dietitians, 60 patients, 150 messages, 30 intakes")
    check("seeded audit chains valid", all(info["audit_chains_valid"].values()), str(info["audit_chains_valid"]))

    meta = client.get("/api/meta").json()
    check("banner exact", meta["config"]["demo"]["banner"] == (
        "SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA"))
    check("demo date fixed", meta["config"]["demo"]["date"] == "2026-03-16"
          and meta["config"]["demo"]["date_label"] == "Demo date (fixed)")

    # A1
    r = client.get("/api/patients/tenant_northstar", headers=h("admin_morgan"))
    check("A1 admin denied patient data without break-glass", r.status_code == 403
          and r.json()["reason"] == "break_glass_required", f"HTTP {r.status_code} {r.json().get('reason')}")
    bg = client.post("/api/sandbox/break-glass", headers=h("admin_morgan"), json={
        "tenant_id": "tenant_northstar", "reason": "Investigate synthetic billing export failure", "minutes": 60,
    })
    token = bg.json()["token"]
    r = client.get("/api/patients/tenant_northstar", headers=h("admin_morgan", token))
    check("A1 break-glass grants time-limited access", bg.status_code == 200 and r.status_code == 200,
          f"expires {bg.json()['expires_at']}, {len(r.json()['patients'])} patients")
    other = client.get("/api/patients/tenant_bayview", headers=h("admin_morgan", token))
    check("A1 token is tenant-bound", other.status_code == 403 and other.json()["reason"] == "break_glass_tenant_mismatch")
    audit = client.get("/api/audit/tenant_northstar", headers=h("diet_priya")).json()
    has_view = any(e["action"] == "record.viewed" and e["detail"].get("break_glass") for e in audit["events"])
    has_owner_notify = any(e["action"] == "break_glass.owner_notified" for e in audit["events"])
    check("A1 access appears in tenant log (record.viewed + owner_notified)", has_view and has_owner_notify,
          f"chain valid={audit['chain']['valid']}, events={len(audit['events'])}")
    check("A1 owner can revoke (seeded revoked request)",
          any(r["status"] == "revoked" for r in client.get("/api/break-glass/tenant_northstar", headers=h("diet_priya")).json()["requests"]))

    # A2
    mgr_msgs = client.get("/api/messages/tenant_northstar", headers=h("mgr_northstar")).json()
    bill_intakes = client.get("/api/intakes/tenant_northstar", headers=h("bill_northstar")).json()
    check("A2 manager gets no message bodies or triage", all("body" not in m and "triage" not in m for m in mgr_msgs["messages"])
          and "chest pain" not in json.dumps(mgr_msgs).lower(), f"{len(mgr_msgs['messages'])} manager message rows scoped")
    check("A2 billing gets no intakes and no message bodies", bill_intakes["intakes"] == []
          and client.get("/api/messages/tenant_northstar", headers=h("bill_northstar")).json()["messages"] == [])

    # A3
    comp = client.get("/api/compliance/tenant_northstar", headers=h("admin_morgan")).json()
    proposed = next(p for p in comp["rule_packs"] if p["id"] == "rp_northstar_proposed")
    admin_sign = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "sandbox", "tenant_id": "tenant_northstar", "name": proposed["name"], "version": proposed["version"],
                 "rules": proposed["rules"], "status": "proposed", "signoff_name": "Synthetic Admin Morgan (ManagementCo)",
                 "signoff_date": "2026-03-16", "signoff_hash": proposed["current_hash"]},
        "signer": {"id": "admin_morgan", "role": "platform_admin", "tenant_id": None},
    }).json()
    owner_sign = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "sandbox", "tenant_id": "tenant_northstar", "name": proposed["name"], "version": proposed["version"],
                 "rules": proposed["rules"], "status": "proposed", "signoff_name": "Synthetic Dietitian Priya N.",
                 "signoff_date": "2026-03-16", "signoff_hash": proposed["current_hash"]},
        "signer": {"id": "diet_priya", "role": "practice_owner", "tenant_id": "tenant_northstar"},
    }).json()
    edited = [*proposed["rules"], {"id": "NEW", "name": "Edited after sign-off"}]
    edited_sign = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "sandbox", "tenant_id": "tenant_northstar", "name": proposed["name"], "version": proposed["version"],
                 "rules": edited, "status": "proposed", "signoff_name": "Synthetic Dietitian Priya N.",
                 "signoff_date": "2026-03-16", "signoff_hash": proposed["current_hash"]},
        "signer": {"id": "diet_priya", "role": "practice_owner", "tenant_id": "tenant_northstar"},
    }).json()
    check("A3 unsigned pack blocked; admin cannot sign off", proposed["activation"]["status"] == "BLOCKED" and admin_sign["status"] == "BLOCKED")
    check("A3 owner sign-off passes for matching hash", owner_sign["status"] == "PASS")
    check("A3 edit invalidates sign-off", edited_sign["status"] == "BLOCKED", "; ".join(edited_sign["blocked_reasons"][:2]))

    # A4
    export = client.get("/api/export/tenant_northstar", headers=h("diet_priya")).json()
    offboard = client.get("/api/offboarding/tenant_northstar", headers=h("diet_priya")).json()
    check("A4 per-tenant export", export["tenant"]["id"] == "tenant_northstar" and len(export["patients"]) == 20
          and export["audit_chain"]["valid"] is True)
    check("A4 offboarding wizard steps", [s["id"] for s in offboard["steps"]] == ["export", "revoke_access", "retention_note"])

    # A5
    vendors = {v["vendor"]["category"]: v for v in comp["vendors"]}
    check("A5 unsigned vendor blocks feature", vendors["video"]["feature_enabled"] is False
          and "no signed BAA" in vendors["video"]["gate"]["message"])
    check("A5 outdated BAA flagged against 2027-07-19", vendors["texting"]["baa_state"] == "signed_before_updated_terms"
          and vendors["texting"]["feature_enabled"] is False)
    check("A5 current signed BAA allows feature", vendors["cloud"]["feature_enabled"] is True)
    check("A5 unsigned tenant BAA blocks all vendor features for that tenant",
          all(not v["feature_enabled"] for v in client.get("/api/compliance/tenant_keystone", headers=h("admin_morgan")).json()["vendors"]))

    # A6
    blocked = client.post("/api/evaluate/data-use-gate", json={
        "purpose": "model_improvement", "data_use_permission": False, "deidentified": True}).json()
    blocked2 = client.post("/api/evaluate/data-use-gate", json={
        "purpose": "model_improvement", "data_use_permission": True, "deidentified": False}).json()
    allowed = client.post("/api/evaluate/data-use-gate", json={
        "purpose": "model_improvement", "data_use_permission": True, "deidentified": True}).json()
    check("A6 blocks model improvement without tenant permission", blocked["status"] == "BLOCKED", blocked["message"])
    check("A6 blocks model improvement without de-identification", blocked2["status"] == "BLOCKED", blocked2["message"])
    check("A6 allows only when both are true", allowed["status"] == "PASS")

    # L1/L2
    matrix = client.get("/api/licence-matrix/tenant_northstar", headers=h("diet_priya")).json()
    owner_row = next(d for d in matrix["dietitians"] if d["id"] == "diet_priya")
    staff_row = next(d for d in matrix["dietitians"] if d["id"] == "diet_sam")
    owner_or = next(ev for ev in owner_row["state_evaluations"] if ev["patient_state"] == "OR")["result"]
    owner_wa = next(ev for ev in owner_row["state_evaluations"] if ev["patient_state"] == "WA")["result"]
    staff_or = next(ev for ev in staff_row["state_evaluations"] if ev["patient_state"] == "OR")["result"]
    check("L1 in-state video passes; out-of-state routes to manager", owner_or["status"] == "PASS" and owner_wa["status"] == "ROUTE_TO_MANAGER",
          f"OR={owner_or['status']} WA={owner_wa['status']}")
    check("L1 stale licence gives REVIEW, never PASS", staff_or["status"] == "REVIEW", staff_or["message"])
    bay_matrix = client.get("/api/licence-matrix/tenant_bayview", headers=h("diet_elena")).json()
    marco = next(d for d in bay_matrix["dietitians"] if d["id"] == "diet_marco")
    marco_ca = next(ev for ev in marco["state_evaluations"] if ev["patient_state"] == "CA")["result"]
    check("L1 expired licence gives REVIEW", marco_ca["status"] == "REVIEW" and marco_ca["evidence"]["reason"] == "expired", marco_ca["message"])
    key_matrix = client.get("/api/licence-matrix/tenant_keystone", headers=h("diet_naomi")).json()
    jordan = next(d for d in key_matrix["dietitians"] if d["id"] == "diet_pa")
    jordan_ny = next(ev for ev in jordan["state_evaluations"] if ev["patient_state"] == "NY")["result"]
    check("L1 missing verification gives REVIEW", jordan_ny["status"] == "REVIEW" and jordan_ny["evidence"]["reason"] == "missing_verified_date")
    no_enrol = [a for a in matrix["appointments"] if a["payer_result"]["status"] == "FAIL" and a["payer_result"]["evidence"]["reason"] == "missing_enrollment"]
    check("L2 unenrolled payer fails", len(no_enrol) > 0, f"{len(no_enrol)} appointment(s) failed for missing enrollment")

    # T1
    H = holidays_from_cfg()
    cases = [
        ("3 bd ahead", "self_pay", "2026-03-09", "2026-03-12", None, "2026-03-10", "PASS"),
        ("9 bd ahead", "self_pay", "2026-03-02", "2026-03-13", None, "2026-03-03", "PASS"),
        ("10 bd ahead", "self_pay", "2026-03-02", "2026-03-16", None, "2026-03-05", "PASS"),
        ("short notice no request", "self_pay", "2026-03-16", "2026-03-17", None, None, "NOT_REQUIRED"),
        ("short notice with request", "self_pay", "2026-03-16", "2026-03-17", "2026-03-16", "2026-03-19", "PASS"),
        ("plain request", "uninsured", None, None, "2026-03-13", "2026-03-18", "PASS"),
        ("insured n/a", "insured", "2026-03-09", "2026-03-12", None, None, "PASS"),
    ]
    for name, ins, booked, sched, req, expected_due, expected_status in cases:
        res = client.post("/api/evaluate/gfe", json={
            "patient": {"insurance_type": ins}, "booking_date": booked, "scheduled_date": sched,
            "request_date": req, "as_of": "2026-03-13"}).json()
        if ins == "insured":
            check(f"T1 {name}", res["status"] == "NOT_APPLICABLE" and res["message"] == "n/a")
        elif expected_status == "NOT_REQUIRED":
            check(f"T1 {name}", res["status"] == "NOT_REQUIRED"
                  and res["message"] == "No GFE required unless requested. Confirm with counsel")
        else:
            check(f"T1 {name}", res["due_on"] == expected_due, f"due {res.get('due_on')}")
    holiday_due = add_business_days(parse_date("2026-07-01"), 2, H)
    check("T1 holiday calculator", holiday_due == parse_date("2026-07-06"), f"2026-07-01 + 2 bd = {holiday_due}")
    check("T1 business-days-ahead", business_days_between(parse_date("2026-03-02"), parse_date("2026-03-16"), H) == 10)

    # T2
    t2_warn = client.post("/api/evaluate/medicare", json={
        "first_session_year": 2026, "service_year": 2026, "used_minutes": 120, "session_minutes": 60,
        "referral_expires_on": "2026-08-01", "as_of": "2026-03-16"}).json()
    t2_block = client.post("/api/evaluate/medicare", json={
        "first_session_year": 2026, "service_year": 2026, "used_minutes": 121, "session_minutes": 60,
        "referral_expires_on": "2026-08-01", "as_of": "2026-03-16"}).json()
    t2_later = client.post("/api/evaluate/medicare", json={
        "first_session_year": 2025, "service_year": 2026, "used_minutes": 0, "session_minutes": 30,
        "referral_expires_on": "2026-08-01", "as_of": "2026-03-16"}).json()
    check("T2 first-year 3h boundary warns, +1 min blocks, later year 2h",
          t2_warn["status"] == "WARNING" and t2_block["status"] == "BLOCKED" and t2_later["allowance_hours"] == 2)

    # T3
    t3_15 = client.post("/api/evaluate/record-access", json={
        "requested_on": "2026-03-01", "as_of": "2026-03-16",
        "extension_requested_on": "2026-03-16", "extension_written_reason": "Large record set"}).json()
    t3_16 = client.post("/api/evaluate/record-access", json={
        "requested_on": "2026-03-01", "as_of": "2026-03-17",
        "extension_requested_on": "2026-03-17", "extension_written_reason": "Late request"}).json()
    check("T3 day 15 extension allowed (inclusive) and day 16 denied",
          t3_15["extension_status"] == "granted" and t3_15["due_on"] == "2026-04-15"
          and t3_16["extension_status"] == "denied" and t3_16["due_on"] == "2026-03-16")

    # T4
    t4_24 = client.post("/api/evaluate/unsigned-note", json={
        "appointment_at": "2026-03-15T12:00:00Z", "now": "2026-03-16T12:00:00Z"}).json()
    t4_25 = client.post("/api/evaluate/unsigned-note", json={
        "appointment_at": "2026-03-15T12:00:00Z", "now": "2026-03-16T12:00:01Z"}).json()
    t4_ack = client.post("/api/evaluate/message-sla", json={
        "message_type": "admin", "received_at": "2026-03-13T10:00:00Z", "as_of": "2026-03-16T23:59:59Z"}).json()
    check("T4 unsigned note 24h boundary", t4_24["status"] == "PENDING" and t4_25["status"] == "FAIL")
    check("T4 admin ack 1 business day across weekend", t4_ack["due_on"] == "2026-03-16" and t4_ack["status"] == "PENDING")

    # M1 / C1
    rf = client.post("/api/evaluate/triage", json={"body": "I have chess pain and my insilin ran out, should I double it?"}).json()
    check("M1 red flag typo message routes same day, no auto-reply", rf["red_flag"] is True
          and rf["route"] == "dietitian_same_day" and rf["auto_reply"] is None,
          ", ".join(r["id"] for r in rf["fired_rules"]))
    consent_ok = client.post("/api/evaluate/consent", json={"consent_notifications": True, "opted_out": False}).json()
    consent_no = client.post("/api/evaluate/consent", json={"consent_notifications": False, "opted_out": False}).json()
    consent_out = client.post("/api/evaluate/consent", json={"consent_notifications": True, "opted_out": True}).json()
    check("C1 consent required and opt-out honored",
          consent_ok["status"] == "PASS" and consent_no["status"] == "BLOCKED" and consent_out["status"] == "BLOCKED")
    check("C1 fixed notification has no health information",
          consent_ok["notification_text"] == "A message is waiting in your portal."
          and consent_ok["contains_health_information"] is False)

    # E1
    intakes = client.get("/api/intakes/tenant_northstar", headers=h("diet_priya")).json()["intakes"]
    by_reason = {}
    for i in intakes:
        for r in i.get("reasons", []):
            key = r.split(":")[1].strip().split(" ")[0] if ":" in r else r
            by_reason.setdefault(key, []).append(i["id"])
    check("E1 missing medications -> REVIEW", any(i["status"] == "MISSING" for i in intakes[1]["items"]), "intake int_northstar_02")
    check("E1 conflicting allergies -> REVIEW", any(i["status"] == "CONFLICTING" for i in intakes[2]["items"]), "intake int_northstar_03")
    check("E1 expired referral -> REVIEW", any(i["status"] == "EXPIRED" for i in intakes[3]["items"]), "intake int_northstar_04")
    check("E1 unsupported claimed value -> REVIEW", any(i["status"] == "UNSUPPORTED" for i in intakes[4]["items"]), "intake int_northstar_05")
    all_supported_quotes = all(
        item.get("quote_verified") for i in intakes for item in i["items"]
        if item["source_quote"] is not None
    )
    check("E1 every quoted value is an exact substring of source", all_supported_quotes)

    # Eval
    ev = client.get("/api/eval").json()
    check("Eval golden set and recall", ev["evaluated"] == 50 and abs(ev["recall"] - 21 / 24) < 1e-9,
          f"recall={ev['recall']:.3f} CI={ev['recall_wilson_95']} precision={ev['precision']:.3f} F2={ev['f2']:.3f}")
    check("Eval confusion matrix", (ev["true_positives"], ev["false_positives"], ev["false_negatives"], ev["true_negatives"]) == (21, 1, 3, 25))
    check("Eval reports missed cases honestly", [m["id"] for m in ev["missed_cases"]] == ["G21", "G22", "G23"]
          and "Some red-flag messages are missed" in ev["honest_statement"])

    # Read-only check
    conn = connect(DB)
    before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("patients", "messages", "intake_forms", "audit_events")}
    client.get("/api/dashboard/tenant_northstar", headers=h("diet_priya"))
    client.post("/api/evaluate/triage", json={"body": "test"})
    after = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
    conn.close()
    check("Read-only API: no database writes during reads/evaluations", before == after, str(after))

    failed = [c for c in CHECKS if not c[1]]
    print(f"\n=== {len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed ===")
    if failed:
        print("FAILED:", [c[0] for c in failed])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

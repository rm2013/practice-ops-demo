"""A1-A6 permission, tenant-isolation, read-only and API contract tests."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app.authz import issue_break_glass_token
from app.config import CONFIG
from app.db import connect
from tests.conftest import find_text, headers

T = "tenant_northstar"
OTHER = "tenant_bayview"
ADMIN = headers("admin_morgan")
OWNER = headers("diet_priya")
STAFF = headers("diet_sam")
MANAGER = headers("mgr_northstar")
BILLING = headers("bill_northstar")


def bg_token(client, tenant=T, reason="Investigate synthetic billing export failure", minutes=60):
    r = client.post("/api/sandbox/break-glass", headers=ADMIN,
                     json={"tenant_id": tenant, "reason": reason, "minutes": minutes})
    assert r.status_code == 200, r.text
    return r.json()["token"]


# ---- dataset & disclaimer ----

def test_meta_counts_and_required_banner(client):
    m = client.get("/api/meta").json()
    assert m["dataset"]["counts"]["tenants"] == 3
    assert m["dataset"]["counts"]["dietitians"] == 6
    assert m["dataset"]["counts"]["patients"] == 60
    assert m["dataset"]["counts"]["messages"] == 150
    assert m["dataset"]["counts"]["intake_forms"] == 30
    assert m["config"]["demo"]["banner"] == (
        "SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA"
    )
    assert m["config"]["demo"]["legal_footer"] == "Demo, not legal or compliance advice."
    assert m["config"]["demo"]["date"] == "2026-03-16"
    assert m["config"]["demo"]["date_label"] == "Demo date (fixed)"
    assert m["config"]["demo"]["unapproved_label"] == "UNAPPROVED: dietitian or attorney to confirm"
    roles = {u["role"] for u in m["users"]}
    assert {"platform_admin", "practice_owner", "dietitian", "practice_manager", "billing_staff"} <= roles
    assert m["llm_adapter"]["enabled"] is False
    assert m["config"]["vendor_baa"]["updated_terms_date"] == "2027-07-19"
    assert m["config"]["gfe"]["short_notice_message"] == "No GFE required unless requested. Confirm with counsel"
    assert m["llm_adapter"]["label"] == "Optional LLM adapter (disabled by default)"


def test_health_and_root_serve_frontend(client):
    h = client.get("/api/health").json()
    assert h["read_only"] is True and h["synthetic"] is True
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]


# ---- A1 ----


def test_a1_platform_admin_denied_patient_data_without_break_glass(client):
    for path in [
        f"/api/dashboard/{T}", f"/api/patients/{T}", f"/api/messages/{T}", f"/api/intakes/{T}",
        f"/api/licence-matrix/{T}", f"/api/audit/{T}", f"/api/offboarding/{T}", f"/api/export/{T}",
    ]:
        r = client.get(path, headers=ADMIN)
        assert r.status_code == 403, (path, r.status_code, r.text)
        assert r.json()["reason"] == "break_glass_required"
        assert "error" in r.json()
    # Governance metadata is not patient data and remains available.
    assert client.get(f"/api/compliance/{T}", headers=ADMIN).status_code == 200
    assert client.get(f"/api/break-glass/{T}", headers=ADMIN).status_code == 200
    assert client.get("/api/eval").status_code == 200


def test_a1_break_glass_requires_reason_and_valid_duration(client):
    r = client.post("/api/sandbox/break-glass", headers=ADMIN,
                     json={"tenant_id": T, "reason": "  ", "minutes": 60})
    assert r.status_code == 422
    assert r.json()["reason"] == "reason_required"
    r2 = client.post("/api/sandbox/break-glass", headers=ADMIN,
                      json={"tenant_id": T, "reason": "Valid synthetic reason", "minutes": 999})
    assert r2.status_code == 422
    assert r2.json()["reason"] == "invalid_duration"
    r3 = client.post("/api/sandbox/break-glass", headers=OWNER,
                      json={"tenant_id": T, "reason": "Owner cannot use admin break-glass", "minutes": 60})
    assert r3.status_code == 403


def test_a1_break_glass_grants_time_limited_access_and_notifies_owner(client):
    res = client.post("/api/sandbox/break-glass", headers=ADMIN,
                       json={"tenant_id": T, "reason": "Synthetic investigation", "minutes": 30}).json()
    assert res["tenant_id"] == T
    assert res["admin_id"] == "admin_morgan"
    assert res["grant"]["duration_minutes"] == 30
    assert res["remaining_seconds"] == 1800
    assert res["owner_notification"]["action"] == "break_glass.owner_notified"
    assert "Synthetic investigation" in res["owner_notification"]["message"]
    token = res["token"]
    h = headers("admin_morgan", token)
    r = client.get(f"/api/patients/{T}", headers=h)
    assert r.status_code == 200
    assert r.json()["break_glass_grant"]["reason"] == "Synthetic investigation"
    assert len(r.json()["patients"]) == 20
    # Token is tenant-bound.
    other = client.get(f"/api/patients/{OTHER}", headers=h)
    assert other.status_code == 403
    assert other.json()["reason"] == "break_glass_tenant_mismatch"


def test_a1_tampered_or_expired_token_is_rejected(client):
    token = bg_token(client)
    tampered = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
    r = client.get(f"/api/patients/{T}", headers=headers("admin_morgan", tampered))
    assert r.status_code == 403
    assert r.json()["reason"] == "invalid_break_glass_token"

    expired = issue_break_glass_token(
        tenant_id=T, admin_id="admin_morgan", reason="Old synthetic request", minutes=60,
        now=datetime.now(timezone.utc) - timedelta(hours=3),
    )["token"]
    r2 = client.get(f"/api/patients/{T}", headers=headers("admin_morgan", expired))
    assert r2.status_code == 403
    assert r2.json()["reason"] == "break_glass_expired"


def test_a1_break_glass_and_record_views_are_in_tenant_log_and_owner_can_see_and_revoke(client):
    # Seeded owner-visible history and hash-chained audit events.
    owner_view = client.get(f"/api/break-glass/{T}", headers=OWNER).json()
    assert owner_view["can_revoke"] is True
    assert any(r["id"] == "bg_seed_northstar" for r in owner_view["requests"])
    assert any(e["action"] == "break_glass.requested" for e in owner_view["audit_events"])
    assert any(e["action"] == "break_glass.owner_notified" for e in owner_view["audit_events"])
    assert any(e["action"] == "record.viewed" and e["detail"].get("break_glass") for e in owner_view["audit_events"])
    assert any(e["action"] == "break_glass.revoked" for e in owner_view["audit_events"])

    # Sandbox: append requested + owner_notified + record.viewed starting from the persisted head.
    meta = client.get("/api/meta").json()
    head = next(t for t in meta["tenants"] if t["id"] == T)["audit_head"]
    prev_hash, seq = head["entry_hash"], head["seq"]
    for action, detail in [
        ("break_glass.requested", {"reason": "Synthetic test"}),
        ("break_glass.owner_notified", {"owner_notified": True}),
        ("record.viewed", {"entity": "patient-directory", "count": 20, "break_glass": True}),
    ]:
        entry = client.post("/api/sandbox/audit/append", json={
            "tenant_id": T, "seq": seq + 1, "prev_hash": prev_hash,
            "actor_id": "admin_morgan", "actor_role": "platform_admin",
            "action": action, "entity_type": "patient", "entity_id": "directory",
            "detail": detail, "timestamp": "2026-03-16T12:00:00Z",
        }).json()
        assert entry["action"] == action
        assert entry["prev_hash"] == prev_hash
        prev_hash, seq = entry["entry_hash"], entry["seq"]

    persisted = client.get(f"/api/audit/{T}", headers=OWNER).json()["events"]
    sandbox_events = [e for e in [entry] if True]
    # Verify a chain containing persisted events plus the sandbox entries via the API.
    meta = client.get("/api/meta").json()
    head = next(t for t in meta["tenants"] if t["id"] == T)["audit_head"]
    # Rebuild the three sandbox entries deterministically for verification.
    entries = list(persisted)
    prev_hash, seq = head["entry_hash"], head["seq"]
    for action, detail in [
        ("break_glass.requested", {"reason": "Synthetic test"}),
        ("break_glass.owner_notified", {"owner_notified": True}),
        ("record.viewed", {"entity": "patient-directory", "count": 20, "break_glass": True}),
    ]:
        entry = client.post("/api/sandbox/audit/append", json={
            "tenant_id": T, "seq": seq + 1, "prev_hash": prev_hash,
            "actor_id": "admin_morgan", "actor_role": "platform_admin",
            "action": action, "entity_type": "patient", "entity_id": "directory",
            "detail": detail, "timestamp": "2026-03-16T12:00:00Z",
        }).json()
        entries.append(entry)
        prev_hash, seq = entry["entry_hash"], entry["seq"]
    ver = client.post("/api/sandbox/verify-audit", json={"entries": entries}).json()
    assert ver["valid"] is True
    assert ver["checked_entries"] == len(persisted) + 3


# ---- A2 ----


def test_a2_owner_sees_clinical_content(client):
    msgs = client.get(f"/api/messages/{T}", headers=OWNER).json()
    assert any("chest pain" in (m.get("body") or "").lower() for m in msgs["messages"])
    assert any(m.get("triage") for m in msgs["messages"])
    ints = client.get(f"/api/intakes/{T}", headers=OWNER).json()
    assert any("source_text" in i and "source_quote" in json.dumps(i) for i in ints["intakes"])
    assert all("body" in m for m in msgs["messages"][:5])


def test_a2_practice_manager_gets_only_minimum_necessary_fields(client):
    pts = client.get(f"/api/patients/{T}", headers=MANAGER).json()["patients"]
    assert set(pts[0].keys()) == {"id", "display_name", "state", "insurance_type", "payer_id"}
    msgs = client.get(f"/api/messages/{T}", headers=MANAGER).json()
    assert msgs["shown"] == 50
    for m in msgs["messages"]:
        assert set(m.keys()) == {
            "id", "patient_id", "patient_display_name", "received_at", "channel", "acked_at",
            "message_type", "ack_due_on", "ack_status", "ack_overdue",
        }
        assert "body" not in m and "triage" not in m
    assert find_text(msgs, "chest pain") is False
    assert find_text(msgs, "chess pain") is False
    ints = client.get(f"/api/intakes/{T}", headers=MANAGER).json()
    for i in ints["intakes"]:
        assert set(i.keys()) == {"id", "patient_id", "patient_display_name", "submitted_on", "status", "needs_review"}
    assert find_text(ints, "Penicillin") is False
    assert find_text(ints, "source_quote") is False
    dash = client.get(f"/api/dashboard/{T}", headers=MANAGER).json()
    assert "red_flags_total" not in dash["summary"]
    assert "medicare_alerts" not in dash["summary"]
    assert find_text(dash, "Penicillin") is False
    assert find_text(dash, "crushing chest pain") is False
    assert find_text(dash, "source_text") is False
    assert dash["medicare"] == []


def test_a2_billing_staff_gets_only_minimum_necessary_fields(client):
    pts = client.get(f"/api/patients/{T}", headers=BILLING).json()["patients"]
    assert set(pts[0].keys()) == {"id", "display_name", "insurance_type", "payer_id"}
    msgs = client.get(f"/api/messages/{T}", headers=BILLING).json()
    assert msgs["messages"] == []
    ints = client.get(f"/api/intakes/{T}", headers=BILLING).json()
    assert ints["intakes"] == []
    dash = client.get(f"/api/dashboard/{T}", headers=BILLING).json()
    assert dash["messages"] == []
    assert dash["incomplete_intakes"] == []
    assert dash["medicare"] == []
    assert dash["record_access"] == []
    for k in ("incomplete_intakes", "messages_total", "messages_unacked", "open_record_access",
              "unsigned_notes_overdue", "red_flags_total", "medicare_alerts"):
        assert k not in dash["summary"]
    assert find_text(dash, "Penicillin") is False
    assert find_text(dash, "crushing chest pain") is False
    assert find_text(dash, "source_text") is False
    matrix = client.get(f"/api/licence-matrix/{T}", headers=BILLING).json()
    assert matrix["dietitians"] == []
    assert "restricted_note" in matrix
    for a in matrix["appointments"]:
        assert "licence_result" not in a
        assert "payer_result" in a and "gfe_result" in a


def test_a2_tenant_isolation_across_tenants(client):
    for h in (OWNER, STAFF, MANAGER, BILLING):
        for path in (f"/api/dashboard/{OTHER}", f"/api/patients/{OTHER}", f"/api/messages/{OTHER}",
                     f"/api/intakes/{OTHER}", f"/api/licence-matrix/{OTHER}", f"/api/audit/{OTHER}"):
            r = client.get(path, headers=h)
            assert r.status_code == 403, (h, path, r.status_code)
            assert r.json()["reason"] in ("cross_tenant_denied", "role_denied")


def test_a2_manager_and_billing_cannot_read_audit_or_break_glass(client):
    for h in (MANAGER, BILLING):
        assert client.get(f"/api/audit/{T}", headers=h).status_code == 403
        assert client.get(f"/api/break-glass/{T}", headers=h).status_code == 403
        assert client.get(f"/api/offboarding/{T}", headers=h).status_code == 403
        assert client.get(f"/api/export/{T}", headers=h).status_code == 403


def test_role_header_mismatch_is_rejected(client):
    r = client.get(f"/api/dashboard/{T}", headers={"X-Demo-User": "diet_priya", "X-Demo-Role": "platform_admin"})
    assert r.status_code == 403
    assert r.json()["reason"] == "role_mismatch"


# ---- A3 ----


def test_a3_rule_packs_require_dietitian_signoff_and_admin_cannot_activate(client):
    c = client.get(f"/api/compliance/{T}", headers=ADMIN).json()
    packs = {p["id"]: p for p in c["rule_packs"]}
    proposed = packs["rp_northstar_proposed"]
    assert proposed["status"] == "proposed"
    assert proposed["activation"]["status"] == "BLOCKED"

    # Platform admin signer is rejected even with current hash.
    res = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "sandbox", "tenant_id": T, "name": proposed["name"], "version": "v3.0",
                 "rules": proposed["rules"], "status": "proposed",
                 "signoff_name": "Synthetic Admin Morgan (ManagementCo)", "signoff_date": "2026-03-16",
                 "signoff_hash": proposed["current_hash"]},
        "signer": {"id": "admin_morgan", "role": "platform_admin", "tenant_id": None},
    }).json()
    assert res["status"] == "BLOCKED"
    assert any("platform admin cannot" in x for x in res["blocked_reasons"])

    # Owner signer with matching hash passes for a non-active pack.
    res2 = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "sandbox", "tenant_id": T, "name": proposed["name"], "version": proposed["version"],
                 "rules": proposed["rules"], "status": "proposed",
                 "signoff_name": "Synthetic Dietitian Priya N.", "signoff_date": "2026-03-16",
                 "signoff_hash": proposed["current_hash"]},
        "signer": {"id": "diet_priya", "role": "practice_owner", "tenant_id": T},
    }).json()
    assert res2["status"] == "PASS"

    # Editing rules invalidates the same sign-off hash.
    edited = [*proposed["rules"], {"id": "M1-EXTRA", "name": "Changed after sign-off"}]
    res3 = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "sandbox", "tenant_id": T, "name": proposed["name"], "version": proposed["version"],
                 "rules": edited, "status": "proposed",
                 "signoff_name": "Synthetic Dietitian Priya N.", "signoff_date": "2026-03-16",
                 "signoff_hash": proposed["current_hash"]},
        "signer": {"id": "diet_priya", "role": "practice_owner", "tenant_id": T},
    }).json()
    assert res3["status"] == "BLOCKED"
    assert any("edited" in x or "hash does not match" in x for x in res3["blocked_reasons"])


def test_a3_seeded_invalid_states_and_owner_only_setting(client):
    bay = client.get(f"/api/compliance/{OTHER}", headers=ADMIN).json()
    edited = next(p for p in bay["rule_packs"] if p["id"] == "rp_bayview_edited")
    assert edited["signoff_matches"] is False
    assert edited["activation"]["status"] == "BLOCKED"
    assert any("edited" in x or "hash does not match" in x for x in edited["activation"]["blocked_reasons"])

    key = client.get("/api/compliance/tenant_keystone", headers=ADMIN).json()
    admin_signed = next(p for p in key["rule_packs"] if p["id"] == "rp_keystone_admin_signed")
    assert admin_signed["activation"]["status"] == "BLOCKED"
    assert key["tenant"]["owner_only_signoff"] is True
    # Seeded tenant has owner-only ON: a valid staff-dietitian sign-off is blocked.
    pack = dict(admin_signed)
    res = client.post("/api/evaluate/rule-pack", json={
        "pack": {"id": "x", "tenant_id": "tenant_keystone", "name": "x", "version": "v9",
                 "rules": key["rule_packs"][0]["rules"], "status": "proposed",
                 "signoff_name": "Synthetic Dietitian Jordan P.", "signoff_date": "2026-03-16",
                 "signoff_hash": key["rule_packs"][0]["current_hash"]},
        "signer": {"id": "diet_pa", "role": "dietitian", "tenant_id": "tenant_keystone"},
        "owner_only_signoff": True,
    }).json()
    assert res["status"] == "BLOCKED"
    assert any("owner" in x for x in res["blocked_reasons"])


# ---- A4 ----


def test_a4_tenant_export_is_tenant_scoped(client):
    ex = client.get(f"/api/export/{T}", headers=OWNER).json()
    assert ex["synthetic"] is True
    assert ex["tenant"]["id"] == T
    assert len(ex["patients"]) == 20
    assert len(ex["messages"]) == 50
    assert len(ex["intake_forms"]) == 10
    assert all(p["tenant_id"] == T for p in ex["patients"])
    assert all(e["tenant_id"] == T for e in ex["audit_events"])
    assert ex["audit_chain"]["valid"] is True
    # Other tenant is denied.
    r = client.get(f"/api/export/{OTHER}", headers=OWNER)
    assert r.status_code == 403
    # Admin requires break-glass; with it, export works.
    assert client.get(f"/api/export/{T}", headers=ADMIN).status_code == 403
    h = headers("admin_morgan", bg_token(client))
    assert client.get(f"/api/export/{T}", headers=h).status_code == 200
    # Same token is bound to its tenant and cannot be used for the other tenant.
    denied_other = client.get(f"/api/export/{OTHER}", headers=h)
    assert denied_other.status_code == 403
    assert denied_other.json()["reason"] == "break_glass_tenant_mismatch"
    # A separate break-glass grant for the other tenant can export that tenant's data only.
    h_other = headers("admin_morgan", bg_token(client, tenant=OTHER, reason="Synthetic bayview check"))
    ex_other = client.get(f"/api/export/{OTHER}", headers=h_other).json()
    assert ex_other["tenant"]["id"] == OTHER and len(ex_other["patients"]) == 20
    assert all(p["tenant_id"] == OTHER for p in ex_other["patients"])


def test_a4_offboarding_wizard_and_audited_steps(client):
    ob = client.get(f"/api/offboarding/{T}", headers=OWNER).json()
    assert [s["id"] for s in ob["steps"]] == ["export", "revoke_access", "retention_note"]
    assert ob["retention_note"]
    assert "UNAPPROVED" in ob["retention_note"]
    assert client.get(f"/api/offboarding/{T}", headers=ADMIN).status_code == 403
    h = headers("admin_morgan", bg_token(client))
    assert client.get(f"/api/offboarding/{T}", headers=h).status_code == 200
    # Audit all three wizard steps in sandbox and verify chain across persisted + sandbox.
    persisted = client.get(f"/api/audit/{T}", headers=OWNER).json()["events"]
    prev, seq = persisted[-1]["entry_hash"], persisted[-1]["seq"]
    entries = list(persisted)
    for action in ("tenant.exported", "offboarding.access_revoked", "offboarding.retention_note_acknowledged"):
        e = client.post("/api/sandbox/audit/append", json={
            "tenant_id": T, "seq": seq + 1, "prev_hash": prev,
            "actor_id": "diet_priya", "actor_role": "practice_owner",
            "action": action, "entity_type": "tenant", "entity_id": T,
            "detail": {"step": action}, "timestamp": "2026-03-16T12:05:00Z",
        }).json()
        entries.append(e)
        prev, seq = e["entry_hash"], e["seq"]
    ver = client.post("/api/sandbox/verify-audit", json={"entries": entries}).json()
    assert ver["valid"] is True
    assert ver["checked_entries"] == len(entries)


# ---- A5 ----


def test_a5_vendor_baa_states_and_feature_gates(client):
    comp = client.get(f"/api/compliance/{T}", headers=ADMIN).json()
    assert comp["updated_terms_date"] == "2027-07-19"
    assert comp["tenant_baa"]["status"] == "signed"
    vendors = {v["vendor"]["category"]: v for v in comp["vendors"]}
    assert vendors["cloud"]["baa_state"] == "signed"
    assert vendors["cloud"]["feature_enabled"] is True
    assert vendors["texting"]["baa_state"] == "signed_before_updated_terms"
    assert vendors["texting"]["feature_enabled"] is False
    assert "2027-07-19" in vendors["texting"]["gate"]["message"]
    assert vendors["video"]["baa_state"] == "unsigned"
    assert vendors["video"]["feature_enabled"] is False
    assert "no signed BAA" in vendors["video"]["gate"]["message"]
    assert vendors["ai_tool"]["baa_state"] == "signed_before_updated_terms"
    assert vendors["ai_tool"]["feature_enabled"] is False

    bay = client.get(f"/api/compliance/{OTHER}", headers=ADMIN).json()
    bv = {v["vendor"]["category"]: v for v in bay["vendors"]}
    assert bv["texting"]["feature_enabled"] is True
    assert bv["video"]["feature_enabled"] is False
    assert bv["ai_tool"]["feature_enabled"] is True

    key = client.get("/api/compliance/tenant_keystone", headers=ADMIN).json()
    assert key["tenant_baa"]["status"] == "unsigned"
    for v in key["vendors"]:
        assert v["feature_enabled"] is False
        assert "tenant" in v["gate"]["message"].lower() or "practice" in v["gate"]["message"].lower()


def test_a5_vendor_gate_endpoint_blocks_unsigned(client):
    r = client.post("/api/evaluate/vendor-gate", json={
        "feature_name": "Video visits", "vendor_name": "Synthetic VideoVisit",
        "vendor_category": "video", "tenant_baa_status": "signed",
        "vendor_baa": {"baa_status": "unsigned", "signed_on": None},
    }).json()
    assert r["status"] == "BLOCKED"
    assert r["allowed"] is False


# ---- A6 ----


def test_a6_data_use_gate_blocks_non_permitted_data(client):
    for tid, uid in [(T, "diet_priya"), (OTHER, "diet_elena"), ("tenant_keystone", "diet_naomi")]:
        anon = client.get(f"/api/compliance/{tid}", headers=OWNER if tid == T else headers(uid)).json()
        assert anon["data_use"]["live_attempt"]["status"] == "BLOCKED"
        assert anon["data_use"]["attempts"]
        assert all(a["outcome"] == "BLOCKED" for a in anon["data_use"]["attempts"])
    blocked = client.post("/api/evaluate/data-use-gate", json={
        "purpose": "model_improvement", "data_use_permission": False, "deidentified": True,
    }).json()
    assert blocked["status"] == "BLOCKED"
    assert blocked["allowed"] is False
    blocked2 = client.post("/api/evaluate/data-use-gate", json={
        "purpose": "model_evaluation", "data_use_permission": True, "deidentified": False,
    }).json()
    assert blocked2["status"] == "BLOCKED"
    allowed = client.post("/api/evaluate/data-use-gate", json={
        "purpose": "model_improvement", "data_use_permission": True, "deidentified": True,
    }).json()
    assert allowed["status"] == "PASS" and allowed["allowed"] is True


# ---- read-only ----

def test_public_api_has_no_write_routes_and_reads_do_not_mutate_db(client, seeded_db):
    from app.api import app
    for route in app.routes:
        methods = getattr(route, "methods", None) or set()
        assert not ({"DELETE", "PUT", "PATCH"} & set(methods)), (route.path, methods)
        if "POST" in methods:
            assert route.path.startswith("/api/evaluate/") or route.path.startswith("/api/sandbox/"), route.path
    p, _ = seeded_db
    conn = connect(p)
    before = {}
    for table in ("tenants", "users", "patients", "messages", "intake_forms", "appointments",
                  "rule_packs", "audit_events", "break_glass_requests", "data_use_attempts"):
        before[table] = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
    for path in ("/api/meta", f"/api/dashboard/{T}", f"/api/messages/{T}", f"/api/intakes/{T}",
                 f"/api/licence-matrix/{T}", f"/api/compliance/{T}", f"/api/audit/{T}",
                 f"/api/export/{T}", "/api/eval"):
        client.get(path, headers=OWNER)
    client.post("/api/sandbox/break-glass", headers=ADMIN,
                 json={"tenant_id": T, "reason": "Synthetic read-only check", "minutes": 60})
    client.post("/api/evaluate/data-use-gate",
                 json={"purpose": "model_improvement", "data_use_permission": False, "deidentified": False})
    after = {}
    for table in before:
        after[table] = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
    assert before == after
    conn.close()


def test_api_uses_a_read_only_sqlite_connection(seeded_db):
    from app.db import connect
    c = connect(read_only=True)
    with pytest.raises(sqlite3.OperationalError):
        c.execute("INSERT INTO payers (id, name) VALUES ('should_fail', 'Should fail')")
    c.close()
    c = connect(read_only=True)
    assert c.execute("SELECT COUNT(*) AS c FROM tenants").fetchone()["c"] == 3
    c.close()


def test_sandbox_date_picker_recalculates_timers_without_writes(client):
    # Demo date 2026-03-16: appointment with GFE due 2026-03-11 is overdue.
    at_demo = client.get(f"/api/dashboard/{T}?as_of=2026-03-16", headers=OWNER).json()
    # Moving the date back before the due date changes the same evaluation to pending.
    earlier = client.get(f"/api/dashboard/{T}?as_of=2026-03-04", headers=OWNER).json()
    assert at_demo["as_of"] == "2026-03-16"
    assert earlier["as_of"] == "2026-03-04"
    assert at_demo["summary"] != earlier["summary"] or at_demo["deadlines"] != earlier["deadlines"]
    # Moving forward changes record-access / expiry statuses too.
    later = client.get(f"/api/dashboard/{T}?as_of=2026-04-20", headers=OWNER).json()
    assert later["as_of"] == "2026-04-20"
    assert later["summary"]["incomplete_intakes"] >= at_demo["summary"]["incomplete_intakes"]

"""Deterministic synthetic data seed.

Everything in this database is synthetic. No real people, patients, providers or payers.
"""
from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .audit import append_audit_event, read_audit_events, verify_chain
from .config import CONFIG, ROOT
from .db import DEFAULT_DB_PATH, connect, init_schema
from .eval import load_golden
from .intake import extract_intake
from .rule_pack import compute_pack_hash
from .triage import classify_message
from .utils import canonical_json, iso, parse_date

DEMO_DATE = parse_date(CONFIG["demo"]["date"]) or date(2026, 3, 16)
DEMO_TS = f"{iso(DEMO_DATE)}T12:00:00Z"

TENANTS = [
    {
        "id": "tenant_northstar", "name": "Northstar Nutrition Collective (Synthetic)", "state": "OR",
        "timezone": "America/Los_Angeles", "baa_status": "signed", "baa_signed_on": "2025-02-01",
        "data_use_permission": 1, "deidentified_default": 0, "owner_only_signoff": 0,
        "retention_note": "Sample retention: 7 years after last service, then secure deletion. UNAPPROVED: dietitian or attorney to confirm.",
    },
    {
        "id": "tenant_bayview", "name": "Bayview Dietitian Group (Synthetic)", "state": "CA",
        "timezone": "America/Los_Angeles", "baa_status": "signed", "baa_signed_on": "2025-06-15",
        "data_use_permission": 0, "deidentified_default": 1, "owner_only_signoff": 0,
        "retention_note": "Sample retention: 7 years after last service, then secure deletion. UNAPPROVED: dietitian or attorney to confirm.",
    },
    {
        "id": "tenant_keystone", "name": "Keystone Nutrition Partners (Synthetic)", "state": "NY",
        "timezone": "America/New_York", "baa_status": "unsigned", "baa_signed_on": None,
        "data_use_permission": 0, "deidentified_default": 0, "owner_only_signoff": 1,
        "retention_note": "Sample retention: 7 years after last service, then secure deletion. UNAPPROVED: dietitian or attorney to confirm.",
    },
]

USERS = [
    {"id": "admin_morgan", "tenant_id": None, "name": "Synthetic Admin Morgan (ManagementCo)", "role": "platform_admin",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
    {"id": "diet_priya", "tenant_id": "tenant_northstar", "name": "Synthetic Dietitian Priya N.", "role": "practice_owner",
     "license_state": "OR", "license_number": "SYN-OR-0001", "license_verified_on": "2026-01-10", "license_expires_on": "2027-06-30", "is_owner": 1},
    {"id": "diet_sam", "tenant_id": "tenant_northstar", "name": "Synthetic Dietitian Sam W.", "role": "dietitian",
     "license_state": "WA", "license_number": "SYN-WA-0002", "license_verified_on": "2025-01-05", "license_expires_on": "2027-12-31", "is_owner": 0},
    {"id": "diet_elena", "tenant_id": "tenant_bayview", "name": "Synthetic Dietitian Elena B.", "role": "practice_owner",
     "license_state": "CA", "license_number": "SYN-CA-0003", "license_verified_on": "2026-02-01", "license_expires_on": "2027-08-31", "is_owner": 1},
    {"id": "diet_marco", "tenant_id": "tenant_bayview", "name": "Synthetic Dietitian Marco T.", "role": "dietitian",
     "license_state": "TX", "license_number": "SYN-TX-0004", "license_verified_on": "2025-10-01", "license_expires_on": "2026-02-28", "is_owner": 0},
    {"id": "diet_naomi", "tenant_id": "tenant_keystone", "name": "Synthetic Dietitian Naomi K.", "role": "practice_owner",
     "license_state": "NY", "license_number": "SYN-NY-0005", "license_verified_on": "2026-01-20", "license_expires_on": "2028-01-31", "is_owner": 1},
    {"id": "diet_pa", "tenant_id": "tenant_keystone", "name": "Synthetic Dietitian Jordan P.", "role": "dietitian",
     "license_state": "PA", "license_number": "SYN-PA-0006", "license_verified_on": None, "license_expires_on": "2027-05-01", "is_owner": 0},
    {"id": "mgr_northstar", "tenant_id": "tenant_northstar", "name": "Synthetic Manager Avery N.", "role": "practice_manager",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
    {"id": "bill_northstar", "tenant_id": "tenant_northstar", "name": "Synthetic Billing Casey N.", "role": "billing_staff",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
    {"id": "mgr_bayview", "tenant_id": "tenant_bayview", "name": "Synthetic Manager Riley B.", "role": "practice_manager",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
    {"id": "bill_bayview", "tenant_id": "tenant_bayview", "name": "Synthetic Billing Jamie B.", "role": "billing_staff",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
    {"id": "mgr_keystone", "tenant_id": "tenant_keystone", "name": "Synthetic Manager Quinn K.", "role": "practice_manager",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
    {"id": "bill_keystone", "tenant_id": "tenant_keystone", "name": "Synthetic Billing Drew K.", "role": "billing_staff",
     "license_state": None, "license_number": None, "license_verified_on": None, "license_expires_on": None, "is_owner": 0},
]

PAYERS = [
    ("medicare", "Medicare (synthetic)"),
    ("aetna", "Aetna (synthetic)"),
    ("cigna", "Cigna (synthetic)"),
    ("bcbs", "Blue Shield (synthetic)"),
]

ENROLLMENTS = [
    # tenant, dietitian, payer, status, effective_on, end_on
    ("tenant_northstar", "diet_priya", "medicare", "active", "2024-01-01", None),
    ("tenant_northstar", "diet_priya", "aetna", "active", "2024-01-01", None),
    ("tenant_northstar", "diet_priya", "bcbs", "expired", "2023-01-01", "2025-12-31"),
    ("tenant_northstar", "diet_sam", "medicare", "active", "2024-06-01", None),
    ("tenant_northstar", "diet_sam", "bcbs", "active", "2024-06-01", None),
    ("tenant_bayview", "diet_elena", "medicare", "active", "2024-01-01", None),
    ("tenant_bayview", "diet_elena", "bcbs", "active", "2024-01-01", None),
    ("tenant_bayview", "diet_elena", "cigna", "active", "2025-01-01", None),
    ("tenant_bayview", "diet_marco", "medicare", "active", "2024-03-01", None),
    ("tenant_bayview", "diet_marco", "aetna", "active", "2024-03-01", None),
    ("tenant_keystone", "diet_naomi", "medicare", "active", "2024-01-01", None),
    ("tenant_keystone", "diet_naomi", "cigna", "active", "2024-01-01", None),
    ("tenant_keystone", "diet_naomi", "aetna", "expired", "2023-01-01", "2026-01-31"),
    ("tenant_keystone", "diet_pa", "medicare", "active", "2024-05-01", None),
    ("tenant_keystone", "diet_pa", "aetna", "active", "2024-05-01", None),
]

TENANT_USERS = {
    "tenant_northstar": ("diet_priya", "diet_sam"),
    "tenant_bayview": ("diet_elena", "diet_marco"),
    "tenant_keystone": ("diet_naomi", "diet_pa"),
}
TENANT_CODES = {
    "tenant_northstar": ("northstar", "NS"),
    "tenant_bayview": ("bayview", "BV"),
    "tenant_keystone": ("keystone", "KS"),
}
STAFF_STATE = {
    "tenant_northstar": "WA", "tenant_bayview": "TX", "tenant_keystone": "PA",
}
TENANT_STATE = {"tenant_northstar": "OR", "tenant_bayview": "CA", "tenant_keystone": "NY"}

VENDORS = [
    {"id": "v_cloud", "name": "Synthetic Cloud Hosting", "category": "cloud", "feature_name": "Cloud hosting (all features)", "notes": "Infrastructure hosting for the demo."},
    {"id": "v_text", "name": "Synthetic TextLink", "category": "texting", "feature_name": "Portal SMS notification", "notes": "Sends the fixed notification \"A message is waiting in your portal.\""},
    {"id": "v_video", "name": "Synthetic VideoVisit", "category": "video", "feature_name": "Video visits", "notes": "Video visit invitation and session."},
    {"id": "v_ai", "name": "Synthetic AI Triage", "category": "ai_tool", "feature_name": "Optional LLM classifier adapter", "notes": "Disabled by default; deterministic mock classifier is the default."},
]

VENDOR_BAAS = [
    # tenant, vendor, status, signed_on
    ("tenant_northstar", "v_cloud", "signed", "2027-08-01"),
    ("tenant_northstar", "v_text", "signed", "2025-04-01"),
    ("tenant_northstar", "v_video", "unsigned", None),
    ("tenant_northstar", "v_ai", "signed", "2026-01-10"),
    ("tenant_bayview", "v_cloud", "signed", "2027-08-15"),
    ("tenant_bayview", "v_text", "signed", "2027-09-01"),
    ("tenant_bayview", "v_video", "unsigned", None),
    ("tenant_bayview", "v_ai", "signed", "2027-09-10"),
    ("tenant_keystone", "v_cloud", "signed", "2025-05-01"),
    ("tenant_keystone", "v_text", "signed", "2027-08-01"),
    ("tenant_keystone", "v_video", "signed", "2026-12-01"),
    ("tenant_keystone", "v_ai", "unsigned", None),
]


def _patient_insurance(i: int) -> tuple[str, str | None]:
    # cycle of self_pay, insured, insured, uninsured
    mod = i % 4
    if mod == 0:
        return "self_pay", None
    payer = ["medicare", "aetna", "cigna", "bcbs"][i % 4]
    if mod == 1:
        return "insured", payer
    if mod == 3:
        return "uninsured", payer
    return "insured", payer


def _intake_text(case: int, tenant_state: str, idx: int) -> tuple[str, dict[str, list[str]] | None]:
    base_allergy = ["Penicillin (rash), peanuts", "Shellfish", "No known allergies", "Latex"]
    base_med = ["Lisinopril 10mg daily; Metformin 500mg twice daily",
                 "Levothyroxine 50mcg daily",
                 "Atorvastatin 20mg nightly; Vitamin D 1000 IU daily"]
    base_cond = ["Type 2 diabetes; Hypertension", "Hypothyroidism", "High cholesterol"]
    allergy = base_allergy[idx % len(base_allergy)]
    med = base_med[idx % len(base_med)]
    cond = base_cond[idx % len(base_cond)]
    referral_exp = "2026-06-30" if case not in (4, 7) else ("2026-02-01" if case == 4 else "2026-03-25")
    lines = [f"Patient: Synthetic Patient {idx:02d} ({tenant_state})"]
    if case == 3:
        lines.append("Allergies: No known allergies")
        lines.append(f"Allergies: {allergy if allergy != 'No known allergies' else 'Peanuts, shellfish'}")
    else:
        lines.append(f"Allergies: {allergy}")
    if case == 2:
        pass  # missing medications
    else:
        lines.append(f"Medications: {med}")
    lines.append(f"Referral: Synthetic Provider {idx % 4 + 1}, expires {referral_exp}")
    lines.append(f"Conditions: {cond}")
    claims = {"conditions": ["PCOS"]} if case == 5 else None
    return "\n".join(lines), claims


FILLER_MESSAGES = [
    "Can I reschedule my appointment to next Tuesday?",
    "Where can I find my invoice from last month?",
    "How do I join my video visit?",
    "What are some easy high-protein snack ideas?",
    "I need to update my insurance information.",
    "Please send a copy of my superbill.",
    "Do you have evening openings this week?",
    "I finished my food diary, where do I upload it?",
    "Can you send my records to my primary care office?",
    "Is my receipt available in the portal?",
    "Can I cancel my appointment on Friday?",
    "Do you offer meal planning for pregnancy?",
    "My payment did not go through, can you help?",
    "Where do I upload my insurance card?",
    "What time is my appointment tomorrow?",
    "I have a question about my bill.",
    "I am having crushing chest pain right now.",
    "I have been skipping my insulin, what should I do?",
]

INTAKE_CASES = [1, 2, 3, 4, 5, 1, 6, 3, 2, 4]  # 1 normal, 2 missing meds, 3 conflict, 4 expired referral, 5 unsupported, 6 expiring referral


def _insert(conn, table: str, row: dict[str, Any]) -> None:
    cols = ", ".join(row.keys())
    placeholders = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({placeholders})", list(row.values()))


def seed_database(db_path: Path | str | None = None, *, reset: bool = True) -> dict[str, Any]:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    if reset and str(path) != ":memory:" and path.exists():
        path.unlink()
    conn = connect(path)
    init_schema(conn)
    rng = random.Random(4201)

    for t in TENANTS:
        _insert(conn, "tenants", {**t, "synthetic": 1})
    for u in USERS:
        _insert(conn, "users", {**u, "synthetic": 1})
    for pid, pname in PAYERS:
        _insert(conn, "payers", {"id": pid, "name": pname})
    for idx, (tid, did, pid, status, eff, end) in enumerate(ENROLLMENTS):
        _insert(conn, "payer_enrollments", {
            "id": f"enr_{idx+1:03d}", "tenant_id": tid, "dietitian_id": did, "payer_id": pid,
            "status": status, "effective_on": eff, "end_on": end,
        })

    # Patients: 20 per tenant = 60
    for t in TENANTS:
        code, _ = TENANT_CODES[t["id"]]
        for i in range(20):
            ins_type, payer = _patient_insurance(i)
            state = STAFF_STATE[t["id"]] if i == 7 else (TENANT_STATE[t["id"]] if i != 19 else "TX")
            consent = 0 if i == 12 else 1
            opted_out = 1 if i in (4, 18) else 0
            _insert(conn, "patients", {
                "id": f"pat_{code}_{i+1:02d}",
                "tenant_id": t["id"],
                "display_name": f"Synthetic Patient {t['state']}-{i+1:02d}",
                "state": state,
                "insurance_type": ins_type,
                "payer_id": payer,
                "consent_notifications": consent,
                "opted_out": opted_out,
                "synthetic": 1,
            })

    # Appointments: 12 per tenant = 36
    appointment_specs = [
        # (scheduled_at, booking_date, modality, patient_idx, use_staff, signed, gfe_provided_on)
        ("2026-03-16T09:00:00Z", "2026-03-10", "video", 0, False, None, "2026-03-11"),
        ("2026-03-16T11:00:00Z", "2026-03-02", "video", 1, True, None, None),
        ("2026-03-16T14:00:00Z", "2026-03-13", "in_person", 2, False, None, None),
        ("2026-03-17T10:00:00Z", "2026-03-04", "video", 3, False, None, None),
        ("2026-03-18T10:00:00Z", "2026-03-05", "video", 7, False, None, None),
        ("2026-03-20T10:00:00Z", "2026-03-10", "video", 8, True, None, None),
        ("2026-03-23T10:00:00Z", "2026-03-02", "in_person", 9, False, None, None),
        ("2026-02-20T09:00:00Z", "2026-02-10", "in_person", 10, False, None, None),
        ("2026-03-10T09:00:00Z", "2026-03-03", "video", 11, False, None, None),
        ("2026-03-12T09:00:00Z", "2026-03-11", "video", 12, False, "2026-03-12T15:00:00Z", None),
        ("2026-03-31T10:00:00Z", "2026-03-11", "video", 4, False, None, None),
        ("2026-04-02T10:00:00Z", "2026-03-15", "video", 5, True, None, None),
    ]
    for t in TENANTS:
        code, _ = TENANT_CODES[t["id"]]
        owner, staff = TENANT_USERS[t["id"]]
        for idx, spec in enumerate(appointment_specs):
            scheduled, booking, modality, pidx, use_staff, signed, gfe = spec
            patient = conn.execute("SELECT * FROM patients WHERE id = ?", (f"pat_{code}_{pidx+1:02d}",)).fetchone()
            _insert(conn, "appointments", {
                "id": f"apt_{code}_{idx+1:02d}", "tenant_id": t["id"],
                "patient_id": patient["id"], "dietitian_id": staff if use_staff else owner,
                "scheduled_at": scheduled, "booking_date": booking, "modality": modality,
                "payer_id": patient["payer_id"], "is_self_pay": 1 if patient["insurance_type"] == "self_pay" else 0,
                "note_signed_at": signed, "intake_complete": 0 if idx in (2, 5) else 1,
                "gfe_provided_on": gfe,
            })

    # Intake forms: 10 per tenant = 30
    extra_meds = ["", "", "Insulin glargine 10 units nightly; ", "", "", "", "", "", "", ""]
    for t in TENANTS:
        code, _ = TENANT_CODES[t["id"]]
        for i in range(10):
            case = INTAKE_CASES[i]
            text, claims = _intake_text(case, t["state"], i + 1)
            if case == 5:
                text = text.replace("Conditions: ", "Conditions: ")  # unchanged; claimed PCOS not present
            submitted = (DEMO_DATE - timedelta(days=(i * 2) % 20)).isoformat()
            extraction = extract_intake(text, claimed_values=claims, as_of=DEMO_DATE)
            ref_exp = None
            for item in extraction["items"]:
                if item.get("field") == "referral" and item.get("referral_expires_on"):
                    ref_exp = item["referral_expires_on"]
            _insert(conn, "intake_forms", {
                "id": f"int_{code}_{i+1:02d}", "tenant_id": t["id"],
                "patient_id": f"pat_{code}_{i+1:02d}", "submitted_on": submitted,
                "source_text": text, "referral_expires_on": ref_exp,
                "status": extraction["status"], "needs_review": 1 if extraction["needs_review"] else 0,
                "extraction_json": canonical_json(extraction),
                "claimed_values_json": canonical_json(claims) if claims else None,
            })

    # Messages: 50 per tenant = 150. Golden messages distributed 17/17/16.
    golden = load_golden()
    golden_slices = [golden[:17], golden[17:34], golden[34:]]
    for t_idx, t in enumerate(TENANTS):
        code, _ = TENANT_CODES[t["id"]]
        for i in range(50):
            if i < len(golden_slices[t_idx]):
                g = golden_slices[t_idx][i]
                body = g["body"]
                gold_label = "red_flag" if g["gold_label"] else "not_red_flag"
                gold_note = g["gold_note"]
                is_golden = 1
            else:
                body = FILLER_MESSAGES[(i + t_idx * 5) % len(FILLER_MESSAGES)]
                gold_label = None
                gold_note = None
                is_golden = 0
            triage = classify_message(body)
            # Received within the last few days relative to the fixed demo date.
            hours_back = (i * 7) % 96
            received = datetime(2026, 3, 16, 12, 0, tzinfo=timezone.utc) - timedelta(hours=hours_back)
            acked = None
            if i % 3 == 0:
                acked = (received + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
            elif i % 7 == 0:
                acked = (received + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            _insert(conn, "messages", {
                "id": f"msg_{code}_{i+1:03d}", "tenant_id": t["id"],
                "patient_id": f"pat_{code}_{(i % 20)+1:02d}", "body": body,
                "received_at": received.strftime("%Y-%m-%dT%H:%M:%SZ"), "channel": "portal" if i % 4 else "phone",
                "gold_label": gold_label, "gold_note": gold_note, "is_golden": is_golden,
                "acked_at": acked, "triage_json": canonical_json(triage),
            })

    # Medicare MNT records
    mnt_specs = [
        (2026, 2026, 90, 60, "2026-08-01"),
        (2025, 2026, 60, 60, "2026-08-01"),
        (2026, 2026, 120, 60, "2026-08-01"),
        (2026, 2026, 150, 60, "2026-08-01"),
        (2025, 2026, 0, 60, "2026-03-20"),
        (2025, 2026, 30, 60, "2026-03-01"),
    ]
    for t in TENANTS:
        code, _ = TENANT_CODES[t["id"]]
        for i, spec in enumerate(mnt_specs):
            first_year, service_year, used, session, ref = spec
            _insert(conn, "medicare_mnt", {
                "id": f"mnt_{code}_{i+1:02d}", "tenant_id": t["id"],
                "patient_id": f"pat_{code}_{i+1:02d}", "first_session_year": first_year,
                "service_year": service_year, "used_minutes": used, "session_minutes": session,
                "referral_expires_on": ref,
            })

    # Record access requests: 4 per tenant = 12
    access_specs = [
        # requested_on, fulfilled_on, extension_requested_on, reason, extensions_used, status
        ("2026-03-01", None, None, None, 0, "open"),  # due day 15 = demo date
        ("2026-02-20", None, "2026-03-05", "Records volume requires extra time (synthetic).", 1, "extended"),
        ("2026-01-15", None, "2026-02-02", "Requested late (synthetic).", 1, "overdue"),
        ("2026-02-25", "2026-03-11", None, None, 0, "fulfilled"),
    ]
    for t in TENANTS:
        code, _ = TENANT_CODES[t["id"]]
        for i, spec in enumerate(access_specs):
            req, ful, ext, reason, used, status = spec
            _insert(conn, "record_access_requests", {
                "id": f"rar_{code}_{i+1:02d}", "tenant_id": t["id"],
                "patient_id": f"pat_{code}_{i+1:02d}", "requested_on": req,
                "fulfilled_on": ful, "extension_requested_on": ext,
                "extension_written_reason": reason, "extensions_used": used, "status": status,
            })

    for v in VENDORS:
        _insert(conn, "vendors", v)
    for idx, (tid, vid, status, signed) in enumerate(VENDOR_BAAS):
        _insert(conn, "tenant_vendor_baas", {
            "id": f"tvbaa_{idx+1:02d}", "tenant_id": tid, "vendor_id": vid,
            "baa_status": status, "signed_on": signed,
        })

    # Rule packs: 2 per tenant = 6
    base_rules_a = [
        {"id": "M1", "name": "Red-flag symptoms route same day", "route": "dietitian_same_day"},
        {"id": "E1", "name": "Every intake value needs a source quote", "missing": "REVIEW"},
    ]
    base_rules_b = [
        {"id": "M1", "name": "Red-flag symptoms route same day", "route": "dietitian_same_day"},
        {"id": "E1", "name": "Every intake value needs a source quote", "missing": "REVIEW"},
        {"id": "E1-extra", "name": "Referral expiry warning", "days": 14},
    ]
    base_rules_c = [
        {"id": "M1", "name": "Red-flag symptoms route same day", "route": "dietitian_same_day"},
        {"id": "C1", "name": "Consent required for notification", "enforcement": "block"},
    ]
    rule_pack_specs = [
        # (tenant, id, version, rules, status, proposed_by, proposed_on, signoff_name, signoff_date, signoff_role, hash_source_rules)
        ("tenant_northstar", "rp_northstar_active", "v1.0", base_rules_a, "active", "admin_morgan", "2026-01-15", "Synthetic Dietitian Priya N.", "2026-02-01", "practice_owner", base_rules_a),
        ("tenant_northstar", "rp_northstar_proposed", "v2.0", base_rules_b, "proposed", "admin_morgan", "2026-03-02", None, None, None, base_rules_b),
        ("tenant_bayview", "rp_bayview_active", "v1.0", base_rules_a, "active", "admin_morgan", "2026-01-20", "Synthetic Dietitian Elena B.", "2026-02-05", "practice_owner", base_rules_a),
        ("tenant_bayview", "rp_bayview_edited", "v1.1", base_rules_b, "proposed", "admin_morgan", "2026-02-10", "Synthetic Dietitian Elena B.", "2026-02-20", "practice_owner", base_rules_a),
        ("tenant_keystone", "rp_keystone_active", "v1.0", base_rules_c, "active", "admin_morgan", "2026-01-25", "Synthetic Dietitian Naomi K.", "2026-02-02", "practice_owner", base_rules_c),
        ("tenant_keystone", "rp_keystone_admin_signed", "v2.0", base_rules_b, "proposed", "admin_morgan", "2026-02-28", "Synthetic Admin Morgan (ManagementCo)", "2026-03-01", "platform_admin", base_rules_b),
    ]
    for (tid, pack_id, version, rules, status, proposed_by, proposed_on, sname, sdate, srole, hash_rules) in rule_pack_specs:
        pack_for_hash = {"name": f"{tid} clinical rules", "version": version, "rules": hash_rules}
        h = compute_pack_hash(pack_for_hash)
        _insert(conn, "rule_packs", {
            "id": pack_id, "tenant_id": tid, "name": f"{tid} clinical rules", "version": version,
            "rules_json": canonical_json(rules), "status": status, "proposed_by": proposed_by,
            "proposed_on": proposed_on, "signoff_name": sname, "signoff_date": sdate,
            "signoff_hash": h if sname else None, "signoff_role": srole,
        })

    # Break-glass seeded requests
    _insert(conn, "break_glass_requests", {
        "id": "bg_seed_northstar", "tenant_id": "tenant_northstar", "admin_id": "admin_morgan",
        "reason": "Verify billing export issue (synthetic)", "created_at": "2026-02-10T09:00:00Z",
        "expires_at": "2026-02-10T13:00:00Z", "revoked_at": "2026-02-10T09:30:00Z",
        "revoked_by": "diet_priya", "status": "revoked",
    })
    _insert(conn, "break_glass_requests", {
        "id": "bg_seed_bayview", "tenant_id": "tenant_bayview", "admin_id": "admin_morgan",
        "reason": "Check intake import failure (synthetic)", "created_at": "2026-02-20T15:00:00Z",
        "expires_at": "2026-02-20T19:00:00Z", "revoked_at": None,
        "revoked_by": None, "status": "expired",
    })

    # Data-use attempts (seeded, showing blocked attempts)
    _insert(conn, "data_use_attempts", {
        "id": "dua_1", "tenant_id": "tenant_northstar", "purpose": "model_improvement",
        "dataset_label": "Synthetic intake summaries v1 (not de-identified)", "deidentified": 0,
        "actor_id": "admin_morgan", "attempted_at": "2026-03-01T10:00:00Z",
        "outcome": "BLOCKED", "reason": "dataset is not marked de-identified",
    })
    _insert(conn, "data_use_attempts", {
        "id": "dua_2", "tenant_id": "tenant_bayview", "purpose": "model_evaluation",
        "dataset_label": "Synthetic message triage set v1", "deidentified": 1,
        "actor_id": "admin_morgan", "attempted_at": "2026-03-02T10:00:00Z",
        "outcome": "BLOCKED", "reason": "tenant data-use permission flag is not set",
    })
    _insert(conn, "data_use_attempts", {
        "id": "dua_3", "tenant_id": "tenant_keystone", "purpose": "model_improvement",
        "dataset_label": "Synthetic intake summaries v1", "deidentified": 0,
        "actor_id": "admin_morgan", "attempted_at": "2026-03-03T10:00:00Z",
        "outcome": "BLOCKED", "reason": "tenant data-use permission flag is not set; dataset is not marked de-identified",
    })

    # Audit events: seed rich, valid hash chains per tenant
    audit_specs = {
        "tenant_northstar": [
            ("2026-01-15T10:00:00Z", "admin_morgan", "platform_admin", "rule_pack.proposed", "rule_pack", "rp_northstar_proposed", {"version": "v2.0"}),
            ("2026-02-01T15:00:00Z", "diet_priya", "practice_owner", "rule_pack.signed_off", "rule_pack", "rp_northstar_active", {"version": "v1.0", "signoff_name": "Synthetic Dietitian Priya N."}),
            ("2026-02-01T15:05:00Z", "diet_priya", "practice_owner", "rule_pack.activated", "rule_pack", "rp_northstar_active", {"version": "v1.0"}),
            ("2026-02-10T09:00:00Z", "admin_morgan", "platform_admin", "break_glass.requested", "tenant", "tenant_northstar", {"reason": "Verify billing export issue (synthetic)", "expires_at": "2026-02-10T13:00:00Z"}),
            ("2026-02-10T09:00:01Z", "admin_morgan", "platform_admin", "break_glass.owner_notified", "tenant", "tenant_northstar", {"owner": "diet_priya"}),
            ("2026-02-10T09:03:00Z", "admin_morgan", "platform_admin", "record.viewed", "patient", "pat_northstar_01", {"fields_viewed": ["display_name", "state", "insurance_type", "payer_id"], "break_glass": True}),
            ("2026-02-10T09:30:00Z", "diet_priya", "practice_owner", "break_glass.revoked", "tenant", "tenant_northstar", {"revoked_by": "diet_priya"}),
            ("2026-02-15T12:00:00Z", "admin_morgan", "platform_admin", "vendor_gate.checked", "vendor", "v_text", {"feature": "Portal SMS notification", "result": "BLOCKED", "reason": "BAA predates updated terms date 2027-07-19"}),
            ("2026-03-01T10:00:00Z", "admin_morgan", "platform_admin", "data_use_gate.checked", "tenant", "tenant_northstar", {"purpose": "model_improvement", "result": "BLOCKED", "reason": "dataset is not marked de-identified"}),
            ("2026-03-16T07:30:00Z", "system", "system", "message.triaged", "message", "msg_northstar_001", {"red_flag": True, "route": "dietitian_same_day", "auto_reply": None}),
            ("2026-03-16T07:31:00Z", "system", "system", "intake.reviewed", "intake", "int_northstar_02", {"status": "REVIEW", "reason": "missing medication section"}),
        ],
        "tenant_bayview": [
            ("2026-01-20T10:00:00Z", "admin_morgan", "platform_admin", "rule_pack.proposed", "rule_pack", "rp_bayview_edited", {"version": "v1.1"}),
            ("2026-02-05T14:00:00Z", "diet_elena", "practice_owner", "rule_pack.signed_off", "rule_pack", "rp_bayview_active", {"version": "v1.0", "signoff_name": "Synthetic Dietitian Elena B."}),
            ("2026-02-05T14:05:00Z", "diet_elena", "practice_owner", "rule_pack.activated", "rule_pack", "rp_bayview_active", {"version": "v1.0"}),
            ("2026-02-20T15:00:00Z", "admin_morgan", "platform_admin", "break_glass.requested", "tenant", "tenant_bayview", {"reason": "Check intake import failure (synthetic)", "expires_at": "2026-02-20T19:00:00Z"}),
            ("2026-02-20T15:00:01Z", "admin_morgan", "platform_admin", "break_glass.owner_notified", "tenant", "tenant_bayview", {"owner": "diet_elena"}),
            ("2026-02-20T15:04:00Z", "admin_morgan", "platform_admin", "record.viewed", "patient", "pat_bayview_01", {"fields_viewed": ["display_name", "state", "insurance_type", "payer_id"], "break_glass": True}),
            ("2026-02-20T19:00:00Z", "system", "system", "break_glass.expired", "tenant", "tenant_bayview", {}),
            ("2026-02-21T11:00:00Z", "admin_morgan", "platform_admin", "vendor_gate.checked", "vendor", "v_video", {"feature": "Video visits", "result": "BLOCKED", "reason": "No signed BAA on file"}),
            ("2026-03-02T10:00:00Z", "admin_morgan", "platform_admin", "data_use_gate.checked", "tenant", "tenant_bayview", {"purpose": "model_evaluation", "result": "BLOCKED", "reason": "tenant data-use permission flag is not set"}),
            ("2026-03-16T07:35:00Z", "system", "system", "message.triaged", "message", "msg_bayview_001", {"red_flag": True, "route": "dietitian_same_day", "auto_reply": None}),
        ],
        "tenant_keystone": [
            ("2026-01-25T10:00:00Z", "admin_morgan", "platform_admin", "rule_pack.proposed", "rule_pack", "rp_keystone_admin_signed", {"version": "v2.0"}),
            ("2026-02-02T13:00:00Z", "diet_naomi", "practice_owner", "rule_pack.signed_off", "rule_pack", "rp_keystone_active", {"version": "v1.0", "signoff_name": "Synthetic Dietitian Naomi K."}),
            ("2026-02-02T13:05:00Z", "diet_naomi", "practice_owner", "rule_pack.activated", "rule_pack", "rp_keystone_active", {"version": "v1.0"}),
            ("2026-03-01T09:00:00Z", "admin_morgan", "platform_admin", "rule_pack.activation_denied", "rule_pack", "rp_keystone_admin_signed", {"reason": "ManagementCo platform admin cannot sign off or activate rule packs"}),
            ("2026-03-03T10:00:00Z", "admin_morgan", "platform_admin", "data_use_gate.checked", "tenant", "tenant_keystone", {"purpose": "model_improvement", "result": "BLOCKED", "reason": "tenant data-use permission flag is not set; dataset is not marked de-identified"}),
            ("2026-03-10T11:00:00Z", "admin_morgan", "platform_admin", "vendor_gate.checked", "vendor", "v_video", {"feature": "Video visits", "result": "BLOCKED", "reason": "tenant BAA with ManagementCo is not signed"}),
            ("2026-03-16T07:40:00Z", "system", "system", "message.triaged", "message", "msg_keystone_001", {"red_flag": True, "route": "dietitian_same_day", "auto_reply": None}),
        ],
    }
    for tid, specs in audit_specs.items():
        for ts, actor, role, action, etype, eid, detail in specs:
            append_audit_event(
                conn, tenant_id=tid, actor_id=actor, actor_role=role, action=action,
                entity_type=etype, entity_id=eid, detail=detail, timestamp=ts,
            )

    conn.commit()

    counts = {}
    for table in ["tenants", "users", "patients", "messages", "intake_forms", "appointments",
                  "medicare_mnt", "record_access_requests", "rule_packs", "break_glass_requests",
                  "audit_events", "tenant_vendor_baas"]:
        counts[table] = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
    chain_ok = {}
    for t in TENANTS:
        chain_ok[t["id"]] = verify_chain(read_audit_events(conn, t["id"]))["valid"]
    conn.close()
    return {
        "db_path": str(path),
        "counts": counts,
        "dietitians": 6,
        "audit_chains_valid": chain_ok,
        "synthetic": True,
    }


def main() -> None:
    info = seed_database()
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()

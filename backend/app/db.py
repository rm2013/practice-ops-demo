"""SQLite schema and connection helpers."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "data" / "demo.sqlite3"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    state TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'UTC',
    baa_status TEXT NOT NULL,
    baa_signed_on TEXT,
    data_use_permission INTEGER NOT NULL DEFAULT 0,
    deidentified_default INTEGER NOT NULL DEFAULT 0,
    retention_note TEXT NOT NULL,
    owner_only_signoff INTEGER NOT NULL DEFAULT 0,
    synthetic INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    tenant_id TEXT,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    license_state TEXT,
    license_number TEXT,
    license_verified_on TEXT,
    license_expires_on TEXT,
    is_owner INTEGER NOT NULL DEFAULT 0,
    synthetic INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);

CREATE TABLE IF NOT EXISTS payers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payer_enrollments (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    dietitian_id TEXT NOT NULL,
    payer_id TEXT NOT NULL,
    status TEXT NOT NULL,
    effective_on TEXT,
    end_on TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (dietitian_id) REFERENCES users(id),
    FOREIGN KEY (payer_id) REFERENCES payers(id)
);

CREATE TABLE IF NOT EXISTS patients (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    state TEXT NOT NULL,
    insurance_type TEXT NOT NULL,
    payer_id TEXT,
    consent_notifications INTEGER NOT NULL DEFAULT 0,
    opted_out INTEGER NOT NULL DEFAULT 0,
    synthetic INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);

CREATE TABLE IF NOT EXISTS appointments (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    dietitian_id TEXT NOT NULL,
    scheduled_at TEXT NOT NULL,
    booking_date TEXT NOT NULL,
    modality TEXT NOT NULL,
    payer_id TEXT,
    is_self_pay INTEGER NOT NULL DEFAULT 0,
    note_signed_at TEXT,
    intake_complete INTEGER NOT NULL DEFAULT 1,
    gfe_provided_on TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (patient_id) REFERENCES patients(id),
    FOREIGN KEY (dietitian_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS intake_forms (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    submitted_on TEXT NOT NULL,
    source_text TEXT NOT NULL,
    referral_expires_on TEXT,
    status TEXT NOT NULL,
    needs_review INTEGER NOT NULL DEFAULT 0,
    extraction_json TEXT,
    claimed_values_json TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (patient_id) REFERENCES patients(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    body TEXT NOT NULL,
    received_at TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'portal',
    gold_label TEXT,
    gold_note TEXT,
    is_golden INTEGER NOT NULL DEFAULT 0,
    acked_at TEXT,
    triage_json TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (patient_id) REFERENCES patients(id)
);

CREATE TABLE IF NOT EXISTS medicare_mnt (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    first_session_year INTEGER NOT NULL,
    service_year INTEGER NOT NULL,
    used_minutes INTEGER NOT NULL DEFAULT 0,
    session_minutes INTEGER NOT NULL DEFAULT 60,
    referral_expires_on TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (patient_id) REFERENCES patients(id)
);

CREATE TABLE IF NOT EXISTS record_access_requests (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    requested_on TEXT NOT NULL,
    fulfilled_on TEXT,
    extension_requested_on TEXT,
    extension_written_reason TEXT,
    extensions_used INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (patient_id) REFERENCES patients(id)
);

CREATE TABLE IF NOT EXISTS vendors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    feature_name TEXT NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS tenant_vendor_baas (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    vendor_id TEXT NOT NULL,
    baa_status TEXT NOT NULL,
    signed_on TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
    FOREIGN KEY (vendor_id) REFERENCES vendors(id)
);

CREATE TABLE IF NOT EXISTS rule_packs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    rules_json TEXT NOT NULL,
    status TEXT NOT NULL,
    proposed_by TEXT,
    proposed_on TEXT,
    signoff_name TEXT,
    signoff_date TEXT,
    signoff_hash TEXT,
    signoff_role TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);

CREATE TABLE IF NOT EXISTS break_glass_requests (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    admin_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    revoked_by TEXT,
    status TEXT NOT NULL,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    detail_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    UNIQUE (tenant_id, seq),
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);

CREATE TABLE IF NOT EXISTS data_use_attempts (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    dataset_label TEXT NOT NULL,
    deidentified INTEGER NOT NULL,
    actor_id TEXT NOT NULL,
    attempted_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reason TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);
"""


def db_path() -> Path:
    p = os.environ.get("DEMO_DB_PATH")
    return Path(p) if p else DEFAULT_DB_PATH


def connect(path: Path | str | None = None, *, read_only: bool = False) -> sqlite3.Connection:
    """Open the demo database.

    The public API uses read_only=True so it works on read-only serverless
    filesystems (e.g. Vercel) and cannot mutate the seeded data.
    """
    p = Path(path) if path else db_path()
    if str(p) == ":memory:":
        conn = sqlite3.connect(":memory:")
    elif read_only:
        resolved = p.resolve()
        conn = sqlite3.connect(f"file:{resolved.as_posix()}?mode=ro", uri=True)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()

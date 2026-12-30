"""Per-tenant hash-chained audit log.

Each tenant has an independent chain starting at GENESIS_HASH.
entry_hash = sha256(prev_hash + "|" + canonical_json(payload))
where payload excludes entry_hash.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from typing import Any

from .utils import canonical_json

GENESIS_HASH = "0" * 64


def hash_entry(prev_hash: str, payload: dict[str, Any]) -> str:
    body = canonical_json(payload)
    return hashlib.sha256(f"{prev_hash}|{body}".encode("utf-8")).hexdigest()


def build_entry(
    *,
    tenant_id: str,
    seq: int,
    timestamp: str,
    actor_id: str,
    actor_role: str,
    action: str,
    entity_type: str,
    entity_id: str | None,
    detail: dict[str, Any] | None,
    prev_hash: str,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "tenant_id": tenant_id,
        "seq": seq,
        "timestamp": timestamp,
        "actor_id": actor_id,
        "actor_role": actor_role,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "detail": detail or {},
    }
    entry_hash = hash_entry(prev_hash, payload)
    return {**payload, "prev_hash": prev_hash, "entry_hash": entry_hash}


def verify_chain(entries: list[dict[str, Any]], genesis: str = GENESIS_HASH) -> dict[str, Any]:
    """Verify ordering, sequence continuity, prev links and hashes."""
    problems: list[str] = []
    prev = genesis
    expected_seq: int | None = None
    ordered = sorted(entries, key=lambda e: (e.get("seq", 0), e.get("timestamp", "")))
    for idx, entry in enumerate(ordered):
        seq = entry.get("seq")
        if expected_seq is None:
            expected_seq = seq
        if seq != expected_seq:
            problems.append(f"entry {idx}: expected seq {expected_seq}, got {seq}")
            expected_seq = seq
        if entry.get("prev_hash") != prev:
            problems.append(f"seq {seq}: prev_hash does not match previous entry hash")
        payload = {
            "tenant_id": entry.get("tenant_id"),
            "seq": entry.get("seq"),
            "timestamp": entry.get("timestamp"),
            "actor_id": entry.get("actor_id"),
            "actor_role": entry.get("actor_role"),
            "action": entry.get("action"),
            "entity_type": entry.get("entity_type"),
            "entity_id": entry.get("entity_id"),
            "detail": entry.get("detail") or {},
        }
        expected_hash = hash_entry(prev, payload)
        if entry.get("entry_hash") != expected_hash:
            problems.append(f"seq {seq}: entry_hash mismatch (tampered or broken link)")
        prev = entry.get("entry_hash", "")
        expected_seq += 1
    return {
        "valid": len(problems) == 0,
        "checked_entries": len(ordered),
        "problems": problems,
        "head_hash": prev if ordered else genesis,
    }


def append_audit_event(
    conn: sqlite3.Connection,
    *,
    tenant_id: str,
    actor_id: str,
    actor_role: str,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    detail: dict[str, Any] | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Append a persisted event to a tenant's hash chain (used by seed/tests)."""
    row = conn.execute(
        "SELECT seq, entry_hash FROM audit_events WHERE tenant_id = ? ORDER BY seq DESC LIMIT 1",
        (tenant_id,),
    ).fetchone()
    if row is None:
        prev_hash, seq = GENESIS_HASH, 1
    else:
        prev_hash, seq = row["entry_hash"], int(row["seq"]) + 1
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = build_entry(
        tenant_id=tenant_id,
        seq=seq,
        timestamp=ts,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail or {},
        prev_hash=prev_hash,
    )
    conn.execute(
        """INSERT INTO audit_events
           (tenant_id, seq, timestamp, actor_id, actor_role, action, entity_type, entity_id,
            detail_json, prev_hash, entry_hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            entry["tenant_id"], entry["seq"], entry["timestamp"], entry["actor_id"], entry["actor_role"],
            entry["action"], entry["entity_type"], entry["entity_id"], canonical_json(entry["detail"]),
            entry["prev_hash"], entry["entry_hash"],
        ),
    )
    return entry


def read_audit_events(conn: sqlite3.Connection, tenant_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM audit_events WHERE tenant_id = ? ORDER BY seq ASC", (tenant_id,)
    ).fetchall()
    out = []
    for row in rows:
        d = dict(row)
        d["detail"] = __import__("json").loads(d.pop("detail_json") or "{}")
        out.append(d)
    return out


def head_of(conn: sqlite3.Connection, tenant_id: str) -> tuple[int, str]:
    row = conn.execute(
        "SELECT seq, entry_hash FROM audit_events WHERE tenant_id = ? ORDER BY seq DESC LIMIT 1",
        (tenant_id,),
    ).fetchone()
    if row is None:
        return 0, GENESIS_HASH
    return int(row["seq"]), row["entry_hash"]

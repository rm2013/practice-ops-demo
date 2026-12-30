"""Hash-chained audit log tests."""
from __future__ import annotations

import copy

from app.audit import GENESIS_HASH, append_audit_event, head_of, read_audit_events, verify_chain
from app.seed import TENANTS


def test_seeded_chains_are_valid_and_per_tenant():
    from app.db import connect
    from app.seed import seed_database
    import tempfile
    from pathlib import Path
    p = Path(tempfile.mkdtemp()) / "audit.sqlite3"
    seed_database(p)
    conn = connect(p)
    for t in TENANTS:
        events = read_audit_events(conn, t["id"])
        assert len(events) >= 7
        assert events[0]["seq"] == 1
        assert events[0]["prev_hash"] == GENESIS_HASH
        ver = verify_chain(events)
        assert ver["valid"] is True
        assert ver["head_hash"] == events[-1]["entry_hash"]
        for prev, cur in zip(events, events[1:]):
            assert cur["prev_hash"] == prev["entry_hash"]
            assert cur["seq"] == prev["seq"] + 1
    # Chains are independent: same seq but different hashes across tenants.
    a = read_audit_events(conn, "tenant_northstar")[0]
    b = read_audit_events(conn, "tenant_bayview")[0]
    assert a["seq"] == b["seq"] == 1
    assert a["prev_hash"] == b["prev_hash"] == GENESIS_HASH
    assert a["entry_hash"] != b["entry_hash"]
    conn.close()


def test_tampering_with_detail_breaks_chain(conn):
    events = read_audit_events(conn, "tenant_northstar")
    tampered = copy.deepcopy(events)
    tampered[2]["detail"]["version"] = "v9.9-tampered"
    ver = verify_chain(tampered)
    assert ver["valid"] is False
    assert any("entry_hash mismatch" in p for p in ver["problems"])


def test_deleting_or_reordering_breaks_chain(conn):
    events = read_audit_events(conn, "tenant_northstar")
    missing = [e for i, e in enumerate(events) if i != 3]
    ver = verify_chain(missing)
    assert ver["valid"] is False
    reordered = copy.deepcopy(events)
    reordered[1]["seq"], reordered[2]["seq"] = reordered[2]["seq"], reordered[1]["seq"]
    assert verify_chain(reordered)["valid"] is False


def test_appending_extends_chain(conn):
    before_seq, before_hash = head_of(conn, "tenant_bayview")
    entry = append_audit_event(
        conn, tenant_id="tenant_bayview", actor_id="diet_elena", actor_role="practice_owner",
        action="record.viewed", entity_type="patient", entity_id="pat_bayview_01",
        detail={"fields_viewed": ["display_name"]}, timestamp="2026-03-16T12:00:00Z",
    )
    assert entry["seq"] == before_seq + 1
    assert entry["prev_hash"] == before_hash
    conn.commit()
    events = read_audit_events(conn, "tenant_bayview")
    assert verify_chain(events)["valid"] is True


def test_record_view_events_are_present_in_seed(conn):
    events = read_audit_events(conn, "tenant_northstar")
    views = [e for e in events if e["action"] == "record.viewed"]
    assert views
    assert views[0]["entity_type"] == "patient"
    assert views[0]["detail"]["break_glass"] is True


def test_meta_audit_heads_match_db(conn):
    from app.services import get_meta
    meta = get_meta(conn)
    for t in meta["tenants"]:
        seq, head = head_of(conn, t["id"])
        assert t["audit_head"] == {"seq": seq, "entry_hash": head}
        assert t["audit_chain_valid"] is True
        assert t["audit_events_count"] == seq

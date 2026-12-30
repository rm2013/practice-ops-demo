"""T2 Medicare MNT and T3 record-access timer boundary tests."""
from __future__ import annotations

from app.rules.medicare import evaluate_medicare_mnt
from app.rules.record_access import evaluate_record_access


def mnt(**kw):
    base = {"first_session_year": 2026, "service_year": 2026, "used_minutes": 0,
            "session_minutes": 60, "referral_expires_on": "2026-08-01", "as_of": "2026-03-16"}
    base.update(kw)
    return evaluate_medicare_mnt(**base)


def test_t2_first_year_allowance_is_three_hours():
    r = mnt(used_minutes=0, session_minutes=60)
    assert r["status"] == "PASS"
    assert r["allowance_hours"] == 3
    assert r["remaining_after_minutes"] == 120
    assert r["config_label"] == "UNAPPROVED: dietitian or attorney to confirm"


def test_t2_later_calendar_year_allowance_is_two_hours():
    r = mnt(first_session_year=2025, service_year=2026, used_minutes=0, session_minutes=30)
    assert r["allowance_hours"] == 2
    assert r["remaining_after_minutes"] == 90
    assert r["status"] == "PASS"


def test_t2_first_year_exact_allowance_warns_not_blocks():
    # 3h = 180 min; used 120 + session 60 = 180 -> 0 remaining, not blocked.
    r = mnt(used_minutes=120, session_minutes=60)
    assert r["remaining_after_minutes"] == 0
    assert r["status"] == "WARNING"


def test_t2_later_year_exact_allowance_warns_not_blocks():
    r = mnt(first_session_year=2025, service_year=2026, used_minutes=60, session_minutes=60)
    assert r["allowance_hours"] == 2
    assert r["remaining_after_minutes"] == 0
    assert r["status"] == "WARNING"


def test_t2_over_allowance_by_one_minute_blocks():
    r = mnt(used_minutes=121, session_minutes=60)
    assert r["remaining_after_minutes"] == -1
    assert r["status"] == "BLOCKED"
    assert r["remaining_minutes"] == 59


def test_t2_warning_threshold_boundary():
    # 3h allowance, used 60, session 60 -> 60 remaining -> warning (<= 60).
    warn = mnt(used_minutes=60, session_minutes=60)
    assert warn["remaining_after_minutes"] == 60
    assert warn["status"] == "WARNING"
    ok = mnt(used_minutes=59, session_minutes=60)
    assert ok["remaining_after_minutes"] == 61
    assert ok["status"] == "PASS"


def test_t2_referral_expiry_alerts_and_boundaries():
    # as_of 2026-03-16, alert window 14 days.
    ok = mnt(referral_expires_on="2026-03-31")  # 15 days
    assert ok["referral_status"] == "ok"
    assert ok["status"] == "PASS"
    soon = mnt(referral_expires_on="2026-03-30")  # 14 days inclusive
    assert soon["referral_status"] == "expiring_soon"
    assert soon["status"] == "WARNING"
    today = mnt(referral_expires_on="2026-03-16")  # expires today -> not expired, expiring soon
    assert today["referral_status"] == "expiring_soon"
    expired = mnt(referral_expires_on="2026-03-15")
    assert expired["referral_status"] == "expired"
    assert expired["status"] == "REVIEW"
    missing = mnt(referral_expires_on=None)
    assert missing["status"] == "REVIEW"


def test_t2_over_allowance_takes_precedence_over_referral():
    r = mnt(used_minutes=150, session_minutes=60, referral_expires_on="2026-03-01")
    assert r["status"] == "BLOCKED"


def ra(**kw):
    base = {"requested_on": "2026-03-01", "as_of": "2026-03-16"}
    base.update(kw)
    return evaluate_record_access(**base)


def test_t3_base_deadline_is_15_calendar_days():
    r = ra(fulfilled_on="2026-03-16")
    assert r["due_on"] == "2026-03-16"
    assert r["status"] == "PASS"


def test_t3_pending_on_day_15_and_overdue_day_16():
    on_day_15 = ra(as_of="2026-03-16")
    assert on_day_15["due_on"] == "2026-03-16"
    assert on_day_15["status"] == "PENDING"
    assert on_day_15["overdue"] is False
    day_16 = ra(as_of="2026-03-17")
    assert day_16["status"] == "FAIL"
    assert day_16["overdue"] is True


def test_t3_fulfilled_one_day_late_fails():
    r = ra(fulfilled_on="2026-03-17")
    assert r["status"] == "FAIL"


def test_t3_extension_on_day_15_with_reason_is_allowed_inclusive():
    r = ra(extension_requested_on="2026-03-16",
           extension_written_reason="Large record set (synthetic).", as_of="2026-03-16")
    assert r["status"] == "PENDING"
    assert r["extension_status"] == "granted"
    assert r["original_due_on"] == "2026-03-16"
    assert r["due_on"] == "2026-04-15"
    assert r["extension_allowed"] is True


def test_t3_extension_on_day_16_is_denied():
    r = ra(extension_requested_on="2026-03-17",
           extension_written_reason="Asked too late (synthetic).", as_of="2026-03-17")
    assert r["status"] == "BLOCKED"
    assert r["extension_status"] == "denied"
    assert r["extension_allowed"] is False
    assert r["due_on"] == "2026-03-16"
    assert "after day 15" in r["extension_denied_reason"]


def test_t3_extension_requires_written_reason():
    r = ra(extension_requested_on="2026-03-10", extension_written_reason="   ", as_of="2026-03-10")
    assert r["status"] == "BLOCKED"
    assert "written reason" in r["extension_denied_reason"].lower()


def test_t3_only_one_extension_allowed():
    r = ra(extension_requested_on="2026-03-10", extension_written_reason="Second try", extensions_used=1,
           as_of="2026-03-10")
    assert r["status"] == "BLOCKED"
    assert "one extension" in r["extension_denied_reason"].lower()


def test_t3_calendar_days_include_weekends_and_extension_day_can_be_weekend():
    # Requested Fri 2026-03-06 -> due Sun 2026-03-21 (15 calendar days).
    r = ra(requested_on="2026-03-06", extension_requested_on="2026-03-21",
           extension_written_reason="Weekend upload (synthetic).", as_of="2026-03-21")
    assert r["original_due_on"] == "2026-03-21"
    assert r["extension_status"] == "granted"
    assert r["due_on"] == "2026-04-20"


def test_t3_extended_pending_on_extended_due_and_overdue_after():
    pending = ra(extension_requested_on="2026-03-10", extension_written_reason="Reason",
                  as_of="2026-04-15")
    assert pending["status"] == "PENDING"
    assert pending["due_on"] == "2026-04-15"
    overdue = ra(extension_requested_on="2026-03-10", extension_written_reason="Reason",
                  as_of="2026-04-16")
    assert overdue["status"] == "FAIL"

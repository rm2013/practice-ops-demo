"""T1 GFE timing and business-day calculator boundary tests."""
from __future__ import annotations

from app.rules.gfe import evaluate_gfe
from app.utils import add_business_days, business_days_between, holidays_from_cfg, parse_date

H = holidays_from_cfg()


def test_add_business_days_weekend():
    assert add_business_days(parse_date("2026-03-13"), 1, H) == parse_date("2026-03-16")  # Fri -> Mon
    assert add_business_days(parse_date("2026-03-16"), 1, H) == parse_date("2026-03-17")


def test_add_business_days_holiday():
    # 2026-07-03 is a configured holiday; Jul 4-5 weekend.
    assert add_business_days(parse_date("2026-07-01"), 1, H) == parse_date("2026-07-02")
    assert add_business_days(parse_date("2026-07-01"), 2, H) == parse_date("2026-07-06")
    # Dec 24 + 1 business day skips Dec 25 holiday and the weekend.
    assert add_business_days(parse_date("2026-12-24"), 1, H) == parse_date("2026-12-28")


def test_business_days_between():
    assert business_days_between(parse_date("2026-03-09"), parse_date("2026-03-12"), H) == 3
    assert business_days_between(parse_date("2026-03-09"), parse_date("2026-03-16"), H) == 5
    assert business_days_between(parse_date("2026-07-01"), parse_date("2026-07-06"), H) == 2
    assert business_days_between(parse_date("2026-03-16"), parse_date("2026-03-15"), H) == 0


def test_insured_is_not_applicable():
    r = evaluate_gfe(patient={"insurance_type": "insured"}, booking_date="2026-03-09",
                      scheduled_date="2026-03-12", as_of="2026-03-16")
    assert r["status"] == "NOT_APPLICABLE"
    assert r["message"] == "n/a"
    assert r["required"] is False


def test_three_business_days_ahead_due_one_business_day():
    r = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-09",
                      scheduled_date="2026-03-12", as_of="2026-03-09")
    assert r["required"] is True
    assert r["basis"] == "booked_3_to_9_business_days_ahead"
    assert r["due_on"] == "2026-03-10"
    assert r["config_label"] == "UNAPPROVED: dietitian or attorney to confirm"


def test_nine_business_days_ahead_due_one_business_day():
    # Mon 3/2 -> Fri 3/13 is 9 business days.
    r = evaluate_gfe(patient={"insurance_type": "uninsured"}, booking_date="2026-03-02",
                      scheduled_date="2026-03-13", as_of="2026-03-02")
    assert r["due_on"] == "2026-03-03"
    assert r["evidence"]["business_days_ahead"] == 9


def test_ten_business_days_ahead_due_three_business_days():
    # Mon 3/2 -> Mon 3/16 is 10 business days.
    r = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-02",
                      scheduled_date="2026-03-16", as_of="2026-03-02")
    assert r["basis"] == "booked_10_plus_business_days_ahead"
    assert r["due_on"] == "2026-03-05"


def test_holiday_booking_due_date():
    # Wed 7/1 -> Tue 7/7 is 3 business days (Jul 2, Jul 6, Jul 7; Jul 3 holiday).
    r = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-07-01",
                      scheduled_date="2026-07-07", as_of="2026-07-01")
    assert r["due_on"] == "2026-07-02"


def test_short_notice_no_gfe_required_unless_requested():
    r = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-16",
                      scheduled_date="2026-03-17", as_of="2026-03-16")
    assert r["status"] == "NOT_REQUIRED"
    assert r["required"] is False
    assert r["due_on"] is None
    assert r["message"] == "No GFE required unless requested. Confirm with counsel"


def test_short_notice_with_request_gets_three_business_days_from_request():
    r = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-16",
                      scheduled_date="2026-03-17", request_date="2026-03-16", as_of="2026-03-16")
    assert r["required"] is True
    assert r["basis"] == "request_within_short_notice"
    assert r["due_on"] == "2026-03-19"


def test_plain_request_three_business_days():
    r = evaluate_gfe(patient={"insurance_type": "uninsured"}, request_date="2026-03-13",
                      as_of="2026-03-13")
    assert r["basis"] == "plain_request"
    assert r["due_on"] == "2026-03-18"  # Mon 3/16, Tue 3/17, Wed 3/18


def test_provided_on_due_date_passes_and_one_day_late_fails():
    on_time = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-09",
                            scheduled_date="2026-03-12", gfe_provided_on="2026-03-10", as_of="2026-03-16")
    assert on_time["status"] == "PASS"
    late = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-09",
                         scheduled_date="2026-03-12", gfe_provided_on="2026-03-11", as_of="2026-03-16")
    assert late["status"] == "FAIL"
    assert late["overdue"] is True


def test_missing_gfe_pending_on_due_date_and_fail_after():
    on_due = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-09",
                           scheduled_date="2026-03-12", as_of="2026-03-10")
    assert on_due["status"] == "PENDING"
    after = evaluate_gfe(patient={"insurance_type": "self_pay"}, booking_date="2026-03-09",
                          scheduled_date="2026-03-12", as_of="2026-03-11")
    assert after["status"] == "FAIL"
    assert after["overdue"] is True

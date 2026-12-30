"""L1 licence match and L2 payer enrollment tests."""
from __future__ import annotations

from app.rules.licensing import evaluate_licence_match, evaluate_payer_enrollment


def lic(**kw):
    base = {"state": "OR", "verified_on": "2026-01-10", "expires_on": "2027-06-30"}
    base.update(kw)
    return base


def test_l1_in_person_not_applicable():
    r = evaluate_licence_match(modality="in_person", patient_state="OR", licence=lic(), as_of="2026-03-16")
    assert r["status"] == "NOT_APPLICABLE"


def test_l1_missing_licence_is_review_never_pass():
    r = evaluate_licence_match(modality="video", patient_state="OR", licence=None, as_of="2026-03-16")
    assert r["status"] == "REVIEW"
    assert "never PASS" in r["plain_english"]


def test_l1_missing_verified_date_is_review():
    r = evaluate_licence_match(modality="video", patient_state="OR", licence=lic(verified_on=None), as_of="2026-03-16")
    assert r["status"] == "REVIEW"
    assert r["evidence"]["reason"] == "missing_verified_date"


def test_l1_expired_is_review_and_expiry_day_is_still_valid():
    expired = evaluate_licence_match(modality="video", patient_state="OR",
                                      licence=lic(expires_on="2026-03-15"), as_of="2026-03-16")
    assert expired["status"] == "REVIEW"
    assert expired["evidence"]["reason"] == "expired"
    on_expiry = evaluate_licence_match(modality="video", patient_state="OR",
                                        licence=lic(expires_on="2026-03-16"), as_of="2026-03-16")
    assert on_expiry["status"] == "PASS"


def test_l1_stale_boundary():
    # Exactly 365 days is not stale; 366 days is stale -> REVIEW.
    ok = evaluate_licence_match(modality="video", patient_state="OR",
                                 licence=lic(verified_on="2025-03-16"), as_of="2026-03-16")
    assert ok["status"] == "PASS"
    stale = evaluate_licence_match(modality="video", patient_state="OR",
                                    licence=lic(verified_on="2025-03-15"), as_of="2026-03-16")
    assert stale["status"] == "REVIEW"
    assert stale["evidence"]["reason"] == "stale"
    assert stale["evidence"]["age_days"] == 366


def test_l1_stale_is_review_even_when_state_mismatch():
    r = evaluate_licence_match(modality="video", patient_state="CA",
                                licence=lic(state="OR", verified_on="2025-03-15"), as_of="2026-03-16")
    assert r["status"] == "REVIEW"


def test_l1_out_of_state_routes_to_manager():
    r = evaluate_licence_match(modality="video", patient_state="CA", licence=lic(state="OR"), as_of="2026-03-16")
    assert r["status"] == "ROUTE_TO_MANAGER"
    assert r["evidence"]["reason"] == "state_mismatch"


def test_l1_match_passes():
    r = evaluate_licence_match(modality="video", patient_state="OR", licence=lic(), as_of="2026-03-16")
    assert r["status"] == "PASS"


def enrol(**kw):
    base = {"payer_id": "aetna", "status": "active", "effective_on": "2024-01-01", "end_on": None}
    base.update(kw)
    return base


def test_l2_self_pay_and_uninsured_not_applicable():
    for t in ("self_pay", "uninsured"):
        r = evaluate_payer_enrollment(insurance_type=t, payer_id=None, enrollments=[], as_of="2026-03-16")
        assert r["status"] == "NOT_APPLICABLE"


def test_l2_missing_enrollment_fails():
    r = evaluate_payer_enrollment(insurance_type="insured", payer_id="aetna", enrollments=[], as_of="2026-03-16")
    assert r["status"] == "FAIL"
    assert r["evidence"]["reason"] == "missing_enrollment"


def test_l2_active_enrollment_passes_boundaries_inclusive():
    r = evaluate_payer_enrollment(insurance_type="insured", payer_id="aetna",
                                   enrollments=[enrol(effective_on="2026-03-16", end_on="2026-03-16")],
                                   as_of="2026-03-16")
    assert r["status"] == "PASS"


def test_l2_inactive_expired_or_future_enrollment_fails():
    for e in (
        enrol(status="inactive"),
        enrol(end_on="2026-03-15"),
        enrol(effective_on="2026-03-17"),
    ):
        r = evaluate_payer_enrollment(insurance_type="insured", payer_id="aetna", enrollments=[e], as_of="2026-03-16")
        assert r["status"] == "FAIL"


def test_l2_matches_only_the_visits_payer():
    r = evaluate_payer_enrollment(insurance_type="insured", payer_id="cigna",
                                   enrollments=[enrol(payer_id="aetna")], as_of="2026-03-16")
    assert r["status"] == "FAIL"

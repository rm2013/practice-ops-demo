"""Evidence-first intake extraction tests."""
from __future__ import annotations

from app.intake import extract_intake

NORMAL = """Allergies: Penicillin (rash), peanuts
Medications: Lisinopril 10mg daily; Metformin 500mg twice daily
Referral: Synthetic Provider, expires 2026-06-30
Conditions: Type 2 diabetes; Hypertension"""


def items_by_field(extraction, field):
    return extraction["by_field"].get(field, [])


def test_normal_intake_supported_and_quotes_verified():
    ex = extract_intake(NORMAL, as_of="2026-03-16")
    assert ex["status"] == "SUPPORTED"
    assert ex["needs_review"] is False
    assert ex["reasons"] == []
    assert ex["source_quote_rule"]
    for item in ex["items"]:
        assert item["quote_verified"] is True
        assert item["source_quote"] in NORMAL
    # Allergies split into two supported values with the same verbatim line.
    allergy_values = [i["value"] for i in items_by_field(ex, "allergy")]
    assert allergy_values == ["Penicillin (rash)", "peanuts"]
    assert all(i["source_quote"] == "Allergies: Penicillin (rash), peanuts" for i in items_by_field(ex, "allergy"))
    # Medications split too.
    med_values = [i["value"] for i in items_by_field(ex, "medication")]
    assert med_values == ["Lisinopril 10mg daily", "Metformin 500mg twice daily"]
    # Referral has expiry and is current.
    ref = items_by_field(ex, "referral")[0]
    assert ref["status"] == "SUPPORTED"
    assert ref["referral_expires_on"] == "2026-06-30"


def test_missing_medications_produces_review():
    text = """Allergies: Latex
Referral: Synthetic Provider, expires 2026-06-30
Conditions: Hypertension"""
    ex = extract_intake(text, as_of="2026-03-16")
    assert ex["status"] == "REVIEW"
    assert ex["needs_review"] is True
    meds = items_by_field(ex, "medication")
    assert len(meds) == 1
    assert meds[0]["status"] == "MISSING"
    assert meds[0]["source_quote"] is None
    assert any("medication: MISSING" in r for r in ex["reasons"])


def test_conflicting_allergies_produces_review_with_both_quotes():
    text = """Allergies: No known allergies
Allergies: Peanuts, shellfish
Medications: None
Referral: Synthetic Provider, expires 2026-06-30
Conditions: Type 2 diabetes"""
    ex = extract_intake(text, as_of="2026-03-16")
    assert ex["status"] == "REVIEW"
    allergies = items_by_field(ex, "allergy")
    assert len(allergies) == 2
    assert all(a["status"] == "CONFLICTING" for a in allergies)
    quotes = {a["source_quote"] for a in allergies}
    assert "Allergies: No known allergies" in quotes
    assert "Allergies: Peanuts, shellfish" in quotes
    assert all(a["quote_verified"] for a in allergies)
    assert any("allergy: CONFLICTING" in r for r in ex["reasons"])


def test_expired_referral_produces_review():
    text = NORMAL.replace("2026-06-30", "2026-02-01")
    ex = extract_intake(text, as_of="2026-03-16")
    assert ex["status"] == "REVIEW"
    ref = items_by_field(ex, "referral")[0]
    assert ref["status"] == "EXPIRED"
    assert ref["referral_expires_on"] == "2026-02-01"
    assert ref["source_quote"] in text
    assert any("referral: EXPIRED" in r for r in ex["reasons"])


def test_referral_expiring_soon_warns_without_review():
    text = NORMAL.replace("2026-06-30", "2026-03-25")  # 9 days from demo date
    ex = extract_intake(text, as_of="2026-03-16")
    assert ex["status"] == "SUPPORTED"
    ref = items_by_field(ex, "referral")[0]
    assert ref["status"] == "EXPIRING_SOON"
    assert ref["needs_review"] is False
    assert "9 days" in ref["reason"]


def test_missing_referral_expiry_produces_review():
    text = NORMAL.replace(", expires 2026-06-30", "")
    ex = extract_intake(text, as_of="2026-03-16")
    assert ex["status"] == "REVIEW"
    ref = items_by_field(ex, "referral")[0]
    assert ref["status"] == "MISSING"
    assert "no expiry date" in ref["reason"].lower()


def test_unsupported_claimed_value_without_quote_produces_review():
    ex = extract_intake(NORMAL, claimed_values={"conditions": ["PCOS"]}, as_of="2026-03-16")
    assert ex["status"] == "REVIEW"
    unsupported = [i for i in ex["items"] if i["status"] == "UNSUPPORTED"]
    assert len(unsupported) == 1
    assert unsupported[0]["value"] == "PCOS"
    assert unsupported[0]["source_quote"] is None
    assert unsupported[0]["quote_verified"] is False


def test_claimed_value_present_in_text_is_not_flagged_unsupported():
    ex = extract_intake(NORMAL + "\nNotes: history of PCOS", claimed_values={"conditions": ["PCOS"]},
                         as_of="2026-03-16")
    assert ex["status"] == "SUPPORTED"
    assert not [i for i in ex["items"] if i["status"] == "UNSUPPORTED"]


def test_explicit_negative_is_supported():
    text = """Allergies: No known allergies
Medications: None
Referral: Synthetic Provider, expires 2026-06-30
Conditions: None"""
    ex = extract_intake(text, as_of="2026-03-16")
    assert ex["status"] == "SUPPORTED"
    for field in ("allergy", "medication", "condition"):
        assert items_by_field(ex, field)[0]["status"] == "SUPPORTED"


def test_as_of_changes_expiry_verdict():
    text = NORMAL.replace("2026-06-30", "2026-04-20")
    before = extract_intake(text, as_of="2026-03-16")
    assert items_by_field(before, "referral")[0]["status"] == "SUPPORTED"
    after = extract_intake(text, as_of="2026-04-21")
    assert items_by_field(after, "referral")[0]["status"] == "EXPIRED"
    assert after["status"] == "REVIEW"

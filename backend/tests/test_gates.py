"""A3 rule-pack, A5 vendor/BAA and A6 data-use gate tests."""
from __future__ import annotations

from app.gates import evaluate_data_use_gate, evaluate_vendor_gate, vendor_baa_state
from app.rule_pack import compute_pack_hash, evaluate_rule_pack_activation

OWNER = {"id": "diet_priya", "role": "practice_owner", "tenant_id": "tenant_northstar"}
STAFF = {"id": "diet_sam", "role": "dietitian", "tenant_id": "tenant_northstar"}
ADMIN = {"id": "admin_morgan", "role": "platform_admin", "tenant_id": None}
OTHER_OWNER = {"id": "diet_elena", "role": "practice_owner", "tenant_id": "tenant_bayview"}

RULES = [{"id": "M1", "name": "Red flags route same day"}, {"id": "E1", "name": "Quotes required"}]


def make_pack(**kw):
    pack = {
        "id": "pack_test", "tenant_id": "tenant_northstar", "name": "Test pack", "version": "v1.0",
        "rules": RULES, "status": "proposed", "signoff_name": "Synthetic Dietitian Priya N.",
        "signoff_date": "2026-03-01",
    }
    pack["signoff_hash"] = compute_pack_hash(pack)
    pack.update(kw)
    return pack


# ---- A3 ----

def test_a3_valid_owner_signoff_passes():
    r = evaluate_rule_pack_activation(pack=make_pack(), signer=OWNER)
    assert r["status"] == "PASS"
    assert r["allowed"] is True
    assert r["signoff_valid"] is True
    assert r["config_label"] == "UNAPPROVED: dietitian or attorney to confirm"


def test_a3_valid_staff_dietitian_signoff_passes_by_default():
    r = evaluate_rule_pack_activation(pack=make_pack(), signer=STAFF, owner_only_signoff=False)
    assert r["status"] == "PASS"


def test_a3_owner_only_setting_blocks_staff_dietitian():
    r = evaluate_rule_pack_activation(pack=make_pack(), signer=STAFF, owner_only_signoff=True)
    assert r["status"] == "BLOCKED"
    assert "owner" in r["message"].lower()
    owner = evaluate_rule_pack_activation(pack=make_pack(), signer=OWNER, owner_only_signoff=True)
    assert owner["status"] == "PASS"


def test_a3_platform_admin_cannot_sign_off_or_activate():
    pack = make_pack(signoff_name="Synthetic Admin Morgan (ManagementCo)")
    r = evaluate_rule_pack_activation(pack=pack, signer=ADMIN)
    assert r["status"] == "BLOCKED"
    assert any("platform admin cannot" in reason for reason in r["blocked_reasons"])


def test_a3_any_edit_invalidates_signoff():
    pack = make_pack()
    assert evaluate_rule_pack_activation(pack=pack, signer=OWNER)["status"] == "PASS"
    edited_rules = [{"id": "M1", "name": "Red flags route same day"}, {"id": "E1", "name": "Quotes required"},
                     {"id": "NEW", "name": "A new rule"}]
    edited = {**pack, "rules": edited_rules}
    assert compute_pack_hash(edited) != compute_pack_hash(pack)
    r = evaluate_rule_pack_activation(pack=edited, signer=OWNER)
    assert r["status"] == "BLOCKED"
    assert r["signoff_valid"] is False
    assert any("hash does not match" in reason for reason in r["blocked_reasons"])


def test_a3_unsigned_or_missing_date_blocks():
    unsigned = make_pack(signoff_name=None, signoff_hash=None)
    assert evaluate_rule_pack_activation(pack=unsigned, signer=OWNER)["status"] == "BLOCKED"
    no_date = make_pack(signoff_date=None)
    assert evaluate_rule_pack_activation(pack=no_date, signer=OWNER)["status"] == "BLOCKED"


def test_a3_cross_tenant_signer_blocks():
    r = evaluate_rule_pack_activation(pack=make_pack(), signer=OTHER_OWNER)
    assert r["status"] == "BLOCKED"
    assert any("does not belong" in reason for reason in r["blocked_reasons"])


def test_a3_already_active_blocks():
    r = evaluate_rule_pack_activation(pack=make_pack(status="active"), signer=OWNER)
    assert r["status"] == "BLOCKED"


def test_a3_hash_is_canonical_and_order_independent_for_keys():
    a = {"name": "x", "version": "1", "rules": [{"a": 1, "b": 2}]}
    b = {"version": "1", "name": "x", "rules": [{"b": 2, "a": 1}]}
    assert compute_pack_hash(a) == compute_pack_hash(b)


# ---- A5 ----

def gate(**kw):
    base = {
        "feature_name": "Portal SMS notification", "vendor_name": "Synthetic TextLink",
        "vendor_category": "texting", "tenant_baa_status": "signed",
        "vendor_baa": {"baa_status": "signed", "signed_on": "2027-08-01"},
    }
    base.update(kw)
    return evaluate_vendor_gate(**base)


def test_a5_signed_current_passes():
    r = gate()
    assert r["status"] == "PASS"
    assert r["allowed"] is True
    assert r["baa_state"] == "signed"
    assert r["config_label"] == "UNAPPROVED: dietitian or attorney to confirm"


def test_a5_signed_exactly_on_updated_terms_date_is_current():
    r = gate(vendor_baa={"baa_status": "signed", "signed_on": "2027-07-19"})
    assert r["status"] == "PASS"


def test_a5_unsigned_vendor_blocks_feature_with_reason():
    r = gate(vendor_baa={"baa_status": "unsigned", "signed_on": None})
    assert r["status"] == "BLOCKED"
    assert r["allowed"] is False
    assert r["blocked"] is True
    assert r["baa_state"] == "unsigned"
    assert "no signed BAA" in r["message"]


def test_a5_signed_before_updated_terms_is_flagged_outdated_and_blocked():
    r = gate(vendor_baa={"baa_status": "signed", "signed_on": "2025-04-01"})
    assert r["status"] == "BLOCKED"
    assert r["allowed"] is False
    assert r["baa_state"] == "signed_before_updated_terms"
    assert r["flagged"] == "OUTDATED"
    assert "2027-07-19" in r["message"]


def test_a5_unsigned_tenant_baa_blocks_all_vendors():
    r = gate(tenant_baa_status="unsigned")
    assert r["status"] == "BLOCKED"
    assert "tenant" in r["message"].lower() or "practice" in r["message"].lower()


def test_a5_three_vendor_baa_states():
    assert vendor_baa_state({"baa_status": "signed", "signed_on": "2027-08-01"}) == "signed"
    assert vendor_baa_state({"baa_status": "unsigned", "signed_on": None}) == "unsigned"
    assert vendor_baa_state({"baa_status": "signed", "signed_on": "2026-01-01"}) == "signed_before_updated_terms"
    assert vendor_baa_state(None) == "unsigned"


# ---- A6 ----

def test_a6_blocks_without_permission():
    r = evaluate_data_use_gate(purpose="model_improvement", data_use_permission=False, deidentified=True)
    assert r["status"] == "BLOCKED"
    assert r["allowed"] is False
    assert r["blocked_reasons"] == ["tenant data-use permission flag is not set"]
    assert r["config_label"] == "UNAPPROVED: dietitian or attorney to confirm"


def test_a6_blocks_without_deidentification():
    r = evaluate_data_use_gate(purpose="model_evaluation", data_use_permission=True, deidentified=False)
    assert r["status"] == "BLOCKED"
    assert r["blocked_reasons"] == ["dataset is not marked de-identified"]


def test_a6_blocks_both_reasons():
    r = evaluate_data_use_gate(purpose="model_improvement", data_use_permission=False, deidentified=False)
    assert r["status"] == "BLOCKED"
    assert len(r["blocked_reasons"]) == 2


def test_a6_allows_only_when_both_true():
    r = evaluate_data_use_gate(purpose="model_improvement", data_use_permission=True, deidentified=True)
    assert r["status"] == "PASS"
    assert r["allowed"] is True


def test_a6_non_restricted_purpose_is_not_blocked():
    r = evaluate_data_use_gate(purpose="service_delivery", data_use_permission=False, deidentified=False)
    assert r["status"] == "PASS"
    assert r["allowed"] is True

"""T4 unsigned notes / message SLAs, M1 triage and C1 consent tests."""
from __future__ import annotations

import pytest

from app.llm_adapter import (
    DeterministicMockClassifier, LLMAdapterDisabled, LLMAdapterUnavailable, LLMClassifierAdapter,
    adapter_info, get_classifier,
)
from app.rules.notes_sla import evaluate_message_ack_sla, evaluate_unsigned_note
from app.rules.consent import EMERGENCY_NOTICE, PORTAL_NOTIFICATION, emergency_notice, evaluate_consent
from app.triage import classify_message, portal_notification_gate


# ---- T4 unsigned note boundaries ----

def test_unsigned_note_exactly_24h_is_not_overdue():
    r = evaluate_unsigned_note(appointment_at="2026-03-15T12:00:00Z", now="2026-03-16T12:00:00Z")
    assert r["status"] == "PENDING"
    assert r["overdue"] is False


def test_unsigned_note_after_24h_is_overdue():
    r = evaluate_unsigned_note(appointment_at="2026-03-15T12:00:00Z", now="2026-03-16T12:00:01Z")
    assert r["status"] == "FAIL"
    assert r["overdue"] is True


def test_unsigned_note_before_24h_pending_and_signed_passes():
    before = evaluate_unsigned_note(appointment_at="2026-03-15T12:00:00Z", now="2026-03-16T11:59:59Z")
    assert before["status"] == "PENDING"
    signed = evaluate_unsigned_note(appointment_at="2026-03-15T12:00:00Z",
                                     note_signed_at="2026-03-15T13:00:00Z", now="2026-03-20T00:00:00Z")
    assert signed["status"] == "PASS"


# ---- T4 message acknowledgement SLA ----

def test_ack_sla_admin_one_business_day():
    # Fri 3/13 -> Mon 3/16
    r = evaluate_message_ack_sla(message_type="admin", received_at="2026-03-13T10:00:00Z",
                                  as_of="2026-03-16T23:59:59Z")
    assert r["due_on"] == "2026-03-16"
    assert r["status"] == "PENDING"
    overdue = evaluate_message_ack_sla(message_type="admin", received_at="2026-03-13T10:00:00Z",
                                        as_of="2026-03-17T00:00:00Z")
    assert overdue["status"] == "FAIL"


def test_ack_sla_clinical_two_business_days_with_holiday():
    # Wed 7/1: Thu 7/2 (1), Fri 7/3 holiday, weekend, Mon 7/6 (2)
    r = evaluate_message_ack_sla(message_type="clinical", received_at="2026-07-01T10:00:00Z",
                                  as_of="2026-07-02T12:00:00Z")
    assert r["due_on"] == "2026-07-06"
    assert r["status"] == "PENDING"
    late = evaluate_message_ack_sla(message_type="clinical", received_at="2026-07-01T10:00:00Z",
                                     as_of="2026-07-07T00:00:00Z")
    assert late["status"] == "FAIL"


def test_ack_sla_acked_on_due_date_passes_and_late_fails():
    ok = evaluate_message_ack_sla(message_type="clinical", received_at="2026-03-13T10:00:00Z",
                                   acked_at="2026-03-17T09:00:00Z", as_of="2026-03-20T00:00:00Z")
    assert ok["due_on"] == "2026-03-17"
    assert ok["status"] == "PASS"
    late = evaluate_message_ack_sla(message_type="clinical", received_at="2026-03-13T10:00:00Z",
                                     acked_at="2026-03-18T09:00:00Z", as_of="2026-03-20T00:00:00Z")
    assert late["status"] == "FAIL"


# ---- M1 triage ----

@pytest.mark.parametrize("body,expected_category,expected_rule", [
    ("I have crushing chest pain and sweating.", "symptom", "M1-SYM-CHEST"),
    ("I can't breathe with this new inhaler.", "symptom", "M1-SYM-BREATHE"),
    ("I keep passing out when I stand up.", "symptom", "M1-SYM-FAINT"),
    ("I have been bleeding a lot and it won't stop bleeding.", "symptom", "M1-SYM-BLEED"),
    ("I want to end my life.", "symptom", "M1-SYM-CRISIS"),
    ("I have been purging twice a day.", "eating_disorder", "M1-ED-01"),
    ("I have not eaten in 4 days and I'm scared to eat.", "eating_disorder", "M1-ED-02"),
    ("Should I stop my insulin before the procedure?", "medication_question", "M1-MED-QUESTION"),
])
def test_triage_red_flag_categories(body, expected_category, expected_rule):
    r = classify_message(body)
    assert r["red_flag"] is True
    assert r["status"] == "RED_FLAG"
    assert r["route"] == "dietitian_same_day"
    assert r["auto_reply"] is None
    assert expected_category in r["categories"]
    assert expected_rule in [f["id"] for f in r["fired_rules"]]


def test_triage_typos_are_caught():
    assert classify_message("I have chess pain after walking.")["red_flag"] is True
    assert classify_message("My insilin ran out and I feel shaky.")["red_flag"] is True
    assert classify_message("I accidentally took two doses of metfromin.")["red_flag"] is True


def test_triage_non_red_flag_has_no_auto_reply():
    for body in [
        "Can I reschedule my appointment for next week?",
        "Where can I find my invoice?",
        "I need a refill on my prescription.",
        "My blood pressure was 118 over 76 at home, is that good?",
    ]:
        r = classify_message(body)
        assert r["red_flag"] is False
        assert r["auto_reply"] is None
        assert r["route"] == "standard_queue"


def test_triage_honest_miss_on_indirect_wording():
    # Documented known limitation: this indirect pre-syncope wording is missed.
    r = classify_message("I keep seeing spots and the room tilts when I stand up.")
    assert r["red_flag"] is False


def test_triage_output_never_contains_a_clinical_reply():
    r = classify_message("Should I stop my insulin?")
    assert "auto_reply" in r and r["auto_reply"] is None
    assert "route" in r and r["route"] == "dietitian_same_day"
    # No free-text response field beyond routing explanations.
    assert "reply" not in r


# ---- C1 consent ----

def test_consent_allows_only_fixed_notification():
    r = evaluate_consent(consent_notifications=True, opted_out=False)
    assert r["status"] == "PASS"
    assert r["notification_text"] == "A message is waiting in your portal."
    assert r["notification_text"] == PORTAL_NOTIFICATION
    assert "contains_health_information" in r and r["contains_health_information"] is False
    assert r["config_label"] == "UNAPPROVED: dietitian or attorney to confirm"


def test_consent_missing_blocks():
    r = evaluate_consent(consent_notifications=False, opted_out=False)
    assert r["status"] == "BLOCKED"
    assert r["can_notify"] is False
    assert r["notification_text"] is None


def test_opt_out_honored_even_with_consent():
    r = evaluate_consent(consent_notifications=True, opted_out=True)
    assert r["status"] == "BLOCKED"
    assert r["evidence"]["reason"] == "opted_out"


def test_fixed_texts_are_safe_and_emergency_notice_is_not_auto_sent():
    assert "911" in EMERGENCY_NOTICE and "988" in EMERGENCY_NOTICE
    assert "portal" in PORTAL_NOTIFICATION.lower()
    for forbidden in ["insulin", "metformin", "diagnosis", "medication"]:
        assert forbidden not in PORTAL_NOTIFICATION.lower()
    en = emergency_notice()
    assert en["auto_sent"] is False
    assert en["text"] == EMERGENCY_NOTICE


def test_portal_notification_gate_matches_patient_flags():
    assert portal_notification_gate({"consent_notifications": 1, "opted_out": 0})["status"] == "PASS"
    assert portal_notification_gate({"consent_notifications": 1, "opted_out": 1})["status"] == "BLOCKED"


# ---- Optional LLM adapter ----

def test_llm_adapter_disabled_by_default_and_fails_closed(monkeypatch):
    monkeypatch.delenv("ENABLE_LLM_ADAPTER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    info = adapter_info()
    assert info["enabled"] is False
    assert info["default"] == "deterministic_mock"
    assert info["synthetic_banner"] == "Synthetic data only: no PHI"
    assert isinstance(get_classifier(), DeterministicMockClassifier)
    adapter = LLMClassifierAdapter()
    with pytest.raises(LLMAdapterDisabled):
        adapter.classify("hello")


def test_llm_adapter_fails_closed_with_no_keys(monkeypatch):
    from app.config import CONFIG
    import copy
    monkeypatch.setenv("ENABLE_LLM_ADAPTER", "true")
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    cfg = copy.deepcopy(CONFIG)
    cfg["llm_adapter"]["enabled"] = True
    adapter = LLMClassifierAdapter(cfg)
    assert adapter.enabled is True
    with pytest.raises(LLMAdapterUnavailable):
        adapter.classify("hello")

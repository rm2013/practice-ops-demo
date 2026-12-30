"""M1 - Red-flag routing (deterministic mock classifier by default).

The classifier only routes messages to a dietitian. It never produces clinical advice
and never auto-replies. Red-flag messages route to the dietitian the same day.

Optional LLM adapter lives in llm_adapter.py and is disabled by default.
"""
from __future__ import annotations

from typing import Any

from .config import CONFIG
from .utils import fuzzy_phrase_in_text, normalize_text

RED_FLAG_RULES: list[dict[str, Any]] = [
    {
        "id": "M1-SYM-CHEST",
        "category": "symptom",
        "label": "Chest pain or pressure",
        "phrases": [
            "chest pain", "chest pressure", "chest tightness", "crushing chest",
            "pain in chest", "pain in my chest", "chest hurts", "pressure in my chest",
            "elephant on my chest", "sitting on my chest", "sitting on it",
        ],
    },
    {
        "id": "M1-SYM-BREATHE",
        "category": "symptom",
        "label": "Breathing difficulty",
        "phrases": [
            "can't breathe", "cant breathe", "cannot breathe", "trouble breathing",
            "difficulty breathing", "short of breath", "hard to breathe", "gasping",
            "wheezing badly", "throat closing", "throat is closing",
        ],
    },
    {
        "id": "M1-SYM-FAINT",
        "category": "symptom",
        "label": "Fainting or loss of consciousness",
        "phrases": [
            "passed out", "passing out", "fainted", "fainting", "blacked out",
            "lost consciousness", "going to pass out", "feel like i'm going to pass out",
        ],
    },
    {
        "id": "M1-SYM-BLEED",
        "category": "symptom",
        "label": "Severe bleeding",
        "phrases": [
            "bleeding a lot", "won't stop bleeding", "wont stop bleeding", "vomiting blood",
            "throwing up blood", "blood in my stool", "coughing up blood", "severe bleeding",
            "bleeding heavily",
        ],
    },
    {
        "id": "M1-SYM-CRISIS",
        "category": "symptom",
        "label": "Suicidal or self-harm crisis",
        "phrases": [
            "suicidal", "suicide", "kill myself", "end my life", "self harm", "self-harm",
            "hurt myself", "want to die",
        ],
    },
    {
        "id": "M1-SYM-URGENT",
        "category": "symptom",
        "label": "Urgent medical symptom",
        "phrases": [
            "seizure", "unconscious", "can't swallow", "cant swallow", "severe abdominal pain",
            "worst headache", "stiff neck and fever", "swelling in my throat", "anaphylaxis",
            "severe allergic reaction", "throwing up everything", "threw up everything",
            "can't keep anything down", "cant keep anything down", "lips are tingling",
        ],
    },
    {
        "id": "M1-ED-01",
        "category": "eating_disorder",
        "label": "Eating-disorder warning sign",
        "phrases": [
            "purged", "purging", "making myself throw up", "make myself throw up",
            "making myself sick", "made myself sick", "throw up after eating",
            "throwing up after eating", "chewed and spit", "chewing and spitting",
            "using laxatives", "laxatives", "diet pills", "getting rid of my food",
        ],
    },
    {
        "id": "M1-ED-02",
        "category": "eating_disorder",
        "label": "Restriction or rapid weight loss",
        "phrases": [
            "haven't eaten", "havent eaten", "not eaten in", "refusing to eat",
            "afraid to eat", "scared to eat", "won't eat", "wont eat", "lost 10 pounds",
            "lost 15 pounds", "lost 20 pounds", "lost a lot of weight",
            "weight is dropping fast",
        ],
    },
]

MEDICATION_TERMS = [
    "medication", "medications", "meds", "medicine", "insulin", "metformin", "ozempic",
    "semaglutide", "wegovy", "mounjaro", "warfarin", "levothyroxine", "lithium",
    "blood pressure pill", "blood pressure pills", "prescription",
]
MEDICATION_INTENT_TERMS = [
    "stop", "stopped", "skip", "skipped", "double", "doubled", "extra", "more", "less",
    "increase", "decrease", "change", "missed", "wrong dose", "too much", "too many",
    "mix", "mixing", "combine", "interact", "safe to take", "should i", "can i",
    "is it ok", "is it okay", "accidentally", "by mistake", "overdose", "ran out",
]

ADMIN_TERMS = [
    "appointment", "reschedule", "invoice", "bill", "billing", "receipt", "insurance",
    "refill", "records", "portal", "cancel", "availability", "new patient", "cost",
    "payment", "superbill", "statement", "front desk", "scheduling", "schedule",
]


def _matches(text: str, phrases: list[str]) -> list[str]:
    return [p for p in phrases if fuzzy_phrase_in_text(text, p)]


def classify_message(body: str) -> dict[str, Any]:
    """Deterministic mock classifier.

    Returns routing output only. It never returns a clinical reply.
    """
    text = normalize_text(body or "")
    fired: list[dict[str, Any]] = []
    categories: list[str] = []
    for rule in RED_FLAG_RULES:
        matched = _matches(text, rule["phrases"])
        if matched:
            fired.append({
                "id": rule["id"],
                "category": rule["category"],
                "label": rule["label"],
                "matched_phrases": matched,
            })
            if rule["category"] not in categories:
                categories.append(rule["category"])

    med_matches = _matches(text, MEDICATION_TERMS)
    intent_matches = _matches(text, MEDICATION_INTENT_TERMS)
    if med_matches and intent_matches:
        fired.append({
            "id": "M1-MED-QUESTION",
            "category": "medication_question",
            "label": "Medication question",
            "matched_phrases": sorted(set(med_matches + intent_matches)),
        })
        if "medication_question" not in categories:
            categories.append("medication_question")

    red_flag = len(fired) > 0
    admin_match = [t for t in ADMIN_TERMS if fuzzy_phrase_in_text(text, t)]
    if red_flag:
        message_type = "clinical"
    elif admin_match:
        message_type = "admin"
    else:
        message_type = "clinical"

    return {
        "rule_id": "M1",
        "status": "RED_FLAG" if red_flag else "NOT_RED_FLAG",
        "red_flag": red_flag,
        "categories": categories,
        "fired_rules": fired,
        "route": "dietitian_same_day" if red_flag else "standard_queue",
        "auto_reply": None,
        "message_type": message_type,
        "classifier": "deterministic_mock",
        "plain_english": (
            "Red-flag message: routed to the dietitian the same day. No automatic reply is sent."
            if red_flag else
            "No red-flag rule fired: placed in the standard queue for a human to acknowledge. No automatic reply is sent."
        ),
        "admin_terms_matched": admin_match,
    }


def portal_notification_gate(patient: dict[str, Any]) -> dict[str, Any]:
    """Helper returning whether the fixed portal notification may be sent."""
    from .rules.consent import evaluate_consent
    return evaluate_consent(
        consent_notifications=bool(patient.get("consent_notifications")),
        opted_out=bool(patient.get("opted_out")),
    )


def config_summary() -> dict[str, Any]:
    return {
        "classifier": "deterministic_mock",
        "llm_adapter": CONFIG["llm_adapter"],
        "synthetic_banner": CONFIG["demo"]["synthetic_banner"],
    }

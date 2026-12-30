"""Evidence-first intake extraction.

Extracts allergies, medications, referral and conditions from synthetic intake text.
Every supported value carries a verbatim source quote (exact substring of the source).
Missing, conflicting, expired or unsupported values produce REVIEW for the dietitian.

No LLM is used by default; this is deterministic pattern extraction.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from .config import CONFIG
from .utils import iso, parse_date

SECTION_PATTERNS = {
    "allergy": r"allerg(?:y|ies)",
    "medication": r"medications?|meds",
    "referral": r"referral",
    "condition": r"conditions?",
}
SECTION_RE = re.compile(
    r"^\s*(?P<heading>allergies|allergy|medications|medication|meds|referral|conditions|condition)\s*:\s*(?P<value>.*)$",
    re.IGNORECASE,
)
NEGATIVE_VALUES = {"none", "none reported", "no known allergies", "nka", "nkda", "no medications", "no known", "no"}
EXPIRY_RE = re.compile(r"(?:expires?|expiry|valid\s+through|through)\s*:?\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)


def _canon_field(heading: str) -> str:
    h = heading.lower().strip()
    if h.startswith("allerg"):
        return "allergy"
    if h.startswith("med"):
        return "medication"
    if h.startswith("referral"):
        return "referral"
    return "condition"


def _is_negative(value: str) -> bool:
    return value.strip().lower().rstrip(".") in NEGATIVE_VALUES


def _split_values(value: str) -> list[str]:
    if _is_negative(value):
        return [value.strip()]
    parts = [p.strip() for p in re.split(r"[;,]", value) if p.strip()]
    return parts or [value.strip()]


def extract_intake(
    source_text: str,
    *,
    claimed_values: dict[str, list[str]] | None = None,
    as_of: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["intake"]
    as_of_d = parse_date(as_of) or parse_date(data["demo"]["date"])
    alert_days = int(conf["referral_expiry_alert_days"])
    claims = claimed_values or {}
    lines = (source_text or "").splitlines()
    sections: dict[str, list[dict[str, Any]]] = {f: [] for f in conf["required_fields"]}
    for idx, line in enumerate(lines):
        m = SECTION_RE.match(line)
        if not m:
            continue
        field = _canon_field(m.group("heading"))
        if field not in sections:
            continue
        sections[field].append({
            "line_index": idx,
            "line": line.strip(),
            "value": m.group("value").strip(),
        })

    items: list[dict[str, Any]] = []
    for field in conf["required_fields"]:
        occurrences = sections[field]
        if not occurrences:
            items.append({
                "field": field,
                "value": None,
                "source_quote": None,
                "status": "MISSING",
                "reason": f"No {field} section found in the intake form.",
                "needs_review": True,
            })
            continue
        unique_values = []
        for occ in occurrences:
            v = occ["value"].strip()
            if v not in unique_values:
                unique_values.append(v)
        if field == "referral":
            occ = occurrences[0]
            line = occ["line"]
            value = occ["value"]
            exp_match = EXPIRY_RE.search(line)
            if not exp_match:
                items.append({
                    "field": "referral", "value": value, "source_quote": line,
                    "status": "MISSING", "reason": "Referral has no expiry date.",
                    "needs_review": True, "referral_expires_on": None,
                })
            else:
                expires = parse_date(exp_match.group(1))
                if expires is None:
                    items.append({
                        "field": "referral", "value": value, "source_quote": line,
                        "status": "UNSUPPORTED", "reason": "Referral expiry date could not be parsed.",
                        "needs_review": True, "referral_expires_on": None,
                    })
                elif expires < as_of_d:
                    items.append({
                        "field": "referral", "value": value, "source_quote": line,
                        "status": "EXPIRED",
                        "reason": f"Referral expired on {iso(expires)} (as of {iso(as_of_d)}).",
                        "needs_review": True, "referral_expires_on": iso(expires),
                    })
                else:
                    days = (expires - as_of_d).days
                    status = "EXPIRING_SOON" if days <= alert_days else "SUPPORTED"
                    items.append({
                        "field": "referral", "value": value, "source_quote": line,
                        "status": status,
                        "reason": (
                            f"Referral expires on {iso(expires)} ({days} days) - within {alert_days}-day alert window."
                            if status == "EXPIRING_SOON" else
                            f"Referral current through {iso(expires)}."
                        ),
                        "needs_review": False, "referral_expires_on": iso(expires),
                    })
            continue

        if len(unique_values) > 1:
            quote_lines = [occ["line"] for occ in occurrences]
            negative_present = any(_is_negative(v) for v in unique_values)
            for occ in occurrences:
                items.append({
                    "field": field, "value": occ["value"], "source_quote": occ["line"],
                    "status": "CONFLICTING",
                    "reason": (
                        "Intake contains conflicting entries (including a 'none' statement and a listed value)."
                        if negative_present else
                        "Intake contains multiple differing entries for this field."
                    ),
                    "needs_review": True, "conflicting_quotes": quote_lines,
                })
            continue

        # Single consistent value. All supported items get the verbatim line as quote.
        occ = occurrences[0]
        if _is_negative(occ["value"]):
            items.append({
                "field": field, "value": occ["value"], "source_quote": occ["line"],
                "status": "SUPPORTED", "reason": "Explicit negative ('none'/'no known') statement.",
                "needs_review": False, "values": _split_values(occ["value"]),
            })
        else:
            for val in _split_values(occ["value"]):
                items.append({
                    "field": field, "value": val, "source_quote": occ["line"],
                    "status": "SUPPORTED", "reason": "Supported by verbatim source quote.",
                    "needs_review": False,
                })

    # Claimed/inferred values not present in the source text are unsupported.
    lower_source = (source_text or "").lower()
    for field, values in claims.items():
        for val in values or []:
            if str(val).lower() not in lower_source:
                items.append({
                    "field": field, "value": val, "source_quote": None,
                    "status": "UNSUPPORTED", "reason": "Claimed value has no supporting quote in the intake form.",
                    "needs_review": True,
                })

    # Verify the core evidence invariant.
    for item in items:
        if item["source_quote"] is not None:
            item["quote_verified"] = item["source_quote"] in (source_text or "")
        else:
            item["quote_verified"] = False

    review_items = [i for i in items if i.get("needs_review")]
    reasons = [f"{i['field']}: {i['status']} - {i['reason']}" for i in review_items]
    by_field: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_field.setdefault(item["field"], []).append(item)
    return {
        "rule_id": "E1",
        "status": "REVIEW" if review_items else "SUPPORTED",
        "needs_review": bool(review_items),
        "items": items,
        "by_field": by_field,
        "reasons": reasons,
        "source_quote_rule": "Every supported value must carry a source_quote that is an exact substring of the intake text.",
        "config_label": data["demo"]["unapproved_label"],
        "as_of": iso(as_of_d),
    }

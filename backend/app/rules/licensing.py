"""L1 - Licence match for video visits and L2 - payer enrollment."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..config import CONFIG
from ..utils import iso, parse_date
from .common import FAIL, NOT_APPLICABLE, PASS, REVIEW, ROUTE_TO_MANAGER, result


def evaluate_licence_match(
    *,
    modality: str,
    patient_state: str,
    licence: dict[str, Any] | None,
    as_of: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["licence"]
    as_of_d = parse_date(as_of) or parse_date(data["demo"]["date"])
    config_value = {
        "staleness_days": conf["staleness_days"],
        "required_for_modality": conf["required_for_modality"],
    }
    inputs = {
        "modality": modality,
        "patient_state": patient_state,
        "licence": licence or None,
        "as_of": iso(as_of_d),
    }
    if str(modality).lower() != str(conf["required_for_modality"]).lower():
        return result(
            "L1", NOT_APPLICABLE, "Licence match: only video visits require a licence in the patient's state.",
            message=f"n/a for {modality} visit", evidence={"modality": modality},
            config_value=config_value, inputs=inputs,
        )
    if not licence:
        return result(
            "L1", REVIEW, "Licence match: missing licence record; route to dietitian review, never PASS.",
            message="Missing licence record for this dietitian.", evidence={"reason": "missing_record"},
            config_value=config_value, inputs=inputs,
        )
    verified = parse_date(licence.get("verified_on") or licence.get("license_verified_on"))
    expires = parse_date(licence.get("expires_on") or licence.get("license_expires_on"))
    lic_state = (licence.get("state") or licence.get("license_state") or "").upper()
    p_state = (patient_state or "").upper()
    if verified is None:
        return result(
            "L1", REVIEW, "Licence match: licence has no verification date; route to review, never PASS.",
            message="Licence verification date is missing.", evidence={"reason": "missing_verified_date", "state": lic_state},
            config_value=config_value, inputs=inputs,
        )
    if expires is not None and expires < as_of_d:
        return result(
            "L1", REVIEW, "Licence match: licence is expired; route to review, never PASS.",
            message=f"Licence expired on {iso(expires)} (as of {iso(as_of_d)}).",
            evidence={"reason": "expired", "expires_on": iso(expires), "state": lic_state},
            config_value=config_value, inputs=inputs,
        )
    age_days = (as_of_d - verified).days
    if age_days > conf["staleness_days"]:
        return result(
            "L1", REVIEW, "Licence match: verification is stale; route to review, never PASS.",
            message=f"Licence verification is stale: verified {iso(verified)} ({age_days} days ago; limit {conf['staleness_days']}).",
            evidence={"reason": "stale", "verified_on": iso(verified), "age_days": age_days,
                      "staleness_days": conf["staleness_days"]},
            config_value=config_value, inputs=inputs,
        )
    if lic_state != p_state:
        return result(
            "L1", ROUTE_TO_MANAGER, "Licence match: dietitian is not licensed in the patient's state; route to manager.",
            message=f"Out-of-state video visit: dietitian licensed in {lic_state or 'unknown'}, patient in {p_state}.",
            evidence={"reason": "state_mismatch", "licence_state": lic_state, "patient_state": p_state},
            config_value=config_value, inputs=inputs,
        )
    return result(
        "L1", PASS, "Licence match: dietitian licence covers the patient's state for this video visit.",
        message=f"Licence verified in {lic_state} on {iso(verified)}; patient in {p_state}.",
        evidence={"reason": "matched", "licence_state": lic_state, "patient_state": p_state,
                  "verified_on": iso(verified), "expires_on": iso(expires) if expires else None,
                  "verified_age_days": age_days},
        config_value=config_value, inputs=inputs,
    )


def evaluate_payer_enrollment(
    *,
    insurance_type: str,
    payer_id: str | None,
    enrollments: list[dict[str, Any]],
    as_of: Any = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    as_of_d = parse_date(as_of) or parse_date(data["demo"]["date"])
    insurance = (insurance_type or "").lower()
    inputs = {"insurance_type": insurance, "payer_id": payer_id, "as_of": iso(as_of_d)}
    config_value = {"payer_enrollment_required_for_insured": True}
    if insurance in ("self_pay", "uninsured"):
        return result(
            "L2", NOT_APPLICABLE, "Payer enrollment: n/a for self-pay/uninsured visits.",
            message="n/a (self-pay/uninsured)", evidence={"insurance_type": insurance},
            config_value=config_value, inputs=inputs,
        )
    matching = [e for e in enrollments if str(e.get("payer_id")) == str(payer_id)]
    if not matching:
        return result(
            "L2", FAIL, "Payer enrollment: dietitian must be enrolled with the patient's payer.",
            message=f"No enrollment on file for payer {payer_id}.",
            evidence={"reason": "missing_enrollment", "payer_id": payer_id},
            config_value=config_value, inputs=inputs,
        )
    active = []
    detail = []
    for e in matching:
        eff = parse_date(e.get("effective_on"))
        end = parse_date(e.get("end_on"))
        status = str(e.get("status") or "").lower()
        ok = status == "active" and (eff is None or eff <= as_of_d) and (end is None or end >= as_of_d)
        detail.append({"status": status, "effective_on": iso(eff), "end_on": iso(end), "active_on_date": ok})
        if ok:
            active.append(e)
    if active:
        return result(
            "L2", PASS, "Payer enrollment: dietitian is enrolled with the patient's payer.",
            message=f"Active enrollment for payer {payer_id} on {iso(as_of_d)}.",
            evidence={"reason": "active_enrollment", "payer_id": payer_id, "enrollments": detail},
            config_value=config_value, inputs=inputs,
        )
    return result(
        "L2", FAIL, "Payer enrollment: dietitian's enrollment with the patient's payer is not active.",
        message=f"Enrollment for payer {payer_id} is inactive, not yet effective, or expired on {iso(as_of_d)}.",
        evidence={"reason": "inactive_enrollment", "payer_id": payer_id, "enrollments": detail},
        config_value=config_value, inputs=inputs,
    )

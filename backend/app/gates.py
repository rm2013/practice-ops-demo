"""A5 vendor/BAA gate and A6 data-use gate."""
from __future__ import annotations

from typing import Any

from .config import CONFIG
from .utils import iso, parse_date
from .rules.common import BLOCKED, PASS, result


def vendor_baa_state(vendor_baa: dict[str, Any] | None, cfg: dict[str, Any] | None = None) -> str:
    data = CONFIG if cfg is None else cfg
    if not vendor_baa:
        return "unsigned"
    status = str(vendor_baa.get("baa_status") or vendor_baa.get("status") or "").lower()
    signed_on = parse_date(vendor_baa.get("signed_on"))
    updated = parse_date(data["vendor_baa"]["updated_terms_date"])
    if status != "signed" or signed_on is None:
        return "unsigned"
    if updated is not None and signed_on < updated:
        return "signed_before_updated_terms"
    return "signed"


def evaluate_vendor_gate(
    *,
    feature_name: str,
    vendor_name: str,
    vendor_category: str,
    tenant_baa_status: str,
    vendor_baa: dict[str, Any] | None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["vendor_baa"]
    state = vendor_baa_state(vendor_baa, data)
    signed_on = parse_date((vendor_baa or {}).get("signed_on"))
    updated = parse_date(conf["updated_terms_date"])
    config_value = {
        "updated_terms_date": conf["updated_terms_date"],
        "block_outdated": conf.get("block_outdated", True),
        "categories": conf["categories"],
    }
    inputs = {
        "feature_name": feature_name,
        "vendor_name": vendor_name,
        "vendor_category": vendor_category,
        "tenant_baa_status": tenant_baa_status,
        "vendor_baa": vendor_baa,
    }
    evidence = {
        "tenant_baa_status": tenant_baa_status,
        "vendor_baa_state": state,
        "vendor_signed_on": iso(signed_on),
        "updated_terms_date": iso(updated),
    }
    if (tenant_baa_status or "").lower() != "signed":
        return result(
            "A5", BLOCKED, "BAA gate: tenant BAA with ManagementCo must be signed before sending patient data.",
            message=f"Blocked: {feature_name} requires a signed BAA between ManagementCo and this practice tenant "
                    f"(status: {tenant_baa_status}).",
            evidence=evidence, config_value=config_value, inputs=inputs,
            extra={"allowed": False, "feature": feature_name, "vendor": vendor_name,
                   "baa_state": state, "blocked": True},
        )
    if state == "unsigned":
        return result(
            "A5", BLOCKED, "BAA gate: a feature that sends patient data to a vendor without a signed BAA is blocked.",
            message=f"Blocked: {feature_name} cannot use vendor \"{vendor_name}\" ({vendor_category}) because no signed BAA is on file.",
            evidence=evidence, config_value=config_value, inputs=inputs,
            extra={"allowed": False, "feature": feature_name, "vendor": vendor_name,
                   "baa_state": state, "blocked": True},
        )
    if state == "signed_before_updated_terms" and conf.get("block_outdated", True):
        return result(
            "A5", BLOCKED, "BAA gate: BAA predates the updated terms date and must be re-executed.",
            message=f"Blocked (flagged outdated): {feature_name} cannot use vendor \"{vendor_name}\" because its BAA "
                    f"(signed {iso(signed_on)}) predates the {iso(updated)} updated terms/compliance date.",
            evidence=evidence, config_value=config_value, inputs=inputs,
            extra={"allowed": False, "feature": feature_name, "vendor": vendor_name,
                   "baa_state": state, "blocked": True, "flagged": "OUTDATED"},
        )
    return result(
        "A5", PASS, "BAA gate: signed BAA is current.",
        message=f"Allowed: {feature_name} may use \"{vendor_name}\" under a current signed BAA (signed {iso(signed_on)}).",
        evidence=evidence, config_value=config_value, inputs=inputs,
        extra={"allowed": True, "feature": feature_name, "vendor": vendor_name,
               "baa_state": state, "blocked": False},
    )


def evaluate_data_use_gate(
    *,
    purpose: str,
    data_use_permission: bool,
    deidentified: bool,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["data_use"]
    restricted = [p.lower() for p in conf.get("restricted_purposes", [])]
    purpose_l = (purpose or "").lower()
    config_value = {
        "restricted_purposes": conf.get("restricted_purposes", []),
        "require_permission": conf.get("require_permission", True),
        "require_deidentified": conf.get("require_deidentified", True),
    }
    inputs = {
        "purpose": purpose,
        "data_use_permission": bool(data_use_permission),
        "deidentified": bool(deidentified),
    }
    if purpose_l not in restricted:
        return result(
            "A6", PASS, "Data-use gate: purpose is not model evaluation or improvement.",
            message=f"Allowed: purpose \"{purpose}\" is outside the restricted model evaluation/improvement purposes.",
            evidence={"restricted": False}, config_value=config_value, inputs=inputs,
            extra={"allowed": True, "blocked": False},
        )
    reasons = []
    if conf.get("require_permission", True) and not data_use_permission:
        reasons.append("tenant data-use permission flag is not set")
    if conf.get("require_deidentified", True) and not deidentified:
        reasons.append("dataset is not marked de-identified")
    if reasons:
        return result(
            "A6", BLOCKED,
            "Data-use gate: no tenant data may be used for model evaluation or improvement unless the tenant permission flag is set and the data is marked de-identified.",
            message="Blocked for \"" + purpose + "\": " + "; ".join(reasons) + ".",
            evidence={"data_use_permission": bool(data_use_permission),
                      "deidentified": bool(deidentified), "reasons": reasons},
            config_value=config_value, inputs=inputs,
            extra={"allowed": False, "blocked": True, "blocked_reasons": reasons},
        )
    return result(
        "A6", PASS, "Data-use gate: permission and de-identification both satisfied.",
        message=f"Allowed for \"{purpose}\": tenant permission is set and dataset is marked de-identified.",
        evidence={"data_use_permission": True, "deidentified": True},
        config_value=config_value, inputs=inputs,
        extra={"allowed": True, "blocked": False},
    )

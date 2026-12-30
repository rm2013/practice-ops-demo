"""A3 - Rule pack version hash, sign-off and activation gate."""
from __future__ import annotations

import hashlib
from typing import Any

from .config import CONFIG
from .utils import canonical_json, iso, parse_date
from .rules.common import BLOCKED, PASS, result


def compute_pack_hash(pack: dict[str, Any]) -> str:
    """Canonical hash over name, version and rules. Any edit changes the hash."""
    payload = {
        "name": pack.get("name"),
        "version": pack.get("version"),
        "rules": pack.get("rules") or [],
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def evaluate_rule_pack_activation(
    *,
    pack: dict[str, Any],
    signer: dict[str, Any] | None = None,
    owner_only_signoff: bool = False,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    conf = data["rule_pack"]
    current_hash = compute_pack_hash(pack)
    signoff_name = (pack.get("signoff_name") or "").strip()
    signoff_date = parse_date(pack.get("signoff_date"))
    signoff_hash = (pack.get("signoff_hash") or "").strip()
    config_value = {
        "owner_only_signoff_default": conf.get("owner_only_signoff_default", False),
        "allow_roles": conf.get("allow_roles", ["practice_owner", "dietitian"]),
    }
    inputs = {
        "pack_id": pack.get("id"),
        "version": pack.get("version"),
        "current_hash": current_hash,
        "signoff_name": signoff_name,
        "signoff_date": iso(signoff_date),
        "signoff_hash": signoff_hash,
        "signer": signer,
        "owner_only_signoff": owner_only_signoff,
    }
    reasons: list[str] = []
    if (pack.get("status") or "").lower() == "active":
        reasons.append("pack is already active")
    if not signoff_name:
        reasons.append("missing dietitian sign-off name")
    if not signoff_date:
        reasons.append("missing sign-off date")
    if not signoff_hash:
        reasons.append("missing sign-off version hash")
    elif signoff_hash != current_hash:
        reasons.append("sign-off hash does not match current pack (the pack was edited after sign-off)")
    if signer is None:
        reasons.append("no signer on record")
    else:
        role = (signer.get("role") or "").lower()
        tenant_id = signer.get("tenant_id")
        if role == "platform_admin":
            reasons.append("ManagementCo platform admin cannot sign off or activate rule packs")
        elif role not in [r.lower() for r in conf.get("allow_roles", ["practice_owner", "dietitian"])]:
            reasons.append(f"role {role} is not a licensed dietitian role")
        if tenant_id is None or (pack.get("tenant_id") is not None and tenant_id != pack.get("tenant_id")):
            reasons.append("signer does not belong to this practice tenant")
        if owner_only_signoff and role != "practice_owner":
            reasons.append("this tenant restricts sign-off to the practice owner")
    if reasons:
        return result(
            "A3", BLOCKED,
            "Rule pack activation: a dietitian sign-off with name, date and matching version hash is required; ManagementCo cannot activate.",
            message="Blocked: " + "; ".join(reasons) + ".",
            evidence={"current_hash": current_hash, "signoff_hash": signoff_hash or None,
                      "signoff_name": signoff_name or None, "signoff_date": iso(signoff_date),
                      "reasons": reasons},
            config_value=config_value, inputs=inputs,
            extra={"allowed": False, "blocked": True, "current_hash": current_hash,
                   "signoff_valid": False, "blocked_reasons": reasons},
        )
    return result(
        "A3", PASS, "Rule pack activation: valid dietitian sign-off matches the current version hash.",
        message=f"Allowed: {signoff_name} signed version {pack.get('version')} on {iso(signoff_date)} "
                f"(hash {current_hash[:12]}...).",
        evidence={"current_hash": current_hash, "signoff_hash": signoff_hash,
                  "signoff_name": signoff_name, "signoff_date": iso(signoff_date)},
        config_value=config_value, inputs=inputs,
        extra={"allowed": True, "blocked": False, "current_hash": current_hash,
               "signoff_valid": True},
    )

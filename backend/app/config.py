"""Configuration loader.

All thresholds, deadlines and legal-style sample values live in config/demo.yaml.
UNAPPROVED: dietitian or attorney to confirm.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "demo.yaml"


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    p = Path(path) if path else CONFIG_PATH
    with p.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError("config/demo.yaml must contain a mapping")
    return data


CONFIG: dict[str, Any] = load_config()
UNAPPROVED_LABEL: str = CONFIG["demo"]["unapproved_label"]
BANNER: str = CONFIG["demo"]["banner"]
LEGAL_FOOTER: str = CONFIG["demo"]["legal_footer"]
SYNTHETIC_BANNER: str = CONFIG["demo"]["synthetic_banner"]


def get_cfg(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    return CONFIG if cfg is None else cfg


def public_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Config subset exposed to the frontend (no secrets exist in this demo)."""
    data = get_cfg(cfg)
    return copy.deepcopy({
        "demo": data["demo"],
        "gfe": data["gfe"],
        "licence": data["licence"],
        "medicare_mnt": data["medicare_mnt"],
        "record_access": data["record_access"],
        "notes": data["notes"],
        "message_sla": data["message_sla"],
        "consent": data["consent"],
        "break_glass": data["break_glass"],
        "rule_pack": data["rule_pack"],
        "vendor_baa": data["vendor_baa"],
        "data_use": data["data_use"],
        "intake": data["intake"],
        "llm_adapter": data["llm_adapter"],
        "holidays": data["holidays"],
    })

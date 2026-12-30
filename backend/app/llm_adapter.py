"""Optional LLM adapter.

Disabled by default. The deterministic mock classifier in triage.py is the default.
With no keys the adapter fails closed and makes no network calls.
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

from .config import CONFIG
from .triage import classify_message

ADAPTER_LABEL = "Optional LLM adapter (disabled by default)"
SYNTHETIC_ONLY = "Synthetic data only: no PHI"


class LLMAdapterDisabled(RuntimeError):
    """Raised when the optional LLM adapter is not enabled."""


class LLMAdapterUnavailable(RuntimeError):
    """Raised when the optional LLM adapter is enabled but lacks configuration."""


class DeterministicMockClassifier:
    name = "deterministic_mock"

    def classify(self, body: str) -> dict[str, Any]:
        return classify_message(body)


class LLMClassifierAdapter:
    """Optional adapter; any AI output is a draft a dietitian must accept before saving."""

    name = "optional_llm_adapter"
    label = ADAPTER_LABEL

    def __init__(self, cfg: dict[str, Any] | None = None):
        data = CONFIG if cfg is None else cfg
        self.conf = data.get("llm_adapter", {})
        self.enabled = bool(self.conf.get("enabled", False)) and os.environ.get("ENABLE_LLM_ADAPTER", "").lower() == "true"
        self.api_key = os.environ.get("LLM_API_KEY", "")
        self.base_url = os.environ.get("LLM_BASE_URL", "")
        self.model = os.environ.get("LLM_MODEL", "")
        self.draft_only = True

    def classify(self, body: str) -> dict[str, Any]:
        if not self.enabled:
            raise LLMAdapterDisabled(
                f"{ADAPTER_LABEL}. Set llm_adapter.enabled=true and ENABLE_LLM_ADAPTER=true to enable."
            )
        if not (self.api_key and self.base_url and self.model):
            raise LLMAdapterUnavailable(
                "LLM adapter fails closed: LLM_API_KEY, LLM_BASE_URL and LLM_MODEL must all be configured."
            )
        # Optional OpenAI-compatible chat completion call. Never used by default or by tests.
        prompt = (
            "You are assisting a synthetic demo. Classify the message as red-flag or not and return JSON only. "
            "Do not give medical advice. This output is a draft a dietitian must accept before saving. "
            f"{SYNTHETIC_ONLY}.\n\nMessage: {body}"
        )
        req = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps({
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
            }).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - optional, opt-in only
            payload = json.loads(resp.read().decode("utf-8"))
        content = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
        return {
            "rule_id": "M1-LLM-DRAFT",
            "status": "DRAFT_ONLY",
            "red_flag": None,
            "model_output": content,
            "requires_dietitian_acceptance": True,
            "auto_reply": None,
            "classifier": "optional_llm_adapter",
            "label": ADAPTER_LABEL,
            "synthetic_banner": SYNTHETIC_ONLY,
            "plain_english": "AI output is a draft. A dietitian must accept it before anything is saved or routed.",
        }


def get_classifier(cfg: dict[str, Any] | None = None):
    data = CONFIG if cfg is None else cfg
    adapter = LLMClassifierAdapter(data)
    if adapter.enabled:
        return adapter
    return DeterministicMockClassifier()


def adapter_info(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    data = CONFIG if cfg is None else cfg
    adapter = LLMClassifierAdapter(data)
    return {
        "enabled": adapter.enabled,
        "default": "deterministic_mock",
        "label": ADAPTER_LABEL,
        "provider": data["llm_adapter"]["provider"],
        "fails_closed_without_keys": True,
        "synthetic_banner": SYNTHETIC_ONLY,
        "draft_only": True,
    }

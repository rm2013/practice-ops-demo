"""Shared date, business-day and text helpers."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any, Iterable

from .config import CONFIG, UNAPPROVED_LABEL


def parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        d = parse_date(s)
        if d is None:
            return None
        return datetime.combine(d, time(0, 0), tzinfo=timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def holidays_from_cfg(cfg: dict[str, Any] | None = None) -> set[date]:
    data = CONFIG if cfg is None else cfg
    return {d for d in (parse_date(x) for x in data.get("holidays", {}).get("dates", [])) if d}


def is_business_day(d: date, holidays: Iterable[date] = ()) -> bool:
    return d.weekday() < 5 and d not in set(holidays)


def add_business_days(start: date, n: int, holidays: Iterable[date] = ()) -> date:
    """Return the date n business days after start (start itself is day 0)."""
    if n < 0:
        raise ValueError("n must be >= 0")
    holiday_set = set(holidays)
    current = start
    added = 0
    while added < n:
        current += timedelta(days=1)
        if is_business_day(current, holiday_set):
            added += 1
    return current


def business_days_between(start_exclusive: date, end_inclusive: date, holidays: Iterable[date] = ()) -> int:
    """Count business days in (start_exclusive, end_inclusive].

    Monday -> Thursday counts Tue, Wed, Thu = 3 business days ahead.
    """
    if end_inclusive <= start_exclusive:
        return 0
    holiday_set = set(holidays)
    count = 0
    current = start_exclusive
    while current < end_inclusive:
        current += timedelta(days=1)
        if is_business_day(current, holiday_set):
            count += 1
    return count


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def normalize_text(text: str) -> str:
    text = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"[^a-z0-9'/\s.-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> list[str]:
    return [t.strip(".") for t in normalize_text(text).split() if t.strip(".")]


def edit_distance(a: str, b: str) -> int:
    """Small Levenshtein implementation (used for typo-tolerant keyword matching)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur.append(min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = cur
    return prev[-1]


def token_close(token: str, target: str) -> bool:
    if token == target:
        return True
    if len(target) < 5:
        return False
    max_dist = 1 if len(target) < 8 else 2
    if abs(len(token) - len(target)) > max_dist:
        return False
    return edit_distance(token, target) <= max_dist


def fuzzy_phrase_in_text(text: str, phrase: str) -> bool:
    """Find a phrase allowing small typos on words of 5+ characters."""
    phrase_tokens = tokenize(phrase)
    text_tokens = tokenize(text)
    if not phrase_tokens or len(text_tokens) < len(phrase_tokens):
        return False
    n = len(phrase_tokens)
    for i in range(0, len(text_tokens) - n + 1):
        window = text_tokens[i : i + n]
        if all(token_close(w, t) for w, t in zip(window, phrase_tokens)):
            return True
    return False


def unapproved() -> dict[str, str]:
    return {"label": UNAPPROVED_LABEL, "value_status": "sample_only"}

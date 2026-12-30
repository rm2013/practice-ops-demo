"""Shared pytest fixtures."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db import connect  # noqa: E402
from app.seed import seed_database  # noqa: E402


@pytest.fixture()
def seeded_db(tmp_path, monkeypatch):
    p = tmp_path / "test.sqlite3"
    info = seed_database(p)
    monkeypatch.setenv("DEMO_DB_PATH", str(p))
    return p, info


@pytest.fixture()
def conn(seeded_db):
    p, _ = seeded_db
    c = connect(p)
    yield c
    c.close()


@pytest.fixture()
def client(seeded_db):
    from app.api import app
    return TestClient(app)


def headers(user_id: str, bg_token: str | None = None) -> dict[str, str]:
    h = {"X-Demo-User": user_id}
    if bg_token:
        h["X-Break-Glass"] = bg_token
    return h


def find_text(obj, needle: str) -> bool:
    return needle.lower() in json.dumps(obj, default=str).lower()

"""Tests for short-term 5-minute LLM response cache (SQLite & PostgreSQL) in rb-geofactors."""

from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path
from typing import Any

import pytest

from rb_geofactors import LLMResponse, Message, ResponseCache, analyze, analyze_async, make_cache_key


def _make_llm_payload(detail: str) -> str:
    return json.dumps(
        {
            "factors": [
                {"key": "answer_units_structure", "present": True, "detail": detail},
            ]
        }
    )


def test_analyze_llm_cache_hit_and_force_bypass(tmp_path: Path) -> None:
    cache = ResponseCache(database_url="", sqlite_path=tmp_path / "geo.sqlite")
    assert cache.backend_kind == "sqlite"
    calls = 0

    def fake_llm(_messages: list[Message]) -> LLMResponse:
        nonlocal calls
        calls += 1
        return LLMResponse(content=_make_llm_payload(f"call #{calls}"))

    rep1 = analyze(
        text="# Заголовок\n\nКороткий прямой ответ по делу.",
        url="https://example.com/a",
        groups=["i-chanking-i-rag-izvlekaemost"],
        llm_fn=fake_llm,
        cache=cache,
    )
    assert calls == 1
    assert rep1["mode"] == "hybrid"
    assert rep1["from_cache"] is False

    # Second call within TTL hits cache without calling LLM
    rep2 = analyze(
        text="# Заголовок\n\nКороткий прямой ответ по делу.",
        url="https://example.com/a",
        groups=["i-chanking-i-rag-izvlekaemost"],
        llm_fn=fake_llm,
        cache=cache,
    )
    assert calls == 1
    assert rep2["from_cache"] is True
    bluf = next(f for f in rep2["factors"] if f["key"] == "answer_units_structure")
    assert bluf["detail"] == "call #1"

    # force=True bypasses cache and updates it
    rep3 = analyze(
        text="# Заголовок\n\nКороткий прямой ответ по делу.",
        url="https://example.com/a",
        groups=["i-chanking-i-rag-izvlekaemost"],
        llm_fn=fake_llm,
        cache=cache,
        force=True,
    )
    assert calls == 2
    assert rep3["from_cache"] is False
    bluf3 = next(f for f in rep3["factors"] if f["key"] == "answer_units_structure")
    assert bluf3["detail"] == "call #2"


def test_analyze_async_llm_cache_hit(tmp_path: Path) -> None:
    cache = ResponseCache(database_url="", sqlite_path=tmp_path / "geo_async.sqlite")
    calls = 0

    async def fake_async_llm(_messages: list[Message]) -> LLMResponse:
        nonlocal calls
        calls += 1
        return LLMResponse(content=_make_llm_payload(f"async #{calls}"))

    rep1 = asyncio.run(
        analyze_async(
            text="# Заголовок\n\nПрямой ответ.",
            url="https://example.com/b",
            groups=["i-chanking-i-rag-izvlekaemost"],
            llm_fn=fake_async_llm,
            cache=cache,
        )
    )
    assert calls == 1
    assert rep1["from_cache"] is False

    rep2 = asyncio.run(
        analyze_async(
            text="# Заголовок\n\nПрямой ответ.",
            url="https://example.com/b",
            groups=["i-chanking-i-rag-izvlekaemost"],
            llm_fn=fake_async_llm,
            cache=cache,
        )
    )
    assert calls == 1
    assert rep2["from_cache"] is True


def test_cache_prune_and_ttl_zero(tmp_path: Path) -> None:
    cache = ResponseCache(database_url="", sqlite_path=tmp_path / "prune.sqlite")
    key = make_cache_key(group_slug="rag", messages=[{"role": "user", "content": "hi"}])
    cache.put(key, group_slug="rag", url="https://example.com/", payload={"verdicts": {"k": [True, "ok"]}})

    assert cache.get(key, ttl_seconds=0) is None
    assert cache.get(key, ttl_seconds=300) == {"verdicts": {"k": [True, "ok"]}}
    assert cache.prune(older_than_seconds=0) == 1
    assert cache.get(key, ttl_seconds=300) is None


def test_cache_postgres_backend_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, tuple[str, float]] = {}

    class _FakeCursor:
        def __init__(self) -> None:
            self.rowcount = 0
            self._row: tuple[Any, ...] | None = None

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            if "INSERT INTO" in sql:
                store[params[0]] = (params[3], params[4])
            elif "SELECT payload_json" in sql:
                entry = store.get(params[0])
                self._row = (entry[0],) if entry and entry[1] >= params[1] else None
            elif "DELETE FROM" in sql:
                before = len(store)
                for k in [k for k, (_, ts) in store.items() if ts < params[0]]:
                    del store[k]
                self.rowcount = before - len(store)

        def fetchone(self) -> tuple[Any, ...] | None:
            return self._row

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    class _FakePsycopg:
        @staticmethod
        def connect(_url: str, autocommit: bool = True) -> _FakeConn:
            return _FakeConn()

    real_import = importlib.import_module
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name, *a, **kw: _FakePsycopg() if name == "psycopg" else real_import(name, *a, **kw),
    )

    cache = ResponseCache(database_url="postgresql://user:pass@neon.example/neondb")
    assert cache.backend_kind == "postgres"
    key = make_cache_key(group_slug="rag", messages=[{"role": "user", "content": "neon"}])
    cache.put(key, group_slug="rag", url="https://example.com/", payload={"verdicts": {"a": [True, "ok"]}})
    assert cache.get(key, ttl_seconds=300) == {"verdicts": {"a": [True, "ok"]}}
    assert cache.prune(older_than_seconds=0) == 1
    assert cache.get(key, ttl_seconds=300) is None

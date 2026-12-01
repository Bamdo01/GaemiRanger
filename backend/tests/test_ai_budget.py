"""AI 사용량과 예산 보호 (A3): 대화·루틴은 하루 한도에서 하네스 몫(30번)을 남기고 쉰다. 하네스 판단은 한도 끝까지."""

import asyncio
from datetime import datetime

import pytest
from fastapi import HTTPException

from app import ai, config, market


def today() -> str:
    return datetime.now(market.KST).strftime("%Y-%m-%d")


def set_used(monkeypatch, n: int, day: str | None = None) -> None:
    monkeypatch.setitem(ai._count, "day", day or today())
    monkeypatch.setitem(ai._count, "n", n)


def test_usage_shape(monkeypatch):
    set_used(monkeypatch, 12)
    u = ai.usage()
    L = config.AI_DAILY_LIMIT
    assert u == {"day": today(), "used": 12, "limit": L, "left": L - 12, "reserve": ai.HARNESS_RESERVE, "optionalLeft": max(0, L - 12 - ai.HARNESS_RESERVE)}


def test_new_day_resets_count(monkeypatch):
    set_used(monkeypatch, config.AI_DAILY_LIMIT - 1, "2000-01-01")
    assert ai.usage()["used"] == 0 and ai.usage()["day"] == today()


def test_budget_boundary(monkeypatch):
    L = config.AI_DAILY_LIMIT
    set_used(monkeypatch, L - ai.HARNESS_RESERVE - 1)
    assert ai.budget_ok()
    set_used(monkeypatch, L - ai.HARNESS_RESERVE)
    assert not ai.budget_ok()
    assert ai.usage()["optionalLeft"] == 0


def test_optional_calls_stop_at_the_reserve(monkeypatch):
    calls = []

    async def fake(system, prompt, max_tokens=1500):
        calls.append(prompt)
        return "답"

    monkeypatch.setattr(ai, "ask_system", fake)
    L = config.AI_DAILY_LIMIT
    set_used(monkeypatch, L - ai.HARNESS_RESERVE - 1)
    assert asyncio.run(ai.ask_optional("지시", "질문")) == "답"
    set_used(monkeypatch, L - ai.HARNESS_RESERVE)
    with pytest.raises(HTTPException) as e:
        asyncio.run(ai.ask_optional("지시", "질문"))
    assert e.value.status_code == 429 and "하네스" in e.value.detail
    assert calls == ["질문"], "막힌 호출은 AI 로 나가지 않는다"


def test_harness_calls_can_use_the_reserve(monkeypatch):
    # 하네스가 쓰는 진짜 카운터는 한도 직전까지 통과하고 한도에서만 막힌다
    set_used(monkeypatch, config.AI_DAILY_LIMIT - 1)
    ai._count_one()
    assert ai.usage()["left"] == 0
    with pytest.raises(HTTPException):
        ai._count_one()


def test_usage_api(client, monkeypatch):
    set_used(monkeypatch, 10)
    r = client.get("/api/ai/usage")
    assert r.status_code == 200 and r.json() == ai.usage()

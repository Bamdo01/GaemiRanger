"""화면 확인용 시험 서버(backend/tools/dev_server.py)의 안전장치와 예시 기록 시험.

핵심: 시험 서버가 어떤 모드로 켜져도 주문·취소·정정, 텔레그램 보내기, 진짜 AI 호출은 나갈 길이 없어야 한다.
"""

import asyncio
import json

import pytest
from fastapi import HTTPException

from app import ai, ants, config, harness, kis, orders, routines, rules, telegram
from tools import dev_server


def run(c):
    return asyncio.run(c)


def test_safety_blocks_every_order_path(monkeypatch):
    dev_server.apply_safety(monkeypatch.setattr)
    for fn, args in (
        (orders.place, (object(),)),
        (orders.cancel, ("1",)),
        (orders.cancel_all, ()),
        (orders.modify, ("1", object())),
    ):
        with pytest.raises(HTTPException) as e:
            run(fn(*args))
        assert e.value.status_code == 403
    # 가장 아래 길: 한투에 POST 를 보내는 함수 자체가 막힘 (주문 코드가 바뀌어도 여기서 걸린다)
    with pytest.raises(HTTPException) as e:
        run(kis.kis.post("/uapi/domestic-stock/v1/trading/order-cash", "TTTC0012U", {}))
    assert e.value.status_code == 403


def test_safety_silences_telegram_and_clears_secrets(monkeypatch):
    dev_server.apply_safety(monkeypatch.setattr)
    assert run(telegram.send("시험")) == 0
    assert run(telegram.call("sendMessage", chat_id="1", text="x")) == 0
    assert not config.TELEGRAM_BOT_TOKEN and not config.TELEGRAM_CHAT_ID
    assert not config.ANTHROPIC_API_KEY and not config.CLAUDE_CODE_OAUTH_TOKEN and not config.CLAUDE_BIN


def test_idle_stops_background_loops(monkeypatch):
    dev_server.apply_idle(False, monkeypatch.setattr)
    for loop in (harness.run_forever, rules.run_forever, routines.run_forever):
        with pytest.raises(asyncio.TimeoutError):
            run(asyncio.wait_for(loop(), 0.05))  # 일하지 않고 그냥 기다린다


def test_fakes_replace_every_ai_call(monkeypatch):
    dev_server.apply_fakes(False, monkeypatch.setattr)
    assert ai.configured()
    assert "가짜 AI" in run(ai.ask_once("질문", ""))
    d = json.loads(run(ai.ask_system("개미 캐릭터를 만든다", "힌트")))
    assert d["name"]


def test_seed_makes_history_for_the_screens(monkeypatch):
    dev_server.apply_safety(monkeypatch.setattr)
    dev_server.apply_fakes(False, monkeypatch.setattr)
    dev_server.seed()
    d = harness.data
    assert len(d["ants"]) >= 6
    solo, team = d["accounts"][:2]
    assert solo["decisions"] and team["decisions"]
    assert team["debate"]["us"]["block"], "토론 기록(리스크 반대)이 없음"
    lessons = {a["name"]: len(a["lessons"]) for a in d["ants"]}
    assert lessons["혼자 개미"] >= 1 and lessons["버핏 개미"] >= 1, lessons
    assert d["hq"]["runs"], "운용 본부 보고가 없음"
    assert ants.get_by_name("그레이엄 개미")["stats"].get("n", 0) >= 5
    json.dumps(run(harness.view()), ensure_ascii=False)


def test_offline_blocks_outgoing_http(monkeypatch):
    import httpx

    dev_server.apply_offline(monkeypatch.setattr)
    with pytest.raises(RuntimeError, match="가짜 모드"):
        run(httpx.AsyncClient().get("http://example.com/"))


def test_fake_market_fills_quotes_and_balance(monkeypatch):
    import time

    from app import market
    from app.universe import UNIVERSE

    monkeypatch.setattr(market, "quotes", {})
    monkeypatch.setattr(market, "balance", {})
    dev_server.fake_market()
    assert len(market.quotes) == len(UNIVERSE)
    assert len(market.balance["holdings"]) == 3 and time.time() - market.balance["at"] < 5
    assert all(q["price"] > 0 and q["prev"] > 0 for q in market.quotes.values())


def test_company_seed_fills_the_org_chart_verification_and_meetings(monkeypatch):
    """조직도·검증·회의 화면용 예시: 팀 3개(검증 통과 1·거의 통과 1·막 시작 1), 대기 사원, 휴직 사원, 텔레그램 기록"""
    from app import company, notify

    dev_server.apply_safety(monkeypatch.setattr)
    dev_server.apply_fakes(False, monkeypatch.setattr)
    dev_server.seed()
    dev_server.seed_autotrade()
    dev_server.seed_company()
    o = run(company.overview())
    by = {t["name"]: t for t in o["teams"]}
    assert len(o["teams"]) == 3 and o["live"] and o["live"]["teamName"] == "가상 팀 (균형 5인)"
    assert by["추세 2인"]["check"]["ready"] and by["추세 2인"]["stage"] == "paper"
    assert by["가상 팀 (균형 5인)"]["stage"] == "live" and by["가상 팀 (균형 5인)"]["check"]["passed"] >= 5
    assert not by["가상 하네스 (AI)"]["check"]["ready"]
    assert len(o["bench"]) == 1 and len(o["resting"]) == 1
    assert any(m["talk"] for m in company.meetings("live")["items"]), "실전 부서 회의에 팀 대화가 있다"
    v = notify.view()
    assert v["todaySent"] >= 1 and v["todayHeld"] >= 1

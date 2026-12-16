"""가상 하네스·개미·복기·운용 본부 시험. KIS·진짜 AI·텔레그램 없이 가짜 시세와 가짜 AI 로"""

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from app import ai, ants, evolve, harness, market
from tools.fakes import make_ai

PX = {"MSFT": 400.0, "QQQ": 500.0, "AAPL": 200.0, "KO": 60.0, "005930": 70000.0}


@pytest.fixture(autouse=True)
def fake_market(monkeypatch):
    async def price_of(asset, code):
        return PX.get(code, 100.0), code

    async def ctx(a, mkt):
        return f"[시험 데이터] {a['name']} {mkt}"

    monkeypatch.setattr(harness, "price_of", price_of)
    monkeypatch.setattr(harness, "session_open", lambda asset: True)
    # 지수 종목 명단은 서버 데이터라 시험에선 PX 에 있는 것만 "핵심 범위"로 본다
    monkeypatch.setattr(harness, "in_universe", lambda asset, code, wide=False: wide or code in PX)
    monkeypatch.setattr(harness, "_fx", lambda: 1400.0)
    monkeypatch.setattr(harness, "_context", ctx)
    monkeypatch.setattr(evolve, "_real_ctx", lambda: "[실제 계좌] 시험")
    monkeypatch.setitem(market.indices, "sp500", {"id": "sp500", "name": "S&P 500", "value": 5100.0, "prev": 5050})


def run(c):
    return asyncio.run(c)


def fake_ai(monkeypatch, hq: dict | None = None):
    systems: list[str] = []
    monkeypatch.setattr(ai, "ask_system", make_ai(systems, hq))
    return systems


# ---------- 새 장부 ----------
def test_fresh_ledger_has_ant_teams():
    d = harness.load()
    assert d["antsMigrated"]
    solo, team = d["accounts"][:2]
    assert len(solo["team"]) == 1 and len(team["team"]) == 5
    for a in (solo, team):
        roles = [m["role"] for m in harness.team_of(a)]
        assert roles.count("manager") == 1
    assert len({x["id"] for x in d["ants"]}) == len(d["ants"])
    assert len([x for x in d["ants"] if x["by"] != "개발자"]) == 6  # 옛 팀에서 옮긴 개미 (개발자 봇은 bots.py)


# ---------- 코드가 강제하는 안전장치 ----------
def test_limits_are_clipped_to_hard_range():
    a = harness.load()["accounts"][0]
    changed = harness.set_limits(a, {"maxPosPct": 500, "stopPct": -1, "minCashPct": -10, "universe": "wide"}, "시험", "AI")
    L = harness.lim(a)
    assert L["maxPosPct"] == 100 and L["stopPct"] == -3 and L["minCashPct"] == 0 and L["universe"] == "wide"
    assert changed and a["limitLog"][-1]["by"] == "AI"


def test_buy_never_goes_into_debt():
    a = harness.load()["accounts"][0]
    harness.set_limits(a, {"maxPosPct": 100, "maxTradePct": 100, "minCashPct": 0, "universe": "wide"}, "시험", "시험")
    r = run(harness.execute(a, {"side": "buy", "market": "kr", "code": "005930", "amountKrw": 10**12}, "시험"))
    assert r.startswith("체결"), r
    assert a["cash"] >= 0


def test_emergency_and_disabled_block_orders(monkeypatch):
    from app import settings

    a = harness.load()["accounts"][0]
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k, *d: True if k == "emergency" else real_get(k, *d))
    assert "비상 정지" in run(harness.execute(a, {"side": "buy", "market": "kr", "code": "005930", "amountKrw": 100000}, "시험"))
    monkeypatch.setattr(settings, "get", real_get)
    a["enabled"] = False
    assert "꺼져" in run(harness.execute(a, {"side": "buy", "market": "kr", "code": "005930", "amountKrw": 100000}, "시험"))


def test_halt_at_minus_30(monkeypatch):
    a = harness.load()["accounts"][0]

    async def val(a, fetch=False):
        return {"total": 6_900_000, "pnlPct": -31.0}

    monkeypatch.setattr(harness, "valuation", val)
    run(harness._check_halt(a))
    assert not a["enabled"] and a["halted"]


def test_outside_universe_rejected():
    a = harness.load()["accounts"][0]
    assert "범위 밖" in run(harness.execute(a, {"side": "buy", "market": "us", "code": "ZZZZ", "amountKrw": 100000}, "시험"))


def test_risk_block_stops_buy():
    a = harness.load()["accounts"][0]
    a["debate"] = {"us": {"block": ["QQQ"]}}
    assert "리스크" in run(harness.execute(a, {"side": "buy", "market": "us", "code": "QQQ", "amountKrw": 100000}, "시험"))


# ---------- 개미 ----------
def test_ant_rules(monkeypatch):
    fake_ai(monkeypatch)
    d = harness.load()
    draft = run(ants.generate("배당주 좋아하는 개미"))
    new = ants.create(draft)
    with pytest.raises(ValueError):
        ants.create(draft)  # 같은 이름
    solo, team = d["accounts"][:2]
    with pytest.raises(ValueError):  # 결정자 둘
        harness.set_team(team, [m["ant"] for m in team["team"]] + [solo["team"][0]["ant"]])
    harness.set_team(team, [m["ant"] for m in team["team"]] + [new["id"]])
    with pytest.raises(ValueError):  # 팀에 있으면 휴직 안 됨
        ants.set_status(new, "rest")


def test_team_decision_uses_character(monkeypatch):
    systems = fake_ai(monkeypatch)
    d = harness.load()
    new = ants.create(run(ants.generate("배당")))
    team = d["accounts"][1]
    harness.set_team(team, [m["ant"] for m in team["team"]] + [new["id"]])
    rec = run(harness.decide(team, "us", "시험"))
    assert not rec["error"], rec["error"]
    assert any("배당 개미" in s and "배당은 거짓말을 안 해" in s and "10년 넘게" in s for s in systems)
    assert any(s["name"] == "배당 개미" for s in rec["debate"])
    assert "QQQ" in team["debate"]["us"]["block"]


def test_solo_decision(monkeypatch):
    fake_ai(monkeypatch)
    solo = harness.load()["accounts"][0]
    rec = run(harness.decide(solo, "us", "시험"))
    assert not rec["error"] and rec["manager"] == "혼자 개미"
    assert rec["results"][0].startswith("체결"), rec["results"]
    assert any(c["who"] == solo["team"][0]["ant"] for c in solo["calls"])


# ---------- 복기 ----------
def test_review_writes_lessons_on_ant(monkeypatch):
    fake_ai(monkeypatch)
    solo = harness.load()["accounts"][0]
    ant_id = solo["team"][0]["ant"]
    old = (datetime.now(market.KST) - timedelta(days=2)).isoformat(timespec="seconds")
    for _ in range(8):
        harness.add_call(solo, ant_id, "us", "buy", "MSFT", 380.0, "MSFT")
        solo["calls"][-1]["at"] = old
    run(evolve.review(solo))
    assert "시험 교훈" in json.dumps(ants.get(ant_id)["lessons"], ensure_ascii=False)


# ---------- 운용 본부 ----------
def test_transfer_limits():
    d = harness.load()
    a, b = d["accounts"][:2]
    total = a["cash"] + b["cash"]
    assert evolve.transfer(a, b, 10**12, "시험").startswith("옮김")
    assert a["cash"] >= 0 and a["cash"] + b["cash"] == total
    assert b["cash"] <= 15_000_000  # 한 번에 절반까지만


def test_hq_hire_swap_rest_spawn(monkeypatch):
    d = harness.load()
    team = d["accounts"][1]
    out_name = harness.team_of(team)[2]["name"]
    fake_ai(monkeypatch, {
        "view": "시험 본부", "moves": [],
        "hire": [{"name": "추세 개미", "role": "analyst", "persona": "momentum", "temper": "aggr", "motto": "달리는 말에 타라", "philosophy": "신고가만 산다.", "color": 1}],
        "swap": [{"account": team["id"], "out": out_name, "in": "추세 개미", "reason": "성적"}],
        "rest": [{"ant": out_name, "reason": "소속 없음"}],
        "spawn": {"name": "추세 팀", "team": ["추세 개미", "혼자 개미"], "fund": [{"from": team["id"], "amountKrw": 1_000_000}], "reason": "실험"},
        "real": [],
    })
    r = run(evolve.hq_run("시험"))
    assert not r["error"], r
    assert ants.get_by_name(out_name)["status"] == "rest"
    assert any(m["name"] == "추세 개미" for m in harness.team_of(team))
    assert any(a["name"] == "추세 팀" for a in harness.data["accounts"])


def test_views_are_json():
    harness.load()
    v = run(harness.view())
    json.dumps(v, ensure_ascii=False)
    assert v["catalog"]["fields"]["limits"]["personality"] == 500  # 화면이 칸 길이를 서버에서 받는다
    assert all("personality" not in m for a in v["accounts"] for m in a["team"]), "긴 글 칸은 계좌 팀 목록에 넣지 않는다"
    json.dumps(run(harness.summary()), ensure_ascii=False)


# ---------- 장이 닫혀 있어도 회의는 열 수 있다 (2026-12-03 사용자: 야간에도 돌려 보고 싶음) ----------
def test_a_manual_meeting_opens_when_the_market_is_closed_but_no_order_goes_through(client, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "kis_configured", lambda: True)
    monkeypatch.setattr(ai, "configured", lambda: True)
    fake_ai(monkeypatch)
    monkeypatch.setattr(harness, "session_open", lambda asset: False)
    a = harness.load()["accounts"][1]
    cash = a["cash"]
    r = client.post(f"/api/harness/{a['id']}/decide", json={"market": "us"})
    assert r.status_code == 200, r.text
    rec = r.json()
    assert not rec["error"] and "장 닫힘" in rec["why"]
    assert rec["results"] and all(x == "거절: 정규장 시간이 아님" for x in rec["results"]), "회의는 열려도 주문은 코드가 거절한다"
    assert a["cash"] == cash and not a["positions"] and a["trades"] == []
    assert client.post(f"/api/harness/{a['id']}/decide", json={"market": "eu"}).status_code == 400
    monkeypatch.setattr(harness, "session_open", lambda asset: True)
    ok = client.post(f"/api/harness/{a['id']}/decide", json={"market": "us"}).json()
    assert "장 닫힘" not in ok["why"] and ok["why"] == "직접 요청"

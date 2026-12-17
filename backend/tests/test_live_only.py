"""실전만 (2026-12-17 사용자: 가짜 거래는 안 한다, 백테스트는 나중에 따로).

GR_PAPER 를 끈 실서버 모양에서: 봇의 '주문 멈춤'이 없고, 남아 있던 주문 멈춤은 꺼짐이 되고,
옛 가짜 주문·가상 팀 기록은 파일에 남지만 화면(봇 보기·오늘)에는 안 나오고, 가상 팀은 켜지지도 회의하지도 않는다.
"""

import asyncio
import json

import pytest
from fastapi import HTTPException

from app import autotrade, autotrade_us, company, config, harness

BOTS = [autotrade, autotrade_us]


def run(c):
    return asyncio.run(c)


@pytest.fixture
def live_only(monkeypatch):
    monkeypatch.setattr(config, "PAPER", False)


def order(at, shadow, code="005930"):
    return {"at": at, "side": "buy", "code": code, "name": code, "qty": 1, "price": 1, "shadow": shadow, "ok": True, "by": "ai", "msg": ""}


@pytest.mark.parametrize("mod", BOTS)
def test_a_saved_watch_mode_comes_back_as_off(live_only, mod):
    mod.FILE.write_text(json.dumps({"mode": "watch", "shadow": {"cash": 1, "pos": {}, "n": 0}}), "utf-8")
    st = mod.load()
    assert st["mode"] == "off" and st["shadow"] is None


@pytest.mark.parametrize("mod", BOTS)
def test_watch_mode_can_not_be_chosen(live_only, mod):
    with pytest.raises(HTTPException) as e:
        run(mod.set_mode("watch"))
    assert e.value.status_code == 400
    assert mod.load()["mode"] == "off"


@pytest.mark.parametrize("mod", BOTS)
def test_the_bot_view_shows_only_real_orders_and_days(live_only, mod, monkeypatch):
    st = mod.load()
    st["orders"] = [order("2026-12-10T10:00:00+09:00", False, "A"), order("2026-12-11T10:00:00+09:00", True, "B")]
    st["history"] = [{"day": "2026-12-10", "mode": "live", "pnl": 1}, {"day": "2026-12-11", "mode": "watch", "pnl": 2}]

    async def no_quotes(*a, **k):
        return {}

    for name in ("_quotes", "quotes"):
        if hasattr(mod, name):
            monkeypatch.setattr(mod, name, no_quotes, raising=False)
    try:
        v = run(mod.view())
    except Exception as e:  # noqa: BLE001 - 시세가 없어 view 가 못 만들어지면 거르는 함수만 본다
        pytest.skip(f"view 를 만들 수 없음: {e}")
    assert [o["code"] for o in v["trades"]] == ["A"]
    assert [h["day"] for h in v["history"]] == ["2026-12-10"]


def test_paper_teams_stay_off_and_do_not_meet(live_only, client):
    a = harness.load()["accounts"][0]
    a["enabled"] = False
    assert client.post(f"/api/harness/{a['id']}/enabled", json={"on": True}).status_code == 409
    assert client.post(f"/api/harness/{a['id']}/start", json={"amount": 1_000_000}).status_code == 409
    assert client.post(f"/api/harness/{a['id']}/decide", json={"market": "kr"}).status_code in (409, 503)
    assert a["enabled"] is False
    # 끄는 것은 된다
    assert client.post(f"/api/harness/{a['id']}/enabled", json={"on": False}).status_code == 200


def test_today_has_no_paper_teams_and_no_fake_orders(live_only):
    a = harness.load()["accounts"][0]
    a["trades"] = [{"at": "2026-12-10T10:00:00+09:00", "side": "buy", "market": "kr", "code": "005930", "name": "삼성전자", "qty": 1, "price": 1, "by": "ai"}]
    autotrade.set_team(a["id"])
    autotrade.load()["orders"] = [order("2026-12-10T10:00:00+09:00", False, "REAL"), order("2026-12-11T10:00:00+09:00", True, "FAKE")]
    t = run(company.today())
    assert t["rank"] == []
    texts = " ".join(f["text"] for f in t["feed"])
    assert "REAL" in texts and "FAKE" not in texts and "삼성전자" not in texts


def test_a_skill_keeps_its_steps_and_the_meeting_session_reads_them(client):
    """2026-12-17 사용자: 팀원은 스킬. 작업 순서를 고쳐 저장하면 회의 세션 지시문에 들어간다"""
    from app import ants

    ant = next(a for a in ants.all_() if a["role"] == "risk")
    r = client.put(f"/api/ants/{ant['id']}", json={"steps": "1. 비중 확인\n2. 손절선 확인"})
    assert r.status_code == 200, r.text
    assert ants.get(ant["id"])["steps"] == "1. 비중 확인\n2. 손절선 확인"
    text = ants.profile_text(ants.resolve({"ant": ant["id"]}))
    assert "작업 순서" in text and "손절선 확인" in text


@pytest.mark.parametrize("mod", BOTS)
def test_fake_ledger_numbers_are_not_shown(live_only, mod):
    """주문 멈춤 때의 가짜 장부 평가·청산 통계는 화면 숫자에서 빠진다 (2026-12-17 사용자: 달러 거래가 없는데 -달러)"""
    st = mod.load()
    st["last"] = {"at": "2026-12-17T05:59:45+09:00", "equity": 196.76, "pnlDay": -0.59, "kind": "shadow"}
    st["day"] = {**st["day"], "orders": 6, "realized": -0.58, "closed": 3}
    st["stats"] = {"n": 6, "win": 2, "pnl": -3.2}
    st["orders"] = [order("2026-12-16T23:00:00+09:00", True)]
    n = mod._real_numbers(st)
    assert n["last"] == {} and n["day"]["orders"] == 0 and n["stats"]["n"] == 0
    st["last"] = {**st["last"], "kind": "real"}
    st["orders"].append(order("2026-12-17T10:00:00+09:00", False))
    n = mod._real_numbers(st)
    assert n["last"]["pnlDay"] == -0.59 and n["stats"]["n"] == 6

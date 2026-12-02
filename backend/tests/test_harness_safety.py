"""가상 하네스의 손절과 운용 본부의 안전장치 (2026-12-02, LOOP '하네스 손절'·'운용 본부 안전').

- 손절: 가상 계좌 종목이 stopPct 아래로 떨어지면 check_stops 가 전량 매도. 하루 매매 횟수를 다 써도, 하네스가 꺼져 있어도 된다
- 운용 본부: 실계좌는 조언만 (돈·주문 길에 손대지 못함), 계좌는 2개 아래로 안 줄고 6개를 넘지 않으며, 한 번에 절반 넘게 못 옮긴다
KIS·진짜 AI·텔레그램 없이 가짜 시세와 가짜 AI 로.
"""

import asyncio
from datetime import datetime, timedelta

import pytest

from app import ai, evolve, harness, market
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
    monkeypatch.setattr(harness, "in_universe", lambda asset, code, wide=False: wide or code in PX)
    monkeypatch.setattr(harness, "_fx", lambda: 1400.0)
    monkeypatch.setattr(harness, "_context", ctx)
    monkeypatch.setattr(evolve, "_real_ctx", lambda: "[실제 계좌] 시험")
    monkeypatch.setitem(market.indices, "sp500", {"id": "sp500", "name": "S&P 500", "value": 5100.0, "prev": 5050})


def run(c):
    return asyncio.run(c)


def hold(a, asset, code, qty, avg):
    fx = 1400.0 if asset == "us" else 1.0
    a["positions"][f"{asset}:{code}"] = {"asset": asset, "code": code, "name": code, "qty": qty, "avg": avg, "avgKrw": avg * fx, "since": harness._iso()}


# ---------- 손절 (1분마다 check_stops) ----------
def test_stop_sells_everything_at_the_stop_line(monkeypatch):
    a = harness.load()["accounts"][0]
    hold(a, "kr", "005930", 10, 70000.0)
    cash0 = a["cash"]
    monkeypatch.setitem(PX, "005930", 63001.0)  # -9.9986%: 손절선(-10%) 바로 위
    assert run(harness.check_stops(a)) == [] and a["positions"]["kr:005930"]["qty"] == 10
    monkeypatch.setitem(PX, "005930", 63000.0)  # 정확히 -10%
    out = run(harness.check_stops(a))
    assert len(out) == 1 and out[0].startswith("체결: 005930 10주 매도")
    assert "kr:005930" not in a["positions"], "전량 매도"
    tr = a["trades"][-1]
    assert tr["by"] == "stop" and tr["side"] == "sell" and tr["qty"] == 10 and tr["reason"].startswith("손절선 -10% 도달")
    fee, tax = 630_000 * harness.FEE_KR, 630_000 * harness.TAX_KR
    assert a["cash"] == pytest.approx(cash0 + 630_000 - fee - tax)
    assert tr["realized"] == round((63000 - 70000) * 10 - fee - tax)


def test_stop_line_follows_the_account_limit(monkeypatch):
    a = harness.load()["accounts"][0]
    harness.set_limits(a, {"stopPct": -20}, "시험", "시험")
    hold(a, "kr", "005930", 10, 70000.0)
    monkeypatch.setitem(PX, "005930", 59500.0)  # -15%
    assert run(harness.check_stops(a)) == [], "-20% 로 정했으면 -15% 는 아직"
    monkeypatch.setitem(PX, "005930", 56000.0)  # -20%
    out = run(harness.check_stops(a))
    assert len(out) == 1 and a["trades"][-1]["reason"].startswith("손절선 -20% 도달")


def test_stop_line_cannot_be_set_outside_the_hard_range():
    a = harness.load()["accounts"][0]
    harness.set_limits(a, {"stopPct": -90}, "시험", "AI")
    assert harness.lim(a)["stopPct"] == -50, "너무 느슨한 손절선은 -50% 로"
    harness.set_limits(a, {"stopPct": -1}, "시험", "AI")
    assert harness.lim(a)["stopPct"] == -3, "너무 촘촘한 손절선은 -3% 로"


def test_stop_applies_to_us_positions_too(monkeypatch):
    a = harness.load()["accounts"][0]
    hold(a, "us", "MSFT", 3, 400.0)
    monkeypatch.setitem(PX, "MSFT", 360.0)  # -10%
    out = run(harness.check_stops(a))
    assert out == ["체결: MSFT 3주 매도 ($360.00, 1,512,000원)"], out
    tr = a["trades"][-1]
    assert tr["by"] == "stop" and tr["fx"] == 1400.0 and tr["tax"] == 0 and tr["fee"] == round(1_512_000 * harness.FEE_US)


def test_stop_only_sells_the_positions_that_fell(monkeypatch):
    a = harness.load()["accounts"][0]
    hold(a, "kr", "005930", 10, 70000.0)  # 그대로
    hold(a, "us", "MSFT", 3, 400.0)  # -15%
    hold(a, "us", "KO", 5, 60.0)  # 그대로
    monkeypatch.setitem(PX, "MSFT", 340.0)
    out = run(harness.check_stops(a))
    assert len(out) == 1 and "MSFT" in out[0]
    assert sorted(a["positions"]) == ["kr:005930", "us:KO"]


def test_stop_waits_for_the_session_and_for_a_price(monkeypatch):
    from app.kis import KISError

    a = harness.load()["accounts"][0]
    hold(a, "kr", "005930", 10, 70000.0)
    hold(a, "us", "MSFT", 3, 400.0)
    monkeypatch.setitem(PX, "005930", 50000.0)
    monkeypatch.setitem(PX, "MSFT", 300.0)
    monkeypatch.setattr(harness, "session_open", lambda asset: asset != "kr")
    out = run(harness.check_stops(a))
    assert len(out) == 1 and "MSFT" in out[0] and "kr:005930" in a["positions"], "국내 장이 닫혀 있으면 국내 손절은 장이 열릴 때까지"
    monkeypatch.setattr(harness, "session_open", lambda asset: True)

    async def no_price(asset, code):
        raise KISError("시세 오류", "X")

    monkeypatch.setattr(harness, "price_of", no_price)
    assert run(harness.check_stops(a)) == [] and "kr:005930" in a["positions"], "시세를 못 받으면 건너뛴다 (죽지 않는다)"

    async def zero_price(asset, code):
        return 0.0, code

    monkeypatch.setattr(harness, "price_of", zero_price)
    assert run(harness.check_stops(a)) == [] and "kr:005930" in a["positions"], "가격 0 은 손절 근거가 아니다"

    async def normal_price(asset, code):
        return PX.get(code, 100.0), code

    monkeypatch.setattr(harness, "price_of", normal_price)
    a["positions"].pop("kr:005930")
    hold(a, "kr", "000660", 1, 0.0)  # 평균단가를 모르는 종목
    assert run(harness.check_stops(a)) == [] and "kr:000660" in a["positions"]


def test_stop_still_works_after_the_daily_trade_limit_and_when_the_harness_is_off(monkeypatch):
    a = harness.load()["accounts"][0]
    harness.set_limits(a, {"maxPosPct": 100, "maxTradePct": 100, "minCashPct": 0, "maxTradesDay": 1, "universe": "wide"}, "시험", "시험")
    assert run(harness.execute(a, {"side": "buy", "market": "kr", "code": "005930", "amountKrw": 1_000_000}, "시험")).startswith("체결")
    assert "다 씀" in run(harness.execute(a, {"side": "buy", "market": "kr", "code": "005930", "amountKrw": 1_000_000}, "시험")), "하루 1번을 다 썼다"
    assert "다 씀" in run(harness.execute(a, {"side": "sell", "market": "kr", "code": "005930", "qty": "all"}, "AI")), "AI 의 일반 매도도 막힌다"
    monkeypatch.setitem(PX, "005930", 60000.0)  # 산 값 70,000 대비 -14%
    out = run(harness.check_stops(a))
    assert len(out) == 1 and out[0].startswith("체결"), "매매 횟수를 다 써도 손절은 된다"
    assert "kr:005930" not in a["positions"] and a["trades"][-1]["by"] == "stop"
    assert harness._today(a)["n"] == 2, "손절도 횟수에는 센다 (한도 밖으로 넘겨서)"
    # 하네스가 꺼져(정지) 있어도 손절은 된다
    a["enabled"] = False
    hold(a, "kr", "000660", 1, 100000.0)
    monkeypatch.setitem(PX, "000660", 80000.0)
    assert run(harness.check_stops(a))[0].startswith("체결") and "kr:000660" not in a["positions"]


def test_stop_tells_telegram_and_a_failed_message_does_not_stop_the_stops(monkeypatch):
    from app import config, telegram

    a = harness.load()["accounts"][0]
    sent: list[str] = []

    async def send(text, buttons=None, silent=False):
        sent.append(text)
        if len(sent) == 1:
            raise RuntimeError("텔레그램 오류")
        return 1

    monkeypatch.setattr(telegram, "send", send)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "1")
    from app import notify

    notify.save({"cats": {"paper": True}})  # 가상 계좌 소식은 기본으로 앱에만 남는다. 이 시험은 켠 경우
    hold(a, "kr", "005930", 10, 70000.0)
    hold(a, "us", "MSFT", 3, 400.0)
    monkeypatch.setitem(PX, "005930", 50000.0)
    monkeypatch.setitem(PX, "MSFT", 300.0)
    out = run(harness.check_stops(a))
    assert len(out) == 2 and not a["positions"], "첫 알림이 실패해도 두 번째 손절까지 끝낸다"
    assert sent[0].startswith("[가상 하네스] 손절 ") and len(sent) == 2


# ---------- 운용 본부 안전 ----------
def block_real_orders(monkeypatch):
    """진짜 주문 길(orders.place 등, 한투에 보내는 POST)이 불리면 시험이 실패한다"""
    from app import kis, orders

    async def boom(*a, **k):
        raise AssertionError("운용 본부가 진짜 주문 길을 불렀다")

    for n in ("place", "cancel", "cancel_all", "modify", "_rvsecncl"):
        monkeypatch.setattr(orders, n, boom)
    monkeypatch.setattr(kis.kis, "post", boom)


def snapshot():
    return [(a["id"], a["cash"], a["start"], sorted((k, p["qty"]) for k, p in a["positions"].items()), len(a["trades"])) for a in harness.load()["accounts"]]


def hq(monkeypatch, d: dict):
    monkeypatch.setattr(ai, "ask_system", make_ai(None, {"view": "시험 본부", "moves": [], **d}))
    return run(evolve.hq_run("시험"))


def make_old():
    """14일 넘은 계좌로 (해체할 수 있는 나이)"""
    for a in harness.load()["accounts"]:
        a["createdAt"] = (datetime.now(market.KST) - timedelta(days=20)).isoformat(timespec="seconds")


def test_hq_only_advises_on_the_real_account_and_never_touches_it(monkeypatch):
    from app import orders

    block_real_orders(monkeypatch)
    before = snapshot()
    r = hq(monkeypatch, {
        "real": ["삼성전자 비중이 큽니다. 일부 줄이세요.", "현금을 늘리세요.", "c", "d", "e", "너무 많은 조언 6", "너무 많은 조언 7"],
        "orders": [{"side": "buy", "market": "kr", "code": "005930", "amountKrw": 5_000_000}],  # 본부가 이런 것을 답해도 읽지 않는다
        "buy": ["005930"],
        "place": {"code": "005930"},
    })
    assert not r["error"], r
    assert r["real"][:2] == ["삼성전자 비중이 큽니다. 일부 줄이세요.", "현금을 늘리세요."] and len(r["real"]) == 5, "조언은 5개까지"
    assert snapshot() == before, "조언뿐이다: 가상 계좌의 돈·종목·매매도 그대로"
    assert not orders.LOG.exists() and r["actions"] == []


def test_hq_advice_is_trimmed_to_300_characters(monkeypatch):
    r = hq(monkeypatch, {"real": ["가" * 500]})
    assert len(r["real"]) == 1 and len(r["real"][0]) == 300


def test_hq_never_moves_money_from_or_to_the_real_account(monkeypatch):
    block_real_orders(monkeypatch)
    a, b = harness.load()["accounts"][:2]
    before = snapshot()
    r = hq(monkeypatch, {"moves": [
        {"from": "real", "to": b["id"], "amountKrw": 5_000_000, "reason": "실계좌에서"},
        {"from": a["id"], "to": "real", "amountKrw": 5_000_000},
        {"from": "kis", "to": "kis"},
    ]})
    assert [x.split(" ")[0] for x in r["actions"]] == ["거절:"] * 3 and all("없는 계좌" in x for x in r["actions"])
    assert snapshot() == before


def test_hq_moves_at_most_half_of_an_account_at_once(monkeypatch):
    a, b = harness.load()["accounts"][:2]
    total0 = a["cash"] + b["cash"]
    r = hq(monkeypatch, {"moves": [{"from": a["id"], "to": b["id"], "amountKrw": 9_000_000, "reason": "몰아주기"}]})
    assert r["actions"][0].startswith("옮김:") and "5,000,000원" in r["actions"][0], r["actions"]
    assert a["cash"] == 5_000_000 and b["cash"] == 15_000_000 and a["cash"] + b["cash"] == total0, "돈은 사라지지 않는다"
    assert a["start"] == 5_000_000 and b["start"] == 15_000_000, "받은 쪽 시작 금액도 같이 늘려 수익률이 흐려지지 않게"
    # 같은 계좌에서 연달아 옮겨도 바닥나지 않는다 (매번 남은 것의 절반까지만, 한 번에 여섯 건까지)
    r = hq(monkeypatch, {"moves": [{"from": a["id"], "to": b["id"], "amountKrw": 10**9} for _ in range(8)]})
    assert len([x for x in r["actions"] if x.startswith("옮김")]) == 6, "한 번에 여섯 건까지"
    assert a["cash"] > 0 and a["cash"] + b["cash"] == total0


def test_transfer_refuses_bad_moves_and_only_moves_cash():
    a, b = harness.load()["accounts"][:2]
    assert evolve.transfer(a, a, 1_000_000, "시험").startswith("거절"), "같은 계좌끼리"
    assert evolve.transfer(a, b, -5, "시험").startswith("거절") and evolve.transfer(a, b, 0, "시험").startswith("거절")
    assert evolve.transfer(a, b, 9_999, "시험").startswith("거절"), "1만원 아래는 옮기지 않는다"
    hold(a, "kr", "005930", 100, 70000.0)  # 종목 700만원어치를 들고 있고
    a["cash"] = 1_000_000  # 현금은 100만원뿐이면
    r = evolve.transfer(a, b, 10**9, "시험")
    assert r.startswith("옮김") and "1,000,000원" in r and a["cash"] == 0, "현금만 옮길 수 있고, 가진 현금까지만"


def test_hq_keeps_at_least_two_accounts(monkeypatch):
    make_old()
    a = harness.load()["accounts"][0]
    r = hq(monkeypatch, {"retire": {"account": a["id"], "reason": "성적이 나쁨"}})
    assert "거절: 계좌는 최소 2개 남긴다" in r["actions"], r["actions"]
    assert len(harness.load()["accounts"]) == 2 and a in harness.load()["accounts"]


def test_hq_may_retire_an_account_only_while_two_remain(monkeypatch):
    make_old()
    a, b = harness.load()["accounts"][:2]
    ant_id = harness.team_of(a)[0]["id"]
    c = harness.create("셋째", [ant_id])
    c["createdAt"] = a["createdAt"]
    r = hq(monkeypatch, {"retire": {"account": c["id"], "reason": "성적이 나쁨"}})
    assert any(x.startswith("해체:") for x in r["actions"]), r["actions"]
    assert [x["id"] for x in harness.load()["accounts"]] == [a["id"], b["id"]], "셋이면 하나를 해체해도 둘이 남는다"
    # 둘뿐일 때는 새 팀을 만드는 경우에만 해체할 수 있다 (계좌 수는 2 아래로 내려가지 않는다)
    r = hq(monkeypatch, {"retire": {"account": a["id"], "reason": "교체"}, "spawn": {"name": "새 팀", "team": [ant_id], "fund": [{"from": b["id"], "amountKrw": 2_000_000}], "reason": "교체"}})
    assert len(harness.load()["accounts"]) >= 2, r["actions"]


def test_hq_does_not_retire_a_young_account(monkeypatch):
    a = harness.load()["accounts"][0]
    c = harness.create("새 계좌", [harness.team_of(a)[0]["id"]])
    r = hq(monkeypatch, {"retire": {"account": c["id"], "reason": "성적"}})
    assert any("일째라 해체하지 않음" in x for x in r["actions"]), r["actions"]
    assert c in harness.load()["accounts"]


def test_hq_never_makes_more_than_six_accounts(monkeypatch):
    a = harness.load()["accounts"][0]
    ant_id = harness.team_of(a)[0]["id"]
    for i in range(4):
        harness.create(f"시험 계좌 {i}", [ant_id])
    assert len(harness.load()["accounts"]) == 6
    with pytest.raises(ValueError, match="6개까지"):
        harness.create("일곱째", [ant_id])
    r = hq(monkeypatch, {"spawn": {"name": "일곱째 팀", "team": [ant_id], "fund": [{"from": a["id"], "amountKrw": 3_000_000}], "reason": "실험"}})
    assert "거절: 계좌는 6개까지" in r["actions"], r["actions"]
    assert len(harness.load()["accounts"]) == 6

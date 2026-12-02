"""실계좌 미국 봇 시험 (2026-12-03). 진짜 한투·텔레그램·AI 는 쓰지 않는다: 가짜 창구(FakeUSBroker), 가짜 시계, 가짜 AI.

- plan_buy: 한도표 항목마다 한 번씩 깨뜨려서 거절되는지, 정상일 때 크기가 가장 좁은 한도로 정해지는지
- 엔진: 손절·목표·시간·마감 전 청산, 하루 손실·누적 손실 정지, 경고선, 주문 연속 실패, 데이터 실패, 시세 못 받는 종목 정리
- 안전: 내 보유는 건드리지 않음, 지켜보기는 진짜 주문 길을 안 부름, 자동은 비밀번호와 시작 전 점검, 정지는 비밀번호 없이·재시작은 비밀번호
- 개미 쪽: 한도를 바꾸려는 말은 읽지 않음, 이 파일은 국내 봇·주문 모듈을 가져오지 않고 미국 주문 길은 창구 파일만 부른다 (AST)
"""

import ast
import asyncio
import inspect
import json
import pathlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import PASSWORD
from fastapi import HTTPException

from app import ai, autotrade_us, broker_us, harness, market, notify, orders, prices, usorders, views
from tools.fakes import FakeUSBroker, make_ai

KST = market.KST
NY = timezone(timedelta(hours=-5))  # 12월은 표준시
UNI = {"SOXL", "QQQ", "AAPL", "MSFT"}


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self):
        self.at(10, 30)

    def at(self, h, m, day=3):
        """뉴욕 시각으로 맞춘다 (2026-12-03 은 목요일, 평일 정규장)"""
        self.now = datetime(2026, 12, day, h, m, tzinfo=NY).astimezone(KST)

    def add(self, **kw):
        self.now += timedelta(**kw)


def block_real_orders(monkeypatch):
    """진짜 주문 길이 불리면 시험이 실패한다"""
    from app import kis

    async def boom(*a, **k):
        raise AssertionError("진짜 주문 길이 불렸다")

    for n in ("place", "cancel"):
        monkeypatch.setattr(usorders, n, boom)
        monkeypatch.setattr(orders, n, boom, raising=False)
    monkeypatch.setattr(kis.kis, "post", boom)


class Sent(list):
    def __init__(self):
        super().__init__()
        self.buttons: list = []
        self.cats: list = []


@pytest.fixture
def sent(monkeypatch):
    out = Sent()

    async def fake(text, buttons=None, silent=False, cat="bot_order"):
        out.append(text)
        out.buttons.append((text, buttons, silent))
        out.cats.append(cat)

    monkeypatch.setattr(autotrade_us, "notify", fake)
    return out


@pytest.fixture
def bot(monkeypatch, sent):
    clock = Clock()
    monkeypatch.setattr(autotrade_us, "_now", lambda: clock.now)
    monkeypatch.setattr(autotrade_us, "_ts", lambda: clock.now.timestamp())
    b = FakeUSBroker(cash=300.0, ts=lambda: clock.now.timestamp())
    monkeypatch.setattr(autotrade_us, "make_broker", lambda st: b)
    monkeypatch.setattr(autotrade_us, "universe_ok", lambda s: s in UNI)
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setitem(prices.fx, "usd", 1400.0)
    block_real_orders(monkeypatch)
    b.set_price("SOXL", 40.0, ask=40.04, bid=40.0, name="SOXL")
    b.set_price("QQQ", 60.0, ask=60.05, bid=60.0, name="QQQ")
    b.set_price("AAPL", 200.0, ask=200.1, bid=200.0, name="애플")
    st = autotrade_us.load()
    st["mode"] = "live"
    return SimpleNamespace(st=st, b=b, clock=clock, sent=sent)


def buy(bot, sym="SOXL", amount=60.0, stop=2.0, target=3.0, **extra):
    o = {"side": "buy", "market": "us", "code": sym, "amountUsd": amount, "stopPct": stop, "targetPct": target, "reason": "시험", **extra}
    return run(autotrade_us._exec(bot.st, bot.b, o, []))


def tick(bot, **k):
    return run(autotrade_us.tick(**k))


# ---------- 한도표 검사 (plan_buy) ----------
def X(**kw):
    q = {"price": 40.0, "ask": 40.04, "bid": 40.0, "at": 1000.0}
    x = {"since_open": 60, "to_close": 300, "halt": "", "orders": 0, "buys": 0, "held": set(), "foreign": set(), "blocked": set(), "cash": 300.0, "invested": 0.0, "soft": False, "q": q, "ts": 1010.0}
    x.update(kw)
    return x


@pytest.fixture
def uni(monkeypatch):
    monkeypatch.setattr(autotrade_us, "universe_ok", lambda s: s in UNI)


O = {"code": "SOXL", "amountUsd": 500.0, "stopPct": 1.5, "targetPct": 2.5}


def test_plan_buy_is_sized_by_the_narrowest_limit(uni):
    L = autotrade_us.DEFAULT_LIMITS
    plan, why = autotrade_us.plan_buy(O, L, X())
    assert not why and plan["price"] == round(40.04 * 1.0015, 2) and plan["binding"] == "종목당 한도"
    assert plan["qty"] == 1 and plan["amount"] <= L["maxPosUsd"], "종목당 $80 안에서 1주(2주는 $80.2 라 넘음)"
    assert plan["stopPct"] == 1.5 and plan["targetPct"] == 2.5
    p2, _ = autotrade_us.plan_buy({**O, "stopPct": 2.0}, {**L, "riskPerTradePct": 0.5, "maxPosUsd": 150.0}, X())  # 운용금 $200 × 0.5% ÷ 2% = $50
    assert p2["binding"] == "거래 하나 최대 손실" and p2["qty"] == 1
    p3, why3 = autotrade_us.plan_buy(O, L, X(cash=45.0))  # 남길 현금 $10 → 살 수 있는 $35 < 1주
    assert p3 is None and "살 수 있는 수량이 없음" in why3 and "남길 현금" in why3


def test_plan_buy_uses_the_remaining_capital(uni):
    L = autotrade_us.DEFAULT_LIMITS
    p, _ = autotrade_us.plan_buy(O, L, X(invested=170.0))  # 운용금 $200 중 $170 사용 → $30 < 1주($40.1)
    assert p is None
    p, _ = autotrade_us.plan_buy(O, L, X(invested=150.0))  # $50 남음 → 1주
    assert p["qty"] == 1 and p["binding"] == "운용금 남은 몫"


def test_plan_buy_stop_can_only_be_tighter_than_the_limit(uni):
    L = autotrade_us.DEFAULT_LIMITS
    assert autotrade_us.plan_buy({**O, "stopPct": 5.0}, L, X())[0]["stopPct"] == 2.0
    assert autotrade_us.plan_buy({**O, "stopPct": 1.0}, L, X())[0]["stopPct"] == 1.0
    assert autotrade_us.plan_buy({**O, "stopPct": 0.1}, L, X())[0]["stopPct"] == 0.5, "너무 좁은 손절은 0.5% 로"
    assert autotrade_us.plan_buy({**O, "targetPct": 50}, L, X())[0]["targetPct"] == 10.0
    assert autotrade_us.plan_buy({**O, "stopPct": 1.5, "targetPct": 1.0}, L, X())[0]["targetPct"] == 1.5, "목표가 손절보다 좁으면 손절폭까지"


@pytest.mark.parametrize(
    "mod,reason",
    [
        ({"halt": "하루 손실로 정지"}, "새 매수 중지 중"),
        ({"since_open": 5}, "신규 매수 시간이 아님"),
        ({"to_close": 30}, "신규 매수 시간이 아님"),
        ({"blocked": {"SOXL"}}, "리스크 관리자가 반대"),
        ({"foreign": {"SOXL"}}, "내가 이미 가진 종목"),
        ({"held": {"SOXL"}}, "이미 가진 종목"),
        ({"held": {"QQQ", "AAPL"}}, "동시에 2종목까지"),
        ({"buys": 3}, "오늘 매수 3번을 다 씀"),
        ({"orders": 9}, "주문 여유가 팔 몫까지 모자람"),
        ({"q": {"price": 40.0, "ask": 0, "bid": 40.0, "at": 1000.0}}, "호가·시세가 없음"),
        ({"q": {"price": 40.0, "ask": 40.04, "bid": 40.0, "at": 900.0}}, "시세가 낡음"),
        ({"q": {"price": 40.0, "ask": 41.0, "bid": 40.0, "at": 1000.0}}, "호가 차이가 큼"),
        ({"q": {"price": 38.0, "ask": 40.04, "bid": 40.0, "at": 1000.0}}, "현재가에서"),
    ],
)
def test_plan_buy_refuses_each_broken_rule(uni, mod, reason):
    plan, why = autotrade_us.plan_buy(O, autotrade_us.DEFAULT_LIMITS, X(**mod))
    assert plan is None and reason in why, why


def test_plan_buy_refuses_bad_orders(uni):
    L = autotrade_us.DEFAULT_LIMITS
    assert "투자 범위 밖" in autotrade_us.plan_buy({**O, "code": "ZZZZ"}, L, X())[1]
    assert "투자 범위 밖" in autotrade_us.plan_buy({**O, "code": "005930"}, L, X())[1], "국내 코드는 미국 봇이 안 산다"
    assert "주문 금액이 없음" in autotrade_us.plan_buy({**O, "amountUsd": 0}, L, X())[1]
    assert "숫자가 아님" in autotrade_us.plan_buy({**O, "amountUsd": "많이"}, L, X())[1]


def test_limit_sheet_is_validated():
    D = autotrade_us.DEFAULT_LIMITS
    assert autotrade_us.clean_limits({"capital": 500, "maxPosUsd": 100})["maxPosUsd"] == 100
    for bad, why in (({"capital": 5}, "사이여야"), ({"maxPosUsd": 999}, "운용금보다"), ({"dailyLossUsd": 100}, "누적 손실 한도보다"), ({"flatBeforeCloseMin": 60}, "마감 전 분"), ({"maxBuysDay": 10, "maxOrdersDay": 10}, "2배 이상"), ({"stopPct": "x"}, "숫자")):
        with pytest.raises(ValueError, match=why):
            autotrade_us.clean_limits(bad, D)
    with pytest.raises(ValueError):
        autotrade_us.clean_limits({"minCashUsd": 200}, D)


def test_default_limits_are_small_and_consistent():
    D = autotrade_us.DEFAULT_LIMITS
    assert autotrade_us.clean_limits({}, D) == D
    assert D["capital"] <= 200 and D["dailyLossUsd"] <= D["capital"] * 0.05 and D["ddUsd"] <= D["capital"] * 0.2


# ---------- 시계: 뉴욕 정규장 ----------
def test_clock_follows_new_york_not_seoul():
    c = Clock()
    c.at(9, 30)
    assert autotrade_us.clock(c.now)["since_open"] == 0 and autotrade_us.session_regular(c.now)
    assert c.now.hour == 23 and c.now.minute == 30, "겨울 정규장은 한국 시간 23:30 에 열린다"
    c.at(15, 40)
    assert autotrade_us.clock(c.now)["to_close"] == 20
    c.at(9, 29)
    assert not autotrade_us.session_regular(c.now)
    c.at(16, 0)
    assert not autotrade_us.session_regular(c.now)
    c.at(10, 0, day=5)  # 토요일
    assert not autotrade_us.session_regular(c.now)
    assert autotrade_us.trade_day(Clock().now) == "2026-12-03"


def test_early_close_day_flattens_by_one_oclock(monkeypatch):
    from app import holidays

    monkeypatch.setattr(holidays, "us_early_close", lambda d: d.day == 24)
    c = Clock()
    c.at(12, 40, day=24)
    k = autotrade_us.clock(c.now)
    assert k["close"] == 780 and k["to_close"] == 20


# ---------- 엔진 ----------
def test_stop_target_time_and_end_of_day_exits(bot):
    assert "접수" in buy(bot)
    assert bot.b.pos["SOXL"]["qty"] == 1
    bot.clock.add(minutes=1)
    tick(bot)  # 시세가 그대로면 아무것도 안 판다
    assert len(bot.b.calls) == 1
    bot.b.set_price("SOXL", 39.1, ask=39.15, bid=39.1)  # 진입 40.10 대비 -2.5% → 손절
    bot.clock.add(minutes=1)
    ev = tick(bot)
    assert any("매도 접수(stop)" in e for e in ev) and "SOXL" not in bot.b.pos
    assert bot.b.calls[-1][0] == "sell" and bot.b.calls[-1][3] == round(39.1 * (1 - 0.15 / 100), 2), "손절은 매수호가보다 조금 양보한 지정가 (미국은 시장가 없음)"


def test_target_sells_at_the_bid_without_giving_away_more(bot):
    buy(bot)
    bot.b.set_price("SOXL", 41.5, ask=41.55, bid=41.5)  # +3.5% 이상
    bot.clock.add(minutes=1)
    ev = tick(bot)
    assert any("(target)" in e for e in ev)
    assert bot.b.calls[-1][3] == 41.5, "목표 도달은 호가 그대로"


def test_end_of_day_flat_starts_20_minutes_before_the_close(bot):
    bot.clock.at(14, 0)  # 최대 보유 시간(3시간)에 걸리지 않게 오후에 산다
    buy(bot)
    bot.clock.at(15, 35)  # 마감 25분 전: 아직
    assert not [e for e in tick(bot) if "매도 접수" in e]
    bot.clock.at(15, 41)
    ev = tick(bot)
    assert any("(eod)" in e for e in ev) and "SOXL" not in bot.b.pos


def test_max_hold_time(bot):
    buy(bot)
    bot.clock.add(minutes=181)
    ev = tick(bot)
    assert any("(time)" in e for e in ev)


def test_nothing_runs_outside_the_regular_session(bot):
    buy(bot)
    bot.clock.at(16, 5)
    assert tick(bot) == [] and len([c for c in bot.b.calls if c[0] == "sell"]) == 0
    bot.clock.at(9, 20)
    assert tick(bot) == []
    assert "정규장 시간이 아님" in buy(bot, "QQQ")


def test_off_mode_does_nothing(bot):
    bot.st["mode"] = "off"
    buy(bot)
    assert tick(bot) == []
    assert "봇이 꺼져 있음" in buy(bot)


def test_day_loss_needs_two_confirmations_then_flattens_and_halts_for_the_day(bot):
    buy(bot, amount=80.0)
    tick(bot)  # 하루 시작 평가를 먼저 잡는다
    bot.b.cash -= 8.0  # 평가 -$8: 하루 한도($6)는 넘고 누적 한도($30)는 안 넘는다
    bot.clock.add(minutes=1)
    ev1 = tick(bot)
    assert any("확인 중 (1/2)" in e for e in ev1) and not bot.st["halt"], "한 바퀴만으로는 안 멈춘다 (잔고가 어긋나 보이는 것에 속지 않음)"
    bot.clock.add(seconds=30)
    ev2 = tick(bot)
    assert bot.st["halt"]["kind"] == "day" and bot.st["halt"]["flat"] and any("정지" in e for e in ev2)
    assert "SOXL" not in bot.b.pos, "전량 청산"
    # 다음 거래일에 풀린다
    bot.clock.at(10, 30, day=4)
    bot.b.cash, bot.b.pos = 300.0, {}
    tick(bot)
    assert bot.st["halt"] is None


def test_cumulative_drawdown_halts_until_the_password(bot):
    bot.st["peak"] = 400.0  # 고점이 높았다 (누적 한도 $30)
    bot.clock.add(minutes=1)
    tick(bot)
    tick(bot)
    assert bot.st["halt"]["kind"] == "bot" and "누적 한도" in bot.st["halt"]["why"]
    tick(bot)
    assert bot.st["halt"]["kind"] == "bot", "다음 거래일이 와도 비밀번호로만 풀린다"
    bot.clock.at(10, 30, day=4)
    tick(bot)
    assert bot.st["halt"] and bot.st["halt"]["kind"] == "bot"


def test_soft_line_halves_the_next_buy(bot):
    buy(bot, amount=80.0)
    tick(bot)  # 하루 시작 평가를 먼저 잡는다
    bot.b.cash -= 3.5  # 평가 -$3.5 → 하루 한도 $6 의 50% 넘음
    bot.clock.add(minutes=1)
    tick(bot)
    assert bot.st["day"]["soft"] is True and any("경고선" in s for s in bot.sent)
    assert bot.sent.cats[-1] in ("bot_halt", "bot_order", "bot_report")
    cheap = {"price": 10.0, "ask": 10.01, "bid": 10.0, "at": 1000.0}  # 1주가 싸야 절반이 눈에 보인다
    full, _ = autotrade_us.plan_buy(O, autotrade_us.DEFAULT_LIMITS, X(q=cheap))
    half, _ = autotrade_us.plan_buy(O, autotrade_us.DEFAULT_LIMITS, X(q=cheap, soft=True))
    assert full["qty"] == 7 and half["qty"] == 3 and half["amount"] <= 40.0, "경고선을 넘으면 크기가 절반"


def test_consecutive_order_failures_stop_the_bot_but_the_users_emergency_stop_does_not_count(bot):
    bot.b.fail["buy"] = "해외주식 주문이 안 됩니다"
    for _ in range(3):
        assert "거절: 증권사가 받지 않음" in buy(bot)
    assert bot.st["halt"]["kind"] == "bot" and "연속 실패 3번" in bot.st["halt"]["why"]
    bot.st["halt"], bot.st["fails"] = None, 0
    bot.b.fail["buy"] = "비상 정지 중이라 주문하지 않습니다"
    bot.b.fail_status = 423
    for _ in range(5):
        buy(bot)
    assert bot.st["halt"] is None and bot.st["fails"] == 0


def test_data_failures_stop_the_bot(bot):
    bot.b.snap_error = RuntimeError("잔고를 못 받음")
    for _ in range(4):
        tick(bot)
    assert bot.st["halt"]["kind"] == "bot" and "잔고·시세를 계속 못 받아" in bot.st["halt"]["why"]
    assert not bot.b.calls, "보이지 않는 채로 주문하지 않는다"


def test_a_holding_whose_quote_is_missing_is_closed_after_four_misses(bot):
    buy(bot)
    bot.b.quote_missing.add("SOXL")
    evs = []
    for _ in range(4):
        bot.clock.add(seconds=30)
        evs += tick(bot)
    assert any("(blind)" in e for e in evs) and "SOXL" not in bot.b.pos


def test_my_own_holdings_are_never_touched(bot):
    bot.b.give("AAPL", 3, 150.0, "애플")
    bot.b.set_price("AAPL", 100.0, ask=100.1, bid=100.0)  # 크게 하락
    bot.clock.add(minutes=1)
    tick(bot)
    tick(bot)
    assert not [c for c in bot.b.calls if c[1] == "AAPL"] and bot.b.pos["AAPL"]["qty"] == 3
    assert "내가 이미 가진 종목" in buy(bot, "AAPL", amount=60.0)
    assert "봇이 산 보유가 아님" in run(autotrade_us._exec(bot.st, bot.b, {"side": "sell", "code": "AAPL", "qty": "all", "reason": "x"}, []))


def test_unfilled_orders_are_canceled_by_the_bots_own_clock(bot):
    bot.b.instant = False
    buy(bot)
    assert bot.b.open and bot.st["orders"][-1]["ok"]
    bot.clock.add(minutes=2)
    tick(bot)
    assert not bot.b.canceled, "3분 전에는 안 거둔다"
    bot.clock.add(minutes=2)
    ev = tick(bot)
    assert bot.b.canceled and any("취소" in e for e in ev)


def test_a_sell_that_did_not_fill_is_cancelled_and_retried_with_more_give(bot):
    buy(bot)
    bot.b.instant = False
    bot.b.set_price("SOXL", 39.0, ask=39.05, bid=39.0)
    bot.clock.add(minutes=1)
    tick(bot)
    first = bot.b.calls[-1]
    assert first[0] == "sell" and first[3] == round(39.0 * (1 - 0.15 / 100), 2)
    bot.clock.add(seconds=60)
    tick(bot)  # 120초 전이라 다시 안 낸다
    assert len([c for c in bot.b.calls if c[0] == "sell"]) == 1
    bot.clock.add(seconds=90)
    tick(bot)
    sells = [c for c in bot.b.calls if c[0] == "sell"]
    assert len(sells) == 2 and sells[1][3] < first[3] and bot.b.canceled, "걸려 있던 매도를 거두고 더 양보해서 다시"


def test_a_closed_position_is_counted_with_an_estimated_pnl(bot):
    buy(bot)
    bot.b.set_price("SOXL", 41.5, ask=41.55, bid=41.5)
    bot.clock.add(minutes=1)
    tick(bot)
    bot.clock.add(minutes=1)
    tick(bot)  # 보유가 사라진 것을 보고 청산으로 센다
    assert bot.st["stats"]["n"] == 1 and bot.st["stats"]["win"] == 1 and bot.st["day"]["closed"] == 1 and bot.st["day"]["realized"] > 0
    assert any("청산 완료" in s for s in bot.sent)


# ---------- 안전: 모드·비밀번호·정지 ----------
def test_watch_mode_uses_the_shadow_ledger_and_never_the_real_order_path(monkeypatch, sent):
    monkeypatch.setattr(autotrade_us, "_now", lambda: Clock().now)
    monkeypatch.setattr(autotrade_us, "universe_ok", lambda s: s in UNI)
    block_real_orders(monkeypatch)
    st = autotrade_us.load()
    st["mode"] = "watch"
    b = autotrade_us.make_broker(st)
    assert isinstance(b, broker_us.ShadowUSBroker) and b.kind == "shadow"
    monkeypatch.setitem(views._us_px, "SOXL", {"price": 40.0})
    r = run(b.buy("SOXL", 2, 40.0, "SOXL"))
    assert r["ok"] and st["shadow"]["cash"] < 200.0 and st["shadow"]["pos"]["SOXL"]["qty"] == 2
    r2 = run(b.sell("SOXL", 2, "limit", 41.0))
    assert r2["ok"] and not st["shadow"]["pos"] and st["shadow"]["cash"] > 200.0 - 0.5
    assert run(b.sell("SOXL", 1, "limit", 41.0))["ok"] is False
    assert run(b.buy("AAPL", 5, 300.0))["ok"] is False, "가상 현금보다 비싸면 거절"


def test_going_live_needs_the_password_and_the_preflight(bot, monkeypatch):
    bot.st["mode"] = "off"
    with pytest.raises(HTTPException) as e:
        run(autotrade_us.set_mode("live", "틀린비밀번호"))
    assert e.value.status_code == 403 and bot.st["mode"] == "off"

    async def pf(st=None):
        return {"ok": False, "checks": [{"name": "시험", "ok": False, "detail": "x", "block": True}], "foreign": []}

    monkeypatch.setattr(autotrade_us, "preflight", pf)
    with pytest.raises(HTTPException) as e2:
        run(autotrade_us.set_mode("live", PASSWORD))
    assert e2.value.status_code == 409 and e2.value.detail["code"] == "PREFLIGHT" and bot.st["mode"] == "off"

    async def ok(st=None):
        return {"ok": True, "checks": [], "foreign": []}

    monkeypatch.setattr(autotrade_us, "preflight", ok)
    assert run(autotrade_us.set_mode("live", PASSWORD))["mode"] == "live"
    assert run(autotrade_us.set_mode("watch"))["mode"] == "watch", "지켜보기·끄기는 비밀번호 없이"
    assert run(autotrade_us.set_mode("off"))["mode"] == "off"
    with pytest.raises(HTTPException):
        run(autotrade_us.set_mode("아무거나"))


def test_leaving_live_with_holdings_asks_first(bot):
    buy(bot)
    bot.clock.add(minutes=1)
    tick(bot)
    with pytest.raises(HTTPException) as e:
        run(autotrade_us.set_mode("off"))
    assert e.value.status_code == 409 and e.value.detail["code"] == "HOLDING"
    assert run(autotrade_us.set_mode("off", force=True))["mode"] == "off"


def test_halt_needs_no_password_and_resume_does(bot):
    assert "멈췄습니다" in autotrade_us.halt_now()
    assert bot.st["halt"]["kind"] == "bot" and "이미 정지" in autotrade_us.halt_now()
    with pytest.raises(HTTPException):
        run(autotrade_us.resume("틀림"))
    assert bot.st["halt"]
    run(autotrade_us.resume(PASSWORD))
    assert bot.st["halt"] is None and bot.st["peak"] == 0.0
    bot.st["mode"] = "off"
    assert "꺼져 있습니다" in autotrade_us.halt_now()


def test_a_halted_bot_still_watches_stops_but_buys_nothing(bot):
    buy(bot)
    autotrade_us.halt_now()
    assert "새 매수 중지 중" in buy(bot, "QQQ")
    bot.b.set_price("SOXL", 39.0, ask=39.05, bid=39.0)
    bot.clock.add(minutes=1)
    ev = tick(bot)
    assert any("(stop)" in e for e in ev), "정지 중에도 손절은 돈다"


def test_limits_and_team_changes_need_the_password_when_live(bot):
    with pytest.raises(HTTPException) as e:
        autotrade_us.set_limits("틀림", {"capital": 300})
    assert e.value.status_code == 403
    ch = autotrade_us.set_limits(PASSWORD, {"capital": 300, "maxPosUsd": 100})
    assert ch["capital"] == [200.0, 300] and autotrade_us.limits(bot.st)["maxPosUsd"] == 100
    with pytest.raises(HTTPException) as e2:
        autotrade_us.set_limits(PASSWORD, {"capital": 5})
    assert e2.value.status_code == 400
    harness.load()
    with pytest.raises(HTTPException):
        autotrade_us.set_team("paper1", "틀림")  # 자동으로 도는 중에는 팀 바꾸기에 비밀번호
    assert autotrade_us.set_team("paper1", PASSWORD)
    bot.st["mode"] = "off"
    assert autotrade_us.set_team("paper2")
    with pytest.raises(HTTPException) as e3:
        autotrade_us.set_team("없는계좌")
    assert e3.value.status_code == 404


def test_the_us_bot_state_is_separate_from_the_domestic_bot(bot):
    from app import autotrade

    autotrade.load()["mode"] = "off"
    assert autotrade_us.load()["mode"] == "live" and autotrade.FILE != autotrade_us.FILE
    assert autotrade.load()["limits"] != autotrade_us.load()["limits"]


# ---------- 판단 (가짜 AI) ----------
def fake_decision(monkeypatch, orders_json, hq=None):
    systems: list[str] = []

    def extra(system, prompt):
        if "{\"view\"" in system and "최종 결정자" in system:
            return json.dumps({"view": "시험 판단", "orders": orders_json, "limits": {"capital": 99999}}, ensure_ascii=False)
        return None

    monkeypatch.setattr(ai, "ask_system", make_ai(systems, hq, extra=[extra]))
    return systems


def test_a_decision_places_the_order_through_the_checked_path_and_ignores_limit_changes(bot, monkeypatch):
    harness.load()
    autotrade_us.set_team("paper1", PASSWORD)  # 개미 한 마리 팀
    monkeypatch.setitem(views._us_px, "SOXL", {"price": 40.0, "prev": 39.0, "vol": 5_000_000, "name": "SOXL", "cap": 1, "excd": "NAS"})
    monkeypatch.setattr(views, "_us_px_at", [10**12])
    systems = fake_decision(monkeypatch, [{"side": "buy", "market": "us", "code": "SOXL", "amountUsd": 70, "stopPct": 1.5, "targetPct": 2.5, "reason": "추세"}])
    rec = run(autotrade_us._decision_task("시험"))
    assert rec and not rec["error"] and rec["results"][0].startswith("접수: SOXL 1주 매수"), rec
    assert bot.b.calls[0][0] == "buy" and bot.st["intent"]["SOXL"]["stopPct"] == 1.5
    assert autotrade_us.limits(bot.st)["capital"] == 200.0 and rec.get("limitsIgnored") is True, "개미가 한도를 바꾸려 해도 읽지 않는다"
    assert "미국 정규장" in systems[0] and "달러" in systems[0] or "$" in systems[0]
    assert bot.st["decisions"][-1]["view"] == "시험 판단"


def test_the_ai_gets_the_us_context_and_no_korean_market_data(bot, monkeypatch):
    harness.load()
    autotrade_us.set_team("paper1", PASSWORD)
    monkeypatch.setitem(views._us_px, "SOXL", {"price": 40.0, "prev": 39.0, "vol": 5_000_000, "name": "SOXL", "cap": 1, "excd": "NAS"})
    monkeypatch.setattr(views, "_us_px_at", [10**12])
    ctx = run(autotrade_us.build_context(bot.st, autotrade_us.limits(bot.st), bot.clock.now, 300.0, 300.0, {}, {}, 80.0, False))
    assert "뉴욕 10:30" in ctx and "마감까지 330분" in ctx and "SOXL" in ctx and "한도" not in ctx.split("[계좌]")[0]
    assert "코스피" not in ctx and "원" not in ctx.split("[후보")[0].replace("한국", "")


def test_decisions_are_not_made_when_blocked(bot, monkeypatch):
    now = bot.clock.now
    assert autotrade_us.decision_block(bot.st, now) == "결정 팀이 없음"
    harness.load()
    autotrade_us.set_team("paper1", PASSWORD)
    assert autotrade_us.decision_block(bot.st, now) == ""
    bot.clock.at(9, 35)
    assert autotrade_us.decision_block(bot.st, bot.clock.now) == "판단 시간이 아님", "개장 10분 동안은 안 한다"
    bot.clock.at(15, 30)
    assert autotrade_us.decision_block(bot.st, bot.clock.now) == "판단 시간이 아님", "마감 45분 전부터는 안 한다"
    bot.clock.at(11, 0)
    bot.st["lastDecide"] = bot.clock.now.timestamp() - 60
    assert autotrade_us.decision_block(bot.st, bot.clock.now) == "다음 판단을 기다리는 중"
    bot.st["lastDecide"] = 0
    monkeypatch.setattr(ai, "configured", lambda: False)
    assert "AI" in autotrade_us.decision_block(bot.st, bot.clock.now)
    monkeypatch.setattr(ai, "configured", lambda: True)
    autotrade_us.halt_now()
    assert "정지" in autotrade_us.decision_block(bot.st, bot.clock.now)


def test_the_bot_calls_are_tagged_so_they_pass_the_ai_limit_gate(bot, monkeypatch):
    harness.load()
    autotrade_us.set_team("paper1", PASSWORD)
    monkeypatch.setitem(views._us_px, "SOXL", {"price": 40.0, "prev": 39.0, "vol": 1, "name": "SOXL", "cap": 1, "excd": "NAS"})
    monkeypatch.setattr(views, "_us_px_at", [10**12])
    seen = []

    async def fake(system, prompt, max_tokens=1500):
        seen.append(ai.feature.get())
        return json.dumps({"view": "시험", "orders": []})

    monkeypatch.setattr(ai, "ask_system", fake)
    run(autotrade_us._decision_task("시험"))
    assert seen == [ai.BOT]


# ---------- 알림·텔레그램 ----------
def test_notifications_carry_the_stop_button_only_for_real_orders(bot):
    buy(bot)
    text, buttons, silent = bot.sent.buttons[-1]
    assert text.startswith("[미국 봇] 매수 접수") and buttons == [("미국 봇 정지", "u:halt")] and not silent
    assert "$" in text and bot.sent.cats[-1] == "bot_order"


def test_telegram_hooks_are_registered_and_the_button_halts(bot):
    from app import telegram

    assert "u:" in telegram.button_hooks and autotrade_us._text_hook in telegram.text_hooks
    assert "멈췄습니다" in telegram.button_hooks["u:"]("u:halt") and bot.st["halt"]
    assert telegram.button_hooks["u:"]("u:다른것") == "처리할 수 없는 단추입니다"
    assert not autotrade_us._text_hook("그냥 말")
    assert autotrade_us._is_cmd("/미정지") and autotrade_us._is_cmd("/미상태") and autotrade_us._is_cmd("/미청산") and not autotrade_us._is_cmd("/정지"), "국내 봇의 /정지 와 겹치지 않는다"


def test_the_daily_report_is_sent_once_after_the_close(bot):
    tick(bot)
    bot.clock.at(16, 5)
    run(autotrade_us._daily_report(bot.clock.now))
    assert not [s for s in bot.sent if "오늘 요약" in s], "마감 10분 뒤부터"
    bot.clock.at(16, 12)
    run(autotrade_us._daily_report(bot.clock.now))
    run(autotrade_us._daily_report(bot.clock.now))
    assert len([s for s in bot.sent if "오늘 요약" in s]) == 1
    bot.st["mode"] = "off"
    bot.clock.at(16, 12, day=4)
    run(autotrade_us._daily_report(bot.clock.now))
    assert len([s for s in bot.sent if "오늘 요약" in s]) == 1


def test_state_survives_a_restart(bot):
    buy(bot)
    bot.clock.add(minutes=1)
    tick(bot)
    autotrade_us.halt_now("시험")
    saved = json.loads(autotrade_us.FILE.read_text("utf-8"))
    autotrade_us.data.clear()
    again = autotrade_us.load()
    assert again["mode"] == "live" and again["pos"] == saved["pos"] and again["halt"]["why"] == "시험" and again["orders"][-1]["code"] == "SOXL"


# ---------- 점검 (시작 전) ----------
def test_preflight_checks_the_global_limits_in_won_and_the_account(bot, monkeypatch):
    harness.load()

    async def snap(self):
        return {"cash": 250.0, "cashTotal": 250.0, "positions": {}, "at": 0}

    monkeypatch.setattr(broker_us.RealUSBroker, "snapshot", snap)
    monkeypatch.setattr(autotrade_us.telegram, "configured", lambda: True)
    pf = run(autotrade_us.preflight(bot.st))
    names = {c["name"]: c for c in pf["checks"]}
    assert not names["결정 팀이 있음"]["ok"] and not pf["ok"]
    autotrade_us.set_team("paper2", PASSWORD)
    pf = run(autotrade_us.preflight(bot.st))
    assert pf["ok"], [c for c in pf["checks"] if not c["ok"]]
    # 전역 1회 주문 한도가 종목당 한도(원화)의 1.5배보다 작으면 못 올린다
    from app import settings

    settings._save({**settings.load(), "orderLimit": 100_000})
    pf = run(autotrade_us.preflight(bot.st))
    bad = [c["name"] for c in pf["checks"] if not c["ok"]]
    assert any("전역 1회 주문 한도" in n for n in bad)
    snap2 = {"cash": 100.0, "cashTotal": 100.0, "positions": {}, "at": 0}

    async def low(self):
        return snap2

    monkeypatch.setattr(broker_us.RealUSBroker, "snapshot", low)
    assert any("주문가능금액" in c["name"] for c in run(autotrade_us.preflight(bot.st))["checks"] if not c["ok"])


# ---------- 화면 (API) ----------
def test_api_needs_a_login_and_shows_the_state(bot, client, monkeypatch):
    from fastapi.testclient import TestClient

    from app import config, main

    anon = TestClient(main.app)
    for m, p in (("get", "/api/autotrade-us"), ("post", "/api/autotrade-us/halt"), ("post", "/api/autotrade-us/mode")):
        assert getattr(anon, m)(p, **({"json": {"mode": "off"}} if p.endswith("mode") else {})).status_code == 401, p
    v = client.get("/api/autotrade-us").json()
    assert v["mode"] == "live" and v["modeName"] == "자동" and v["session"]["code"] in ("regular", "closed", "pre", "after", "day") and v["limits"]["capital"] == 200.0
    assert {f["key"] for f in v["fields"]} == set(autotrade_us.DEFAULT_LIMITS)
    assert client.post("/api/autotrade-us/halt").json()["msg"]
    assert client.post("/api/autotrade-us/resume", json={"password": "틀림"}).status_code == 403
    assert client.post("/api/autotrade-us/resume", json={"password": PASSWORD}).status_code == 200
    harness.load()
    assert client.put("/api/autotrade-us/team", json={"source": "paper1", "password": PASSWORD}).json()["team"]
    assert client.put("/api/autotrade-us/limits", json={"password": PASSWORD, "limits": {"capital": 250}}).json()["changed"]["capital"] == [200.0, 250]
    assert client.put("/api/autotrade-us/limits", json={"password": "틀림", "limits": {"capital": 250}}).status_code == 403
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    bot.st["mode"] = "off"
    r = client.post("/api/autotrade-us/mode", json={"mode": "live", "password": "틀림"})
    assert r.status_code == 403 and bot.st["mode"] == "off"
    assert client.get("/api/status").json()["kis"]["usBot"]["mode"] == "off"


# ---------- 개미 쪽 파일은 미국 주문 코드를 못 부른다 ----------
def _imports(mod) -> set[str]:
    tree = ast.parse(inspect.getsource(mod))
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            names |= {a.name for a in n.names} | ({n.module} if n.module else set())
        elif isinstance(n, ast.Import):
            names |= {a.name for a in n.names}
    return names


def test_ai_side_modules_cannot_reach_the_us_order_path():
    from app import ai as ai_mod
    from app import ants, evolve, guard, routines

    banned = {"autotrade", "autotrade_us", "broker", "broker_us", "orders", "usorders", "rules"}
    for mod in (harness, ants, ai_mod, routines, evolve, guard):
        got = {n.split(".")[-1] for n in _imports(mod)}
        assert not (banned & got), f"{mod.__name__} 이 주문 쪽을 가져온다: {banned & got}"


def test_only_the_broker_file_and_the_screen_call_the_us_order_functions():
    root = pathlib.Path(inspect.getsourcefile(autotrade_us)).parent
    callers = []
    for p in root.glob("*.py"):
        src = p.read_text("utf-8")
        if "usorders.place(" in src or "usorders.cancel(" in src:
            callers.append(p.name)
    assert sorted(callers) == ["broker_us.py", "main.py"], callers


def _calls(mod):
    """모듈 안의 호출 (객체, 이름) 쌍과 그 호출이 들어 있는 함수 이름"""
    out = []
    tree = ast.parse(inspect.getsource(mod))
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for n in ast.walk(fn):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
                out.append((n.func.value.id, n.func.attr, fn.name))
    return out


def test_the_us_bot_goes_through_the_broker_not_the_order_modules():
    names = {n.split(".")[-1] for n in _imports(autotrade_us)}
    assert not ({"autotrade", "orders", "usorders", "rules", "broker"} & names), names
    got = {(o, a) for o, a, _ in _calls(autotrade_us)}
    assert ("usorders", "place") not in got and ("orders", "place") not in got and ("usorders", "cancel") not in got
    tree = ast.parse(inspect.getsource(autotrade_us))
    from_kis = [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "kis" and n.level == 1 for a in n.names]
    assert from_kis == ["URGENT"], "한투 쪽에서 가져오는 것은 우선순위 표시 하나뿐"


def test_the_domestic_bot_does_not_know_about_the_us_bot():
    from app import autotrade

    names = {n.split(".")[-1] for n in _imports(autotrade)}
    assert not ({"autotrade_us", "broker_us", "usorders"} & names), "국내 봇은 그대로: 미국 쪽을 가져오지 않는다"


def test_notify_policy_reaches_the_us_bot_too():
    sends = [fn for o, a, fn in _calls(autotrade_us) if o == "telegram" and a == "send"]
    assert set(sends) == {"_on_text"}, "텔레그램 직접 보내기는 사용자 명령에 대한 답(_on_text)뿐. 알림은 notify 정책을 거친다"
    assert [fn for o, a, fn in _calls(autotrade_us) if o == "pol" and a == "send"] == ["_send"]
    assert notify.BY_KEY["bot_halt"]["locked"], "정지·손실 경고는 끌 수 없다 (미국 봇도 같은 종류를 쓴다)"

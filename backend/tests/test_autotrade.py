"""실계좌 봇 시험 (2026-12-02). 진짜 한투·텔레그램·AI 는 쓰지 않는다: 가짜 창구(FakeBroker), 가짜 시계, 가짜 AI.

- plan_buy: 한도표 항목마다 한 번씩 깨뜨려서 거절되는지, 정상일 때 크기가 가장 좁은 한도로 정해지는지
- 엔진: 손절·목표·시간·마감 청산, 하루 손실·누적 손실 정지, 경고선, 연속 손실 쉼, 주문 연속 실패, 데이터 실패
- 안전: 내가 가진 보유는 건드리지 않음, 지켜보기는 진짜 주문 길을 안 부름, 자동은 비밀번호와 시작 전 점검, 정지는 비밀번호 없이·재시작은 비밀번호
- 개미 쪽: 한도를 바꾸려는 말은 읽지 않음, 지시문·자료에 뉴스가 없음, 개미 쪽 파일이 주문 코드를 못 부름 (AST)
"""

import ast
import asyncio
import inspect
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import PASSWORD
from fastapi import HTTPException

from app import ai, autotrade, harness, market, orders, telegram
from app import broker as brk
from tools.fakes import FakeBroker

KST = market.KST
UNI = {"069500", "102110", "005930", "003490"}


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 3, 10, 30, tzinfo=KST)  # 목요일, 평일 장중

    def at(self, h, m, day=3):
        self.now = datetime(2026, 12, day, h, m, tzinfo=KST)

    def add(self, **kw):
        self.now += timedelta(**kw)


def block_real_orders(monkeypatch):
    """진짜 주문 길이 불리면 시험이 실패한다"""
    from app import kis

    async def boom(*a, **k):
        raise AssertionError("진짜 주문 길이 불렸다")

    for n in ("place", "cancel", "cancel_all", "modify", "_rvsecncl"):
        monkeypatch.setattr(orders, n, boom)
    monkeypatch.setattr(kis.kis, "post", boom)


class Sent(list):
    """보낸 알림 글 목록. .buttons 에는 (글, 단추, 소리 없음) 도 같이 남는다"""

    def __init__(self):
        super().__init__()
        self.buttons: list = []
        self.cats: list = []  # 알림 종류 (텔레그램 알림 설정이 이것으로 거른다)


@pytest.fixture
def sent(monkeypatch):
    out = Sent()

    async def fake(text, buttons=None, silent=False, cat="bot_order"):
        out.append(text)
        out.buttons.append((text, buttons, silent))
        out.cats.append(cat)

    monkeypatch.setattr(autotrade, "notify", fake)
    return out


@pytest.fixture
def bot(monkeypatch, sent):
    clock = Clock()
    monkeypatch.setattr(autotrade, "_now", lambda: clock.now)
    monkeypatch.setattr(autotrade, "_ts", lambda: clock.now.timestamp())
    b = FakeBroker(cash=500_000, ts=lambda: clock.now.timestamp())
    monkeypatch.setattr(autotrade, "make_broker", lambda st: b)
    monkeypatch.setattr(autotrade, "universe_ok", lambda code: code in UNI)
    monkeypatch.setattr(ai, "configured", lambda: True)
    block_real_orders(monkeypatch)
    b.set_price("069500", 74000, ask=74100, bid=74000, name="KODEX 200")
    b.set_price("102110", 38000, ask=38050, bid=38000, name="TIGER 200")
    b.set_price("005930", 194200, ask=194300, bid=194200, name="삼성전자")
    st = autotrade.load()
    st["mode"] = "live"
    st["liveDays"] = ["d1", "d2", "d3", "d4", "d5"]  # 시작 사다리(처음 5일 50%)는 끝난 것으로: 사다리는 따로 시험한다
    return SimpleNamespace(st=st, b=b, clock=clock, sent=sent)


def buy(bot, code="069500", amount=150_000, stop=2.0, target=3.0, **extra):
    o = {"side": "buy", "market": "kr", "code": code, "amountKrw": amount, "stopPct": stop, "targetPct": target, "reason": "시험", **extra}
    return run(autotrade._exec(bot.st, bot.b, o, []))


def tick(bot, **k):
    return run(autotrade.tick(**k))


# ---------- 한도표 검사 (plan_buy) ----------
def X(**kw):
    q = {"price": 74000, "ask": 74100, "bid": 74000, "at": 1000.0, "upper": 96200, "lower": 51800}
    x = {"min": 10 * 60 + 30, "halt": "", "orders": 0, "buys": 0, "held": set(), "foreign": set(), "blocked": set(), "cash": 500_000, "invested": 0, "soft": False, "ramp": 1.0, "q": q, "ts": 1010.0}
    x.update(kw)
    return x


@pytest.fixture
def uni(monkeypatch):
    monkeypatch.setattr(autotrade, "universe_ok", lambda code: code in UNI)


O = {"code": "069500", "amountKrw": 1_000_000, "stopPct": 1.5, "targetPct": 2.5}


def test_plan_buy_is_sized_by_the_narrowest_limit(uni):
    L = autotrade.DEFAULT_LIMITS
    plan, why = autotrade.plan_buy(O, L, X())
    assert not why and plan["qty"] == 2 and plan["price"] == 74100 and plan["binding"] == "종목당 한도"
    assert plan["amount"] == 148_200 <= L["maxPosWon"], "종목당 150,000원을 넘지 않는다"
    assert plan["stopPct"] == 1.5 and plan["targetPct"] == 2.5
    # 거래 하나의 최대 손실(운용금의 0.3% = 1,500원, 손절 2%)이 더 좁으면 그것이 크기를 정한다 → 75,000원 → 1주
    p2, _ = autotrade.plan_buy({**O, "stopPct": 2.0}, {**L, "riskPerTradePct": 0.3}, X())
    assert p2["qty"] == 1 and p2["binding"] == "거래 하나 최대 손실"
    # 남길 현금이 가장 좁으면 (현금 100,000 − 남길 50,000 = 50,000원 < 1주) 살 수 없다고 이유를 밝힌다
    p3, why3 = autotrade.plan_buy(O, L, X(cash=100_000))
    assert p3 is None and "살 수 있는 수량이 없음" in why3 and "남길 현금" in why3
    p4, _ = autotrade.plan_buy(O, L, X(cash=190_000))  # 남는 140,000원 → 1주
    assert p4["qty"] == 1 and p4["binding"] == "남길 현금"


def test_plan_buy_stop_can_only_be_tighter_than_the_limit(uni):
    L = autotrade.DEFAULT_LIMITS  # 손절 한도 2.0%
    assert autotrade.plan_buy({**O, "stopPct": 5.0}, L, X())[0]["stopPct"] == 2.0, "개미가 더 넓게 정해도 한도로 자른다"
    assert autotrade.plan_buy({**O, "stopPct": 1.0}, L, X())[0]["stopPct"] == 1.0
    assert autotrade.plan_buy({**O, "stopPct": 0.1}, L, X())[0]["stopPct"] == 0.5, "너무 좁은 손절은 0.5% 로"
    p = autotrade.plan_buy({k: v for k, v in O.items() if k not in ("stopPct", "targetPct")}, L, X())[0]
    assert p["stopPct"] == 2.0 and p["targetPct"] == 3.0, "안 정하면 기본값"
    assert autotrade.plan_buy({**O, "stopPct": 2.0, "targetPct": 0.5}, L, X())[0]["targetPct"] == 2.0, "목표는 손절보다 작지 않다"


def test_plan_buy_ramp_and_soft_limit_halve_the_size(uni):
    L = autotrade.DEFAULT_LIMITS
    assert autotrade.plan_buy(O, L, X(ramp=0.5))[0]["qty"] == 1, "시작 사다리 50%: 75,000원 → 1주"
    p = autotrade.plan_buy({**O, "code": "102110"}, L, X(q={"price": 38000, "ask": 38050, "bid": 38000, "at": 1000.0, "upper": 49400, "lower": 26600}))[0]
    q = autotrade.plan_buy({**O, "code": "102110"}, L, X(soft=True, q={"price": 38000, "ask": 38050, "bid": 38000, "at": 1000.0, "upper": 49400, "lower": 26600}))[0]
    assert p["qty"] == 3 and q["qty"] == 1, "경고선을 넘으면 절반 (150,000 → 75,000원)"


REJECTS = [
    ("투자 범위 밖", {"code": "123456"}, {}),
    ("새 매수 중지", {}, {"halt": "연속 손실로 11:00 까지 쉼"}),
    ("신규 매수 시간이 아님", {}, {"min": 9 * 60}),  # 판단 시작(09:10) 전
    ("신규 매수 시간이 아님", {}, {"min": 14 * 60 + 50}),  # 신규 매수 마감(14:50)
    ("반대한 종목", {}, {"blocked": {"069500"}}),
    ("건드리지 않음", {}, {"foreign": {"069500"}}),
    ("이미 가진 종목", {}, {"held": {"069500"}}),
    ("3종목까지", {}, {"held": {"a", "b", "c"}}),
    ("매수 4번을 다 씀", {}, {"buys": 4}),
    ("주문 여유가 팔 몫까지 모자람", {}, {"orders": 10, "held": {"a"}}),
    ("호가·시세가 없음", {}, {"q": {"price": 74000, "ask": 0, "bid": 74000, "at": 1000.0}}),
    ("시세가 낡음", {}, {"ts": 1100.0}),
    ("상·하한가 범위 밖", {}, {"q": {"price": 74000, "ask": 74100, "bid": 74000, "at": 1000.0, "upper": 74000, "lower": 51800}}),
    ("호가 차이가 큼", {}, {"q": {"price": 74000, "ask": 74500, "bid": 74000, "at": 1000.0}}),
    ("현재가에서", {}, {"q": {"price": 73000, "ask": 74100, "bid": 74000, "at": 1000.0}}),
    ("주문 금액이 없음", {"amountKrw": 0}, {}),
    ("금액·손절·목표가 숫자가 아님", {"amountKrw": "많이"}, {}),
    ("살 수 있는 수량이 없음", {}, {"cash": 100_000}),
    ("살 수 있는 수량이 없음", {}, {"invested": 460_000}),
]


@pytest.mark.parametrize("word,over,x", REJECTS, ids=[f"{i}-{r[0]}" for i, r in enumerate(REJECTS)])
def test_plan_buy_rejects_each_broken_limit(uni, word, over, x):
    plan, why = autotrade.plan_buy({**O, **over}, autotrade.DEFAULT_LIMITS, X(**x))
    assert plan is None and word in why, (plan, why)


def test_plan_buy_respects_changed_limits(uni):
    L = {**autotrade.DEFAULT_LIMITS, "maxOpenPos": 1, "maxBuysDay": 1, "maxOrdersDay": 4}
    assert autotrade.plan_buy(O, L, X(held={"a"}))[1].startswith("동시에 1종목")
    assert "매수 1번" in autotrade.plan_buy(O, L, X(buys=1))[1]
    assert autotrade.plan_buy(O, L, X(orders=1))[0] is not None, "1+1+0+1=3 ≤ 4"
    assert "주문 여유" in autotrade.plan_buy(O, L, X(orders=3))[1], "3+1+0+1=5 > 4"


def test_clean_limits_checks_ranges_and_order():
    L = autotrade.DEFAULT_LIMITS
    assert autotrade.clean_limits({"maxPosWon": 100_000}, L)["maxPosWon"] == 100_000
    for bad in ({"capital": 1}, {"stopPct": 9}, {"startAt": "25:00"}, {"startAt": "아침"}, {"maxPosWon": "많이"}, {"flatFrom": "14:00"}):
        with pytest.raises(ValueError):
            autotrade.clean_limits(bad, L)
    with pytest.raises(ValueError, match="종목당"):
        autotrade.clean_limits({"capital": 100_000}, L)  # 종목당 150,000 > 운용금 100,000
    with pytest.raises(ValueError, match="누적"):
        autotrade.clean_limits({"dailyLossWon": 60_000}, L)
    with pytest.raises(ValueError, match="순서"):
        autotrade.clean_limits({"noBuyFrom": "15:00", "flatFrom": "14:40"}, L)  # 각각은 범위 안이지만 마감이 청산보다 늦다
    with pytest.raises(ValueError, match="2배"):
        autotrade.clean_limits({"maxBuysDay": 8}, L)  # 하루 주문 12 < 16
    out = autotrade.clean_limits({"startAt": "9:20"}, L)
    assert out["startAt"] == "09:20"


# ---------- 매수 · 청산 ----------
def test_buy_places_a_limit_order_at_the_ask_and_remembers_the_exits(bot):
    r = buy(bot)
    assert r.startswith("접수: KODEX 200 2주 매수 (지정가 74,100원, 손절 -2.0% · 목표 +3.0%)"), r
    assert bot.b.calls == [("buy", "069500", 2, 74100)]
    assert bot.st["day"]["orders"] == 1 and bot.st["day"]["buys"] == 1
    assert bot.st["intent"]["069500"]["stopPct"] == 2.0
    o = bot.st["orders"][-1]
    assert o["side"] == "buy" and o["kind"] == "limit" and o["by"] == "ai" and o["ok"] and o["stopPct"] == 2.0
    assert any("매수 접수" in s and "KODEX 200" in s for s in bot.sent)


def test_a_buy_is_refused_outside_regular_hours_or_when_off(bot):
    bot.clock.at(8, 30)
    assert "정규장" in buy(bot)
    bot.clock.at(10, 30)
    bot.st["mode"] = "off"
    assert "꺼져" in buy(bot)
    bot.st["mode"] = "live"
    bot.clock.at(10, 30, day=5)  # 토요일
    assert "정규장" in buy(bot)
    assert bot.b.calls == []


def test_stop_loss_sells_everything_at_the_line_with_a_market_order(bot):
    buy(bot)  # 2주, 평균 74,100
    tick(bot)  # 의도가 보유로 바뀜
    assert "069500" in bot.st["pos"] and bot.st["pos"]["069500"]["stopPct"] == 2.0
    bot.b.set_price("069500", 72700, ask=72800, bid=72700)  # -1.89%: 아직
    tick(bot)
    assert [c for c in bot.b.calls if c[0] == "sell"] == []
    bot.b.set_price("069500", 72618, ask=72700, bid=72600)  # 74,100 × 0.98 = 72,618: 정확히 -2.0%
    ev = tick(bot)
    sells = [c for c in bot.b.calls if c[0] == "sell"]
    assert sells == [("sell", "069500", 2, 72600, "market")], sells
    o = bot.st["orders"][-1]
    assert o["by"] == "stop" and o["kind"] == "market" and "손절 -2.0% 도달" in o["reason"]
    assert any("매도 접수(stop)" in e for e in ev)
    tick(bot)  # 다음 바퀴에서 팔린 것을 마무리: 손실 한 번
    assert "069500" not in bot.st["pos"] and bot.st["streak"]["n"] == 1 and bot.st["stats"]["n"] == 1 and bot.st["day"]["closed"] == 1


def test_target_sells_with_a_limit_order_at_the_bid(bot):
    buy(bot)
    tick(bot)
    bot.b.set_price("069500", 76400, ask=76500, bid=76300)  # +3.1%
    tick(bot)
    assert [c for c in bot.b.calls if c[0] == "sell"] == [("sell", "069500", 2, 76300, "limit")]
    assert bot.st["orders"][-1]["by"] == "target"
    tick(bot)
    assert bot.st["streak"]["n"] == 0 and bot.st["stats"]["win"] == 1, "이익 청산은 연속 손실을 끊는다"


def test_time_stop_and_end_of_day_flat(bot):
    buy(bot)
    tick(bot)
    bot.clock.at(13, 29)  # 179분
    tick(bot)
    assert not [c for c in bot.b.calls if c[0] == "sell"]
    bot.clock.at(13, 31)  # 181분 > 180
    tick(bot)
    assert bot.st["orders"][-1]["by"] == "time"
    # 마감 청산: 15:09 까지는 두고 15:10 부터 판다
    buy(bot, code="102110", amount=100_000)
    tick(bot)
    bot.clock.at(15, 9)
    tick(bot)
    assert not [c for c in bot.b.calls if c[0] == "sell" and c[1] == "102110"]
    bot.clock.at(15, 10)
    tick(bot)
    assert bot.st["orders"][-1]["by"] == "eod" and bot.st["orders"][-1]["code"] == "102110"


def test_a_sell_in_flight_is_not_sent_twice(bot):
    buy(bot)
    tick(bot)
    bot.b.instant = False
    bot.b.set_price("069500", 72000, ask=72100, bid=72000)
    tick(bot)
    tick(bot)
    assert len([c for c in bot.b.calls if c[0] == "sell"]) == 1, "방금 판 주문이 처리 중이면 또 내지 않는다"


def test_exits_run_even_when_the_bot_is_halted_and_ai_is_down(bot, monkeypatch):
    buy(bot)
    tick(bot)
    autotrade.halt_now("시험")
    monkeypatch.setattr(ai, "configured", lambda: False)
    bot.b.set_price("069500", 72000, ask=72100, bid=72000)
    tick(bot)
    assert [c for c in bot.b.calls if c[0] == "sell"], "정지 중에도 손절은 돈다"
    assert "새 매수 중지" in buy(bot, code="102110", amount=50_000), "정지 중에는 새 매수 없음"


# ---------- 위험 한도 ----------
def test_daily_loss_flattens_everything_and_halts_for_the_day(bot):
    buy(bot)
    tick(bot)
    bot.b.cash -= 11_000  # 다른 곳에서 11,000원을 잃은 것처럼 (보유 종목 시세는 그대로라 손절은 아님)
    ev = tick(bot)
    assert bot.st["halt"] is None and any("확인 중 (1/2)" in e for e in ev), "첫 바퀴는 확인만"
    ev = tick(bot)
    assert bot.st["halt"]["kind"] == "day" and bot.st["halt"]["flat"]
    assert bot.st["orders"][-1]["by"] == "kill" and not bot.b.pos, "전량 청산"
    assert any("정지" in e for e in ev) and any("오늘은 쉬고" in s for s in bot.sent)
    assert "새 매수 중지" in buy(bot, code="102110", amount=50_000)
    bot.b.cash += 11_000  # (다음 날 시작 평가를 현실적으로)
    bot.clock.at(10, 30, day=4)  # 다음 거래일
    tick(bot)
    assert bot.st["halt"] is None, "하루 정지는 다음 거래일에 풀린다"
    assert bot.st["day"]["day"] == "2026-12-04" and bot.st["day"]["orders"] == 0 and bot.st["hits"] == 0


def test_a_price_crash_is_stopped_out_at_once_and_the_account_halt_follows(bot):
    buy(bot)
    tick(bot)
    bot.b.set_price("069500", 68000, ask=68100, bid=68000)  # 2주 × 약 -6,000 = -12,000: 손절선도 하루 한도도 넘는다
    tick(bot)
    assert bot.st["orders"][-1]["by"] == "stop" and not bot.b.pos, "손절은 확인 없이 바로"
    assert bot.st["halt"] is None
    tick(bot)
    assert bot.st["halt"]["kind"] == "day", "계좌 한도는 두 바퀴째에 확정"


def test_one_glitchy_reading_does_not_kill_the_bot(bot):
    """잔고와 보유가 한 순간 어긋나 평가가 크게 줄어 보여도, 다음 바퀴에 돌아오면 정지하지 않는다"""
    buy(bot)
    tick(bot)
    real_cash = bot.b.cash
    bot.b.cash -= 150_000  # 현금만 줄고 보유는 아직 안 늘어난 것처럼 보이는 한 순간
    ev = tick(bot)
    assert bot.st["halt"] is None and bot.st["hits"] == 1 and any("확인 중" in e for e in ev)
    bot.b.cash = real_cash
    tick(bot)
    assert bot.st["halt"] is None and bot.st["hits"] == 0 and bot.b.pos, "돌아오면 아무 일 없음"


def test_drawdown_from_the_peak_halts_until_the_password_resumes(bot):
    tick(bot)  # 첫 바퀴: 기준 잡기
    bot.st["peak"] = bot.st["peak"] + 60_000  # 고점이 6만 원 위였다고 치면 누적 한도(5만) 초과
    tick(bot)
    assert bot.st["halt"] is None, "첫 바퀴는 확인만"
    tick(bot)
    assert bot.st["halt"]["kind"] == "bot"
    bot.clock.at(10, 30, day=4)
    tick(bot)
    assert bot.st["halt"] and bot.st["halt"]["kind"] == "bot", "누적 정지는 다음 날에도 안 풀린다"
    with pytest.raises(HTTPException) as e:
        run(autotrade.resume("틀린 비밀번호"))
    assert e.value.status_code == 403 and bot.st["halt"]
    run(autotrade.resume(PASSWORD))
    assert bot.st["halt"] is None and bot.st["peak"] == 0.0 and bot.st["day"]["start"] is None, "지금 평가가 새 기준"
    tick(bot)
    assert bot.st["halt"] is None and bot.st["peak"] > 0


def test_soft_limit_halves_the_next_buy(bot):
    tick(bot)
    bot.b.cash -= 5_500  # 평가 -5,500원: 하루 한도(10,000)의 50% 경고선(5,000)을 넘음
    tick(bot)
    assert bot.st["day"]["soft"] and any("경고선" in s for s in bot.sent)
    r = buy(bot, code="102110", amount=150_000)  # 38,050원 → 평소 3주, 경고선 뒤 1주 (75,000원)
    assert "1주 매수" in r, r


def test_three_losing_trades_in_a_row_make_the_bot_rest(bot):
    for i in range(3):
        buy(bot, code="069500", amount=100_000)
        bot.b.set_price("069500", 74000, ask=74100, bid=74000)
        tick(bot)
        bot.b.set_price("069500", 72000, ask=72100, bid=72000)
        tick(bot)  # 손절
        tick(bot)  # 마무리
        bot.b.set_price("069500", 74000, ask=74100, bid=74000)
    assert bot.st["streak"]["n"] == 3 and bot.st["streak"]["coolUntil"]
    assert any("연속 손실 3번" in s for s in bot.sent)
    assert "연속 손실로" in buy(bot, code="102110", amount=50_000)
    bot.clock.add(minutes=31)
    assert "연속 손실로" not in buy(bot, code="102110", amount=50_000), "30분 뒤에는 다시 살 수 있다"


def test_repeated_order_failures_halt_the_bot_but_an_emergency_stop_is_not_a_failure(bot):
    bot.b.fail["buy"] = "증권사 점검 중"
    for _ in range(2):
        assert "거절" in buy(bot)
    assert bot.st["fails"] == 2 and not bot.st["halt"]
    assert "거절" in buy(bot)
    assert bot.st["halt"]["kind"] == "bot" and "연속 실패 3번" in bot.st["halt"]["why"]
    bot.st["halt"], bot.st["fails"] = None, 0
    bot.b.fail["buy"], bot.b.fail_status = "비상 정지 중이라 주문하지 않습니다", 423
    for _ in range(5):
        buy(bot)
    assert bot.st["fails"] == 0 and not bot.st["halt"], "사용자가 건 비상 정지는 실패로 세지 않는다"


def test_no_data_means_no_orders_and_a_halt_after_four_misses(bot):
    buy(bot)
    tick(bot)
    bot.b.snap_error = RuntimeError("잔고 조회 실패")
    bot.b.set_price("069500", 60000, ask=60100, bid=60000)  # 크게 빠져도 보이지 않으니 아무것도 안 한다
    calls = len(bot.b.calls)
    for _ in range(3):
        tick(bot)
    assert bot.st["dataFails"] == 3 and not bot.st["halt"] and len(bot.b.calls) == calls
    tick(bot)
    assert bot.st["halt"]["kind"] == "bot" and "직접 확인" in bot.st["halt"]["why"]
    assert "거절: 시세·잔고를 못 받음" in buy(bot, code="102110")


def test_a_position_whose_price_cannot_be_seen_is_sold_after_two_minutes(bot):
    buy(bot)
    tick(bot)
    bot.b.quote_missing.add("069500")
    bot.b.set_price("069500", 74000, ask=74100, bid=74000)
    for _ in range(3):
        tick(bot)
    assert not [c for c in bot.b.calls if c[0] == "sell"]
    tick(bot)  # 4번째: 약 2분
    assert bot.st["orders"][-1]["by"] == "blind"


# ---------- 내가 직접 가진 것 · 안 체결된 주문 ----------
def test_my_own_holdings_are_never_touched(bot):
    bot.b.give("003490", 1, 24000, "대한항공")
    bot.b.set_price("003490", 23500, ask=23550, bid=23500, name="대한항공")
    bot.clock.at(15, 10)  # 마감 청산 시각
    ev = tick(bot)
    assert bot.b.calls == [] and "003490" in bot.b.pos, ev
    assert bot.st["last"]["foreign"] == [{"code": "003490", "name": "대한항공", "qty": 1}]
    bot.clock.at(10, 30)
    assert "건드리지 않음" in buy(bot, code="003490", amount=20_000)
    o = {"side": "sell", "market": "kr", "code": "003490", "qty": "all", "reason": "시험"}
    assert "봇이 산 보유가 아님" in run(autotrade._exec(bot.st, bot.b, o, []))
    assert bot.st["last"]["equity"] == 500_000, "평가에도 넣지 않는다 (현금만)"


def test_stale_bot_orders_are_cancelled_but_my_own_orders_are_not(bot):
    bot.b.instant = False
    buy(bot)
    bot.b.open.append({"no": "MINE1", "code": "005930", "name": "삼성전자", "side": "buy", "qty": 1, "left": 1, "price": 100000, "status": "미체결", "date": "2026-12-03", "time": "09:30:00"})
    bot.clock.add(minutes=9)
    tick(bot)
    assert bot.b.canceled == []
    bot.clock.add(minutes=2)  # 11분
    ev = tick(bot)
    assert bot.b.canceled == ["F1"], "봇이 낸 주문만 취소"
    assert any("취소" in e for e in ev) and [o["no"] for o in bot.b.open] == ["MINE1"]


# ---------- 지켜보기 (가짜 장부) ----------
def test_watch_mode_trades_on_a_paper_ledger_and_never_touches_the_real_order_path(bot, monkeypatch):
    fb = bot.b

    async def q(self, code):
        return {**fb.px[code], "at": bot.clock.now.timestamp()}

    monkeypatch.setattr(brk.RealBroker, "quote", q)  # (진짜 주문 길은 fixture 가 막아 두었다: 불리면 시험이 실패한다)
    bot.st["mode"] = "watch"
    bot.st["shadow"] = {"cash": 500_000, "pos": {}, "n": 0}
    sb = brk.ShadowBroker(bot.st["shadow"], autotrade.is_etf)
    monkeypatch.setattr(autotrade, "make_broker", lambda st: sb)
    o = {"side": "buy", "market": "kr", "code": "069500", "amountKrw": 150_000, "stopPct": 2.0, "targetPct": 3.0, "reason": "시험"}
    r = run(autotrade._exec(bot.st, sb, o, []))
    assert r.startswith("가상 접수: KODEX 200 2주"), r
    sh = bot.st["shadow"]
    assert sh["pos"]["069500"]["qty"] == 2 and sh["cash"] == pytest.approx(500_000 - 148_200 * (1 + brk.FEE))
    assert bot.st["orders"][-1]["shadow"] is True
    tick(bot)
    fb.set_price("069500", 76400, ask=76500, bid=76300)
    tick(bot)  # 목표 → 가상 매도
    assert "069500" not in sh["pos"], sh
    gain = 2 * 76300 - 2 * 76300 * brk.FEE - 148_200 * brk.FEE
    assert sh["cash"] == pytest.approx(500_000 - 148_200 + gain, abs=2), "ETF 는 매도세 0 (가정)"
    # 같은 가격의 주식은 매도세 0.2% 를 뗀다
    st2 = {"cash": 0.0, "pos": {"005930": {"qty": 1, "avg": 194_000.0, "name": "삼성전자"}}, "n": 0}
    run(brk.ShadowBroker(st2, lambda c: False).sell("005930", 1, "limit", 194_200))
    assert st2["cash"] == pytest.approx(194_200 - 194_200 * brk.FEE - 194_200 * brk.TAX)


# ---------- 켜기 · 끄기 · 정지 ----------
def _ready(bot, monkeypatch):
    harness.load()
    autotrade.set_team("paper1", PASSWORD)
    monkeypatch.setattr(telegram, "configured", lambda: True)

    async def snap(self):
        return await bot.b.snapshot()

    monkeypatch.setattr(brk.RealBroker, "snapshot", snap)


def test_going_live_needs_the_password_and_a_clean_preflight(bot, monkeypatch):
    bot.st["mode"] = "off"
    harness.load()
    monkeypatch.setattr(telegram, "configured", lambda: False)

    async def snap(self):
        return await bot.b.snapshot()

    monkeypatch.setattr(brk.RealBroker, "snapshot", snap)
    with pytest.raises(HTTPException) as e:
        run(autotrade.set_mode("live", "틀림"))
    assert e.value.status_code == 403 and bot.st["mode"] == "off"
    with pytest.raises(HTTPException) as e:
        run(autotrade.set_mode("live", PASSWORD))
    assert e.value.status_code == 409 and e.value.detail["code"] == "PREFLIGHT", "팀·텔레그램이 없으면 못 올린다"
    bad = [c["name"] for c in e.value.detail["checks"] if not c["ok"]]
    assert "결정 팀이 있음" in bad and "텔레그램이 연결돼 있음" in bad
    _ready(bot, monkeypatch)
    out = run(autotrade.set_mode("live", PASSWORD))
    assert out == {"mode": "live"} and bot.st["mode"] == "live" and bot.st["halt"] is None


def test_watch_and_off_need_no_password(bot, monkeypatch):
    run(autotrade.set_mode("watch"))
    assert bot.st["mode"] == "watch" and bot.st["shadow"]["cash"] == 500_000
    run(autotrade.set_mode("off"))
    assert bot.st["mode"] == "off"
    with pytest.raises(HTTPException) as e:
        run(autotrade.set_mode("nonsense"))
    assert e.value.status_code == 400


def test_preflight_checks_the_global_limits_leave_room_for_exits(bot, monkeypatch):
    _ready(bot, monkeypatch)
    pf = run(autotrade.preflight())
    assert pf["ok"], pf
    from app import settings

    d = settings.load()
    settings._save({**d, "orderLimit": 150_000})  # 종목당 한도와 같음: 오른 종목을 팔 때 막힌다
    pf = run(autotrade.preflight())
    assert not pf["ok"] and any(c["name"].startswith("전역 1회 주문 한도") and not c["ok"] for c in pf["checks"])
    settings._save({**d, "dailyMaxOrders": 12})
    assert not run(autotrade.preflight())["ok"]
    settings._save({**d, "allowMarket": False})
    assert not run(autotrade.preflight())["ok"]
    settings._save({**d, "emergency": True})
    assert not run(autotrade.preflight())["ok"]


def test_leaving_live_with_holdings_needs_force(bot):
    buy(bot)
    tick(bot)
    with pytest.raises(HTTPException) as e:
        run(autotrade.set_mode("off"))
    assert e.value.status_code == 409 and e.value.detail["code"] == "HOLDING"
    run(autotrade.set_mode("off", force=True))
    assert bot.st["mode"] == "off"


def test_halt_needs_no_password_but_resuming_does(bot):
    assert "멈췄습니다" in autotrade.halt_now()
    assert bot.st["halt"]["kind"] == "bot" and "이미 정지" in autotrade.halt_now()
    assert "새 매수 중지" in buy(bot)
    with pytest.raises(HTTPException):
        run(autotrade.resume(""))
    run(autotrade.resume(PASSWORD))
    assert bot.st["halt"] is None
    bot.st["mode"] = "off"
    assert "꺼져 있습니다" in autotrade.halt_now()


def test_flatten_sells_everything_now_and_only_in_session(bot):
    buy(bot)
    buy(bot, code="102110", amount=100_000)
    tick(bot)
    run(autotrade.flatten())
    assert not bot.b.pos and bot.st["orders"][-1]["by"] == "user"
    bot.clock.at(16, 0)
    with pytest.raises(HTTPException) as e:
        run(autotrade.flatten())
    assert e.value.status_code == 409


def test_telegram_commands_and_the_stop_button(bot, monkeypatch):
    assert autotrade._is_cmd("/정지") and autotrade._is_cmd("/stop") and autotrade._is_cmd("/상태") and not autotrade._is_cmd("삼성전자 어때?")
    assert autotrade._text_hook in telegram.text_hooks and telegram.button_hooks["a:"] is autotrade._button_hook
    assert "멈췄습니다" in autotrade._button_hook("a:halt") and bot.st["halt"]
    # telegram.handle_update 를 거쳐서: 내 대화방의 /정지 만 듣고, AI 에게는 안 보낸다
    from app import config, guard

    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "7")
    out, guard_texts = [], []

    async def fake_send(text, buttons=None, silent=False):
        out.append(text)

    async def fake_guard(text):
        guard_texts.append(text)

    monkeypatch.setattr(telegram, "send", fake_send)
    monkeypatch.setattr(guard, "on_text", fake_guard)
    bot.st["halt"] = None

    async def go(chat, user, text):
        await telegram.handle_update({"message": {"chat": {"id": chat}, "from": {"id": user}, "text": text}})
        await asyncio.sleep(0.01)

    run(go(7, 7, "/정지"))
    assert bot.st["halt"] and out and "멈췄습니다" in out[0] and guard_texts == []
    bot.st["halt"] = None
    run(go(99, 99, "/정지"))
    assert bot.st["halt"] is None, "남의 대화방은 무시"
    run(go(7, 7, "삼성전자 어때?"))
    assert guard_texts == ["삼성전자 어때?"], "명령이 아닌 말은 지금처럼 AI 에게"


# ---------- 개미에게 묻기 ----------
def _team(bot):
    harness.load()
    autotrade.set_team("paper1", PASSWORD)  # 자동 중에 팀을 바꾸려면 비밀번호


def fake_ai(reply, seen=None):
    async def ask(system, prompt, max_tokens=1500):
        if seen is not None:
            seen.append((system, prompt))
        return json.dumps(reply, ensure_ascii=False)

    return ask


def test_a_decision_places_the_order_through_the_checks_and_ignores_limit_changes(bot, monkeypatch):
    _team(bot)
    seen = []
    reply = {"view": "시험 판단", "orders": [
        {"side": "buy", "market": "kr", "code": "069500", "amountKrw": 900_000, "stopPct": 1.5, "targetPct": 2.5, "reason": "시험 근거"},
        {"side": "buy", "market": "us", "code": "AAPL", "amountKrw": 100_000, "reason": "미국은 안 됨"},
    ], "limits": {"maxPosPct": 100, "universe": "wide"}, "limitsWhy": "한도를 넓히고 싶다"}
    monkeypatch.setattr(ai, "ask_system", fake_ai(reply, seen))
    for c, v in (("069500", 74000), ("102110", 38000), ("005930", 194200)):
        monkeypatch.setitem(market.quotes, c, {"code": c, "name": c, "price": v, "prev": v - 500, "open": v - 100, "high": v + 200, "low": v - 300, "val": 5e10})
    rec = run(autotrade._decision_task("시험"))
    assert rec["error"] == "", rec
    assert rec["results"][0].startswith("접수: KODEX 200 2주 매수") and rec["results"][1] == "거절: 이번 판단의 시장이 아님"
    assert rec.get("limitsIgnored") is True and autotrade.limits(bot.st)["maxPosWon"] == 150_000, "개미가 한도를 바꾸려 해도 읽지 않는다"
    assert bot.b.calls == [("buy", "069500", 2, 74100)]
    assert bot.st["orders"][-1]["who"] == rec["managerId"] and bot.st["decisions"][-1]["view"] == "시험 판단"
    system, prompt = seen[0]
    assert "진짜 돈" in system and "가상 투자 계좌(진짜 돈이 아님)" not in system and "한도: 사용자가 정했다. 바꿀 수 없다" in system
    assert "한도를 스스로 정한다" not in system and "네가 스스로 정한다" not in system
    assert "[계좌] 운용금 500,000원" in prompt and "[후보" in prompt and "069500" in prompt
    assert "005930" not in prompt, "1주가 한 번 매수 상한(150,000원)보다 비싼 종목은 보여 주지 않는다"
    assert "뉴스" not in prompt, "외부 글이 개미를 거쳐 주문이 되는 길을 막는다"


def test_the_decision_prompt_lists_my_positions_with_their_stops(bot, monkeypatch):
    _team(bot)
    buy(bot)
    tick(bot)
    seen = []
    monkeypatch.setattr(ai, "ask_system", fake_ai({"view": "유지", "orders": []}, seen))
    monkeypatch.setitem(market.quotes, "102110", {"code": "102110", "name": "TIGER 200", "price": 38000, "prev": 38100, "open": 38000, "high": 38100, "low": 37900, "val": 1e10})
    run(autotrade._decision_task("시험"))
    prompt = seen[0][1]
    assert "- 069500 KODEX 200 2주 진입 74,100원" in prompt and "손절 -2.0% (72,618원)" in prompt and "목표 +3.0%" in prompt
    assert "[보유] 없음" not in prompt


def test_decision_timing_and_blocks(bot, monkeypatch):
    _team(bot)
    assert autotrade.decision_block(bot.st, bot.clock.now) == ""
    bot.st["lastDecide"] = bot.clock.now.timestamp() - 600
    assert "기다리는 중" in autotrade.decision_block(bot.st, bot.clock.now)
    bot.st["lastDecide"] = bot.clock.now.timestamp() - 15 * 60
    assert autotrade.decision_block(bot.st, bot.clock.now) == "", "15분 간격 (20초 여유)"
    bot.clock.at(9, 5)
    assert "판단 시간이 아님" in autotrade.decision_block(bot.st, bot.clock.now)
    bot.clock.at(14, 50)
    assert "판단 시간이 아님" in autotrade.decision_block(bot.st, bot.clock.now)
    bot.clock.at(10, 30)
    monkeypatch.setattr(ai, "configured", lambda: False)
    assert "AI" in autotrade.decision_block(bot.st, bot.clock.now)
    monkeypatch.setattr(ai, "configured", lambda: True)
    bot.st["team"] = []
    assert "팀" in autotrade.decision_block(bot.st, bot.clock.now)
    _team(bot)
    bot.st["mode"] = "off"
    assert autotrade.decision_block(bot.st, bot.clock.now) == "꺼짐"


def test_tick_starts_a_decision_only_when_it_is_time(bot, monkeypatch):
    _team(bot)
    seen = []
    monkeypatch.setattr(ai, "ask_system", fake_ai({"view": "유지", "orders": []}, seen))
    monkeypatch.setitem(market.quotes, "069500", {"code": "069500", "name": "KODEX 200", "price": 74000, "prev": 74000, "open": 74000, "high": 74100, "low": 73900, "val": 1e10})
    tick(bot, wait=True)
    assert len(seen) == 1 and bot.st["decisions"][-1]["view"] == "유지"
    tick(bot, wait=True)
    assert len(seen) == 1, "15분이 안 지났다"
    bot.clock.add(minutes=15)
    tick(bot, wait=True)
    assert len(seen) == 2


def test_the_ai_failing_does_not_stop_the_exits(bot, monkeypatch):
    _team(bot)
    buy(bot)

    async def boom(system, prompt, max_tokens=1500):
        raise RuntimeError("AI 장애")

    monkeypatch.setattr(ai, "ask_system", boom)
    tick(bot, wait=True)
    assert bot.st["decisions"][-1]["error"].startswith("RuntimeError"), "실패도 기록"
    bot.b.set_price("069500", 72000, ask=72100, bid=72000)
    tick(bot, wait=True)
    assert bot.st["orders"][-1]["by"] == "stop"


def test_the_harness_default_prompts_are_unchanged_for_virtual_accounts():
    a = harness.load()["accounts"][0]
    m = harness.team_of(a)[0]
    s = harness.solo_system(a, m)
    assert "가상 계좌(시작 1천만 원)" in s and "[한도: 네가 스스로 정한다]" in s
    t = harness.load()["accounts"][1]
    mem = harness.team_of(t)[0]
    head = harness._agent_system(t, mem, "kr")
    assert "가상 투자 계좌(진짜 돈이 아님)를 굴리는 팀의" in head and "목표는 시장 평균(코스피·S&P500)보다 더 버는 것이다." in head


# ---------- 개미 쪽 파일은 주문 코드를 못 부른다 ----------
def _imports(mod) -> set[str]:
    tree = ast.parse(inspect.getsource(mod))
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            names |= {a.name for a in n.names} | ({n.module} if n.module else set())
        elif isinstance(n, ast.Import):
            names |= {a.name for a in n.names}
    return names


def test_ai_side_modules_cannot_reach_the_order_path():
    from app import ai as ai_mod
    from app import ants, evolve, guard, routines

    banned = {"autotrade", "autotrade_us", "broker", "broker_us", "orders", "usorders", "rules"}
    for mod in (harness, ants, ai_mod, routines, evolve, guard):
        got = {n.split(".")[-1] for n in _imports(mod)}
        assert not (banned & got), f"{mod.__name__} 이 주문 쪽을 가져온다: {banned & got}"
    # harness 가 한투 모듈에서 가져오는 것은 오류 이름(KISError) 하나뿐
    tree = ast.parse(inspect.getsource(harness))
    from_kis = [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "kis" and n.level == 1 for a in n.names]
    assert from_kis == ["KISError"], from_kis
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    calls = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not ({"orders", "kis", "rules", "broker", "autotrade"} & used) and not ({"place", "post"} & calls), "harness 가 주문·한투 호출을 하지 않는다"


def test_only_the_broker_file_calls_the_order_functions():
    root = inspect.getsourcefile(autotrade).rsplit("autotrade.py", 1)[0]
    import pathlib

    callers = []
    for p in pathlib.Path(root).glob("*.py"):
        src = p.read_text("utf-8")
        if "orders.place(" in src or "orders.cancel(" in src:
            callers.append(p.name)
    assert sorted(callers) == ["broker.py", "broker_us.py", "main.py", "rules.py"], callers  # autotrade.py 는 broker 를 거친다 (broker_us.py 는 usorders.place 가 "orders.place(" 를 품고 있어서 걸린다)


def test_autotrade_goes_through_the_broker_not_the_order_module():
    names = {n.split(".")[-1] for n in _imports(autotrade)}
    assert "orders" not in names and "rules" not in names, names
    tree = ast.parse(inspect.getsource(autotrade))
    from_kis = [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "kis" and n.level == 1 for a in n.names]
    assert from_kis == ["URGENT"], "한투 쪽에서 가져오는 것은 우선순위 표시 하나뿐"
    src = inspect.getsource(autotrade)
    assert "orders.place" not in src and "orders.cancel" not in src


# ---------- 진짜 창구 (한투 호출은 가짜로 바꿔 끼움) ----------
def test_real_broker_reads_best_ask_and_bid_and_maps_order_refusals(monkeypatch):
    calls = []

    async def fetch_quote(code):
        return {"code": code, "name": "KODEX 200", "price": 74000, "prev": 73500, "open": 73600, "high": 74200, "low": 73400, "upper": 95550, "lower": 51450}

    async def fetch_book(code):  # asks 는 높은 가격부터, bids 는 높은 가격부터 (market.fetch_book 과 같은 순서)
        return {"asks": [{"p": 74300, "q": 5}, {"p": 74200, "q": 7}, {"p": 74100, "q": 9}], "bids": [{"p": 74000, "q": 11}, {"p": 73900, "q": 13}]}

    async def fetch_balance():
        return {"cash": 512_340, "holdings": [{"code": "003490", "name": "대한항공", "qty": 1, "sellable": 1, "avg": 24000, "price": 23500}]}

    async def fetch_buyable(code, price, mkt):
        return 480_000

    async def place(o, by="화면"):
        calls.append((o.code, o.side, o.kind, o.price, o.qty, by))
        if o.qty == 99:
            raise HTTPException(423, "비상 정지 중이라 주문하지 않습니다")
        return {"orderNo": "0001", "msg": "접수"}

    monkeypatch.setattr(market, "fetch_quote", fetch_quote)
    monkeypatch.setattr(market, "fetch_book", fetch_book)
    monkeypatch.setattr(market, "fetch_balance", fetch_balance)
    monkeypatch.setattr(market, "fetch_buyable", fetch_buyable)
    monkeypatch.setattr(orders, "place", place)
    b = brk.RealBroker()
    q = run(b.quote("069500"))
    assert q["ask"] == 74100 and q["bid"] == 74000 and q["askQty"] == 9 and q["bidQty"] == 11, "최우선 매도호가는 asks 의 마지막, 매수호가는 bids 의 처음"
    s = run(b.snapshot())
    assert s["cash"] == 480_000 and s["cashTotal"] == 512_340 and s["positions"]["003490"]["qty"] == 1
    assert run(b.buy("069500", 2, 74100)) == {"ok": True, "no": "0001", "msg": "접수", "status": 200}
    assert run(b.sell("069500", 2, "market", 74000))["ok"]
    assert calls == [("069500", "buy", "limit", 74100, 2, "봇"), ("069500", "sell", "market", 0, 2, "봇")], "주문자 표시는 '봇', 시장가는 가격 0"
    r = run(b.sell("069500", 99, "market", 74000))
    assert r["ok"] is False and r["status"] == 423 and "비상 정지" in r["msg"]
    r = run(b.buy("069500", 0, 74100))  # 수량 0 은 입력 검사에서 막힘
    assert r["ok"] is False and r["status"] == 0


# ---------- 화면용 · API ----------
def test_view_has_everything_the_screen_needs_and_no_secrets(bot):
    _team(bot)
    bot.st["liveDays"] = []
    v = run(autotrade.view())
    for k in ("mode", "limits", "fields", "halt", "day", "orders", "decisions", "team", "teams", "blockWhy", "global", "ramp", "session", "ai", "telegram"):
        assert k in v, k
    assert len(v["fields"]) == len(autotrade.DEFAULT_LIMITS) and {f["key"] for f in v["fields"]} == set(v["limits"])
    assert v["ramp"] == {"days": 0, "need": 5, "factor": 0.5} and v["effPos"] == 75_000
    assert [t["id"] for t in v["teams"]][:2] == ["paper1", "paper2"] and v["team"]
    blob = json.dumps(v, ensure_ascii=False)
    assert PASSWORD not in blob and "password" not in blob.lower()


def test_api_requires_login_and_the_password_for_limits_and_live(client, monkeypatch):
    from fastapi.testclient import TestClient

    from app import config, main

    monkeypatch.setattr(config, "kis_configured", lambda: True)
    anon = TestClient(main.app)
    for method, path in (("get", "/api/autotrade"), ("post", "/api/autotrade/halt"), ("post", "/api/autotrade/mode"), ("put", "/api/autotrade/limits")):
        assert getattr(anon, method)(path).status_code == 401, path
    assert client.get("/api/autotrade").json()["mode"] == "off"
    assert client.put("/api/autotrade/limits", json={"password": "틀림", "limits": {"maxPosWon": 100_000}}).status_code == 403
    r = client.put("/api/autotrade/limits", json={"password": PASSWORD, "limits": {"maxPosWon": 100_000}})
    assert r.status_code == 200 and r.json()["changed"] == {"maxPosWon": [150_000, 100_000]}
    assert client.put("/api/autotrade/limits", json={"password": PASSWORD, "limits": {"stopPct": 50}}).status_code == 400
    assert client.get("/api/autotrade").json()["limits"]["maxPosWon"] == 100_000
    assert client.post("/api/autotrade/mode", json={"mode": "live", "password": "틀림"}).status_code == 403
    assert client.post("/api/autotrade/mode", json={"mode": "watch"}).status_code == 200
    assert client.post("/api/autotrade/halt").json()["msg"]
    assert client.post("/api/autotrade/resume", json={"password": "틀림"}).status_code == 403
    assert client.post("/api/autotrade/resume", json={"password": PASSWORD}).status_code == 200
    assert client.put("/api/autotrade/team", json={"source": "없는계좌"}).status_code == 404
    harness.load()
    assert client.put("/api/autotrade/team", json={"source": "paper2"}).json()["team"], "팀을 가상 계좌에서 가져온다"
    assert client.get("/api/autotrade").json()["teamFrom"] == "paper2"


def test_state_survives_a_restart(bot):
    buy(bot)
    tick(bot)
    autotrade.halt_now("시험")
    saved = json.loads(autotrade.FILE.read_text("utf-8"))
    autotrade.data.clear()
    again = autotrade.load()
    assert again["mode"] == "live" and again["pos"] == saved["pos"] and again["halt"]["why"] == "시험" and again["orders"][-1]["code"] == "069500"


def test_the_daily_report_is_sent_once_after_the_close(bot):
    tick(bot)
    bot.clock.at(15, 30)
    run(autotrade._daily_report(bot.clock.now))
    assert not [s for s in bot.sent if "오늘 요약" in s], "15:35 전에는 안 보낸다"
    bot.clock.at(15, 40)
    run(autotrade._daily_report(bot.clock.now))
    run(autotrade._daily_report(bot.clock.now))
    assert len([s for s in bot.sent if "오늘 요약" in s]) == 1
    bot.st["mode"] = "off"
    bot.clock.at(15, 41, day=4)
    run(autotrade._daily_report(bot.clock.now))
    assert len([s for s in bot.sent if "오늘 요약" in s]) == 1, "꺼져 있으면 안 보낸다"


def test_the_daily_report_carries_the_ai_limit_line_when_known(bot):
    import time as _t

    from app import ai

    tick(bot)
    bot.clock.at(15, 40)
    run(autotrade._daily_report(bot.clock.now))
    first = next(s for s in bot.sent if "오늘 요약" in s)
    assert "AI 한도" not in first, "읽은 값이 없으면 줄을 붙이지 않는다"
    now = _t.time()
    ai.note_limit({"unifiedWindows": {"five_hour": {"utilization": 0.46, "resetsAt": now + 3 * 3600, "status": "allowed"}, "seven_day": {"utilization": 0.86, "resetsAt": now + 4 * 86400, "status": "allowed"}}}, now)
    bot.st["report"] = {}
    bot.clock.at(15, 41)
    run(autotrade._daily_report(bot.clock.now))
    second = [s for s in bot.sent if "오늘 요약" in s][-1]
    assert second.endswith("AI 한도 5시간 46% · 주간 86% ⚠")


# ---------- 덧붙임: 사다리 · 알림 단추 · 켜기 점검의 남의 보유 · 지금 판단 ----------
def test_the_ramp_counts_live_days_only_and_scales_the_buy(bot, monkeypatch):
    bot.st["liveDays"] = []
    assert autotrade.ramp_factor(bot.st, autotrade.limits(bot.st)) == 0.5
    assert "1주 매수" in buy(bot), "사다리 중에는 한 번 매수가 75,000원까지: 74,100원짜리 1주"
    tick(bot)
    assert bot.st["liveDays"] == ["2026-12-03"], "자동으로 돈 날만 센다"
    bot.st["liveDays"] = ["a", "b", "c", "d"]
    tick(bot)
    assert len(bot.st["liveDays"]) == 5 and autotrade.ramp_factor(bot.st, autotrade.limits(bot.st)) == 1.0, "5일째부터는 전액"
    bot.st["limits"]["rampDays"] = 0
    bot.st["liveDays"] = []
    assert autotrade.ramp_factor(bot.st, autotrade.limits(bot.st)) == 1.0, "0일이면 사다리를 쓰지 않는다"
    bot.st["mode"] = "watch"
    bot.st["liveDays"] = []
    bot.clock.at(10, 30, day=4)
    monkeypatch.setattr(autotrade, "make_broker", lambda st: bot.b)
    tick(bot)
    assert bot.st["liveDays"] == [], "지켜보기는 세지 않는다"


def test_real_orders_carry_the_stop_button_and_watch_orders_do_not(bot, monkeypatch):
    buy(bot)
    text, buttons, silent = bot.sent.buttons[-1]
    assert buttons == [("봇 정지", "a:halt")] and not silent and "매수 접수" in text
    # 지켜보기: 소리 없이, 단추 없이, [지켜보기] 표시
    async def q(self, code):
        return {**bot.b.px[code], "at": bot.clock.now.timestamp()}

    monkeypatch.setattr(brk.RealBroker, "quote", q)
    sb = brk.ShadowBroker({"cash": 500_000, "pos": {}, "n": 0}, autotrade.is_etf)
    o = {"side": "buy", "market": "kr", "code": "069500", "amountKrw": 100_000, "reason": "시험"}
    run(autotrade._exec(bot.st, sb, o, []))
    text, buttons, silent = bot.sent.buttons[-1]
    assert buttons is None and silent and text.startswith("[주문 멈춤] 매수 접수")


def test_preflight_shows_holdings_the_bot_will_leave_alone(bot, monkeypatch):
    _ready(bot, monkeypatch)
    bot.b.give("003490", 1, 24000, "대한항공")
    pf = run(autotrade.preflight())
    assert pf["foreign"] == [{"code": "003490", "name": "대한항공", "qty": 1}] and pf["ok"]


def test_decide_now_explains_why_it_will_not_run(bot, monkeypatch):
    def why(code_text):
        with pytest.raises(HTTPException) as e:
            run(autotrade.decide_now())
        assert e.value.status_code == 409 and code_text in str(e.value.detail), (code_text, e.value.detail)

    bot.st["mode"] = "off"
    why("꺼져")
    bot.st["mode"] = "live"
    bot.clock.at(8, 0)
    why("정규장")
    bot.clock.at(10, 30)
    why("팀")
    _team(bot)
    monkeypatch.setattr(ai, "configured", lambda: False)
    why("AI")
    monkeypatch.setattr(ai, "configured", lambda: True)
    autotrade.halt_now("시험")
    why("지금은 판단하지 않습니다")


def test_a_live_tick_with_a_broken_ledger_entry_does_not_crash_the_loop(bot):
    """상태 파일에 이상한 값이 있어도 반복이 죽지 않고 이유를 남긴다 (run_forever 가 잡는다)"""
    bot.st["pos"]["069500"] = {"stopPct": 2.0, "targetPct": 3.0, "since": "엉터리 시각"}
    bot.b.give("069500", 2, 74100, "KODEX 200")
    with pytest.raises(Exception):
        tick(bot)


def test_a_target_touched_exactly_is_not_missed_by_float_error(bot):
    """진입 10,000원 → 목표 +1.5% = 10,150원. 부동소수점으로는 1.4999999999999902% 라 반올림 없이 비교하면 놓친다"""
    assert (10150 / 10000 - 1) * 100 < 1.5, "이 값이 소수점 오차를 보이는 사례"
    bot.b.set_price("102110", 10000, ask=10000, bid=9990, name="시험 ETF")
    assert "4주 매수" in buy(bot, code="102110", amount=50_000, stop=1.0, target=1.5)  # 목표는 손절보다 작을 수 없어서 손절을 1% 로
    tick(bot)
    assert bot.st["pos"]["102110"]["avg"] == 10000
    bot.b.set_price("102110", 10150, ask=10160, bid=10150)
    tick(bot)
    assert bot.st["orders"][-1]["by"] == "target" and bot.st["orders"][-1]["code"] == "102110"


def test_a_pending_limit_sell_is_not_duplicated_but_a_stop_replaces_it(bot):
    buy(bot)
    tick(bot)
    bot.b.instant = False
    bot.b.set_price("069500", 76400, ask=76500, bid=76300)  # +3.1%: 목표 → 지정가 매도(체결 안 됨)
    tick(bot)
    assert len([c for c in bot.b.calls if c[0] == "sell"]) == 1 and bot.b.open[0]["side"] == "sell"
    bot.clock.add(minutes=3)  # 방금 판 주문 보호(2분)는 지났고, 안 체결된 주문 취소(10분)는 아직
    tick(bot)
    assert len([c for c in bot.b.calls if c[0] == "sell"]) == 1, "걸려 있는 지정가 매도가 있으면 또 내지 않는다"
    bot.b.set_price("069500", 72000, ask=72100, bid=72000)  # 급락: 손절은 급하다
    tick(bot)
    assert bot.b.canceled == ["F2"], "걸려 있던 지정가 매도를 먼저 거두고"
    assert bot.b.calls[-1] == ("sell", "069500", 2, 72000, "market"), "시장가로 판다"


def test_changing_the_team_while_live_needs_the_password(bot):
    harness.load()
    bot.st["mode"] = "off"
    autotrade.set_team("paper1")  # 꺼짐·지켜보기에서는 비밀번호 없이
    bot.st["mode"] = "watch"
    autotrade.set_team("paper1")
    assert bot.st["teamAt"] and bot.st["teamFrom"] == "paper1"
    bot.st["mode"] = "live"
    with pytest.raises(HTTPException) as e:
        autotrade.set_team("paper1")
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        autotrade.set_team("paper1", "틀린 비밀번호")
    assert autotrade.set_team("paper1", PASSWORD)

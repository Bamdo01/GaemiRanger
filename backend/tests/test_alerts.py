"""알림 (2026-12-02, LOOP '알림 시험 옮기기'): 급등락·거래량 급증, 오늘 손익 단계, 같은 알림 30분 쿨다운, 밤에는 소리 없이, 기록 다시 읽기.

텔레그램은 가짜로 바꿔 끼우고 시계는 직접 돌린다 (밖으로 나가는 통신·진짜 시각 없음).
"""

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import alerts, config, market, notify, telegram

KST = market.KST


@pytest.fixture
def env(monkeypatch):
    """평일(월요일) 장중 10:30, 시계 1_000_000초, 국내 장 열림, 텔레그램은 가짜 (보낸 글을 sent 에 모음)"""
    now = [datetime(2026, 11, 23, 10, 30, tzinfo=KST)]
    clock = [1_000_000.0]
    sent: list[tuple[str, bool]] = []

    async def fake_send(text, buttons=None, silent=False):
        sent.append((text, silent))
        return 1

    monkeypatch.setattr(alerts, "_now", lambda: now[0])
    monkeypatch.setattr(notify, "_now", lambda: now[0])  # 밤 무음은 notify 가 시계를 본다
    monkeypatch.setattr(alerts, "time", SimpleNamespace(time=lambda: clock[0]))
    monkeypatch.setattr(market, "market_open", lambda now=None: True)
    monkeypatch.setattr(market, "us_session", lambda now=None: {"code": "regular", "label": "정규장"})
    monkeypatch.setattr(telegram, "send", fake_send)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(alerts, "_take_ai", lambda: False)  # AI 요약은 따로 (여기서는 부르지 않는다)
    # 알림 쪽 시험은 모든 종류를 텔레그램으로 보내게 켠다 (기본은 중요한 것만이라 notify 시험이 따로 본다)
    notify.save({"cats": {c["key"]: True for c in notify.CATS}})
    alerts.recent.clear()
    alerts._hist.clear()
    alerts._cool.clear()
    alerts._day.update(date="", level=0)
    for k in alerts._seen:
        alerts._seen[k].clear()
    yield SimpleNamespace(now=now, clock=clock, sent=sent)
    alerts.recent.clear()
    alerts._hist.clear()
    alerts._cool.clear()
    alerts._day.update(date="", level=0)


def kr(price, vol, code="005930", name="삼성전자", at=None):
    return [{"code": code, "name": name, "asset": "kr", "price": price, "vol": vol, "at": at, "held": True}]


def feed(env, series, **kw):
    """시세를 1분 간격으로 넣고 마지막 결과를 돌려준다. 앞의 것들은 모아서 events 로"""
    s = alerts.settings()
    events, last = [], []
    for price, vol in series:
        last = alerts._check_moves([{**kr(price, vol, **kw)[0], "at": env.clock[0]}], s)
        events += last
        env.clock[0] += 60
    return events, last


QUIET = [(100000, 9_000_000), (100100, 9_100_000), (100200, 9_200_000), (100100, 9_300_000), (100000, 9_400_000), (100000, 9_500_000)]


# ---------- 급등락·거래량 ----------
def test_quiet_market_sends_nothing(env):
    events, _ = feed(env, QUIET)
    assert events == []


def test_drop_and_volume_surge_are_reported_once(env):
    feed(env, QUIET)
    s = alerts.settings()
    out = alerts._check_moves(kr(96500, 12_500_000, at=env.clock[0]), s)  # 5분 사이 -3.6%, 5분 거래량 340만주 (평소 5분 평균의 6.4배)
    assert [e["kind"] for e in out] == ["move", "volume"]
    assert "5분 사이 -3.6%" in out[0]["title"] and "96,500원" in out[0]["title"] and out[0]["detail"] == "보유 종목"
    assert "거래량 급증" in out[1]["title"] and "3,400,000주" in out[1]["title"] and "6.4배" in out[1]["title"]
    env.clock[0] += 60
    assert alerts._check_moves(kr(96000, 12_600_000, at=env.clock[0]), s) == [], "30분 안에는 같은 종목·같은 종류를 다시 알리지 않는다"


def test_cooldown_is_thirty_minutes_per_key(env):
    assert alerts._cool_ok("move:005930:False") is True
    assert alerts._cool_ok("move:005930:False") is False
    assert alerts._cool_ok("move:005930:True") is True, "오르는 쪽은 따로"
    assert alerts._cool_ok("vol:005930") is True
    env.clock[0] += alerts.COOLDOWN - 1
    assert alerts._cool_ok("move:005930:False") is False
    env.clock[0] += 2
    assert alerts._cool_ok("move:005930:False") is True, "30분이 지나면 다시"


def test_small_moves_below_the_threshold_are_ignored(env):
    events, _ = feed(env, [(100000, 9_000_000)] * 5 + [(102000, 9_100_000)])  # +2% (기준 3%)
    assert events == []


def test_a_rise_is_reported_too(env):
    feed(env, QUIET)
    out = alerts._check_moves(kr(104000, 9_600_000, at=env.clock[0]), alerts.settings())
    assert [e["kind"] for e in out] == ["move"] and "+3.9%" in out[0]["title"]


def test_stale_prices_are_not_looked_at(env):
    out = alerts._check_moves([{**kr(96500, 12_500_000)[0], "at": env.clock[0] - 181}], alerts.settings())
    assert out == []
    assert not alerts._hist, "오래된 값은 기록에도 넣지 않는다"


def test_korean_stocks_are_ignored_when_the_market_is_closed(env, monkeypatch):
    monkeypatch.setattr(market, "market_open", lambda now=None: False)
    events, _ = feed(env, QUIET + [(96500, 12_500_000)])
    assert events == []


def test_us_stocks_only_in_the_regular_session(env, monkeypatch):
    def us(price):
        return [{"code": "NVDA", "name": "엔비디아", "asset": "us", "price": price, "vol": 0, "at": env.clock[0], "held": False}]

    s = alerts.settings()
    for _ in range(6):
        alerts._check_moves(us(100.0), s)
        env.clock[0] += 60
    out = alerts._check_moves(us(96.5), s)
    assert [e["kind"] for e in out] == ["move"] and "$96.50" in out[0]["title"] and out[0]["detail"] == "규칙 종목"
    # 프리·애프터마켓에는 가격이 튀어서 알리지 않는다
    alerts._hist.clear()
    alerts._cool.clear()
    monkeypatch.setattr(market, "us_session", lambda now=None: {"code": "pre", "label": "프리마켓"})
    for _ in range(6):
        alerts._check_moves(us(100.0), s)
        env.clock[0] += 60
    assert alerts._check_moves(us(96.5), s) == []


def test_volume_surge_needs_twenty_minutes_after_open_and_real_money(env):
    # 장 시작 10분 뒤(09:10)에는 거래량 급증을 보지 않는다 (가격 급락은 본다)
    env.now[0] = datetime(2026, 11, 23, 9, 10, tzinfo=KST)
    feed(env, QUIET)
    out = alerts._check_moves(kr(96500, 12_500_000, at=env.clock[0]), alerts.settings())
    assert [e["kind"] for e in out] == ["move"]
    # 거래대금이 작은 종목(5분 2천만원)은 3배를 넘어도 알리지 않고, 큰 종목(2억)은 알린다
    env.now[0] = datetime(2026, 11, 23, 10, 30, tzinfo=KST)
    alerts._hist.clear()
    alerts._cool.clear()
    _, small = feed(env, [(1000, 100_000)] * 6 + [(1000, 120_000)], code="111111", name="작은종목")
    assert small == []
    alerts._hist.clear()
    _, big = feed(env, [(10000, 100_000)] * 6 + [(10000, 120_000)], code="222222", name="큰돈종목")
    assert [e["kind"] for e in big] == ["volume"]


# ---------- 오늘 손익 ----------
def port(price):
    return {"cash": 1_000_000, "holdings": [{"qty": 100, "price": price, "prev": 100_000}]}


def test_day_pnl_alerts_once_per_level_and_again_on_a_bigger_level(env):
    s = alerts.settings()
    assert alerts._check_day(port(99_000), s) == [], "-0.9% 는 기준(3%) 아래"
    out = alerts._check_day(port(96_000), s)  # 자산 1,100만원 중 -40만원 = -3.6%
    assert len(out) == 1 and out[0]["kind"] == "day" and "-3.64%" in out[0]["title"] and "-400,000원" in out[0]["title"]
    assert out[0]["detail"] == "총자산 10,600,000원"
    assert alerts._check_day(port(96_000), s) == [], "같은 단계는 다시 알리지 않는다"
    assert alerts._check_day(port(95_500), s) == [], "-4.1% 도 아직 같은 단계(-3%대)"
    out = alerts._check_day(port(92_000), s)  # -7.3%
    assert len(out) == 1 and "-7.27%" in out[0]["title"], "한 단계 더 내려가면 다시"


def test_day_pnl_alerts_when_the_direction_flips_and_resets_the_next_day(env):
    s = alerts.settings()
    alerts._check_day(port(92_000), s)
    out = alerts._check_day(port(104_000), s)
    assert len(out) == 1 and "+3.64%" in out[0]["title"], "방향이 바뀌면 단계가 작아도 알린다"
    env.now[0] += timedelta(days=1)
    out = alerts._check_day(port(104_000), s)
    assert len(out) == 1, "다음 날은 다시 처음부터"


def test_day_pnl_can_be_turned_off_and_ignores_manual_prices(env):
    assert alerts._check_day(port(80_000), {**alerts.settings(), "dayPct": 0}) == []
    assert alerts._check_day(None, alerts.settings()) == []
    p = {"cash": 1_000_000, "holdings": [{"qty": 100, "price": 50_000, "prev": 100_000, "manualPrice": True}]}
    assert alerts._check_day(p, alerts.settings()) == [], "손으로 적은 시세는 오늘 손익에서 뺀다"


# ---------- 내보내기: 텔레그램, 밤 조용히, 기록 ----------
def emit(*evs):
    asyncio.run(alerts.emit(list(evs)))


def test_emit_sends_to_telegram_and_keeps_a_record(env):
    emit(alerts._new("move", "시험 급락", "005930", "삼성전자"))
    assert len(env.sent) == 1
    text, silent = env.sent[0]
    assert text.splitlines()[1] == "• 급등락 | 시험 급락" and silent is False, "낮에는 소리가 난다"
    assert [e["title"] for e in alerts.recent] == ["시험 급락"]
    assert alerts.FILE.read_text("utf-8").count("시험 급락") == 1


def test_night_alerts_are_silent_but_still_sent(env):
    env.now[0] = datetime(2026, 11, 23, 23, 30, tzinfo=KST)
    emit(alerts._new("news", "밤 뉴스"))
    assert env.sent[0][0].splitlines()[1] == "• 뉴스 | 밤 뉴스" and env.sent[0][1] is True
    env.now[0] = datetime(2026, 11, 24, 6, 59, tzinfo=KST)
    emit(alerts._new("news", "새벽 뉴스"))
    assert env.sent[1][1] is True, "07시 전까지"
    env.now[0] = datetime(2026, 11, 24, 7, 0, tzinfo=KST)
    emit(alerts._new("news", "아침 뉴스"))
    assert env.sent[2][1] is False, "07시부터 소리"
    env.now[0] = datetime(2026, 11, 24, 22, 59, tzinfo=KST)
    emit(alerts._new("news", "저녁 뉴스"))
    assert env.sent[3][1] is False, "23시 전까지 소리"


def test_night_quiet_can_be_turned_off(env):
    notify.save({"quietNight": False})  # 밤 무음은 텔레그램 알림 설정(notify.py) 한 곳에서
    env.now[0] = datetime(2026, 11, 23, 23, 30, tzinfo=KST)
    emit(alerts._new("news", "밤 뉴스"))
    assert env.sent[0][1] is False


def test_telegram_off_keeps_the_record_only(env):
    notify.save({"on": False}, password="test-password-1234")
    emit(alerts._new("move", "기록만"))
    assert env.sent == [] and [e["title"] for e in alerts.recent] == ["기록만"]


def test_muted_events_stay_in_the_inbox_only(env):
    emit({**alerts._new("rule", "규칙 알림"), "mute": True})
    assert env.sent == [] and [e["title"] for e in alerts.recent] == ["규칙 알림"]


def test_one_message_for_several_events(env):
    emit(alerts._new("move", "하나"), alerts._new("volume", "둘"))
    assert len(env.sent) == 1 and env.sent[0][0].splitlines()[1:3] == ["• 급등락 | 하나", "• 거래량 | 둘"]


def test_for_ai_lists_recent_non_test_alerts(env):
    emit(alerts._new("move", "삼성전자 급락", detail="보유 종목"))
    emit(alerts._new("test", "시험 알림"))
    env.now[0] -= timedelta(days=2)
    emit(alerts._new("news", "이틀 전 뉴스"))
    env.now[0] += timedelta(days=2)
    lines = alerts.for_ai()
    assert lines == ["11-23 10:30 [급등락] 삼성전자 급락 (보유 종목)"], "시험 알림과 24시간 지난 것은 뺀다"
    assert len(alerts.for_ai(hours=72)) == 2


def test_record_is_read_back_from_the_file_with_ai_summaries(env):
    e = alerts._new("move", "삼성전자 급락")
    emit(e)
    alerts._append({"id": e["id"], "update": True, "ai": "AI 한마디"})  # 요약은 나중에 덧붙인 줄
    emit(alerts._new("news", "다른 알림"))
    alerts.recent.clear()
    alerts._load()
    assert [x["title"] for x in alerts.recent] == ["삼성전자 급락", "다른 알림"]
    assert alerts.recent[0]["ai"] == "AI 한마디" and alerts.recent[1]["ai"] == ""


def test_settings_defaults_and_ranges(env):
    assert alerts.settings() == alerts.DEFAULTS
    changed = alerts.save_settings(alerts.SettingsIn(**{**alerts.DEFAULTS, "movePct": 5.0}))
    assert changed == {"movePct": (3.0, 5.0)} and alerts.settings()["movePct"] == 5.0
    for bad in ({"movePct": 0.1}, {"movePct": 31}, {"moveMin": 0}, {"volX": 1.0}, {"dayPct": -1}, {"aiPerHour": 31}):
        with pytest.raises(HTTPException) as ei:
            alerts.save_settings(alerts.SettingsIn(**{**alerts.DEFAULTS, **bad}))
        assert ei.value.status_code == 400

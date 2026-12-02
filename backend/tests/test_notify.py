"""텔레그램 알림 정책 (2026-12-03 사용자: 뉴스는 그만, 정말 중요한 일만 텔레그램으로).

기본은 돈·보안·큰 변동·검증 통과만 간다. 뉴스·공시·거래량·가상 계좌 소식·작은 움직임은 앱 알림함에만 남는다.
텔레그램은 가짜 (보낸 글과 소리 여부를 sent 에 모은다). 시계도 가짜.
"""

import asyncio
import pathlib
import re
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import alerts, autotrade, config, market, notify, routines, telegram

KST = market.KST
PW = "test-password-1234"
APP = pathlib.Path(__file__).resolve().parents[1] / "app"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def env(monkeypatch):
    """평일 낮 10:30, 텔레그램 연결됨(가짜). sent = [(글, 소리 없음)]"""
    now = [datetime(2026, 12, 3, 10, 30, tzinfo=KST)]
    sent: list[tuple[str, bool]] = []

    async def fake_send(text, buttons=None, silent=False):
        sent.append((text, silent))
        return 7

    monkeypatch.setattr(notify, "_now", lambda: now[0])
    monkeypatch.setattr(alerts, "_now", lambda: now[0])
    monkeypatch.setattr(telegram, "send", fake_send)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(alerts, "_take_ai", lambda: False)
    alerts.recent.clear()
    yield SimpleNamespace(now=now, sent=sent)
    alerts.recent.clear()


def emit(*evs):
    run(alerts.emit(list(evs)))


# ---------- 기본값: 정말 중요한 것만 ----------
def test_defaults_send_only_what_matters():
    s = notify.settings()
    on = {k for k, v in s["cats"].items() if v}
    assert on == {"bot_halt", "bot_order", "bot_report", "rule_fired", "security", "move_big", "day_big", "team_ready", "ant_routine", "guard", "ai_limit"}
    for off in ("news", "disclosure", "volume", "move", "day", "paper", "hq", "bot_watch"):
        assert s["cats"][off] is False, f"{off} 는 기본으로 앱에만 남는다"
    assert s["on"] and s["moveTgPct"] == 8.0 and s["dayTgPct"] == 5.0


def test_every_category_has_a_group_a_label_and_a_sample():
    assert {c["group"] for c in notify.CATS} == set(notify.GROUPS)
    assert len({c["key"] for c in notify.CATS}) == len(notify.CATS)
    for c in notify.CATS:
        assert c["label"] and c["desc"] and c["sample"], c["key"]
    assert {c["key"] for c in notify.CATS if c["locked"]} == {"bot_halt", "rule_fired", "security"}, "돈과 보안만 잠금"


def test_every_category_used_in_the_code_exists():
    """코드에서 쓰는 종류 이름(pol.send("…"), cat="…")이 모두 목록에 있다 (오타로 알림이 새는 것을 막는다)"""
    used: set[str] = set()
    for f in APP.glob("*.py"):
        src = f.read_text("utf-8")
        used |= set(re.findall(r'pol\.(?:send|tell|allowed)\(\s*"([a-z_]+)"', src))
        used |= set(re.findall(r'\bcat="([a-z_]+)"', src))
    used -= {"bot_order"}  # autotrade.notify 의 기본값 (아래 시험이 따로 본다)
    assert used and used <= set(notify.BY_KEY), used - set(notify.BY_KEY)
    assert "bot_order" in notify.BY_KEY


# ---------- 보낼지 정하기 ----------
def test_allowed_follows_the_switches(env):
    assert notify.allowed("security") == (True, "")
    ok, why = notify.allowed("news")
    assert not ok and "앱에만" in why
    notify.save({"cats": {"news": True}})
    assert notify.allowed("news") == (True, "")
    notify.save({"on": False}, password=PW)
    ok, why = notify.allowed("security")
    assert not ok and "전체가 꺼져" in why, "전체를 끄면 잠금 종류도 안 간다"


def test_not_connected_means_nothing_is_sent(env, monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    ok, why = notify.allowed("security")
    assert not ok and "연결" in why


def test_locked_categories_cannot_be_turned_off_one_by_one(env):
    for k in ("bot_halt", "rule_fired", "security"):
        with pytest.raises(HTTPException) as e:
            notify.save({"cats": {k: False}})
        assert e.value.status_code == 400 and "끌 수 없습니다" in e.value.detail
        assert notify.allowed(k)[0]
    with pytest.raises(HTTPException) as e:
        notify.save({"cats": {"없는종류": True}})
    assert e.value.status_code == 400


def test_a_locked_category_stays_on_even_if_the_file_says_off(env):
    notify.FILE.write_text('{"cats": {"security": false, "bot_halt": false}}', "utf-8")
    assert notify.settings()["cats"]["security"] is True and notify.settings()["cats"]["bot_halt"] is True


def test_turning_everything_off_needs_the_password_but_turning_on_does_not(env):
    with pytest.raises(HTTPException) as e:
        notify.save({"on": False})
    assert e.value.status_code == 403 and notify.settings()["on"]
    with pytest.raises(HTTPException) as e:
        notify.save({"on": False}, password="틀림")
    assert e.value.status_code == 403
    assert notify.save({"on": False}, password=PW) == {"on": (True, False)}
    assert notify.save({"on": True}) == {"on": (False, True)}


def test_thresholds_have_a_range(env):
    assert notify.save({"moveTgPct": 10}) == {"moveTgPct": (8.0, 10.0)}
    for bad in (0.5, 51, "많이"):
        with pytest.raises(HTTPException):
            notify.save({"dayTgPct": bad})


# ---------- 알림 사건 ----------
def ev(kind, val=None, title="사건"):
    e = alerts._new(kind, title, val=val)
    return e


def test_news_disclosure_volume_stay_in_the_app(env):
    emit(ev("news", title="삼성전자: 뉴스"), ev("disclosure", title="공시"), ev("volume", title="거래량"))
    assert env.sent == []
    assert [e["title"] for e in alerts.recent] == ["삼성전자: 뉴스", "공시", "거래량"], "앱 알림함에는 그대로 남는다"
    held = [r for r in notify.recent if not r["sent"]]
    assert {r["cat"] for r in held} == {"news", "disclosure", "volume"} and all("앱에만" in r["why"] for r in held)


def test_small_moves_stay_in_the_app_but_big_ones_go(env):
    emit(ev("move", -3.6, "작은 급락"))
    assert env.sent == []
    emit(ev("move", -9.2, "큰 급락"))
    assert len(env.sent) == 1 and "큰 급락" in env.sent[0][0]
    emit(ev("move", 8.0, "딱 기준"))
    assert len(env.sent) == 2, "기준과 같으면 간다"
    assert [(r["cat"], r["sent"]) for r in notify.recent] == [("move", False), ("move_big", True), ("move_big", True)]


def test_turning_on_all_moves_sends_the_small_ones_too(env):
    notify.save({"cats": {"move": True}})
    emit(ev("move", -3.6, "작은 급락"))
    assert len(env.sent) == 1


def test_big_moves_can_be_turned_off(env):
    notify.save({"cats": {"move_big": False}})
    emit(ev("move", -12.0, "아주 큰 급락"))
    assert env.sent == [] and notify.recent[-1]["why"]


def test_the_big_move_threshold_is_adjustable(env):
    notify.save({"moveTgPct": 3.0})
    emit(ev("move", -3.6, "이제는 큰 것"))
    assert len(env.sent) == 1


def test_day_pnl_goes_only_when_big(env):
    emit(ev("day", 3.1, "오늘 +3.1%"))
    assert env.sent == []
    emit(ev("day", -6.4, "오늘 -6.4%"))
    assert len(env.sent) == 1 and "-6.4%" in env.sent[0][0]


def test_a_fired_rule_always_goes_even_at_night_and_with_sound(env):
    env.now[0] = datetime(2026, 12, 3, 23, 40, tzinfo=KST)
    emit(ev("rule", title="규칙 발동"))
    assert len(env.sent) == 1
    # 밤 무음은 알림 묶음 전체에 걸린다 (alerts._quiet). 규칙은 장중에만 발동해서 밤에 오는 일이 없다


def test_mixed_batch_sends_one_message_with_only_the_allowed_events(env):
    emit(ev("news", title="뉴스 제목"), ev("move", -10, "큰 급락"), ev("volume", title="거래량 제목"))
    assert len(env.sent) == 1
    text = env.sent[0][0]
    assert "큰 급락" in text and "뉴스 제목" not in text and "거래량 제목" not in text
    assert sorted(r["cat"] for r in notify.recent) == ["move_big", "news", "volume"]


def test_the_test_alert_goes_unless_everything_is_off(env):
    run(alerts.test())
    assert len(env.sent) == 1
    notify.save({"on": False}, password=PW)
    run(alerts.test())
    assert len(env.sent) == 1, "전체를 끄면 시험도 안 간다"


# ---------- 직접 보내기 (봇·가상 계좌·본부 …) ----------
def test_send_skips_a_category_that_is_off_and_records_it(env):
    assert run(notify.send("paper", "[가상 하네스] 마감 보고")) == 0
    assert env.sent == []
    assert notify.recent[-1]["cat"] == "paper" and notify.recent[-1]["sent"] is False
    notify.save({"cats": {"paper": True}})
    assert run(notify.send("paper", "[가상 하네스] 마감 보고")) == 7
    assert len(env.sent) == 1 and notify.recent[-1]["sent"] is True


def test_quiet_night_silences_normal_categories_but_not_money_and_security(env):
    env.now[0] = datetime(2026, 12, 3, 23, 30, tzinfo=KST)
    run(notify.send("bot_order", "[봇] 매수 접수"))
    run(notify.send("bot_halt", "[봇] 정지"))
    run(notify.send("security", "[개미레인저] 로그인 실패"))
    assert [s for _, s in env.sent] == [True, False, False]
    notify.save({"quietNight": False})
    run(notify.send("bot_order", "[봇] 매수 접수"))
    assert env.sent[-1][1] is False


def test_a_failed_send_is_recorded_and_raised_like_telegram_send(env, monkeypatch):
    async def boom(text, buttons=None, silent=False):
        raise RuntimeError("텔레그램 오류 400")

    monkeypatch.setattr(telegram, "send", boom)
    with pytest.raises(RuntimeError):
        run(notify.send("security", "x"))
    assert notify.recent[-1]["sent"] is False and "텔레그램 오류" in notify.recent[-1]["why"]
    run(notify.tell("security", "x"))  # tell 은 삼킨다
    assert "텔레그램 오류" in telegram.last_error


def test_the_log_is_written_to_a_file_and_read_back(env):
    run(notify.send("security", "첫 번째"))
    run(notify.send("news", "두 번째"))
    notify.recent.clear()
    notify._loaded["log"] = False
    v = notify.view()
    assert [r["text"] for r in v["log"]] == ["두 번째", "첫 번째"], "최근 것이 위"
    assert v["todaySent"] == 1 and v["todayHeld"] == 1


def test_the_view_lists_every_category_with_today_counts(env):
    run(notify.send("security", "a"))
    run(notify.send("news", "b"))
    v = notify.view()
    assert [g["name"] for g in v["groups"]] == notify.GROUPS
    cats = {c["key"]: c for g in v["groups"] for c in g["cats"]}
    assert set(cats) == set(notify.BY_KEY)
    assert cats["security"]["today"] == {"sent": 1, "held": 0} and cats["news"]["today"] == {"sent": 0, "held": 1}
    assert cats["move_big"]["threshold"] == "moveTgPct" and cats["day_big"]["threshold"] == "dayTgPct"
    assert v["configured"] and v["on"]


# ---------- 다른 모듈이 종류를 올바로 붙이는지 ----------
def test_the_bot_tells_telegram_with_the_right_category(env, monkeypatch):
    autotrade.load()
    monkeypatch.setattr(telegram, "configured", lambda: True)

    async def go(cat_args):
        await autotrade.notify("[봇] 시험", **cat_args)
        await asyncio.sleep(0.01)

    run(go({}))
    assert notify.recent[-1]["cat"] == "bot_order" and notify.recent[-1]["sent"]
    run(go({"cat": "bot_halt"}))
    assert notify.recent[-1]["cat"] == "bot_halt"
    autotrade.load()["mode"] = "watch"
    run(go({"cat": "bot_halt"}))
    assert notify.recent[-1]["cat"] == "bot_watch" and notify.recent[-1]["sent"] is False, "지켜보기 중 소식은 앱에만"
    autotrade.load()["mode"] = "live"
    notify.save({"cats": {"bot_order": False}})
    run(go({}))
    assert notify.recent[-1]["cat"] == "bot_order" and notify.recent[-1]["sent"] is False
    run(go({"cat": "bot_halt"}))
    assert notify.recent[-1]["sent"] is True, "정지·손실 경고는 주문 알림을 꺼도 온다"


def test_a_routine_result_is_not_sent_when_the_category_is_off(env, monkeypatch):
    monkeypatch.setattr(routines, "_now", lambda: datetime(2026, 12, 3, 10, 30, tzinfo=KST))
    ant = {"name": "버핏 개미"}
    r = {"name": "아침 점검"}
    assert "텔레그램으로도 보냄" in run(routines._telegram(ant, r, "글")) and len(env.sent) == 1
    notify.save({"cats": {"ant_routine": False}})
    why = run(routines._telegram(ant, r, "글"))
    assert "앱에만" in why and len(env.sent) == 1


def test_the_api_returns_the_policy_and_saves_changes(client, env):
    v = client.get("/api/notify").json()
    assert v["on"] and any(c["key"] == "news" and not c["on"] for g in v["groups"] for c in g["cats"])
    r = client.put("/api/notify", json={"cats": {"news": True}})
    assert r.status_code == 200 and notify.settings()["cats"]["news"] is True
    r = client.put("/api/notify", json={"cats": {"security": False}})
    assert r.status_code == 400
    r = client.put("/api/notify", json={"on": False})
    assert r.status_code == 403 and notify.settings()["on"]
    r = client.put("/api/notify", json={"on": False, "password": PW})
    assert r.status_code == 200 and not notify.settings()["on"]


def test_the_api_needs_a_login():
    from fastapi.testclient import TestClient

    from app import main

    c = TestClient(main.app)
    assert c.get("/api/notify").status_code == 401
    assert c.put("/api/notify", json={"on": False}).status_code == 401


def test_only_replies_and_the_policy_itself_call_telegram_directly():
    """텔레그램을 바로 부르는 곳은 정해진 곳뿐이다: 정책(notify), 알림(이미 종류를 거른 뒤), 사용자가 보낸 말에 대한 답(지킴이·봇 명령), 연결 시험.
    다른 곳이 바로 부르면 이 시험이 실패한다 (뉴스 같은 것이 정책을 건너뛰고 새는 것을 막는다)"""
    allowed_files = {"notify.py", "alerts.py", "guard.py", "autotrade.py", "autotrade_us.py", "telegram_setup.py", "telegram.py"}
    direct = {}
    for f in APP.glob("*.py"):
        n = len(re.findall(r"telegram\.(?:send|notify)\(", f.read_text("utf-8")))
        if n:
            direct[f.name] = n
    assert set(direct) <= allowed_files, f"정책을 건너뛰고 텔레그램을 바로 부르는 곳이 있음: {set(direct) - allowed_files}"
    # autotrade 의 바로 부르기는 /정지 /청산 /상태 답 세 줄뿐이다
    assert direct["autotrade.py"] == 3
    assert direct["autotrade_us.py"] == 3  # 미국 봇도 /미정지 /미청산 /미상태 답 세 줄뿐
    # alerts 는 notify.for_event 로 거른 뒤에만 보낸다
    assert "pol.for_event(e)" in (APP / "alerts.py").read_text("utf-8")

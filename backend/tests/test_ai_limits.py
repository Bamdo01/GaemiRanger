"""Claude 5시간·주간 사용 한도 읽기 (2026-12-03).

claude -p 는 답마다 rate_limit_event 를 내보낸다. 이 시험은 실제로 본 모양 그대로(비율 0.46 등)를 넣어서
- 두 창의 사용률·초기화·지금 속도 예상을 읽고
- 80%·95%·막힘을 넘을 때 창마다 한 번씩만 알리고
- 거의 찼을 때 실계좌 봇만 남기고 AI 를 쉬고
- 스트림에서 이벤트를 읽어 알림까지 이어지는지
를 확인한다. 진짜 claude·텔레그램은 부르지 않는다.
"""

import asyncio
import json
import time

import pytest
from fastapi import HTTPException

from app import ai, config, notify
from app.ai import ask_system as real_ask_system  # conftest 가 시험마다 가짜로 바꾸기 전의 진짜 함수

NOW = 1_800_000_000.0  # 고정 시각 (초)
R5 = NOW + 3 * 3600  # 5시간 창은 3시간 뒤 초기화 → 2시간 지남 (40%)
R7 = NOW + 4 * 86400  # 주간 창은 4일 뒤 초기화 → 3일 지남 (약 43%)


def event(u5=0.46, u7=0.58, s5="allowed", s7="allowed", r5=R5, r7=R7, typ="five_hour"):
    """실제로 본 rate_limit_info 모양"""
    return {
        "status": s5, "resetsAt": r5, "rateLimitType": typ, "overageStatus": "rejected", "overageDisabledReason": "org_level_disabled", "isUsingOverage": False,
        "unifiedWindows": {"five_hour": {"utilization": u5, "resetsAt": r5, "status": s5}, "seven_day": {"utilization": u7, "resetsAt": r7, "status": s7}},
    }


def rows(now=NOW):
    return {r["key"]: r for r in ai.limits_view(now)["windows"]}


# ---------- 읽기 ----------
def test_reads_both_windows_with_percent_reset_and_pace():
    assert ai.note_limit(event(), NOW) == []
    r = rows()
    assert r["five_hour"]["pct"] == 46.0 and r["seven_day"]["pct"] == 58.0
    assert r["five_hour"]["leftSec"] == 3 * 3600 and r["seven_day"]["leftSec"] == 4 * 86400
    assert r["five_hour"]["pace"] == 115, "40% 지난 시점에 46% 면 이 속도로 가면 115%"
    assert r["seven_day"]["pace"] == round(58 / (3 / 7))
    assert r["five_hour"]["level"] == 0 and not ai.limits_view(NOW)["paused"]


def test_reads_the_older_top_level_shape_and_percent_numbers():
    ai.note_limit({"rateLimitType": "seven_day", "status": "allowed_warning", "resetsAt": R7, "utilization": 90}, NOW)
    r = rows()["seven_day"]
    assert r["pct"] == 90.0 and r["level"] == 1, "퍼센트로 와도 읽고, 경고 상태는 주의"
    assert "five_hour" not in rows()


def test_an_event_without_a_number_keeps_the_last_number_of_the_same_window():
    ai.note_limit(event(), NOW)
    ai.note_limit({"rateLimitType": "five_hour", "status": "allowed", "resetsAt": R5}, NOW + 60)
    assert rows(NOW + 60)["five_hour"]["pct"] == 46.0


def test_a_window_that_has_reset_is_unknown_not_stale_numbers():
    ai.note_limit(event(u5=0.99, s5="allowed_warning"), NOW)
    assert ai.pressure(NOW) == 2
    later = R5 + 10  # 5시간 창은 이미 초기화됐다: 옛 99% 를 그대로 믿지 않는다. 주간 58% 만 남는다
    assert rows(later)["five_hour"]["pct"] is None and rows(later)["five_hour"]["resetsAt"] == "" and rows(later)["five_hour"]["pace"] is None
    assert ai.pressure(later) == 0


def test_garbage_events_do_not_break_anything():
    for bad in ({}, {"unifiedWindows": "x"}, {"unifiedWindows": {"five_hour": "x"}}, {"unifiedWindows": {"five_hour": {"utilization": "많이", "resetsAt": "언젠가"}}}, {"rateLimitType": "other"}):
        ai.note_limit(bad, NOW)
    assert ai.pressure(NOW) == 0


def test_the_last_values_survive_a_restart():
    ai.note_limit(event(), NOW)
    ai._lim.update(loaded=False, windows={}, alerted={}, at=0.0)
    assert rows()["five_hour"]["pct"] == 46.0 and ai.LIMITS_FILE.exists()


# ---------- 알림: 창마다 단계마다 한 번 ----------
def test_alerts_come_once_per_window_per_step_and_rearm_for_a_new_window():
    assert ai.note_limit(event(u5=0.5), NOW) == []
    a = ai.note_limit(event(u5=0.82), NOW + 60)
    assert [lv for lv, _ in a] == [1] and "5시간 한도 82% 를 넘었습니다" in a[0][1]
    assert ai.note_limit(event(u5=0.84), NOW + 120) == [], "같은 단계는 다시 안 알린다"
    b = ai.note_limit(event(u5=0.96), NOW + 180)
    assert [lv for lv, _ in b] == [2] and "개미 회의·대화·루틴은 쉽니다" in b[0][1]
    assert ai.note_limit(event(u5=0.97), NOW + 240) == []
    c = ai.note_limit(event(u5=1.0, s5="rejected"), NOW + 300)
    assert [lv for lv, _ in c] == [3] and "막혔습니다" in c[0][1]
    # 새 창(5시간 뒤): 낮은 값은 조용히, 다시 80% 를 넘으면 또 알린다
    n5 = R5 + 5 * 3600
    assert ai.note_limit(event(u5=0.1, r5=n5), R5 + 100) == []
    again = ai.note_limit(event(u5=0.85, r5=n5), R5 + 200)
    assert [lv for lv, _ in again] == [1]


def test_the_alert_text_has_the_analysis():
    ai._stat_add("회의", NOW - 3600)
    ai._stat_add("회의", NOW - 1800)
    ai._stat_add(ai.BOT, NOW - 600)
    out = ai.note_limit(event(u5=0.82), NOW)
    text = out[0][1]
    assert "AI 한도 (이 구독을 쓰는 모든 작업의 합)" in text
    assert "5시간 82% · 3시간 뒤 초기화" in text and "주간 58% · 4일 뒤 초기화" in text
    assert "지금 속도면 초기화 전에 약 205% 까지" in text, "40% 지난 시점의 82% 는 약 205%"
    assert "이번 5시간 창에 이 앱이 3번 (회의 2 · 봇 1)" in text


def test_one_line_for_the_bot_summary_is_empty_without_data():
    assert ai.limit_line(NOW) == ""
    ai.note_limit(event(u5=0.46, u7=0.86), NOW)
    assert ai.limit_line(NOW) == "AI 한도 5시간 46% · 주간 86% ⚠"


# ---------- 거의 찼을 때: 봇만 남기고 쉰다 ----------
def test_when_nearly_full_only_the_bot_may_use_ai(monkeypatch):
    monkeypatch.setattr(ai, "_time", lambda: NOW)
    ai.note_limit(event(u5=0.96), NOW)
    assert ai.pressure(NOW) == 2
    for who in ("회의", "루틴", "개미 대화", "기타"):
        with ai.tag(who):
            with pytest.raises(HTTPException) as e:
                ai._count_one()
        assert e.value.status_code == 429 and "5시간 한도 96%" in e.value.detail and "실계좌 봇 말고는" in e.value.detail
    with ai.tag(ai.BOT):
        ai._count_one()  # 봇은 통과
    assert ai.calls_since(NOW - 3600)["by"] == {ai.BOT: 1}, "막힌 호출은 세지 않고, 나간 호출만 센다"


def test_the_pause_line_can_be_moved_or_turned_off(monkeypatch):
    monkeypatch.setattr(ai, "_time", lambda: NOW)
    ai.note_limit(event(u5=0.96), NOW)
    monkeypatch.setattr(config, "AI_PAUSE_PCT", 100.0)
    assert ai.pressure(NOW) == 1, "100 이면 95% 가 넘어도 쉬지 않는다"
    with ai.tag("회의"):
        ai._count_one()
    ai.note_limit(event(u5=1.0, s5="rejected"), NOW + 10)
    assert ai.pressure(NOW + 10) == 3, "막히면 설정과 상관없이 막힘"


def test_the_real_ask_functions_stop_before_calling_claude_when_nearly_full(monkeypatch):
    monkeypatch.setattr(ai, "_time", lambda: NOW)
    ai.note_limit(event(u7=0.97), NOW)
    assert ai.pressure(NOW) == 2
    with ai.tag("루틴"), pytest.raises(HTTPException) as e:
        asyncio.run(real_ask_system("지시", "질문"))
    assert e.value.status_code == 429 and "주간 한도 97%" in e.value.detail, "진짜 AI 로 나가기 전에 막힌다 (통신은 시험에서 막혀 있다)"
    monkeypatch.setattr(ai, "ask_system", real_ask_system)  # ask_optional 이 부르는 쪽도 진짜로
    with ai.tag("개미 대화"), pytest.raises(HTTPException):
        asyncio.run(ai.ask_optional("지시", "질문"))


# ---------- 호출 수 집계 ----------
def test_calls_are_counted_by_feature_and_old_hours_are_dropped():
    for t, name in ((NOW - 9 * 86400, "옛날"), (NOW - 2 * 86400, "회의"), (NOW - 1800, "회의"), (NOW - 600, "루틴"), (NOW - 60, ai.BOT)):
        ai._stat_add(name, t)
    ai._stat_add("회의", NOW)
    assert "옛날" not in json.dumps(ai._stats["hours"], ensure_ascii=False), "8일 넘은 칸은 지운다"
    day = ai.calls_since(NOW - 3600)
    assert day["n"] == 4 and day["by"]["회의"] == 2
    assert ai.calls_since(NOW - 3 * 86400)["by"]["회의"] == 3


# ---------- 이름표 ----------
def test_tags_nest_and_reset():
    assert ai.feature.get() == "기타"
    with ai.tag("회의"):
        assert ai.feature.get() == "회의"
        with ai.tag("루틴"):
            assert ai.feature.get() == "루틴"
        assert ai.feature.get() == "회의"
    assert ai.feature.get() == "기타"


def test_a_bot_decision_is_tagged_as_the_bot_and_a_team_meeting_is_not(monkeypatch):
    from app import harness

    seen = []

    async def fake(system, prompt, max_tokens=1500):
        seen.append(ai.feature.get())
        return json.dumps({"view": "시험", "orders": []}, ensure_ascii=False)

    async def ctx(a, mkt):
        return "[시험]"

    monkeypatch.setattr(ai, "ask_system", fake)
    monkeypatch.setattr(harness, "_context", ctx)
    a = harness.load()["accounts"][0]  # 개미 한 마리 팀: 한 번만 묻는다
    asyncio.run(harness.decide(a, "kr", "시험"))

    async def executor(acct, o, by):
        return "거절: 시험"

    asyncio.run(harness.decide(a, "kr", "시험", executor=executor))
    assert seen == ["회의", ai.BOT]
    assert ai.feature.get() == "기타", "판단이 끝나면 이름표가 원래대로"


# ---------- 스트림에서 읽어 알림까지 ----------
class _Stdin:
    def write(self, b):
        pass

    async def drain(self):
        pass

    def close(self):
        pass


class _Stream:
    def __init__(self, lines):
        self.lines = [ln if ln.endswith(b"\n") else ln + b"\n" for ln in lines]

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""

    async def read(self):
        return b""


class _Proc:
    def __init__(self, lines):
        self.stdin, self.stdout, self.stderr = _Stdin(), _Stream(lines), _Stream([])
        self.returncode = 0

    async def wait(self):
        return 0

    def kill(self):
        pass


def _fake_claude(monkeypatch, info):
    lines = [
        json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "OK"}}}).encode(),
        json.dumps({"type": "rate_limit_event", "rate_limit_info": info}).encode(),
        json.dumps({"type": "result", "subtype": "success", "result": "OK"}).encode(),
    ]

    async def spawn(*a, **k):
        return _Proc(list(lines))

    monkeypatch.setattr(ai.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(ai, "claude_bin", lambda: "claude")


def test_the_stream_event_is_read_and_a_warning_goes_to_the_hook(monkeypatch):
    got = []

    async def hook(level, text):
        got.append((level, text))

    real = time.time()
    _fake_claude(monkeypatch, event(u5=0.9, r5=real + 3 * 3600, r7=real + 4 * 86400))
    monkeypatch.setattr(ai, "on_limit", hook)

    async def go():
        out = [t async for t in ai._claude_code("지시", [{"role": "user", "content": "안녕"}])]
        await asyncio.sleep(0)  # 알림 작업이 돌 틈
        await asyncio.sleep(0)
        return "".join(out)

    assert asyncio.run(go()) == "OK", "한도 이벤트는 답 글자에 섞이지 않는다"
    assert ai.limits_view()["windows"] and len(got) == 1 and got[0][0] == 1 and "5시간 한도 90%" in got[0][1]


def test_a_failing_hook_or_no_hook_never_breaks_the_answer(monkeypatch):
    async def boom(level, text):
        raise RuntimeError("텔레그램 안 됨")

    real = time.time()
    _fake_claude(monkeypatch, event(u5=0.9, r5=real + 3 * 3600, r7=real + 4 * 86400))
    monkeypatch.setattr(ai, "on_limit", boom)

    async def go():
        out = [t async for t in ai._claude_code("지시", [{"role": "user", "content": "안녕"}])]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return "".join(out)

    assert asyncio.run(go()) == "OK"


# ---------- 화면·텔레그램 연결 ----------
def test_the_limits_api_needs_a_login_and_shows_the_numbers(client):
    from fastapi.testclient import TestClient

    from app import main

    assert TestClient(main.app).get("/api/ai/limits").status_code == 401
    assert client.get("/api/ai/limits").json()["windows"] == []
    real = time.time()  # 화면은 지금 시각 기준이라 지금 시각의 창으로 읽어 둔다
    ai.note_limit(event(r5=real + 3 * 3600, r7=real + 4 * 86400), real)
    d = client.get("/api/ai/limits").json()
    assert {w["key"] for w in d["windows"]} == {"five_hour", "seven_day"} and d["windows"][0]["pct"] == 46.0 and d["paused"] is False


def test_the_alert_goes_through_the_telegram_policy_with_its_own_category(monkeypatch):
    from app import main

    sent = []

    async def tell(cat, text, buttons=None, silent=False):
        sent.append((cat, silent))

    monkeypatch.setattr(notify, "tell", tell)
    asyncio.run(main._limit_alert(1, "x"))
    asyncio.run(main._limit_alert(2, "x"))
    assert sent == [("ai_limit", True), ("ai_limit", False)]
    assert notify.BY_KEY["ai_limit"]["default"] is True and notify.BY_KEY["ai_limit"]["locked"] is False

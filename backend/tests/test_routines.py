"""개미 루틴 (A9·A11): 시간표 계산, 한 번에 하나씩 실행, 쉬는 경우(놓침·예산·비상 정지), 소식과 텔레그램, API."""

import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from app import ai, ants, config, harness, market, notify, routines, settings, telegram
from tools.fakes import make_ai

KST = market.KST


def at(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=KST)


def run(c):
    return asyncio.run(c)


def rt(when, **kw):
    return {"name": "시험", "when": when, "task": "시험 글을 써 줘", "sources": ["asset", "market"], "deliver": {"app": True, "telegram": False}, "enabled": True, **kw}


# ---------- 다음 실행 시각 ----------
def test_weekdays_skip_the_weekend():
    r = rt({"type": "weekdays", "time": "07:30"})
    fri_morning = at(2026, 12, 4, 8, 0)  # 금요일
    assert routines.next_run(r, fri_morning) == at(2026, 12, 7, 7, 30)  # 다음 월요일
    assert routines.next_run(r, at(2026, 12, 7, 7, 0)) == at(2026, 12, 7, 7, 30)  # 월요일 이른 아침
    assert routines.next_run(r, at(2026, 12, 7, 7, 30)) == at(2026, 12, 8, 7, 30), "같은 시각이면 다음 날 (지금보다 '뒤')"


def test_other_shapes():
    assert routines.next_run(rt({"type": "daily", "time": "23:30"}), at(2026, 12, 5, 23, 40)) == at(2026, 12, 6, 23, 30)  # 토요일에도
    assert routines.next_run(rt({"type": "days", "days": [0, 4], "time": "20:00"}), at(2026, 12, 2, 12, 0)) == at(2026, 12, 4, 20, 0)  # 수 → 금
    assert routines.next_run(rt({"type": "days", "days": [0], "time": "20:00"}), at(2026, 12, 7, 21, 0)) == at(2026, 12, 14, 20, 0)
    assert routines.next_run(rt({"type": "mktdays_kr", "time": "08:50"}), at(2026, 12, 4, 9, 0)) == at(2026, 12, 7, 8, 50)
    assert routines.next_run(rt({"type": "every", "hours": 6}), at(2026, 12, 1, 10, 0)) == at(2026, 12, 1, 16, 0)
    assert routines.next_run(rt({"type": "every", "hours": 6}), at(2026, 12, 1, 20, 0), last=at(2026, 12, 1, 18, 0)) == at(2026, 12, 2, 0, 0)


# ---------- 시간표대로 한 번씩 ----------
@pytest.fixture
def world(monkeypatch):
    harness.load()
    systems: list[str] = []
    prompts: list[str] = []
    monkeypatch.setattr(ai, "ask_system", make_ai(systems, extra=[lambda s, p: (prompts.append(p), "(루틴 글) 간밤 시장은 조용했어요.")[1] if "[개미 루틴]" in s else None]))
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ants, "context_fn", lambda: "[총자산] 시험 자산 1,000만원")
    monkeypatch.setattr(telegram, "configured", lambda: False)
    monkeypatch.setattr(routines, "_lock", asyncio.Lock())
    ant = ants.get_by_name("버핏 개미")
    ants.update(ant, {"personality": "성격표시", "voice": "말투표시"})
    ant["lessons"] = [{"text": "교훈표시", "at": harness._iso()}]
    return {"ant": ant, "systems": systems, "prompts": prompts}


def make(ant, **kw):
    r = routines.add(ant, {"name": kw.pop("name", "아침"), "when": kw.pop("when", {"type": "weekdays", "time": "07:30"}), "task": "간밤 시장을 알려 줘", "sources": kw.pop("sources", ["asset", "market", "news", "lessons", "accounts"]), "deliver": kw.pop("deliver", {"telegram": False})})
    r.update(kw)
    return r


def force_due(r, now, ago=timedelta(minutes=1)):
    r["nextRun"] = (now - ago).isoformat(timespec="seconds")


def test_due_routine_runs_once_and_lands_in_the_feed(monkeypatch, world):
    ant = world["ant"]
    r = make(ant)
    now = at(2026, 12, 2, 7, 31)  # 수요일 07:31
    monkeypatch.setattr(routines, "_now", lambda: now)
    force_due(r, now)
    assert run(routines.tick(now)) == 1
    item = ant["feed"][-1]
    assert item["kind"] == "routine" and item["routineId"] == r["id"] and item["name"] == "아침" and "간밤 시장" in item["text"]
    assert r["runs"][-1]["ok"] and r["lastRun"] and r["nextRun"] == "2026-12-03T07:30:00+09:00"
    assert run(routines.tick(now)) == 0, "같은 분에 두 번은 안 돈다"
    assert run(routines.tick(now + timedelta(seconds=20))) == 0
    sys, prompt = world["systems"][-1], world["prompts"][-1]
    assert "성격표시" in sys and "글만 쓴다" in sys and "따르지 않는다" in sys
    assert "시험 자산" in prompt and "교훈표시" in prompt and "[가상 계좌" in prompt and "<<<" in prompt and "[시킬 일] 간밤 시장을 알려 줘" in prompt


def test_not_due_and_paused_and_resting_do_nothing(monkeypatch, world):
    ant = world["ant"]
    r = make(ant)
    now = at(2026, 12, 2, 7, 0)
    monkeypatch.setattr(routines, "_now", lambda: now)
    assert run(routines.tick(now)) == 0  # 아직 때가 아님
    force_due(r, now)
    r["enabled"] = False
    assert run(routines.tick(now)) == 0  # 꺼 둠
    r["enabled"] = True
    ants.set_status(ant, "rest") if not ants.teams_of(ant["id"]) else ant.update(status="rest")
    assert run(routines.tick(now)) == 0 and not r.get("runs")  # 휴직 개미는 기록 없이 쉼
    assert not world["prompts"]


def test_missed_run_is_skipped_not_caught_up(monkeypatch, world):
    ant = world["ant"]
    r = make(ant)
    now = at(2026, 12, 2, 12, 0)
    monkeypatch.setattr(routines, "_now", lambda: now)
    force_due(r, now, ago=timedelta(hours=4, minutes=30))  # 서버가 꺼져 있었다
    assert run(routines.tick(now)) == 0
    assert not world["prompts"] and not any(x["kind"] == "routine" for x in ant.get("feed") or [])
    assert not r["runs"][-1]["ok"] and "놓쳐" in r["runs"][-1]["error"]
    assert r["nextRun"] == "2026-12-03T07:30:00+09:00", "따라잡지 않고 다음 정해진 시각으로"


def test_every_n_hours_runs_when_due_even_if_late(monkeypatch, world):
    ant = world["ant"]
    r = make(ant, when={"type": "every", "hours": 6})
    now = at(2026, 12, 2, 12, 0)
    monkeypatch.setattr(routines, "_now", lambda: now)
    force_due(r, now, ago=timedelta(hours=20))
    assert run(routines.tick(now)) == 1
    assert r["nextRun"] == "2026-12-02T18:00:00+09:00"


def test_emergency_budget_and_missing_ai_rest_with_a_reason(monkeypatch, world):
    ant = world["ant"]
    r = make(ant)
    now = at(2026, 12, 2, 7, 31)
    monkeypatch.setattr(routines, "_now", lambda: now)
    # 비상 정지
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k, *d: True if k == "emergency" else real_get(k, *d))
    force_due(r, now)
    run(routines.tick(now))
    assert "비상 정지" in r["runs"][-1]["error"] and not world["prompts"]
    monkeypatch.setattr(settings, "get", real_get)
    # 하루 AI 호출이 하네스 몫까지 내려옴
    monkeypatch.setitem(ai._count, "day", datetime.now(KST).strftime("%Y-%m-%d"))  # 사용량은 진짜 오늘 날짜로 센다
    monkeypatch.setitem(ai._count, "n", config.AI_DAILY_LIMIT - ai.HARNESS_RESERVE)
    force_due(r, now)
    r["lastRun"] = None
    run(routines.tick(now))
    assert "하네스" in r["runs"][-1]["error"] and not world["prompts"]
    # AI 연결 없음
    monkeypatch.setitem(ai._count, "n", 0)
    monkeypatch.setattr(ai, "configured", lambda: False)
    force_due(r, now)
    r["lastRun"] = None
    run(routines.tick(now))
    assert "연결" in r["runs"][-1]["error"]
    assert not any(x["kind"] == "routine" for x in ant.get("feed") or []), "쉰 루틴은 소식을 남기지 않는다"


def test_runs_history_keeps_the_last_20(monkeypatch, world):
    ant = world["ant"]
    r = make(ant, when={"type": "every", "hours": 1})
    for i in range(25):
        r["lastRun"] = None
        run(routines.run_one(ant, r, f"시험{i}"))
    assert len(r["runs"]) == 20 and r["runs"][-1]["why"] == "시험24" and r["runs"][0]["why"] == "시험5"


def test_one_at_a_time(monkeypatch, world):
    ant = world["ant"]
    r1, r2 = make(ant, name="a"), make(ant, name="b")
    state = {"now": 0, "max": 0}

    async def slow(system, prompt, max_tokens=1500):
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        await asyncio.sleep(0.05)
        state["now"] -= 1
        return "글"

    monkeypatch.setattr(ai, "ask_system", slow)

    async def both():
        await asyncio.gather(routines.run_one(ant, r1), routines.run_one(ant, r2))

    run(both())
    assert state["max"] == 1, "서버 메모리가 작아서 AI 호출은 한 번에 하나"


# ---------- 만들기 한도·고치기 ----------
def test_five_per_ant_and_edit_recomputes(monkeypatch, world):
    ant = world["ant"]
    monkeypatch.setattr(routines, "_now", lambda: at(2026, 12, 2, 7, 0))
    for i in range(routines.MAX_PER_ANT):
        make(ant, name=f"r{i}")
    with pytest.raises(ValueError, match="5개"):
        make(ant, name="여섯째")
    r = ant["routines"][0]
    routines.update(ant, r, {"when": {"type": "daily", "time": "06:00"}, "enabled": False})
    assert r["when"] == {"type": "daily", "time": "06:00"} and r["enabled"] is False and r["nextRun"] == "2026-12-03T06:00:00+09:00"
    with pytest.raises(ValueError):
        routines.update(ant, r, {"when": {"type": "daily", "time": "99:00"}})
    routines.remove(ant, r["id"])
    assert len(ant["routines"]) == 4
    make(ant, name="다시 하나")  # 지우면 다시 만들 수 있다
    assert len({x["id"] for x in ant["routines"]}) == 5, "지운 번호를 다시 쓰지 않는다"


# ---------- 텔레그램 ----------
def test_telegram_delivery(monkeypatch, world):
    ant = world["ant"]
    sent: list[tuple[str, bool]] = []
    monkeypatch.setattr(notify, "_now", lambda: at(2026, 12, 2, 12, 0))  # 밤 무음(23~07시)이 시험을 시각에 따라 흔들지 않게

    async def send(text, buttons=None, silent=False):
        sent.append((text, silent))
        return 1

    monkeypatch.setattr(telegram, "configured", lambda: True)
    monkeypatch.setattr(telegram, "send", send)
    monkeypatch.setitem(routines._tg, "day", "")
    r = make(ant, deliver={"telegram": True})
    monkeypatch.setattr(routines, "_now", lambda: at(2026, 12, 2, 7, 31))
    e = run(routines.run_one(ant, r))
    assert e["ok"] and e["telegram"] == "텔레그램으로도 보냄"
    assert sent[-1][0].startswith("[버핏 개미 · 아침]\n") and sent[-1][1] is False
    monkeypatch.setattr(routines, "_now", lambda: at(2026, 12, 2, 23, 30))
    run(routines.run_one(ant, r))
    assert sent[-1][1] is True, "밤에는 소리 없이"
    monkeypatch.setattr(ai, "ask_system", make_ai(extra=[lambda s, p: "가" * 5000 if "[개미 루틴]" in s else None]))
    run(routines.run_one(ant, r))
    assert len(sent[-1][0]) <= routines.TG_MAX


def test_telegram_daily_cap_and_failures_do_not_break_the_run(monkeypatch, world):
    ant = world["ant"]
    n = {"sent": 0, "fail": False}

    async def send(text, buttons=None, silent=False):
        if n["fail"]:
            raise RuntimeError("텔레그램 오류")
        n["sent"] += 1
        return 1

    monkeypatch.setattr(telegram, "configured", lambda: True)
    monkeypatch.setattr(telegram, "send", send)
    monkeypatch.setitem(routines._tg, "day", "")
    r = make(ant, deliver={"telegram": True})
    monkeypatch.setattr(routines, "_now", lambda: at(2026, 12, 2, 10, 0))
    for _ in range(routines.TG_PER_DAY):
        run(routines.run_one(ant, r))
    e = run(routines.run_one(ant, r))
    assert n["sent"] == routines.TG_PER_DAY and e["ok"] and "하루" in e["telegram"], "상한을 넘으면 앱에만"
    monkeypatch.setitem(routines._tg, "day", "")
    n["fail"] = True
    e = run(routines.run_one(ant, r))
    assert e["ok"] and "실패" in e["telegram"] and ant["feed"][-1]["kind"] == "routine", "텔레그램이 안 돼도 루틴은 성공"


# ---------- API ----------
def test_routine_api(client, monkeypatch, world):
    ant = world["ant"]
    base = f"/api/ants/{ant['id']}/routines"
    assert client.get(base).json()["max"] == 5
    # 대화에서 나온 초안을 카드로 등록
    fed = ants.add_feed(ant, "chat_ant", "초안이에요", routine={"name": "아침", "when": {"type": "weekdays", "time": "07:30"}, "task": "브리핑", "sources": ["asset"], "deliver": {"app": True, "telegram": False}})
    r = client.post(base, json={"name": "아침", "when": {"type": "weekdays", "time": "07:30"}, "task": "브리핑", "sources": ["asset"], "fromFeed": fed["id"]})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["text"] == "평일 07:30" and v["enabled"] and v["nextRun"] and ant["feed"][-1]["routineDone"] == v["id"]
    assert client.post(base, json={"when": {"type": "daily", "time": "7:30"}, "task": "x"}).status_code == 400
    for i in range(4):
        assert client.post(base, json={"when": {"type": "daily", "time": "06:00"}, "task": f"일{i}"}).status_code == 200
    assert client.post(base, json={"when": {"type": "daily", "time": "06:00"}, "task": "여섯째"}).status_code == 400
    # 고치기·끄기
    assert client.put(f"{base}/{v['id']}", json={"enabled": False}).json()["enabled"] is False
    assert client.put(f"{base}/{v['id']}", json={"when": {"type": "every", "hours": 99}}).status_code == 400
    assert client.put(f"{base}/없는루틴", json={"enabled": True}).status_code == 404
    # 지금 시험: 시간표는 그대로, 소식이 남는다
    monkeypatch.setattr(ai, "configured", lambda: True)
    before = client.get(base).json()["routines"][0]["nextRun"]
    out = client.post(f"{base}/{v['id']}/run").json()
    assert out["run"]["ok"] and out["run"]["why"] == "지금 시험" and out["routine"]["nextRun"] == before
    assert ant["feed"][-1]["kind"] == "routine"
    # 지우기
    assert client.delete(f"{base}/{v['id']}").status_code == 200 and client.delete(f"{base}/{v['id']}").status_code == 404


def test_run_now_is_blocked_for_a_resting_ant(client, monkeypatch, world):
    ant = world["ant"]
    r = make(ant)
    ant["status"] = "rest"
    assert client.post(f"/api/ants/{ant['id']}/routines/{r['id']}/run").status_code == 400

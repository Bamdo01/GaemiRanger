"""회사 현황 (2026-12-04 사용자: 화면만 봐도 회사처럼 돌아가는 게 보여야 한다).

지킬 것: 회의 뒤 채점 결과가 그 회의에 붙는다 / 사장 한마디를 반영했는지 결정자가 답하고 기록한다 /
마감 보고서가 텔레그램 없이도 앱에 남는다 / 일정·결재함·업무 일지는 이미 쌓인 기록을 그대로 모은다.
"""

import asyncio

import pytest

from app import ai, ants, company, evolve, harness, market
from tools.fakes import make_ai

PX = {"MSFT": 400.0, "QQQ": 500.0, "AAPL": 200.0}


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
    monkeypatch.setitem(market.indices, "sp500", {"id": "sp500", "name": "S&P 500", "value": 5100.0, "prev": 5050})


def run(c):
    return asyncio.run(c)


def team_a():
    return harness.load()["accounts"][1]


def test_outcomes_attach_to_the_meeting_after_scoring(monkeypatch):
    a = team_a()
    monkeypatch.setattr(ai, "ask_system", make_ai())
    rec = run(harness.decide(a, "us", "시험"))
    assert not rec["error"], rec["error"]
    m = company.meetings(a["id"])["items"][0]
    assert m["outcomes"], "회의에서 나온 판단이 기록돼 있어야 한다"
    assert all(o["ret"] is None and o["hit"] is None for o in m["outcomes"])  # 채점 전
    for c in a["calls"]:
        c["ret"], c["final"] = 2.0, True
    m = company.meetings(a["id"])["items"][0]
    scored = [o for o in m["outcomes"] if o["ret"] is not None]
    assert scored and all(isinstance(o["hit"], bool) for o in scored)
    assert all(o["name"] for o in m["outcomes"])


def test_manager_says_whether_boss_note_was_used(monkeypatch):
    a = team_a()
    harness.add_boss_note(a, "오늘은 방어주만")
    got = []

    def extra(system, prompt):
        if "사장 한마디가 있었다" in prompt:
            got.append(prompt)
            return '{"view": "방어주만 본다", "orders": [], "note": "반영함: 방어주만 보았습니다"}'
        return None

    monkeypatch.setattr(ai, "ask_system", make_ai(None, None, [extra]))
    rec = run(harness.decide(a, "us", "시험"))
    assert got and rec["noteReply"].startswith("반영함") and "방어주" in rec["boss"]
    m = company.meetings(a["id"])["items"][0]["decision"]
    assert m["noteReply"].startswith("반영함") and "방어주" in m["boss"]


def test_no_note_no_reply_field(monkeypatch):
    a = team_a()
    a["bossNotes"] = []
    monkeypatch.setattr(ai, "ask_system", make_ai())
    rec = run(harness.decide(a, "us", "시험"))
    assert "noteReply" not in rec and "boss" not in rec


def test_report_is_kept_in_app_without_telegram(monkeypatch):
    a = team_a()
    t = run(harness.make_report(a, "미국 장 마감 보고"))
    assert "미국 장 마감 보고" in t
    assert a["reports"][-1]["text"] == t
    rows = [r for r in company.journal() if r["kind"] == "report"]
    assert rows and rows[0]["detail"] == t and rows[0]["tid"] == a["id"]
    for _ in range(30):
        run(harness.make_report(a, "x"))
    assert len(a["reports"]) == 20


def test_journal_merges_kinds_newest_first(monkeypatch):
    a = team_a()
    monkeypatch.setattr(ai, "ask_system", make_ai())
    run(harness.decide(a, "us", "시험"))
    ant = ants.get(harness.team_of(a)[0]["id"])
    ant.setdefault("log", []).append({"at": harness._iso(), "added": ["새 교훈"], "removed": [], "note": "성급한 매수를 줄인다"})
    evolve._hq()["runs"].append({"at": harness._iso(), "why": "시험", "view": "큰 변화 없음", "actions": ["새 개미: 배당 개미 (분석가)", "옮김: A → B"], "real": [], "error": ""})
    rows = company.journal()
    kinds = {r["kind"] for r in rows}
    assert {"meeting", "review", "hq", "hr"} <= kinds
    assert [r["at"] for r in rows] == sorted((r["at"] for r in rows), reverse=True)
    assert any(r["kind"] == "hr" and "배당 개미" in r["text"] for r in rows)
    assert any(r["kind"] == "hq" and r["text"].startswith("옮김") for r in rows)
    assert len(company.journal(2)) == 2


def test_inbox_lists_things_the_boss_must_see(monkeypatch):
    a = team_a()
    a["enabled"] = False
    a["halted"] = "12/04 시작 대비 -20%"
    b = harness.load()["accounts"][0]
    b["readyAt"] = harness._iso()
    evolve._hq()["runs"].append({"at": harness._iso(), "why": "시험", "view": "", "actions": [], "real": ["현금을 늘리세요"], "error": ""})
    kinds = [(x["kind"], x["to"]) for x in company.inbox()]
    assert ("halt", f"/ants/team/{a['id']}?tab=perf") in kinds
    assert any(k == "ready" for k, _ in kinds)
    assert any(k == "advice" for k, _ in kinds)


def test_agenda_shows_running_and_next(monkeypatch):
    monkeypatch.setattr(ai, "configured", lambda: True)
    harness.state["running"] = f"{team_a()['id']}:us"
    try:
        items = company.agenda()
    finally:
        harness.state["running"] = ""
    assert items[0]["tone"] == "now" and "회의 중" in items[0]["text"]
    assert any("마감 보고" in x["text"] for x in items) and any("운용 본부" in x["text"] for x in items)


def test_members_carry_job_and_record(client):
    t = client.get("/api/company").json()
    assert t["agenda"] and isinstance(t["inbox"], list)
    mem = next(x for x in t["teams"] if len(x["members"]) > 1)["members"][0]
    assert mem["job"] and "n" in mem and "hit" in mem
    j = client.get("/api/company/journal?limit=5").json()["items"]
    assert len(j) <= 5


# ---------- 2026-12-07 오늘 화면 ----------
def test_today_separates_real_money_from_the_team_ranking():
    from app import autotrade

    a = team_a()
    company.promote(a["id"])
    st = autotrade.load()
    st["day"] = {"day": "2026-12-07", "start": 500000.0, "orders": 0, "buys": 0, "soft": False, "realized": 0.0, "closed": 0}
    st["last"] = {"at": "2026-12-07T10:00:00+09:00", "equity": 503592.0, "pnlDay": 3592, "positions": [{"code": "005930", "name": "삼성전자", "qty": 1, "avg": 70000, "price": 71400}]}
    st["orders"] = [{"at": "2026-12-07T09:40:00+09:00", "side": "buy", "code": "005930", "name": "삼성전자", "qty": 1, "ok": True, "by": "ai", "shadow": False}]
    t = run(company.today())
    assert t["live"]["tid"] == a["id"] and t["live"]["equity"] == 503592.0 and t["live"]["pnlPct"] == 0.72 and t["live"]["holding"] == 1
    assert {r["tid"] for r in t["rank"]} == {x["id"] for x in harness.load()["accounts"]} and sum(r["live"] for r in t["rank"]) == 1
    real = [f for f in t["feed"] if f["live"]]
    assert real and real[0]["text"] == "삼성전자 1주 샀어요" and real[0]["result"]["text"] == "지금 +2.0%" and real[0]["who"]


def test_intraday_keeps_one_point_per_five_minutes_and_resets_each_day():
    from datetime import datetime
    from app import autotrade

    st = autotrade.load()
    st["day"]["day"] = "2026-12-07"
    t0 = datetime.fromisoformat("2026-12-07T09:30:00+09:00")
    for i, v in enumerate((1.0, 2.0, 3.0)):
        autotrade._intraday(st, t0.replace(minute=30 + i * 2), v)  # 2분 간격 → 첫 점만
    autotrade._intraday(st, t0.replace(minute=36), 4.0)
    assert [p["v"] for p in st["intraday"]["pts"]] == [1.0, 4.0]
    st["day"]["day"] = "2026-12-08"
    autotrade._intraday(st, datetime.fromisoformat("2026-12-08T09:30:00+09:00"), 5.0)
    assert st["intraday"] == {"day": "2026-12-08", "pts": [{"t": "2026-12-08T09:30:00+09:00", "v": 5.0}]}

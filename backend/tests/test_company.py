"""회사 (2026-12-03): 조직도, 팀 검증 점검표, 회의록, 규칙 모음, 실전 부서로 보내기, 화면 캐시 지침.

시계·텔레그램·AI 는 가짜. 팀 성적은 시험이 직접 만든 숫자로 (진짜 데이터 없음).
"""

import asyncio
import json
from datetime import datetime, timedelta

import pytest
from conftest import PASSWORD
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import ants, autotrade, company, config, harness, market, notify, settings, telegram

KST = market.KST


def run(coro):
    return asyncio.run(coro)


def day(n: int, base=datetime(2026, 12, 1)) -> str:
    return (base + timedelta(days=n)).strftime("%Y-%m-%d")


def acct(i=1):
    return harness.load()["accounts"][i]


def set_equity(a: dict, values: list[float], **extra):
    a["equity"] = [{"day": day(i), "value": v, **{k: x[i] for k, x in extra.items() if x[i] is not None}} for i, v in enumerate(values)]


def sell(realized, side="sell"):
    return {"at": "2026-12-02T10:00:00+09:00", "side": side, "market": "kr", "code": "005930", "name": "삼성전자", "qty": 1, "price": 1, "amount": 1, "fee": 10, "tax": 20, "by": "ai", "reason": "", "realized": realized}


# ---------- 성적 곡선: 옮긴 돈은 수익률이 아니다 ----------
def test_the_curve_starts_at_100_and_follows_daily_returns():
    a = acct()
    set_equity(a, [10_000_000, 10_100_000, 9_999_000])
    c = company.curve(a)
    assert [p["idx"] for p in c] == [100.0, 101.0, 99.99]
    assert company._mdd(c) == pytest.approx(-1.0, abs=0.01)


def test_money_moved_in_by_the_hq_does_not_count_as_profit():
    a = acct()
    set_equity(a, [10_000_000, 10_100_000, 12_200_000])
    a["flows"] = [{"at": day(2) + "T10:00:00+09:00", "from": "paper1", "to": a["id"], "amount": 2_000_000}]
    c = company.curve(a)
    assert c[2]["idx"] == pytest.approx(102.0, abs=0.01), "(12.2M - 2M 들어온 돈) / 10.1M"


def test_money_moved_out_does_not_count_as_a_loss():
    a = acct()
    set_equity(a, [10_000_000, 8_100_000])
    a["flows"] = [{"at": day(1) + "T10:00:00+09:00", "from": a["id"], "to": "paper9", "amount": 2_000_000}]
    assert company.curve(a)[1]["idx"] == pytest.approx(101.0, abs=0.01), "(8.1M + 2M 나간 돈) / 10M"


def test_metrics_from_a_hand_made_history():
    a = acct()
    a["createdAt"] = day(0) + "T09:00:00+09:00"
    set_equity(a, [10_000_000, 10_200_000, 9_792_000, 10_100_000])
    a["trades"] = [sell(5000), sell(-2000), sell(8000), sell(None, "buy") | {"realized": None}, {**sell(1), "side": "buy"}]
    a["decisions"] = [{"at": f"2026-12-0{i}T10:00:00+09:00", "error": "시간 초과" if i == 1 else ""} for i in range(1, 6)]
    m = company.metrics(a)
    assert m["ret"] == pytest.approx(1.0, abs=0.01)
    assert m["mdd"] == pytest.approx(-4.0, abs=0.01), "10.2M → 9.792M"
    assert m["worst"] == pytest.approx(-4.0, abs=0.01) and m["best"] == pytest.approx(3.15, abs=0.01)
    assert (m["sells"], m["wins"], m["winRate"]) == (3, 2, pytest.approx(66.7, abs=0.1))
    assert m["fees"] == 30 * 5 and m["decisions"] == 5 and m["errors"] == 1 and m["errRate"] == 0.2
    assert m["halted"] is False and m["points"] == 4


def test_metrics_with_no_history_do_not_invent_numbers():
    a = acct()
    a["equity"] = []
    m = company.metrics(a)
    assert m["ret"] is None and m["mdd"] is None and m["worst"] is None and m["winRate"] is None and m["vs"] is None and m["sells"] == 0


def test_market_average_needs_two_days_of_index_records():
    a = acct()
    set_equity(a, [10_000_000, 10_100_000, 10_300_000], kospi=[None, 2500.0, 2550.0], sp500=[None, 5000.0, 5050.0])
    team, bench, n = company._bench(company.curve(a))
    assert n == 2 and team == pytest.approx(1.98, abs=0.01) and bench == pytest.approx(1.5, abs=0.01)
    m = company.metrics(a)
    assert m["vs"] == pytest.approx(0.48, abs=0.01) and m["benchDays"] == 2
    set_equity(a, [10_000_000, 10_100_000], kospi=[None, 2500.0], sp500=[None, 5000.0])
    assert company.metrics(a)["vs"] is None, "지수 기록이 하루뿐이면 비교하지 않는다"


def test_the_snapshot_records_the_indices(monkeypatch):
    a = acct()
    a["equity"] = []
    monkeypatch.setitem(market.indices, "kospi", {"id": "kospi", "name": "코스피", "value": 2512.34, "prev": 2500})
    monkeypatch.setitem(market.indices, "sp500", {"id": "sp500", "name": "S&P 500", "value": 5101.5, "prev": 5100})
    run(harness._snapshot(a))
    assert a["equity"][-1]["kospi"] == 2512.34 and a["equity"][-1]["sp500"] == 5101.5
    monkeypatch.setitem(market.indices, "kospi", {"id": "kospi", "name": "코스피", "value": 0, "prev": 0})
    a["equity"] = []
    run(harness._snapshot(a))
    assert "kospi" not in a["equity"][-1], "값이 없으면 적지 않는다"


# ---------- 점검표 ----------
def good(**kw):
    m = {"days": 30, "points": 30, "ret": 3.0, "mdd": -4.0, "worst": -1.5, "best": 2.0, "sells": 14, "wins": 9, "winRate": 64.0, "trades": 30, "fees": 1000, "decisions": 40, "errors": 1, "errRate": 0.025,
         "halted": False, "bench": 1.0, "benchTeam": 3.0, "vs": 2.0, "benchDays": 25, "hit": 55.0, "total": 10_300_000, "start": 10_000_000, "pnl": 300_000, "pnlPct": 3.0}
    return {**m, **kw}


def states(m):
    return {c["key"]: c["state"] for c in company.checklist(m)}


def test_a_good_team_passes_every_check():
    cl = company.checklist(good())
    assert {c["state"] for c in cl} == {"ok"} and len(cl) == len(company.CRITERIA)
    assert company.summary(cl) == {"passed": 7, "total": 7, "ready": True, "unmet": []}


@pytest.mark.parametrize("change,key", [
    ({"days": 27}, "days"), ({"sells": 9}, "sells"), ({"ret": -0.01}, "ret"), ({"vs": -0.01}, "vs"),
    ({"mdd": -10.01}, "mdd"), ({"worst": -3.01}, "worst"), ({"halted": True}, "clean"), ({"errRate": 0.11, "errors": 5}, "clean"),
])
def test_each_check_fails_at_its_line(change, key):
    s = states(good(**change))
    assert s[key] == "no" and [k for k, v in s.items() if v != "ok"] == [key]


def test_the_lines_are_inclusive():
    assert set(states(good(days=28, sells=10, ret=0.0, vs=0.0, mdd=-10.0, worst=-3.0, errRate=0.10)).values()) == {"ok"}


def test_missing_data_means_wait_not_fail():
    s = states(good(ret=None, mdd=None, worst=None, vs=None, decisions=3, errRate=0.0, errors=0))
    assert s["ret"] == s["mdd"] == s["worst"] == s["vs"] == s["clean"] == "wait"
    assert s["days"] == "ok"
    sm = company.summary(company.checklist(good(vs=None)))
    assert not sm["ready"] and sm["unmet"] == ["시장 평균보다 낫다"]


# ---------- 조직도 ----------
def test_overview_puts_teams_in_departments():
    d = harness.load()
    o = run(company.overview())
    assert [t["stage"] for t in o["teams"]] == ["paper", "paper"] and o["live"] is None and o["botMode"] == "off"
    team2 = next(t for t in o["teams"] if t["id"] == d["accounts"][1]["id"])
    assert len(team2["members"]) == 5 and team2["check"]["total"] == 7 and team2["check"]["passed"] <= 7
    assert "bench" not in o and "resting" not in o, "'대기 사원'은 없다: 같은 개미가 여러 팀에 들어갈 수 있다"


def test_a_team_sent_to_the_live_department_moves_there_and_drift_is_flagged():
    d = harness.load()
    tid = d["accounts"][1]["id"]
    company.promote(tid)
    o = run(company.overview())
    assert {t["id"]: t["stage"] for t in o["teams"]} == {d["accounts"][0]["id"]: "paper", tid: "live"}
    assert o["live"]["teamName"] == d["accounts"][1]["name"] and len(o["live"]["members"]) == 5 and o["live"]["drift"] is False and o["live"]["since"]
    extra = ants.create({"role": "analyst", "persona": "momentum", "temper": "aggr", "name": "새 개미"})
    harness.set_team(d["accounts"][1], [m["ant"] for m in d["accounts"][1]["team"]] + [extra["id"]])
    assert run(company.overview())["live"]["drift"] is True, "모의 팀 구성이 바뀌면 실전에는 이전 구성이 적용 중이라고 알린다"


def test_ant_count_leaves_out_resting_ants_and_counts_a_team_member_once():
    harness.load()
    before = run(company.overview())["ants"]
    free = ants.create({"role": "analyst", "persona": "bogle", "temper": "cons", "name": "쉬는 개미"})
    assert run(company.overview())["ants"] == before + 1
    ants.set_status(free, "rest")
    assert run(company.overview())["ants"] == before


# ---------- 검증 화면과 실전 부서로 보내기 ----------
def test_verify_has_the_numbers_the_screen_needs():
    a = acct()
    set_equity(a, [10_000_000, 10_100_000, 10_200_000])
    v = company.verify(a["id"])
    assert v["m"]["ret"] == pytest.approx(2.0, abs=0.01) and len(v["checklist"]) == 7 and [p["day"] for p in v["curve"]] == [day(0), day(1), day(2)]
    p = v["promote"]
    assert p["live"] is False and p["mode"] == "off" and p["needPassword"] is False and "성적이 그대로 이어지지 않습니다" in p["style"]
    with pytest.raises(HTTPException) as e:
        company.verify("없는팀")
    assert e.value.status_code == 404


def test_a_long_history_is_thinned_for_the_chart_but_keeps_the_last_day():
    a = acct()
    set_equity(a, [10_000_000 + i * 1000 for i in range(400)])
    c = company.verify(a["id"])["curve"]
    assert len(c) <= 125 and c[-1]["day"] == a["equity"][-1]["day"] and c[0]["day"] == a["equity"][0]["day"]


def test_promote_sets_the_bots_team_but_never_switches_the_bot_on():
    a = acct()
    r = company.promote(a["id"])
    st = autotrade.load()
    assert st["mode"] == "off" and r["mode"] == "off" and st["teamFrom"] == a["id"] and len(st["team"]) == len(a["team"])
    assert company.verify(a["id"])["promote"]["live"] is True


def test_promote_while_the_bot_is_live_needs_the_password():
    a = acct()
    autotrade.load()["mode"] = "live"
    with pytest.raises(HTTPException) as e:
        company.promote(a["id"])
    assert e.value.status_code == 403 and not autotrade.load()["team"]
    assert company.verify(a["id"])["promote"]["needPassword"] is True
    company.promote(a["id"], PASSWORD)
    assert autotrade.load()["teamFrom"] == a["id"]


def test_promote_an_unknown_team_is_404():
    with pytest.raises(HTTPException) as e:
        company.promote("없는팀")
    assert e.value.status_code == 404


def test_rename_trims_and_limits_the_name():
    a = acct()
    assert company.rename(a["id"], "  새   이름  ") == "새 이름" and a["name"] == "새 이름"
    assert company.rename(a["id"], "가" * 40) == "가" * 20
    for bad in ("", "   "):
        with pytest.raises(HTTPException) as e:
            company.rename(a["id"], bad)
        assert e.value.status_code == 400


# ---------- 회의록 ----------
def say(name, role, text, **kw):
    return {"id": kw.pop("id", "ant1"), "color": 2, "role": role, "persona": "buffett", "temper": "cons", "name": name, "text": text, "stance": kw.get("stance"), "picks": kw.get("picks", []), "block": kw.get("block", [])}


def test_a_full_meeting_reads_like_a_conversation():
    a = acct()
    mgr = harness.team_of(a)[-1]
    a["decisions"] = [{
        "at": "2026-12-02T10:30:00+09:00", "market": "kr", "why": "정기", "view": "삼성전자를 조금 산다", "manager": mgr["name"], "managerId": mgr["id"],
        "debate": [say("전략가", "strategist", "시장은 보합", stance="유지"), say("분석가", "analyst", "삼성전자 후보", picks=[{"side": "buy", "code": "005930", "reason": "저평가"}]), say("리스크", "risk", "반도체 쏠림 주의", block=["000660"])],
        "block": ["000660"], "orders": [{"side": "buy", "market": "kr", "code": "005930", "amountKrw": 1_000_000, "reason": "저평가"}, {"side": "sell", "market": "kr", "code": "000660", "qty": "all", "reason": "쏠림"}], "results": ["체결: 삼성전자 10주 매수", "거절: 갖고 있지 않은 종목"], "error": "",
    }]
    r = company.meetings(a["id"])
    assert r["next"] == "" and len(r["items"]) == 1
    m = r["items"][0]
    assert m["kind"] == "full" and [t["name"] for t in m["talk"]] == ["전략가", "분석가", "리스크"] and m["talk"][0]["stance"] == "유지"
    assert m["talk"][1]["picks"][0]["code"] == "005930" and m["block"] == ["000660"]
    assert m["decision"]["view"] == "삼성전자를 조금 산다" and m["decision"]["name"] == mgr["name"] and m["decision"]["color"] == (ants.get(mgr["id"]) or {}).get("color", 0)
    assert [(o["code"], o["result"]) for o in m["decision"]["orders"]] == [("005930", "체결: 삼성전자 10주 매수"), ("000660", "거절: 갖고 있지 않은 종목")]


def test_a_follow_up_decision_points_back_to_the_morning_debate_and_a_solo_one_has_no_talk():
    a = acct()
    a["decisions"] = [
        {"at": "2026-12-02T11:30:00+09:00", "market": "kr", "why": "정기", "view": "그대로", "managerId": "", "debateAt": "2026-12-02T10:30:00+09:00", "orders": [], "results": [], "error": ""},
        {"at": "2026-12-02T12:30:00+09:00", "market": "us", "why": "직접 요청", "view": "혼자 판단", "managerId": "", "orders": [], "results": [], "error": "시간 초과"},
    ]
    items = company.meetings(a["id"])["items"]
    assert [m["kind"] for m in items] == ["solo", "follow"], "새것부터"
    assert items[1]["debateAt"] == "2026-12-02T10:30:00+09:00" and items[0]["decision"]["error"] == "시간 초과" and items[0]["why"] == "직접 요청"


def test_meetings_page_back_in_time():
    a = acct()
    a["decisions"] = [{"at": f"2026-12-{i:02d}T10:00:00+09:00", "market": "kr", "why": "정기", "view": f"판단 {i}", "orders": [], "results": [], "error": ""} for i in range(1, 8)]
    p1 = company.meetings(a["id"], limit=3)
    assert [m["decision"]["view"] for m in p1["items"]] == ["판단 7", "판단 6", "판단 5"] and p1["next"] == "2026-12-05T10:00:00+09:00"
    p2 = company.meetings(a["id"], before=p1["next"], limit=3)
    assert [m["decision"]["view"] for m in p2["items"]] == ["판단 4", "판단 3", "판단 2"] and p2["next"]
    p3 = company.meetings(a["id"], before=p2["next"], limit=3)
    assert [m["decision"]["view"] for m in p3["items"]] == ["판단 1"] and p3["next"] == ""


def test_the_live_departments_meetings_come_from_the_bots_record():
    autotrade.load()["decisions"] = [{"at": "2026-12-02T10:00:00+09:00", "why": "정기", "view": "지켜본다", "orders": [], "results": [], "error": "", "manager": "결정자", "managerId": "", "debate": [say("전략가", "strategist", "보합")], "block": []}]
    m = company.meetings("live")["items"][0]
    assert m["kind"] == "full" and m["talk"][0]["text"] == "보합" and m["market"] == "kr"


def test_the_bot_keeps_the_team_debate_in_its_decision_record(monkeypatch):
    """봇의 판단 기록에 팀 대화가 남는다 (회의 화면이 읽는다)"""
    import inspect

    assert '"debate", "debateAt"' in inspect.getsource(autotrade._decision_task)


def test_meetings_of_an_unknown_team_is_404():
    with pytest.raises(HTTPException) as e:
        company.meetings("없는팀")
    assert e.value.status_code == 404


# ---------- 검증 통과 알림 ----------
def test_the_ready_alert_comes_once_and_never_for_the_live_team(monkeypatch):
    sent = []

    async def tell(cat, text, buttons=None, silent=False):
        sent.append((cat, text))

    monkeypatch.setattr(notify, "tell", tell)
    a, b = acct(0), acct(1)
    monkeypatch.setattr(company, "checklist", lambda m: [{"key": "x", "label": "x", "need": "", "have": "", "state": "ok", "note": ""}])
    monkeypatch.setattr(company, "metrics", lambda acc, val=None: {**good(), "name": acc["name"]})
    company.promote(b["id"])
    assert run(company.notify_ready()) == [a["id"]]
    assert sent[0][0] == "team_ready" and a["name"] in sent[0][1] and a["readyAt"]
    assert run(company.notify_ready()) == [], "두 번 알리지 않는다"
    assert not b.get("readyAt"), "실전 부서 팀은 건너뜀"


def test_no_alert_while_a_check_is_unmet(monkeypatch):
    sent = []

    async def tell(cat, text, buttons=None, silent=False):
        sent.append(text)

    monkeypatch.setattr(notify, "tell", tell)
    harness.load()
    assert run(company.notify_ready()) == [] and sent == []


# ---------- 규칙 모음 ----------
def all_rows(rb):
    rows = []
    for s in rb["sections"]:
        rows += s.get("rows", [])
        for g in s.get("groups", []):
            rows += g["rows"]
    return rows


def test_the_rulebook_shows_the_real_values():
    harness.load()
    settings._save({**settings.load(), "orderLimit": 300_000, "dailyMaxOrders": 20, "dailyMaxAmount": 2_000_000})
    rb = company.rulebook()
    sec = {s["id"]: s for s in rb["sections"]}
    assert [s["id"] for s in rb["sections"]] == ["order", "bot", "stops", "iron", "paper", "criteria", "telegram", "mine"]
    order = {r["k"]: r["v"] for r in sec["order"]["rows"]}
    assert order["1회 주문 금액"] == "300,000원" and order["하루 주문 횟수"] == "20번" and order["하루 주문 총액"] == "2,000,000원"
    bot = {r["k"]: r["v"] for g in sec["bot"]["groups"] for r in g["rows"]}
    L = autotrade.limits()
    assert bot["운용금"] == "500,000원" and bot["하루 손실 한도 (평가 기준)"] == "10,000원" and bot["전량 청산 시작"] == L["flatFrom"]
    assert len([r for g in sec["bot"]["groups"] for r in g["rows"]]) == len(autotrade.FIELDS), "한도표 항목이 하나도 빠지지 않는다"
    assert {g["name"] for g in sec["bot"]["groups"]} == {f[3] for f in autotrade.FIELDS}


def test_the_rulebook_follows_changes():
    harness.load()
    autotrade.set_limits(PASSWORD, {"dailyLossWon": 7_000})
    settings.set_emergency(True)
    rb = company.rulebook()
    chips = {c["k"]: c for c in rb["chips"]}
    assert chips["비상 정지"]["tone"] == "bad" and "켜짐" in chips["비상 정지"]["v"]
    bot = {r["k"]: r for g in next(s for s in rb["sections"] if s["id"] == "bot")["groups"] for r in g["rows"]}
    assert bot["하루 손실 한도 (평가 기준)"]["v"] == "7,000원" and "기본값 10,000원" in bot["하루 손실 한도 (평가 기준)"]["note"]
    stops = {r["k"]: r["v"] for r in next(s for s in rb["sections"] if s["id"] == "stops")["rows"]}
    assert "7,000원" in stops["하루 손실이 한도에 닿음"]


def test_every_rule_row_says_who_decides_and_nothing_secret_leaks():
    rb = company.rulebook()
    rows = all_rows(rb)
    assert rows and all(r["who"] in company.WHO and r["k"] and r["v"] for r in rows)
    blob = json.dumps(rb, ensure_ascii=False)
    for secret in (PASSWORD, config.APP_PASSWORD_HASH, config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID):
        if secret:  # 시험 환경에서 비어 있는 값은 검사할 것이 없다
            assert str(secret) not in blob
    assert "password" not in blob.lower()
    assert {r["who"] for r in rows} == {"user", "ant", "code"}


def test_the_rulebook_lists_the_telegram_policy_and_the_check_lines():
    notify.save({"cats": {"news": True}})
    rb = company.rulebook()
    sec = {s["id"]: s for s in rb["sections"]}
    tg = {r["k"]: r["v"] for r in sec["telegram"]["rows"]}
    assert "보유 종목 뉴스" in tg["텔레그램으로 오는 것"] and "거래량 급증" in tg["앱에만 남는 것"] and "8%" in tg["큰 변동 기준"]
    crit = {r["k"]: r["v"] for r in sec["criteria"]["rows"]}
    assert crit["충분히 오래 지켜봤다"].startswith("28일") and crit["고점에서 크게 안 빠졌다"].startswith("-10")


# ---------- 화면 (API) ----------
def test_company_api_needs_a_login_and_returns_the_pieces(client):
    anon = TestClient(__import__("app.main", fromlist=["app"]).app)
    for path in ("/api/company", "/api/rulebook", "/api/teams/paper1/verify", "/api/teams/paper1/meetings"):
        assert anon.get(path).status_code == 401, path
    assert anon.post("/api/teams/paper1/promote", json={}).status_code == 401
    o = client.get("/api/company").json()
    assert {"live", "teams", "ants", "hq", "botMode"} <= set(o) and not {"bench", "resting"} & set(o)
    tid = o["teams"][0]["id"]
    assert client.get(f"/api/teams/{tid}/verify").json()["id"] == tid
    assert client.get(f"/api/teams/{tid}/meetings?limit=5").json()["items"] == []
    assert client.get("/api/teams/없는팀/verify").status_code == 404
    assert client.put(f"/api/teams/{tid}/name", json={"name": "새 이름"}).json() == {"name": "새 이름"}
    r = client.post(f"/api/teams/{tid}/promote", json={})
    assert r.status_code == 200 and r.json()["mode"] == "off"
    assert client.get("/api/rulebook").json()["sections"]


def test_status_carries_a_one_line_bot_summary(client):
    assert client.get("/api/status").json()["kis"]["bot"] == {"mode": "off", "halted": False, "why": "", "kind": ""}
    st = autotrade.load()
    st["mode"], st["halt"] = "live", {"kind": "bot", "at": "2026-12-02T10:00:00+09:00", "why": "주문 연속 실패 3번", "flat": False}
    assert client.get("/api/status").json()["kis"]["bot"] == {"mode": "live", "halted": True, "why": "주문 연속 실패 3번", "kind": "bot"}


# ---------- 화면 캐시 (폰이 옛 화면을 붙들던 문제) ----------
def test_index_is_always_revalidated_and_hashed_assets_are_kept_long(tmp_path):
    from app import main

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>새 화면</html>", "utf-8")
    (dist / "favicon.svg").write_text("<svg/>", "utf-8")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)", "utf-8")
    app2 = FastAPI()
    main.mount_static(app2, dist)
    c = TestClient(app2)
    for path in ("/", "/index.html", "/ants/가나다", "/favicon.svg"):
        r = c.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path
    r = c.get("/assets/index-abc123.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"] and "max-age=31536000" in r.headers["cache-control"]
    assert "cache-control" not in c.get("/assets/없는파일.js").headers or "immutable" not in c.get("/assets/없는파일.js").headers["cache-control"]
    # 화면 밖 파일은 안 내보낸다
    (tmp_path / "secret.txt").write_text("비밀", "utf-8")
    assert "비밀" not in c.get("/../secret.txt").text and "비밀" not in c.get("/%2e%2e/secret.txt").text


# ---------- 2026-12-07: 실전 성적 기록, 국내·미국 한 팀 ----------
def test_promote_gives_the_same_team_to_the_kr_and_us_bots():
    from app import autotrade_us

    a = acct()
    company.promote(a["id"])
    u = autotrade_us.load()
    assert u["teamFrom"] == a["id"] and u["mode"] == "off"
    live = asyncio.run(company.overview())["live"]
    assert live["us"]["same"] is True and live["us"]["mode"] == "off"


def test_promote_needs_the_password_when_only_the_us_bot_is_live():
    from app import autotrade_us

    a = acct()
    autotrade_us.load()["mode"] = "live"
    assert company.verify(a["id"])["promote"]["needPassword"] is True
    with pytest.raises(HTTPException):
        company.promote(a["id"])


@pytest.mark.parametrize("mod", ["kr", "us"])
def test_a_finished_bot_day_is_kept_as_one_history_row(mod):
    from app import autotrade_us

    m = autotrade if mod == "kr" else autotrade_us
    st = m.load()
    st["mode"] = "live"
    st["day"] = {"day": "2026-12-04", "start": 500000.0, "orders": 3, "buys": 1, "soft": False, "realized": 1200.0, "closed": 1}
    st["last"] = {"at": "2026-12-04T15:20:00+09:00", "equity": 503592.0, "pnlDay": 3592}
    m._close_day(st)
    m._close_day(st)  # 같은 날은 두 번 남지 않는다
    assert st["history"] == [{"day": "2026-12-04", "mode": "live", "start": 500000.0, "end": 503592.0, "pnl": 3592.0, "realized": 1200.0, "closed": 1, "orders": 3}]
    st["day"] = {"day": "2026-12-05", "start": None, "orders": 0, "buys": 0, "soft": False, "realized": 0.0, "closed": 0}
    m._close_day(st)  # 평가금을 한 번도 못 본 날은 남기지 않는다
    assert len(st["history"]) == 1


def test_team_cards_carry_the_next_meeting_line():
    o = asyncio.run(company.overview())
    assert all("next" in t and isinstance(t["next"], str) for t in o["teams"])


def test_demote_clears_both_bots_only_when_they_are_off():
    from app import autotrade_us

    a = acct()
    company.promote(a["id"])
    autotrade.load()["mode"] = "watch"
    with pytest.raises(HTTPException) as e:
        company.demote(a["id"])
    assert e.value.status_code == 409 and autotrade.load()["teamFrom"] == a["id"]
    autotrade.load()["mode"] = "off"
    company.demote(a["id"])
    assert not autotrade.load()["team"] and not autotrade_us.load()["team"]
    assert asyncio.run(company.overview())["live"] is None
    with pytest.raises(HTTPException) as e:
        company.demote(a["id"])
    assert e.value.status_code == 400

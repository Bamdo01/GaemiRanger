"""팀 연결(그래프, 2026-12-04): 누가 누구에게 의견을 넘기나. 가짜 시세·가짜 AI 로.

지킬 것: 연결을 안 고친 팀은 예전과 똑같이 앞사람 의견을 모두 읽는다 / 연결이 없으면 읽지 못한다 /
되돌아가는 연결·결정자에서 나가는 연결·팀 밖 개미는 거절 / 실전 부서의 연결은 못 고침 / 리스크 반대는 연결과 상관없이 그대로.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import ai, harness, market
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
    monkeypatch.setitem(market.indices, "sp500", {"id": "sp500", "name": "S&P 500", "value": 5100.0, "prev": 5050})


def run(c):
    return asyncio.run(c)


def team_a():
    return harness.load()["accounts"][1]


def meet(monkeypatch, a):
    """회의를 한 번 열고 (개미 이름 → 그 개미가 받은 글) 를 돌려준다"""
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(ai, "ask_system", make_ai(None, None, [lambda s, p: (seen.append((s, p)) or None)]))
    rec = run(harness.decide(a, "us", "시험"))
    assert not rec["error"], rec["error"]
    got = {}
    for m in harness.team_of(a):
        for s, p in seen:
            if f"'{harness.agent_name(m)}'라는 개미" in s:
                got.setdefault(harness.agent_name(m), p)
    return rec, got


def test_default_graph_is_everyone_reads_everyone_before(monkeypatch):
    a = team_a()
    g = harness.graph_of(a)
    assert not g["custom"]
    team = harness.team_of(a)
    order = [m["id"] for m in harness.speak_order(a)]
    assert order == [m["id"] for m in harness._speak_default(team)]  # 예전 순서 그대로
    rec, got = meet(monkeypatch, a)
    names = [s["name"] for s in rec["debate"]]
    for i, n in enumerate(names):
        for before in names[:i]:
            assert f"- {before}:" in got[n], (n, before)  # 앞사람 의견을 모두 읽음, 믿음 표시 없음
        assert "[믿음" not in got[n]


def test_no_edge_means_no_reading_and_trust_is_labeled(monkeypatch):
    a = team_a()
    team = harness.team_of(a)
    strat = next(m for m in team if m["role"] == "strategist")
    risk = next(m for m in team if m["role"] == "risk")
    mgr = next(m for m in team if m["role"] == "manager")
    harness.set_graph(a, [{"from": strat["id"], "to": mgr["id"], "w": 3}])  # 리스크에게 오는 연결 없음
    rec, got = meet(monkeypatch, a)
    assert "[앞선 팀원 의견]" not in got[harness.agent_name(risk)]  # 혼자 판단
    assert f"{harness.agent_name(strat)} [믿음 높음]:" in got[harness.agent_name(mgr)]
    others = [harness.agent_name(m) for m in team if m["role"] not in ("strategist", "manager")]
    assert all(f"- {n}" not in got[harness.agent_name(mgr)] for n in others)
    assert harness.graph_of(a)["custom"]


def test_manager_with_no_incoming_edge_still_reads_all(monkeypatch):
    a = team_a()
    harness.set_graph(a, [])
    rec, got = meet(monkeypatch, a)
    mgr = next(m for m in harness.team_of(a) if m["role"] == "manager")
    assert all(f"- {s['name']}:" in got[harness.agent_name(mgr)] for s in rec["debate"])


def test_risk_block_is_not_changed_by_the_graph(monkeypatch):
    a = team_a()
    harness.set_graph(a, [])
    rec, _ = meet(monkeypatch, a)
    assert "QQQ" in a["debate"]["us"]["block"]  # 가짜 리스크 개미가 막은 종목은 연결과 상관없이 그대로


def test_graph_validation():
    a = team_a()
    team = harness.team_of(a)
    ids = {m["role"]: m["id"] for m in team}
    s, an, r, g = ids["strategist"], ids["analyst"], ids["risk"], ids["manager"]
    bad = [
        ([{"from": s, "to": s, "w": 2}], "자기 자신"),
        ([{"from": g, "to": s, "w": 2}], "최종 결정자"),
        ([{"from": s, "to": "없는개미", "w": 2}], "없는 개미"),
        ([{"from": s, "to": an, "w": 4}], "믿음"),
        ([{"from": s, "to": an, "w": 2}, {"from": s, "to": an, "w": 3}], "두 번"),
        ([{"from": s, "to": an, "w": 2}, {"from": an, "to": r, "w": 2}, {"from": r, "to": s, "w": 2}], "되돌아"),
        ("edges", "올바르지"),
    ]
    for raw, why in bad:
        with pytest.raises(ValueError, match=why):
            harness.check_graph(team, raw)
    assert harness.check_graph(team, [{"from": s, "to": an, "w": 1}]) == [{"from": s, "to": an, "w": 1}]


def test_speak_order_follows_edges(monkeypatch):
    a = team_a()
    team = harness.team_of(a)
    ids = {m["role"]: m["id"] for m in team}
    harness.set_graph(a, [{"from": ids["risk"], "to": ids["strategist"], "w": 2}])  # 리스크가 먼저 말하고 전략가가 읽는다
    order = [m["id"] for m in harness.speak_order(a)]
    assert order.index(ids["risk"]) < order.index(ids["strategist"])
    harness.set_graph(a, None)
    assert not harness.graph_of(a)["custom"]


def test_graph_api(client):
    o = client.get("/api/company").json()
    tid = next(t["id"] for t in o["teams"] if len(t["members"]) > 1)
    g = client.get(f"/api/teams/{tid}/graph").json()
    assert g["editable"] and not g["custom"] and g["nodes"] and g["edges"] and g["order"][-1] in {n["id"] for n in g["nodes"] if n["role"] == "manager"}
    an = next(n["id"] for n in g["nodes"] if n["role"] == "analyst")
    st = next(n["id"] for n in g["nodes"] if n["role"] == "strategist")
    r = client.put(f"/api/teams/{tid}/graph", json={"edges": [{"from": st, "to": an, "w": 3}]})
    assert r.status_code == 200 and r.json()["custom"] and r.json()["edges"] == [{"from": st, "to": an, "w": 3}]
    assert client.put(f"/api/teams/{tid}/graph", json={"edges": [{"from": an, "to": an, "w": 2}]}).status_code == 400
    assert client.put(f"/api/teams/{tid}/graph", json={"edges": None}).json()["custom"] is False
    assert client.get("/api/teams/없는팀/graph").status_code == 404
    anon = TestClient(__import__("app.main", fromlist=["app"]).app)
    assert anon.get(f"/api/teams/{tid}/graph").status_code in (401, 403)


# ---------- 사장 한마디 ----------
def test_boss_note_reaches_the_meeting_but_cannot_change_rules(monkeypatch):
    a = team_a()
    harness.add_boss_note(a, "오늘은 반도체 말고 방어주만 보자")
    assert "방어주" in harness.boss_note_text(a)
    rec, got = meet(monkeypatch, a)
    assert all("[사장 한마디" in p and "방어주" in p for p in got.values())
    with pytest.raises(ValueError):
        harness.add_boss_note(a, "   ")
    assert len(harness.add_boss_note(a, "가" * 500)["text"]) == 200


def test_old_boss_note_is_not_shown(monkeypatch):
    a = team_a()
    a["bossNotes"] = [{"at": "2020-01-01T09:00:00+09:00", "text": "옛날 이야기"}]
    assert harness.boss_note_text(a) == ""


def test_notes_api(client):
    tid = next(t["id"] for t in client.get("/api/company").json()["teams"] if len(t["members"]) > 1)
    assert client.get(f"/api/teams/{tid}/notes").json()["items"] == []
    r = client.post(f"/api/teams/{tid}/notes", json={"text": "조심해서"})
    assert r.status_code == 200 and r.json()["text"] == "조심해서"
    assert client.get(f"/api/teams/{tid}/notes").json()["items"][-1]["text"] == "조심해서"
    assert client.post(f"/api/teams/{tid}/notes", json={"text": " "}).status_code == 400
    assert client.get("/api/teams/없는팀/notes").status_code == 404


def test_manager_replies_to_boss_note(monkeypatch):
    a = team_a()
    seen: list[str] = []
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ai, "ask_system", make_ai(None, None, [lambda s, p: (seen.append(s) or "알겠습니다. 방어주 위주로 보겠지만 한도는 그대로입니다.") if "[사장 답장]" in s else None]))
    n = harness.add_boss_note(a, "방어주만 보자")
    r = run(harness.reply_boss_note(a, n))
    mgr = next(m for m in harness.team_of(a) if m["role"] == "manager")
    assert r and r["who"] == mgr["id"] and "한도" in r["text"]
    assert a["bossNotes"][-1]["reply"]["text"] == r["text"]
    assert f"'{harness.agent_name(mgr)}'" in seen[0]


def test_note_is_kept_when_ai_fails_or_missing(monkeypatch):
    a = team_a()
    n = harness.add_boss_note(a, "조심해서")
    monkeypatch.setattr(ai, "configured", lambda: False)
    assert run(harness.reply_boss_note(a, n)) is None

    async def boom(*_a, **_k):
        raise RuntimeError("한도")

    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ai, "ask_system", boom)
    assert run(harness.reply_boss_note(a, n)) is None
    assert "reply" not in a["bossNotes"][-1] and a["bossNotes"][-1]["text"] == "조심해서"


def test_notes_api_returns_reply(client, monkeypatch):
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ai, "ask_system", make_ai(None, None, [lambda s, p: "받았습니다." if "[사장 답장]" in s else None]))
    tid = next(t["id"] for t in client.get("/api/company").json()["teams"] if len(t["members"]) > 1)
    r = client.post(f"/api/teams/{tid}/notes", json={"text": "조심해서"}).json()
    assert r["reply"]["text"] == "받았습니다."
    assert client.get(f"/api/teams/{tid}/notes").json()["items"][-1]["reply"]["name"]

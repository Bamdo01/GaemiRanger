"""개미 프로필 칸 시험 (A1): 한 줄 소개·맡은 일·성격·말투·배경·좋아하는 것·싫어하는 것·위험 성향·얼굴 꾸미기.

옛 개미(칸이 없는 것)가 그대로 동작하는지, 칸이 지시문에 들어가는지(토론용과 대화용이 다름), 길이가 잘리는지를 본다.
"""

import asyncio

import pytest

from app import ai, ants, harness
from tools.fakes import make_ai

BASE = {"name": "시험 개미", "role": "analyst", "persona": "neutral", "temper": "mid"}


def run(c):
    return asyncio.run(c)


def make(**kw) -> dict:
    harness.load()
    return ants.create({**BASE, **kw})


# ---------- 칸 검사 ----------
def test_text_fields_are_cut_to_limit():
    a = make(**{k: "가" * 900 for k in ants.TEXT_FIELDS})
    for k in ants.TEXT_FIELDS:
        assert len(a[k]) == ants.LIMITS[k], k
    assert ants.LIMITS["personality"] == 500 and ants.LIMITS["philosophy"] == 500 and ants.LIMITS["tagline"] == 40


def test_tags_are_normalized():
    a = make(likes=" 커피, 산책 ,커피,,  ", dislikes=[f"싫은것{i}" + "가" * 30 for i in range(12)])
    assert a["likes"] == ["커피", "산책"]
    assert len(a["dislikes"]) == ants.TAG_MAX and all(len(x) <= ants.TAG_LEN for x in a["dislikes"])
    with pytest.raises(ValueError):
        ants.check({**BASE, "likes": 5})


@pytest.mark.parametrize("risk,temper", [(0, "cons"), (33, "cons"), (34, "mid"), (66, "mid"), (67, "aggr"), (100, "aggr"), (-5, "cons"), (150, "aggr")])
def test_risk_sets_temper(risk, temper):
    c = ants.check({"name": "위험 개미", "role": "analyst", "persona": "neutral", "risk": risk})  # temper 없이도 된다
    assert c["temper"] == temper and c["risk"] == max(0, min(100, risk))


def test_bad_risk_and_face_rejected():
    with pytest.raises(ValueError):
        ants.check({**BASE, "risk": "abc"})
    with pytest.raises(ValueError):
        ants.check({**BASE, "face": {"acc": "wizard-hat"}})
    with pytest.raises(ValueError):
        ants.check({**BASE, "face": {"mood": "angry"}})
    assert ants.check(BASE)["face"] == {"acc": "auto", "mood": "auto"}


def test_update_keeps_risk_unless_temper_really_changes():
    a = make(risk=20)
    assert a["temper"] == "cons" and a["risk"] == 20
    ants.update(a, {"temper": "cons", "motto": "그대로"})  # 옛 입력 칸이 성향을 그대로 보내도 숫자는 남는다
    assert a["risk"] == 20
    ants.update(a, {"temper": "aggr"})  # 성향을 실제로 바꾸면 예전 숫자는 지운다
    assert "risk" not in a and a["temper"] == "aggr"
    ants.update(a, {"risk": 10})
    assert a["risk"] == 10 and a["temper"] == "cons"


# ---------- 옛 개미 ----------
def test_old_ants_without_new_fields_still_work():
    harness.load()
    old = [x for x in ants.all_() if x["by"] != "개발자"]  # 개발자 봇(bots.py)은 새 칸이 있는 채로 생긴다
    assert len(old) == 6
    for x in old:  # 새 칸이 없던 때의 모양으로 되돌린다
        for k in (*ants.TEXT_FIELDS[1:], "likes", "dislikes", "risk", "face"):
            x.pop(k, None)
    v = ants.view(old[0])
    assert v["tagline"] == "" and v["job"] == "" and v["likes"] == [] and v["face"] == {"acc": "auto", "mood": "auto"}
    assert v["riskSet"] is False and v["risk"] == ants.RISK_OF_TEMPER[old[0]["temper"]]
    for a in harness.data["accounts"][:2]:
        for m in harness.team_of(a):
            assert m["risk"] is None and m["job"] == ""
            s = harness._agent_system(a, m, "us")
            assert "맡은 일" not in s and "위험 성향" not in s  # 새 칸이 없으면 새 줄도 없다
    assert harness.solo_system(harness.data["accounts"][0], harness.team_of(harness.data["accounts"][0])[0])


# ---------- 지시문 ----------
def _member(a: dict) -> dict:
    return ants.resolve(a["team"][0])


def test_debate_prompt_gets_short_profile_only():
    harness.load()
    team = harness.data["accounts"][1]
    x = ants.get(team["team"][1]["ant"])
    ants.update(x, {"job": "삼성전자 실적만 본다", "personality": "가" * 150 + "끝표시" + "나" * 400, "voice": "반말 짧게", "motto": "일단 본다", "risk": 25,
                    "tagline": "한줄소개표시", "backstory": "배경표시", "likes": ["좋아표시"], "dislikes": ["싫어표시"]})
    s = harness._agent_system(team, ants.resolve({"ant": x["id"]}), "us")
    assert "맡은 일: 삼성전자 실적만 본다" in s and "말투: 반말 짧게" in s and "말버릇: 일단 본다" in s and "위험 성향: 25/100" in s
    assert "끝표시" in s and "나" * 100 not in s, "성격은 앞 200자만"
    for hidden in ("한줄소개표시", "배경표시", "좋아표시", "싫어표시"):
        assert hidden not in s, f"토론 지시문에 {hidden} 이 들어감"


def test_full_profile_text_has_every_field():
    x = make(tagline="한줄소개표시", job="맡은일표시", personality="가" * 150 + "끝표시" + "나" * 400, voice="말투표시", backstory="배경표시", likes=["좋아표시"], dislikes=["싫어표시"], risk=80)
    m = ants.resolve({"ant": x["id"]})
    full = ants.profile_text(m, full=True)
    for k in ("한줄소개표시", "맡은일표시", "말투표시", "배경표시", "좋아표시", "싫어표시", "위험 성향: 80/100", "나" * 300):
        assert k in full, k
    short = ants.profile_text(m)
    assert "한줄소개표시" not in short and "배경표시" not in short and "나" * 100 not in short


def test_solo_prompt_has_profile():
    harness.load()
    solo = harness.data["accounts"][0]
    x = ants.get(solo["team"][0]["ant"])
    ants.update(x, {"job": "혼자 다 본다", "voice": "느긋하게"})
    s = harness.solo_system(solo, ants.resolve({"ant": x["id"]}))
    assert "맡은 일: 혼자 다 본다" in s and "말투: 느긋하게" in s


def test_new_fields_reach_the_ai_during_a_team_decision(monkeypatch):
    systems: list[str] = []
    monkeypatch.setattr(ai, "ask_system", make_ai(systems))
    monkeypatch.setattr(harness, "session_open", lambda asset: True)
    monkeypatch.setattr(harness, "in_universe", lambda asset, code, wide=False: True)

    async def price_of(asset, code):
        return 100.0, code

    async def ctx(a, mkt):
        return "[시험 데이터]"

    monkeypatch.setattr(harness, "price_of", price_of)
    monkeypatch.setattr(harness, "_context", ctx)
    harness.load()
    team = harness.data["accounts"][1]
    ants.update(ants.get(team["team"][1]["ant"]), {"job": "반도체만 본다고 외치는 일", "voice": "느낌표를 많이"})
    rec = run(harness.decide(team, "us", "시험"))
    assert not rec["error"], rec["error"]
    assert any("반도체만 본다고 외치는 일" in s and "느낌표를 많이" in s for s in systems)


# ---------- AI 로 채우기 ----------
def test_generate_fills_every_new_field(monkeypatch):
    harness.load()
    monkeypatch.setattr(ai, "ask_system", make_ai())
    d = run(ants.generate("배당주 좋아하는 개미"))
    for k in ("tagline", "job", "personality", "voice", "backstory", "motto", "philosophy"):
        assert d[k], k
    assert d["likes"] and d["dislikes"] and d["risk"] == 25 and d["temper"] == "cons"
    assert d["face"] == {"acc": "auto", "mood": "auto"}
    assert ants.create(d)["tagline"] == d["tagline"]


def test_generate_one_field_again(monkeypatch):
    harness.load()
    monkeypatch.setattr(ai, "ask_system", make_ai())
    assert run(ants.generate("", field="voice", draft={"name": "x"})) == {"voice": "반말, 짧게"}
    assert run(ants.generate("", field="likes")) == {"likes": ["커피", "산책"]}
    assert run(ants.generate("", field="risk")) == {"risk": 70, "temper": "aggr"}
    with pytest.raises(ValueError):
        run(ants.generate("", field="role"))  # 역할은 AI 가 바꾸지 않는다


def test_generate_field_missing_in_answer(monkeypatch):
    harness.load()

    async def ask(system, prompt, max_tokens=1500):
        return '{"other": "x"}'

    monkeypatch.setattr(ai, "ask_system", ask)
    with pytest.raises(ValueError):
        run(ants.generate("", field="voice"))


# ---------- API ----------
def test_api_create_update_and_generate(client, monkeypatch):
    monkeypatch.setattr(ai, "ask_system", make_ai())
    monkeypatch.setattr(ai, "configured", lambda: True)
    r = client.post("/api/ants", json={**BASE, "temper": None, "tagline": "소개", "personality": "차분함", "likes": ["커피"], "risk": 90, "face": {"acc": "crown", "mood": "grin"}})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["temper"] == "aggr" and v["risk"] == 90 and v["riskSet"] and v["face"] == {"acc": "crown", "mood": "grin"} and v["likes"] == ["커피"]
    r = client.put(f"/api/ants/{v['id']}", json={"voice": "느릿하게", "tagline": "새 소개"})
    assert r.status_code == 200 and r.json()["voice"] == "느릿하게" and r.json()["risk"] == 90
    assert client.put(f"/api/ants/{v['id']}", json={"face": {"acc": "wizard"}}).status_code == 400
    assert client.put(f"/api/ants/{v['id']}", json={"risk": "abc"}).status_code == 422  # 숫자가 아니면 받지 않음
    g = client.post("/api/ants/generate", json={"hint": "다시", "field": "personality", "draft": {"name": "x"}})
    assert g.status_code == 200 and g.json() == {"personality": "다시 만든 성격"}
    assert client.post("/api/ants/generate", json={"hint": "", "field": "role"}).status_code == 400


def test_role_change_keeps_every_team_valid(client):
    harness.load()
    by = {x["name"]: x for x in harness.data["ants"]}
    # 팀의 최종 결정자·혼자 개미의 역할은 바꿀 수 없다 (그 팀에 결정자가 없어짐)
    for name in ("결정 개미", "혼자 개미"):
        with pytest.raises(ValueError, match="최종 결정자"):
            ants.update(by[name], {"role": "analyst"})
    assert by["결정 개미"]["role"] == "manager"
    # 분석가끼리 바꾸는 건 된다. 팀 밖 개미는 얼마든지
    ants.update(by["버핏 개미"], {"role": "strategist"})
    assert by["버핏 개미"]["role"] == "strategist"
    free = ants.create({**BASE, "name": "팀 밖 개미", "role": "manager"})
    ants.update(free, {"role": "risk"})
    assert free["role"] == "risk"
    r = client.put(f"/api/ants/{by['결정 개미']['id']}", json={"role": "analyst"})
    assert r.status_code == 400 and "최종 결정자" in r.json()["detail"]

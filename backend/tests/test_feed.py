"""개미 소식 (A2): 저장하는 소식 + 기존 토론 발언·판단·복기를 합쳐 시간 역순으로"""

import asyncio

import pytest

from app import ants, harness


def run(c):
    return asyncio.run(c)


def test_add_feed_basics():
    harness.load()
    a = ants.all_()[0]
    x = ants.add_feed(a, "chat_user", "안녕")
    y = ants.add_feed(a, "chat_ant", "응", routineId="r1")
    assert x["id"] < y["id"] and x["kind"] == "chat_user" and y["routineId"] == "r1" and x["at"]
    with pytest.raises(ValueError):
        ants.add_feed(a, "say", "토론 발언은 직접 저장하지 않는다")


def test_feed_is_capped_keeping_the_newest():
    harness.load()
    a = ants.all_()[0]
    for i in range(ants.FEED_MAX + 20):
        ants.add_feed(a, "system", f"n{i}")
    assert len(a["feed"]) == ants.FEED_MAX
    assert a["feed"][-1]["text"] == f"n{ants.FEED_MAX + 19}" and a["feed"][0]["text"] == "n20"


def test_pages_cover_everything_once(fake_harness):
    harness.load()
    a = ants.all_()[0]
    for i in range(7):
        ants.add_feed(a, "system", f"소식{i}")
    everything = ants.feed_page(a, limit=100)["items"]
    got, cursor = [], ""
    for _ in range(10):
        page = ants.feed_page(a, cursor, 3)
        got += page["items"]
        cursor = page["next"]
        if not cursor:
            break
    assert [x["id"] for x in got] == [x["id"] for x in everything], "쪽을 넘겨 모으면 전체와 같아야 한다 (빠지거나 겹치지 않게)"
    assert [x["text"] for x in everything][:7] == [f"소식{i}" for i in range(6, -1, -1)]
    assert ants.feed_page(a, limit=0)["items"] and len(ants.feed_page(a, limit=1000)["items"]) <= 100


def test_feed_merges_debate_decisions_and_reviews(fake_harness):
    harness.load()
    solo, team = harness.data["accounts"][:2]
    by = {x["name"]: x for x in harness.data["ants"]}
    run(harness.decide(solo, "us", "시험"))
    run(harness.decide(team, "us", "시험"))
    ants.add_feed(by["버핏 개미"], "chat_user", "요즘 어때?")
    by["버핏 개미"].setdefault("log", []).append({"at": harness._iso(), "added": ["새 교훈"], "removed": [], "note": "복기 메모", "hit": 60, "n": 5})

    kinds = lambda name: {x["kind"] for x in ants.feed_page(by[name], limit=100)["items"]}
    assert "decision" in kinds("혼자 개미")  # 혼자 판단한 개미는 자기 결정이 소식으로
    assert "decision" in kinds("결정 개미") and "say" in kinds("버핏 개미") and "say" in kinds("달리오 개미")
    assert {"say", "chat_user", "review"} <= kinds("버핏 개미")
    items = ants.feed_page(by["버핏 개미"], limit=100)["items"]
    assert [(x["at"], x["id"]) for x in items] == sorted(((x["at"], x["id"]) for x in items), reverse=True), "새것부터"
    say = next(x for x in items if x["kind"] == "say")
    assert say["account"] == team["name"] and say["market"] == "us" and say["text"]
    rev = next(x for x in items if x["kind"] == "review")
    assert rev["added"] == ["새 교훈"] and rev["text"] == "복기 메모"
    dec = next(x for x in ants.feed_page(by["결정 개미"], limit=100)["items"] if x["kind"] == "decision")
    assert dec["orders"] and dec["results"]


def test_last_feed_and_view(fake_harness):
    harness.load()
    solo = harness.data["accounts"][0]
    fresh = ants.create({"name": "새 개미", "role": "analyst", "persona": "neutral", "temper": "mid"})
    assert ants.last_feed(fresh) is None
    ants.add_feed(fresh, "chat_ant", "가" * 200)
    last = ants.last_feed(fresh)
    assert last["kind"] == "chat_ant" and len(last["text"]) == 80
    run(harness.decide(solo, "us", "시험"))
    v = run(harness.view())
    mine = next(x for x in v["ants"] if x["name"] == "혼자 개미")
    assert mine["last"]["kind"] == "decision" and mine["last"]["text"]
    assert next(x for x in v["ants"] if x["name"] == "새 개미")["last"]["text"].startswith("가")


def test_feed_api(client):
    harness.load()
    a = ants.all_()[0]
    for i in range(5):
        ants.add_feed(a, "system", f"소식{i}")
    r = client.get(f"/api/ants/{a['id']}/feed?limit=2")
    assert r.status_code == 200
    d = r.json()
    assert [x["text"] for x in d["items"]] == ["소식4", "소식3"] and d["next"]
    r2 = client.get(f"/api/ants/{a['id']}/feed", params={"limit": 2, "before": d["next"]}).json()
    assert [x["text"] for x in r2["items"]] == ["소식2", "소식1"]
    assert client.get("/api/ants/없는개미/feed").status_code == 404
    assert client.get(f"/api/ants/{a['id']}/feed?before=쓰레기").status_code == 200  # 이상한 값도 죽지 않는다

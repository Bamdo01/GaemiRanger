"""인구신 개미: 유튜브 채널 새 영상 제목을 가져와 그 스킬의 회의 세션에만 붙인다 (2026-12-17 사용자)"""

import asyncio
import time

from app import ants, bots, feeds, harness

XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
 <title>전인구경제연구소</title>
 <entry><title>코스피 더 빠집니다</title><published>2026-12-16T23:42:20+00:00</published></entry>
 <entry><title>현금 들고 기다리세요</title><published>2026-12-17T05:16:12+00:00</published></entry>
</feed>"""


def run(c):
    return asyncio.run(c)


def test_parse_keeps_video_titles_newest_first_without_the_channel_title():
    items = feeds.parse(XML)
    assert [x["title"] for x in items] == ["현금 들고 기다리세요", "코스피 더 빠집니다"]


def test_recent_uses_the_saved_list_within_three_hours_and_survives_a_failure(monkeypatch):
    calls = []

    class Resp:
        text, content = XML, XML.encode()

        def raise_for_status(self):
            pass

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def get(self, url):
            calls.append(url)
            return Resp()

    monkeypatch.setattr(feeds.httpx, "AsyncClient", Client)
    assert len(run(feeds.recent("C1"))) == 2
    assert len(run(feeds.recent("C1"))) == 2 and len(calls) == 1  # 3시간 안이면 다시 안 가져온다

    class Broken(Client):
        async def get(self, url):
            raise OSError("끊김")

    monkeypatch.setattr(feeds.httpx, "AsyncClient", Broken)
    feeds._load()["C1"]["at"] = time.time() - feeds.EVERY - 1
    assert len(run(feeds.recent("C1"))) == 2  # 실패하면 지난 목록
    assert feeds.cached("C1")["error"] == "OSError"


def test_no_titles_means_the_skill_is_told_not_to_make_things_up():
    assert "지어내지 말고" in feeds.block("채널", [])


def test_the_skill_is_made_with_its_channel_and_only_it_reads_titles(monkeypatch):
    harness.load()
    ant = ants.get_by_name("인구신 개미")
    assert ant and ant["channel"]["name"] == "전인구경제연구소" and ant["role"] == "strategist"

    async def fake_recent(cid):
        assert cid == ant["channel"]["id"]
        return feeds.parse(XML)

    monkeypatch.setattr(feeds, "recent", fake_recent)
    me = ants.resolve({"ant": ant["id"]})
    other = ants.resolve({"ant": ants.get_by_name("리스크 가드")["id"]})
    assert "현금 들고 기다리세요" in run(harness._feed_text(me))
    assert run(harness._feed_text(other)) == ""


def test_an_old_skill_without_a_channel_gets_it_on_restart():
    data = harness.load()
    ant = ants.get_by_name("인구신 개미")
    ant.pop("channel")
    assert "인구신 개미" in bots.sync(data)
    assert ant["channel"]["id"] == "UCznImSIaxZR7fdLCICLdgaQ"

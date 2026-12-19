"""비서: 세션 하나를 이어 가고(--resume), 길어지면 요약하고 새 세션으로 (2026-12-19)"""
import asyncio

import pytest

from app import ai, assistant


class FakeClaude:
    """ai._claude_code 대신. 부른 세션·이어 쓰기 여부와 받은 글을 남긴다"""

    def __init__(self, reply="네", fail=False):
        self.calls = []
        self.reply = reply
        self.fail = fail

    async def __call__(self, system, msgs, session=None, resume=False):
        self.calls.append({"session": session, "resume": resume, "prompt": msgs[-1]["content"]})
        if self.fail:
            yield "\n[AI 오류: 막힘]"
            return
        yield self.reply


@pytest.fixture
def fake(monkeypatch):
    f = FakeClaude()
    monkeypatch.setattr(ai, "_claude_code", f)
    monkeypatch.setattr(ai, "backend", lambda: "claude-code")
    monkeypatch.setattr(ai, "configured", lambda: True)
    return f


def say(text, ctx="- 국내 자동매매: 꺼짐", page="/market"):
    async def run():
        return "".join([t async for t in assistant.chat(text, page, ctx)])

    return asyncio.run(run())


def test_first_call_starts_session_then_resumes_same_one(fake):
    assert say("안녕") == "네"
    assert say("아까 뭐라고 했지?") == "네"
    a, b = fake.calls
    assert a["session"] and not a["resume"]
    assert b["session"] == a["session"] and b["resume"]
    assert "[지금 상태]" in b["prompt"] and "/market" in b["prompt"] and "아까 뭐라고 했지?" in b["prompt"]
    v = assistant.view()
    assert [m["role"] for m in v["messages"]] == ["user", "assistant", "user", "assistant"]


def test_session_survives_restart(fake):
    say("안녕")
    first = fake.calls[0]["session"]
    assistant.reset_for_tests()  # 서버 재시작: 메모리를 비우고 파일에서 다시 읽는다
    say("나 기억해?")
    assert fake.calls[1]["session"] == first and fake.calls[1]["resume"]


def test_failed_first_answer_does_not_keep_a_broken_session(fake):
    fake.fail = True
    say("안녕")
    assert assistant.load()["session"] is None
    fake.fail = False
    say("다시")
    assert not fake.calls[1]["resume"]


def test_long_session_is_summarized_into_a_new_one(fake, monkeypatch):
    monkeypatch.setattr(assistant, "LIMIT_CHARS", 50)
    fake.reply = "- 사용자는 배당주를 좋아함"
    say("배당주가 좋아. 길게 " + "가" * 60)
    old = fake.calls[0]["session"]
    st = assistant.load()
    assert st["session"] is None and st["chars"] == 0 and "배당주" in st["summary"]
    assert fake.calls[1]["session"] == old and fake.calls[1]["resume"]  # 요약은 그 세션에게 받는다
    fake.reply = "네"
    say("이어서")
    new = fake.calls[2]
    assert new["session"] != old and not new["resume"] and "[앞 세션 요약]" in new["prompt"]
    assert any(m["role"] == "note" for m in assistant.view()["messages"])


def test_api_needs_login_and_text(client, fake):
    assert client.post("/api/assistant", json={"text": "  "}).status_code == 400
    r = client.post("/api/assistant", json={"text": "내 계좌 어때?", "page": "/ants"})
    assert r.status_code == 200 and r.text == "네"
    assert "국내 자동매매" in fake.calls[0]["prompt"] and "[계좌·팀]" in fake.calls[0]["prompt"]
    v = client.get("/api/assistant").json()
    assert v["messages"][-1]["text"] == "네" and v["limit"] == assistant.LIMIT_CHARS

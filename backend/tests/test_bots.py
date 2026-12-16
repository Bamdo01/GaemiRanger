"""개발자가 더하는 봇 (bots.py): 서버가 켜질 때 없는 봇만 만들고, 있는 봇은 건드리지 않는다"""

from app import ants, bots, harness


def test_registry_bots_are_created_once_and_valid():
    d = harness.load()
    names = {a["name"] for a in d["ants"]}
    for b in bots.BOTS:
        assert b["name"] in names
        ants.check(dict(b))  # 칸이 검사를 통과한다
    n = len(d["ants"])
    assert bots.sync(d) == []
    assert len(d["ants"]) == n
    made = [a for a in d["ants"] if a["by"] == "개발자"]
    assert len(made) == len(bots.BOTS) and all(a["status"] == "active" for a in made)


def test_user_edits_are_kept():
    d = harness.load()
    a = ants.get_by_name(bots.BOTS[0]["name"])
    ants.update(a, {"tagline": "내가 고친 소개"})
    bots.sync(d)
    assert ants.get_by_name(bots.BOTS[0]["name"])["tagline"] == "내가 고친 소개"


def test_a_bad_registry_line_is_skipped_not_fatal(monkeypatch, caplog):
    """BOTS 에 잘못된 줄이 있어도 서버(harness.load)는 뜨고, 좋은 줄은 만들어진다"""
    d = harness.load()
    good = {**bots.BOTS[0], "name": "시험 좋은 봇"}
    bad_value = {**bots.BOTS[0], "name": "시험 나쁜 봇", "role": "없는역할"}
    bad_key = {"name": "시험 칸 없는 봇"}
    monkeypatch.setattr(bots, "BOTS", [bad_value, bad_key, good])
    with caplog.at_level("ERROR"):
        made = bots.sync(d)
    assert made == ["시험 좋은 봇"]
    assert ants.get_by_name("시험 좋은 봇")["by"] == "개발자"
    assert ants.get_by_name("시험 나쁜 봇") is None
    assert "건너뜁니다" in caplog.text


def test_a_removed_registry_line_does_not_delete_the_bot(monkeypatch):
    """목록에서 지워도 이미 생긴 봇(과 그 기록)은 그대로"""
    d = harness.load()
    name = bots.BOTS[0]["name"]
    monkeypatch.setattr(bots, "BOTS", bots.BOTS[1:])
    bots.sync(d)
    assert ants.get_by_name(name) is not None


def test_same_name_bot_by_the_user_is_not_duplicated():
    """같은 이름을 사용자가 이미 쓰고 있으면 새로 만들지 않는다"""
    d = harness.load()
    a = ants.get_by_name(bots.BOTS[1]["name"])
    a["by"] = "사용자"
    n = len(d["ants"])
    assert bots.sync(d) == []
    assert len(d["ants"]) == n and ants.get_by_name(bots.BOTS[1]["name"])["by"] == "사용자"

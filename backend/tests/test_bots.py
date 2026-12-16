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

"""지켜보기 시작 (2026-12-08): 새 팀은 꺼진 채 만들고, 금액을 넣어야 돈다. 다시 시작해도 옛 기록은 보관한다."""

import asyncio

import pytest

from app import company, evolve, harness


def make(client, name="새 팀"):
    ids = [m["id"] for m in harness.team_of(harness.load()["accounts"][1])]
    r = client.post("/api/harness", json={"name": name, "ants": ids})
    assert r.status_code == 200, r.text
    return harness.account(r.json()["id"])


def test_a_new_team_waits_for_an_amount(client):
    a = make(client)
    assert a["enabled"] is False and a["pending"] is True
    assert client.post(f"/api/harness/{a['id']}/enabled", json={"on": True}).status_code == 409
    over = asyncio.run(company.overview())
    card = next(t for t in over["teams"] if t["id"] == a["id"])
    assert card["pending"] is True
    assert a["id"] not in [r["tid"] for r in asyncio.run(company.today())["rank"]], "시작 전 팀은 순위에 없다"


def test_starting_sets_the_amount_and_runs(client):
    a = make(client)
    assert client.post(f"/api/harness/{a['id']}/start", json={"amount": 3_000_000}).status_code == 200
    assert (a["start"], a["cash"], a["enabled"]) == (3_000_000, 3_000_000, True)
    assert "pending" not in a and not a.get("archive"), "첫 시작은 보관할 것이 없다"


@pytest.mark.parametrize("amount", [0, 99_999, 1_000_000_001, -5])
def test_a_silly_amount_is_refused(client, amount):
    a = make(client)
    assert client.post(f"/api/harness/{a['id']}/start", json={"amount": amount}).status_code == 400
    assert a["pending"] is True


def test_restarting_keeps_the_old_record_in_the_archive(client):
    a = harness.load()["accounts"][0]
    a["trades"] = [{"at": "2026-12-01T10:00:00+09:00", "side": "buy", "code": "005930"}]
    a["cash"] = 123
    assert client.post(f"/api/harness/{a['id']}/start", json={"amount": 500_000}).status_code == 200
    assert a["trades"] == [] and a["cash"] == 500_000
    old = a["archive"][-1]
    assert old["cash"] == 123 and old["trades"][0]["code"] == "005930"


def test_money_does_not_move_to_a_team_that_has_not_started(client):
    a = make(client)
    src = harness.load()["accounts"][0]
    before = src["cash"]
    assert evolve.transfer(src, a, 1_000_000, "user").startswith("거절")
    assert src["cash"] == before

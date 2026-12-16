"""옛 모양·불완전한·깨진 harness.json 을 읽어도 서버가 뜬다. 깨진 파일은 덮어쓰기 전에 따로 보관한다."""

import json

import pytest

from app import ants, bots, harness


@pytest.fixture
def fresh(monkeypatch, tmp_path):
    f = tmp_path / "harness.json"
    monkeypatch.setattr(harness, "FILE", f)
    saved = dict(harness.data)
    harness.data.clear()
    yield f
    harness.data.clear()
    harness.data.update(saved)


def _load_after(f, content):
    f.write_text(content, "utf-8")
    harness.data.clear()
    return harness.load()


@pytest.mark.parametrize(
    "content",
    [
        "{}",
        '{"accounts": []}',
        '{"accounts": [{"id": "paper1", "name": "옛 계좌", "kind": "paper", "start": 10000000, "cash": 10000000}]}',
        '{"accounts": [{"id": "paper1", "name": "옛", "kind": "paper", "start": 10000000, "cash": 9000000, "positions": {}, "trades": [], "decisions": [], "equity": []}], "teamSeeded": true}',
        '{"accounts": [], "ants": [{"id": "ant1", "name": "옛 봇", "role": "analyst", "persona": "neutral", "temper": "mid"}], "antsMigrated": true}',
    ],
)
def test_old_or_partial_files_still_load(fresh, content):
    d = _load_after(fresh, content)
    assert d["accounts"], "계좌는 늘 하나 이상"
    names = {a["name"] for a in d["ants"]}
    assert all(b["name"] in names for b in bots.BOTS)  # 개발자 봇은 들어옴


def test_old_bot_without_by_or_status_is_listed(fresh):
    d = _load_after(fresh, '{"accounts": [], "ants": [{"id": "ant1", "name": "옛 봇", "role": "analyst", "persona": "neutral", "temper": "mid"}], "antsMigrated": true}')
    old = ants.get_by_name("옛 봇")
    assert old is not None
    v = ants.view(old)  # 화면용 모양을 만들 때 깨지지 않는다
    assert v["name"] == "옛 봇" and v["id"] == "ant1"
    assert d["ants"]


def test_corrupt_file_is_kept_aside_not_silently_overwritten(fresh):
    d = _load_after(fresh, '{"accounts": [{"id": "paper1", "name": "소중한 기록"')  # 잘린 JSON
    assert d["accounts"]  # 서버는 새 기본값으로 뜬다
    kept = list(fresh.parent.glob("harness.json.corrupt-*"))
    assert kept, "깨진 원본이 따로 보관돼야 함"
    assert "소중한 기록" in kept[0].read_text("utf-8")


def test_corrupt_ledger_is_kept_aside(monkeypatch, tmp_path):
    from app import ledger

    f = tmp_path / "ledger.json"
    f.write_text('{"accounts": [{"id": "a1", "name": "내 삼성증권"', "utf-8")
    monkeypatch.setattr(ledger, "FILE", f)
    d = ledger.load()
    assert d["accounts"] == [] and d["records"] == []
    kept = list(tmp_path.glob("ledger.json.corrupt-*"))
    assert kept and "내 삼성증권" in kept[0].read_text("utf-8")
    assert ledger.load()["accounts"] == []  # 두 번째 읽기에서도 깨지지 않음 (원본은 이미 옆으로 옮김)

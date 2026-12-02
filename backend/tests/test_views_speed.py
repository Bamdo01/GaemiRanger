"""히트맵 속도 (2026-12-03 사용자: 불러오는 게 느림).

- 받은 값을 파일에 두어 서버를 다시 켜도 바로 보인다
- 처음 여는 보기는 3초(시험에서는 짧게) 안에 받은 만큼(partial)을 먼저 주고, 계속 받는다
- 낡은 보기는 그 값을 바로 주고 뒤에서 한 번만 새로 받는다
- 최근에 본 보기만 미리 새로 받아 둔다 (안 보는 보기로 한투를 부르지 않는다)
한투는 부르지 않는다: 받기 함수를 가짜로 바꾼다.
"""

import asyncio
import json
import time

import pytest

from app import market, members, views


def mem(n=5):
    return [{"code": f"S{i}", "name": f"종목{i}", "sector": "기술", "cap": 100 - i} for i in range(n)]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(views, "lists", {})
    monkeypatch.setattr(views, "_us_px", {})
    monkeypatch.setattr(views, "_locks", {})
    monkeypatch.setattr(views, "_us_px_at", [0.0])
    monkeypatch.setattr(members, "get", lambda v: mem() if v in ("sp500", "kospi200") else [])

    async def no_members():
        return None

    monkeypatch.setattr(members, "refresh", no_members)
    monkeypatch.setattr(market, "us_session", lambda: {"code": "regular"})
    monkeypatch.setattr(market, "kr_active", lambda: True)


def px(i, at=None):
    return {"price": 100.0 + i, "prev": 99.0 + i, "cap": 10.0 - i, "name": f"종목{i}", "excd": "NAS", "vol": 1, "at": at or time.time()}


def run(c):
    return asyncio.run(c)


# ---------- 파일에 둔 값 ----------
def test_the_last_values_survive_a_restart_and_are_shown_at_once(monkeypatch):
    now = time.time()
    views.lists["sp500"] = {"at": now - 5000, "stocks": [{"code": "S1", "name": "종목1", "sector": "기술", "price": 1.0, "prev": 1.0, "cap": 1, "at": now - 5000}]}
    views._us_px["S1"] = px(1, now - 5000)
    views._us_px_at[0] = now - 5000
    views._seen["sp500"] = now - 100
    views._save_cache(force=True)
    saved = json.loads(views.CACHE.read_text("utf-8"))
    assert saved["lists"]["sp500"]["stocks"][0]["code"] == "S1" and "S1" in saved["usPx"] and "sp500" in saved["seen"]

    # 서버를 다시 켠 것처럼 메모리를 비운다
    views.lists.clear()
    views._us_px.clear()
    views._seen.clear()
    views._cache_state.update(loaded=False, saved=0.0)
    calls = []

    async def slow_refresh(view):
        calls.append(view)
        await asyncio.sleep(0.2)

    monkeypatch.setattr(views, "refresh", slow_refresh)

    async def go():
        d = await views.get_view("sp500")
        await asyncio.sleep(0)  # 뒤에서 새로 받기 시작할 틈
        return d

    d = run(go())
    assert d["stocks"][0]["code"] == "S1" and d["partial"] is False, "받는 데 오래 걸려도 파일의 값을 바로 준다"
    assert calls == ["sp500"], "낡았으니 뒤에서 새로 받기는 시작한다"
    assert "S1" in views._us_px and views._us_px_at[0] == pytest.approx(now - 5000)


def test_the_cache_is_not_rewritten_more_than_once_per_20_seconds():
    views.lists["sp500"] = {"at": time.time(), "stocks": [{"code": "S0"}]}
    views._save_cache()
    assert list(json.loads(views.CACHE.read_text("utf-8"))["lists"]) == ["sp500"]
    views.lists["kospi200"] = {"at": time.time(), "stocks": [{"code": "K0"}]}
    views._save_cache()
    assert list(json.loads(views.CACHE.read_text("utf-8"))["lists"]) == ["sp500"], "20초 안에는 다시 쓰지 않는다 (새로 받은 보기는 다음 저장 때 들어간다)"
    views._save_cache(force=True)
    assert set(json.loads(views.CACHE.read_text("utf-8"))["lists"]) == {"sp500", "kospi200"}


def test_a_broken_cache_file_is_ignored():
    views.CACHE.write_text("{ 깨진 파일", "utf-8")
    views._load_cache()
    assert views.lists == {}


# ---------- 처음 여는 보기: 받은 만큼 먼저 ----------
def test_a_cold_view_returns_what_it_has_so_far_then_the_rest(monkeypatch):
    monkeypatch.setattr(views, "FIRST_WAIT", 0.05)
    for i in (0, 1):  # 순위를 두 쪽 받았다 (5개 중 2개)
        views._us_px[f"S{i}"] = px(i)
    done = {"n": 0}

    async def slow_refresh(view):
        await asyncio.sleep(0.3)
        for i in range(5):
            views._us_px[f"S{i}"] = px(i)
        views.lists[view] = {"at": time.time(), "stocks": views._us_rows(view)}
        done["n"] += 1

    monkeypatch.setattr(views, "refresh", slow_refresh)

    async def go():
        a = await views.get_view("sp500")
        await asyncio.sleep(0.4)
        b = await views.get_view("sp500")
        return a, b

    a, b = run(go())
    assert a["partial"] is True and [s["code"] for s in a["stocks"]] == ["S0", "S1"] and a["total"] == 5
    assert b["partial"] is False and len(b["stocks"]) == 5 and done["n"] == 1, "다 받으면 전체, 받기는 한 번만"


def test_a_cold_view_that_finishes_fast_is_not_partial(monkeypatch):
    async def fast_refresh(view):
        views.lists[view] = {"at": time.time(), "stocks": [{"code": "S0", "name": "a", "sector": "x", "price": 1.0, "prev": 1.0, "cap": 1, "at": time.time()}]}

    monkeypatch.setattr(views, "refresh", fast_refresh)
    d = run(views.get_view("sp500"))
    assert d["partial"] is False and d["stocks"][0]["code"] == "S0"


def test_a_failed_first_fetch_gives_an_empty_list_not_an_error(monkeypatch):
    from app.kis import KISError

    async def broken(view):
        raise KISError("초당 건수 초과", "X")

    monkeypatch.setattr(views, "refresh", broken)
    d = run(views.get_view("sp500"))
    assert d["stocks"] == [] and d["partial"] is False


def test_the_same_view_is_never_fetched_twice_at_once(monkeypatch):
    n = {"n": 0}

    async def slow(view):
        n["n"] += 1
        await asyncio.sleep(0.2)

    monkeypatch.setattr(views, "refresh", slow)
    monkeypatch.setattr(views, "FIRST_WAIT", 0.02)

    async def go():
        await asyncio.gather(views.get_view("sp500"), views.get_view("sp500"), views.get_view("sp500"))
        await asyncio.sleep(0.3)

    run(go())
    assert n["n"] == 1


# ---------- 낡은 보기 ----------
def test_a_stale_view_is_served_at_once_and_refreshed_in_the_background_once(monkeypatch):
    views.lists["sp500"] = {"at": time.time() - 3600, "stocks": [{"code": "S0", "name": "a", "sector": "x", "price": 1.0, "prev": 1.0, "cap": 1, "at": time.time() - 3600}]}
    n = {"n": 0}

    async def slow(view):
        n["n"] += 1
        await asyncio.sleep(0.2)

    monkeypatch.setattr(views, "refresh", slow)

    async def go():
        t0 = time.monotonic()
        a = await views.get_view("sp500")
        b = await views.get_view("sp500")
        took = time.monotonic() - t0
        await asyncio.sleep(0.3)
        return a, b, took

    a, b, took = run(go())
    assert a["stocks"][0]["code"] == "S0" and took < 0.15, "기다리지 않고 낡은 값을 바로"
    assert n["n"] == 1


# ---------- 미리 받기 ----------
def test_warming_picks_only_recently_seen_stale_views(monkeypatch):
    now = time.time()
    fresh = {"at": now, "stocks": [{"code": "S0"}]}
    old = {"at": now - 7200, "stocks": [{"code": "S0"}]}
    views.lists.update({"sp500": old, "kospi200": old, "ndx": fresh})
    views._seen.update({"sp500": now - 60, "kospi200": now - 7200, "ndx": now - 10, "dji": now - 5})
    got = []

    async def fake(view):
        got.append(view)

    monkeypatch.setattr(views, "refresh", fake)
    done = run(views.warm_once())
    assert done == ["dji", "sp500"] and got == ["dji", "sp500"], "30분 안에 본 낡은(또는 아직 없는) 보기만, 최근에 본 순서로. 신선한 ndx·2시간 전에 본 kospi200 은 건너뜀"
    got.clear()
    first = run(views.warm_once(first=True))
    assert first == ["dji", "sp500", "kospi200"], "서버를 막 켠 때는 하루 안에 본 보기까지"


def test_warming_never_fetches_the_default_view_or_unknown_names(monkeypatch):
    views._seen.update({"kospi50": time.time(), "없는보기": time.time()})

    async def boom(view):
        raise AssertionError("부르면 안 됨")

    monkeypatch.setattr(views, "refresh", boom)
    assert run(views.warm_once()) == []


def test_a_failing_warm_does_not_stop_the_other_views(monkeypatch):
    views._seen.update({"sp500": time.time(), "kospi200": time.time() - 10})
    seen = []

    async def flaky(view):
        seen.append(view)
        if view == "sp500":
            raise RuntimeError("실패")

    monkeypatch.setattr(views, "refresh", flaky)
    assert run(views.warm_once()) == ["kospi200"] and seen == ["sp500", "kospi200"]


# ---------- 보기마다 잠금 ----------
def test_us_views_share_a_lock_and_other_views_have_their_own():
    assert views._lock_for("sp500") is views._lock_for("ndx") is views._lock_for("dji")
    assert views._lock_for("kospi200") is not views._lock_for("kosdaq150") and views._lock_for("kospi200") is not views._lock_for("sp500")


# ---------- API ----------
def test_the_view_api_reports_partial(client, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "kis_configured", lambda: True)
    monkeypatch.setattr(views, "FIRST_WAIT", 0.02)
    views._us_px["S0"] = px(0)

    async def slow(view):
        await asyncio.sleep(0.2)

    monkeypatch.setattr(views, "refresh", slow)
    d = client.get("/api/market/view?v=sp500").json()
    assert d["partial"] is True and [s["code"] for s in d["stocks"]] == ["S0"]

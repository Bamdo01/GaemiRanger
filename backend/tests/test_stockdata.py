"""종목 화면 자료 (2026-12-03): 체결·분봉·투자자·뉴스(국내), 1호가·분봉·뉴스(미국). 한투는 부르지 않는다: kis.get 을 가짜로.
확인하는 것: 호출 이름·인자(공식 예제대로), 응답을 평범한 모양으로 바꾸는 것, 이상한 응답에도 죽지 않는 것, 짧게 기억하는 것, 화면 주소."""

import asyncio

import pytest

from app import config, market, stockdata, views


def run(c):
    return asyncio.run(c)


@pytest.fixture
def fake(monkeypatch):
    st = {"calls": [], "resp": {}}

    async def get(path, tr_id, params=None, tr_cont=""):
        st["calls"].append((path, tr_id, dict(params or {})))
        r = st["resp"].get((path, tr_id), {})
        return r(params) if callable(r) else r

    async def us_detail(sym):
        return {"code": sym, "excd": "NAS", "price": 200.0, "prev": 198.0, "name": "애플"}

    monkeypatch.setattr(stockdata.kis, "get", get)
    monkeypatch.setattr(views, "us_detail", us_detail)
    monkeypatch.setattr(stockdata, "_cache", {})
    return st


def test_kr_ccnl_is_normalized_and_cached(fake):
    fake["resp"][(stockdata.CCNL, "FHKST01010300")] = {"output": [
        {"stck_cntg_hour": "101530", "stck_prpr": "71300", "prdy_vrss": "1200", "cntg_vol": "15"},
        {"stck_cntg_hour": "101529", "stck_prpr": "71200", "prdy_vrss": "1100", "cntg_vol": "3"},
        {"stck_cntg_hour": "101528", "stck_prpr": "0", "cntg_vol": "1"},
    ]}
    rows = run(stockdata.kr_ccnl("005930"))
    assert rows == [{"t": "10:15:30", "p": 71300, "v": 15, "d": 1200}, {"t": "10:15:29", "p": 71200, "v": 3, "d": 1100}]
    assert fake["calls"][0][2] == {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "005930"}
    run(stockdata.kr_ccnl("005930"))
    assert len(fake["calls"]) == 1, "몇 초 안에 다시 물으면 한투를 또 부르지 않는다"


def test_kr_ccnl_survives_odd_answers(fake):
    fake["resp"][(stockdata.CCNL, "FHKST01010300")] = {"output": {"stck_cntg_hour": "100000", "stck_prpr": "100"}}
    assert run(stockdata.kr_ccnl("005930"))[0]["p"] == 100
    stockdata._cache.clear()
    fake["resp"][(stockdata.CCNL, "FHKST01010300")] = {}
    assert run(stockdata.kr_ccnl("005930")) == []


def test_kr_minute_walks_back_until_the_open_and_keeps_today(fake, monkeypatch):
    monkeypatch.setattr(market, "kr_active", lambda: True)
    pages = {
        "103000": [{"stck_bsop_date": "20261203", "stck_cntg_hour": f"10{m:02d}00", "stck_prpr": str(71000 + m), "stck_oprc": "71000", "stck_hgpr": "71500", "stck_lwpr": "70900", "cntg_vol": "10"} for m in range(30, 0, -1)],
        "100000": [{"stck_bsop_date": "20261203", "stck_cntg_hour": f"09{m:02d}00", "stck_prpr": str(70000 + m), "stck_oprc": "70000", "stck_hgpr": "70100", "stck_lwpr": "69900", "cntg_vol": "5"} for m in range(59, 0, -1)] + [{"stck_bsop_date": "20261202", "stck_cntg_hour": "153000", "stck_prpr": "1", "cntg_vol": "1"}],
    }
    fake["resp"][(stockdata.KR_MIN, "FHKST03010200")] = lambda p: {"output2": pages.get(p["FID_INPUT_HOUR_1"], [])}

    class N:
        hour, minute = 10, 30

    import app.stockdata as sd

    monkeypatch.setattr(sd, "datetime", type("D", (), {"now": staticmethod(lambda tz=None: N)}))
    rows = run(stockdata.kr_minute("005930"))
    assert rows[0]["t"] == "09:01" and rows[-1]["t"] == "10:30" and len(rows) == 59 + 30, "어제 봉은 빠지고 오늘 봉만 오래된 것부터"
    assert [c[2]["FID_INPUT_HOUR_1"] for c in fake["calls"]] == ["103000", "100000"], "30분씩 거슬러 올라가다 장 시작에서 멈춘다"
    assert all(set(r) == {"t", "o", "h", "l", "c", "v"} for r in rows)


def test_kr_investor_and_news(fake):
    fake["resp"][(stockdata.INVESTOR, "FHKST01010900")] = {"output": [
        {"stck_bsop_date": "20261203", "prsn_ntby_qty": "-1200", "frgn_ntby_qty": "800", "orgn_ntby_qty": "400"},
        {"stck_bsop_date": "bad", "prsn_ntby_qty": "1"},
    ] + [{"stck_bsop_date": f"2026120{i}", "prsn_ntby_qty": "0", "frgn_ntby_qty": "0", "orgn_ntby_qty": "0"} for i in range(2, 8)]}
    rows = run(stockdata.kr_investor("005930"))
    assert rows[0] == {"date": "2026-12-03", "person": -1200, "foreign": 800, "inst": 400} and len(rows) <= 5
    fake["resp"][(stockdata.KR_NEWS, "FHKST01011800")] = {"output": [{"data_dt": "20261203", "data_tm": "093000", "hts_pbnt_titl_cntt": " 삼성전자 신제품 발표 ", "dorg": "연합뉴스"}, {"hts_pbnt_titl_cntt": ""}]}
    news = run(stockdata.kr_news("005930"))
    assert news == [{"at": "12/03 09:30", "title": "삼성전자 신제품 발표", "src": "연합뉴스"}]
    assert fake["calls"][-1][2]["FID_INPUT_ISCD"] == "005930"


def test_us_book_minute_news(fake):
    fake["resp"][(stockdata.US_ASK, "HHDFS76200100")] = {"output2": [{"pask1": "200.10", "pbid1": "200.00", "vask1": "300", "vbid1": "500"}]}
    b = run(stockdata.us_book("AAPL"))
    assert b["asks"] == [{"p": 200.1, "q": 300}] and b["bids"] == [{"p": 200.0, "q": 500}]
    assert fake["calls"][-1][2] == {"AUTH": "", "EXCD": "NAS", "SYMB": "AAPL"}
    stockdata._cache.clear()
    fake["resp"][(stockdata.US_ASK, "HHDFS76200100")] = {"output2": {}}
    assert run(stockdata.us_book("AAPL"))["asks"] == [], "호가를 못 받으면 빈 목록"
    fake["resp"][(stockdata.US_MIN, "HHDFS76950200")] = {"output2": [
        {"xymd": "20261202", "xhms": "155900", "open": "1", "high": "1", "low": "1", "last": "1", "evol": "1"},
        {"xymd": "20261203", "xhms": "093100", "open": "199", "high": "201", "low": "198", "last": "200", "evol": "100"},
        {"xymd": "20261203", "xhms": "093000", "open": "198", "high": "199", "low": "197", "last": "199", "evol": "50"},
    ]}
    m = run(stockdata.us_minute("AAPL"))
    assert [r["t"] for r in m] == ["09:30", "09:31"] and m[1]["c"] == 200.0
    p = fake["calls"][-1][2]
    assert p["NMIN"] == "1" and p["PINC"] == "1" and p["EXCD"] == "NAS" and p["SYMB"] == "AAPL" and p["AUTH"] == ""
    fake["resp"][(stockdata.US_NEWS, "HHPSTH60100C1")] = {"outblock1": [{"data_dt": "20261203", "data_tm": "083000", "title": "애플, 신제품", "source": "Reuters"}]}
    assert run(stockdata.us_news("AAPL")) == [{"at": "12/03 08:30", "title": "애플, 신제품", "src": "Reuters"}]


def test_endpoints_need_a_login_and_validate_the_code(fake, client, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    anon = TestClient(main.app)
    for p in ("/api/stock/005930/ccnl", "/api/stock/005930/minute", "/api/stock/005930/investor", "/api/stock/005930/news", "/api/us/AAPL/book", "/api/us/AAPL/minute", "/api/us/AAPL/news"):
        assert anon.get(p).status_code == 401, p
        assert client.get(p).status_code == 503, "한투 키가 없으면 닫혀 있다"
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    fake["resp"][(stockdata.CCNL, "FHKST01010300")] = {"output": [{"stck_cntg_hour": "100000", "stck_prpr": "100", "cntg_vol": "1"}]}
    assert client.get("/api/stock/005930/ccnl").json()["rows"][0]["p"] == 100
    assert client.get("/api/stock/ABC/ccnl").status_code == 400 and client.get("/api/us/1ABC/book").status_code == 400
    fake["resp"][(stockdata.US_ASK, "HHDFS76200100")] = {"output2": [{"pask1": "10", "pbid1": "9", "vask1": "1", "vbid1": "1"}]}
    assert client.get("/api/us/aapl/book").json()["asks"][0]["p"] == 10.0

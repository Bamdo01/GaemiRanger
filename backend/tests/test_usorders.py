"""해외(미국) 주식 주문 (2026-12-03). 한투는 부르지 않는다: kis.get·post 와 시세를 가짜로 바꾼다.

확인하는 것
- 주문 본문과 TR 이 공식 예제대로 나간다 (실전 매수 TTTT1002U · 매도 TTTT1006U, 모의 VTTT1002U · VTTT1001U)
- 거절은 한투를 부르기 전에 서버가 한다: 비상 정지 · 정규장 아님 · 호가 단위 · 현재가에서 너무 먼 가격 · 환율 없음 · 1회 한도 · 하루 횟수·총액(국내 주문과 합산) · 주문가능금액 · 매도 수량
- 모든 시도는 orders.jsonl 에 남고, 접수는 원화 환산 금액(amount)을 같이 남긴다
- 미체결 목록(실전만)과 취소 본문
"""

import asyncio
import json

import pytest
from fastapi import HTTPException

from app import config, market, orders, prices, settings, usorders, views
from app.kis import KISError


def run(c):
    return asyncio.run(c)


def rows():
    return [json.loads(x) for x in orders.LOG.read_text("utf-8").splitlines()] if orders.LOG.exists() else []


@pytest.fixture
def us(monkeypatch):
    st = {"post": [], "get": [], "detail": {"code": "AAPL", "name": "애플", "excd": "NAS", "price": 200.0, "prev": 198.0, "fx": 1400.0, "tradable": True},
          "psamount": {"ovrs_ord_psbl_amt": "5000.00", "max_ord_psbl_qty": "25"}, "balance": {"holdings": [], "overseas": [{"symbol": "AAPL", "qty": 5, "sellable": 5, "avg": 190.0, "price": 200.0, "excd": "NAS"}]},
          "nccs": [], "session": "regular", "post_error": None}

    async def us_detail(sym):
        return {**st["detail"], "code": sym}

    async def get(path, tr_id, params=None, tr_cont=""):
        st["get"].append((path, tr_id, params))
        if path == usorders.PSAMOUNT:
            return {"output": st["psamount"]}
        if path == usorders.NCCS:
            return {"output": st["nccs"], "_tr_cont": ""}
        raise AssertionError(f"모르는 조회: {path}")

    async def post(path, tr_id, body):
        st["post"].append((path, tr_id, body))
        if st["post_error"]:
            raise KISError(st["post_error"], "X")
        return {"output": {"ODNO": "0000123", "ORD_TMD": "231501"}, "msg1": "모의투자 주문이 완료되었습니다."}

    async def fetch_balance():
        return st["balance"]

    monkeypatch.setattr(views, "us_detail", us_detail)
    monkeypatch.setattr(usorders.kis, "get", get)
    monkeypatch.setattr(usorders.kis, "post", post)
    monkeypatch.setattr(market, "fetch_balance", fetch_balance)
    monkeypatch.setattr(market, "us_session", lambda now=None: {"code": st["session"], "label": "정규장" if st["session"] == "regular" else "장 마감"})
    monkeypatch.setitem(prices.fx, "usd", 1400.0)
    return st


def buy(**k):
    return usorders.USOrderIn(**{"symbol": "AAPL", "side": "buy", "price": 200.0, "qty": 2, **k})


def refused(o, status=400):
    with pytest.raises(HTTPException) as e:
        run(usorders.place(o))
    assert e.value.status_code == status
    return e.value.detail


# ---------- 나가는 본문 ----------
def test_a_buy_goes_out_with_the_documented_body_and_is_logged_in_won(us):
    r = run(usorders.place(buy()))
    path, tr, body = us["post"][-1]
    assert path == "/uapi/overseas-stock/v1/trading/order" and tr == "VTTT1002U"
    assert body["OVRS_EXCG_CD"] == "NASD" and body["PDNO"] == "AAPL" and body["ORD_QTY"] == "2" and body["OVRS_ORD_UNPR"] == "200.00"
    assert body["ORD_DVSN"] == "00" and body["SLL_TYPE"] == "" and body["ORD_SVR_DVSN_CD"] == "0" and body["CTAC_TLNO"] == "" and body["MGCO_APTM_ODNO"] == ""
    assert r["result"] == "접수" and r["orderNo"] == "0000123" and r["amount"] == 560_000 and r["usd"] == 400.0 and r["market"] == "us" and r["by"] == "화면"
    assert rows()[-1]["result"] == "접수" and rows()[-1]["amount"] == 560_000


def test_real_account_uses_the_t_ids_and_the_sell_exception(us, monkeypatch):
    monkeypatch.setattr(config, "REAL", True)
    run(usorders.place(buy()))
    assert us["post"][-1][1] == "TTTT1002U"
    run(usorders.place(buy(side="sell", qty=1)))
    path, tr, body = us["post"][-1]
    assert tr == "TTTT1006U" and body["SLL_TYPE"] == "00", "실전 매도는 V→T 규칙이 아니라 TTTT1006U"
    assert us["get"][-1][1] == "TTTS3007R" or us["get"][0][1] == "TTTS3007R", "실전 매수가능금액 TR"


def test_mock_sell_id(us):
    run(usorders.place(buy(side="sell", qty=1)))
    assert us["post"][-1][1] == "VTTT1001U"


def test_exchange_codes_follow_the_quote(us):
    for excd, want in (("NYS", "NYSE"), ("AMS", "AMEX"), ("NAS", "NASD")):
        us["detail"]["excd"] = excd
        run(usorders.place(buy()))
        assert us["post"][-1][2]["OVRS_EXCG_CD"] == want
        assert us["get"][-1][2]["OVRS_EXCG_CD"] == want, "매수가능금액 조회도 같은 거래소로"


def test_cents_below_one_dollar_use_four_decimals(us):
    us["detail"]["price"] = 0.5
    run(usorders.place(buy(price=0.5012, qty=10)))
    assert us["post"][-1][2]["OVRS_ORD_UNPR"] == "0.5012"


# ---------- 거절 (한투를 부르기 전에) ----------
def test_emergency_stop_refuses_before_anything_else(us):
    settings.set_emergency(True)
    assert "비상 정지" in refused(buy(), 423)
    assert not us["post"] and not us["get"] and rows()[-1]["result"] == "거절"


def test_only_in_the_regular_session(us):
    us["session"] = "closed"
    assert "정규장에만" in refused(buy())
    assert not us["post"] and rows()[-1]["result"] == "거절" and "정규장" in rows()[-1]["reason"]


def test_tick_size(us):
    assert "호가 단위" in refused(buy(price=200.005))
    assert "호가 단위" in refused(buy(price=0.50005))
    assert not us["post"]


def test_far_prices_are_refused(us):
    assert "벗어난 가격" in refused(buy(price=212.0))  # +6%
    assert "벗어난 가격" in refused(buy(price=188.0))  # -6%
    run(usorders.place(buy(price=209.99)))  # +4.99% 는 된다
    assert len(us["post"]) == 1


def test_untradable_symbol_and_missing_fx(us, monkeypatch):
    us["detail"]["tradable"] = False
    assert "거래할 수 없는" in refused(buy())
    us["detail"]["tradable"] = True
    us["detail"]["fx"] = 0
    monkeypatch.setitem(prices.fx, "usd", 0)
    assert "환율" in refused(buy(), 502)
    assert not us["post"]


def test_one_order_limit_uses_won_not_dollars(us):
    # 3,000,000원 한도 / 1,400원 = 약 $2,142. 2주×$1,100 = $2,200 → 3,080,000원 → 거절
    us["detail"]["price"] = 1100.0
    assert "1회 주문 한도" in refused(buy(price=1100.0, qty=2))
    assert not us["post"]
    run(usorders.place(buy(price=1100.0, qty=1)))


def test_daily_count_and_total_are_shared_with_domestic_orders(us):
    lim = settings.load()
    for i in range(lim["dailyMaxOrders"] - 1):  # 국내 주문이 이미 29번 접수됨
        orders._log({"at": usorders._now().isoformat(timespec="seconds"), "code": "005930", "result": "접수", "amount": 1000})
    run(usorders.place(buy()))  # 30번째는 됨
    assert "회를 넘었습니다" in refused(buy()), "31번째는 국내 주문과 합쳐서 막힌다"


def test_daily_total_is_shared(us):
    lim = settings.load()
    orders._log({"at": usorders._now().isoformat(timespec="seconds"), "code": "005930", "result": "접수", "amount": lim["dailyMaxAmount"] - 100_000})
    assert "하루 주문 총액" in refused(buy())  # 560,000원짜리는 남은 100,000원을 넘음


def test_buying_power_checks_dollars_and_quantity(us):
    us["psamount"] = {"ovrs_ord_psbl_amt": "300.00", "max_ord_psbl_qty": "1"}
    assert "주문가능금액" in refused(buy(qty=2))
    us["psamount"] = {"ovrs_ord_psbl_amt": "0", "max_ord_psbl_qty": "0"}
    assert "주문가능금액" in refused(buy(qty=1)), "한투가 0 이라고 하면 못 산다"
    us["psamount"] = {"ord_psbl_frcr_amt": "1000.00"}  # 다른 항목 이름 후보
    run(usorders.place(buy(qty=2)))
    assert len(us["post"]) == 1


def test_sell_needs_shares_and_the_broker_error_is_a_clean_refusal(us):
    assert "매도가능수량은 5주" in refused(buy(side="sell", qty=6))
    assert not us["post"]
    us["balance"] = {"holdings": [], "overseas": []}
    assert "매도가능수량은 0주" in refused(buy(side="sell", qty=1))
    us["balance"] = {"holdings": [], "overseas": [{"symbol": "AAPL", "qty": 3, "sellable": 0, "excd": "NAS"}]}
    run(usorders.place(buy(side="sell", qty=3)))  # sellable 이름을 못 읽었을 때는 보유 수량으로 (한투가 최종 검사)
    us["post_error"] = "해외주식 주문 불가 시간"
    assert "한투가 주문을 받지 않았습니다" in refused(buy(), 502)
    assert rows()[-1]["result"] == "거절"


def test_quote_failure_refuses_instead_of_guessing(us, monkeypatch):
    async def broken(sym):
        raise KISError("시세 오류", "X")

    monkeypatch.setattr(views, "us_detail", broken)
    assert "시세를 확인하지 못해" in refused(buy(), 502)


def test_order_input_is_validated():
    for bad in ({"symbol": "aapl"}, {"symbol": "1ABC"}, {"side": "short"}, {"price": 0}, {"qty": 0}, {"qty": 100_001}):
        with pytest.raises(Exception):
            buy(**bad)


# ---------- 미체결·취소 ----------
NCCS_ROW = {"odno": "0000777", "orgn_odno": "", "pdno": "AAPL", "prdt_name": "애플", "sll_buy_dvsn_cd": "02", "ft_ord_qty": "5", "ft_ord_unpr3": "199.50", "ft_ccld_qty": "2", "nccs_qty": "3", "ord_dt": "20261202", "ord_tmd": "231500", "ovrs_excg_cd": "NASD"}


def test_open_orders_are_real_only_and_normalized(us, monkeypatch):
    assert run(usorders.list_open()) == [], "모의는 한투가 미체결 조회를 안 해 준다"
    assert not us["get"]
    monkeypatch.setattr(config, "REAL", True)
    us["nccs"] = [NCCS_ROW, {**NCCS_ROW, "odno": "0000778", "nccs_qty": "0"}]
    got = run(usorders.list_open())
    assert len(got) == 1 and got[0] == {"no": "0000777", "orig": "", "symbol": "AAPL", "name": "애플", "side": "buy", "price": 199.5, "qty": 5, "filled": 2, "left": 3, "date": "2026-12-02", "time": "23:15:00", "excd": "NASD"}
    assert us["get"][-1][1] == "TTTS3018R"


def test_cancel_sends_the_documented_body(us, monkeypatch):
    monkeypatch.setattr(config, "REAL", True)
    us["nccs"] = [NCCS_ROW]
    r = run(usorders.cancel("0000777"))
    path, tr, body = us["post"][-1]
    assert path == "/uapi/overseas-stock/v1/trading/order-rvsecncl" and tr == "TTTT1004U"
    assert body["RVSE_CNCL_DVSN_CD"] == "02" and body["ORGN_ODNO"] == "0000777" and body["ORD_QTY"] == "3" and body["OVRS_ORD_UNPR"] == "0" and body["PDNO"] == "AAPL" and body["OVRS_EXCG_CD"] == "NASD"
    assert r["result"] == "접수" and rows()[-1]["action"] == "취소"
    with pytest.raises(HTTPException) as e:
        run(usorders.cancel("없는번호"))
    assert e.value.status_code == 404 and rows()[-1]["result"] == "거절"


# ---------- 화면 (API) ----------
def test_api_needs_a_login_and_kis(us, client, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    anon = TestClient(main.app)
    assert anon.post("/api/us/orders", json={"symbol": "AAPL", "side": "buy", "price": 200, "qty": 1}).status_code == 401
    assert anon.get("/api/us/orders/open").status_code == 401
    assert client.post("/api/us/orders", json={"symbol": "AAPL", "side": "buy", "price": 200, "qty": 1}).status_code == 503, "한투 키가 없으면 주문 길이 닫혀 있다"
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    r = client.post("/api/us/orders", json={"symbol": "AAPL", "side": "buy", "price": 200, "qty": 1})
    assert r.status_code == 200 and r.json()["orderNo"] == "0000123"
    assert client.post("/api/us/orders", json={"symbol": "aapl", "side": "buy", "price": 200, "qty": 1}).status_code == 422
    assert client.get("/api/us/orders/open").json() == {"orders": [], "real": False}
    b = client.get("/api/us/AAPL/buyable?price=200").json()
    assert b["usd"] == 5000.0 and b["qty"] == 25 and b["fx"] == 1400.0
    assert client.get("/api/us/AAPL/buyable?price=0").status_code == 400

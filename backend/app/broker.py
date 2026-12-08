"""증권사 창구 (2026-12-02, 실계좌 봇 autotrade.py 용).

진짜(RealBroker)와 '주문 멈춤'용 가짜(ShadowBroker)가 같은 모양이라, 엔진은 어느 쪽인지 모르고 같은 규칙으로 움직인다.
진짜 주문이 나가는 길(orders.place · orders.cancel)은 이 파일에서만 부른다.
개미·하네스 쪽 파일은 이 파일도 autotrade.py 도 부르지 못한다 (tests/test_autotrade.py 가 확인).

돌려주는 값은 모두 평범한 dict 다 (JSON 으로 저장·표시하기 쉽게).
- snapshot(): {"cash": 주문가능현금, "cashTotal": 예수금(정산 예정 포함), "positions": {코드: {code, name, qty, sellable, avg, price}}, "at": 시각}
- quote(code): {code, name, price, prev, open, high, low, upper, lower, ask, bid, askQty, bidQty, at}   ask·bid = 최우선 매도·매수 호가
- buy / sell: {"ok": 접수 여부, "no": 주문번호, "msg": 글, "status": 거절이면 HTTP 상태, "price": 체결가(가짜만)}
"""

import time
from collections.abc import Callable
from datetime import datetime

from fastapi import HTTPException

from . import market, orders
from .kis import KISError

FEE = 0.00015  # 매매 수수료 가정 (harness.FEE_KR 과 같은 값)
TAX = 0.0020  # 주식 매도세 가정 (harness.TAX_KR 과 같은 값)
ETF_TAX = 0.0  # 국내 상장 ETF 매도세. KB자산운용 안내는 '없음', 블로그 둘은 반대라 확정은 아님 (2026-12-02 조사). 진짜 계좌는 증권사가 실제로 뗀다
BENCH = "069500"  # 주문가능현금을 물을 때 쓰는 종목 (현금은 종목과 상관없다)


def sell_costs(price: float, qty: int, etf: bool) -> float:
    """매도 때 드는 수수료+세금 (원, 근사). 매수 수수료는 따로: price*qty*FEE"""
    amt = price * qty
    return amt * FEE + amt * (ETF_TAX if etf else TAX)


class RealBroker:
    """한투 실계좌. 주문은 orders.place 를 지나므로 기존 주문 검사(비상 정지·장 시간·1회 한도·하루 횟수·하루 총액)를 그대로 받는다"""

    kind = "real"

    async def snapshot(self) -> dict:
        bal = await market.fetch_balance()
        pos = {h["code"]: {"code": h["code"], "name": h["name"], "qty": h["qty"], "sellable": h["sellable"], "avg": h["avg"], "price": h["price"]} for h in bal["holdings"]}
        total = int(bal.get("cash") or 0)
        try:
            cash = min(total, int(await market.fetch_buyable(BENCH, 0, True)))
        except KISError:
            cash = total  # 주문할 때 주문 검사가 한 번 더 막는다
        return {"cash": cash, "cashTotal": total, "positions": pos, "at": time.time()}

    async def quote(self, code: str) -> dict:
        q = await market.fetch_quote(code)
        b = await market.fetch_book(code)
        asks, bids = b.get("asks") or [], b.get("bids") or []
        # fetch_book 의 asks 는 높은 가격부터라 마지막이 최우선 매도호가, bids 는 첫째가 최우선 매수호가
        return {
            "code": code, "name": q.get("name") or code, "price": q["price"], "prev": q["prev"], "open": q["open"], "high": q["high"], "low": q["low"],
            "upper": q["upper"], "lower": q["lower"],
            "ask": asks[-1]["p"] if asks else 0, "bid": bids[0]["p"] if bids else 0,
            "askQty": asks[-1]["q"] if asks else 0, "bidQty": bids[0]["q"] if bids else 0,
            "at": time.time(),
        }

    async def _place(self, side: str, code: str, qty: int, kind: str, price: float) -> dict:
        try:
            o = orders.OrderIn(code=code, side=side, kind=kind, price=int(price) if kind == "limit" else 0, qty=int(qty))
            res = await orders.place(o, by="봇")
        except HTTPException as e:
            return {"ok": False, "msg": str(e.detail), "status": e.status_code}
        except Exception as e:  # noqa: BLE001 - 입력 검사 실패 등
            return {"ok": False, "msg": f"{e.__class__.__name__}: {e}", "status": 0}
        return {"ok": True, "no": res.get("orderNo", ""), "msg": res.get("msg", ""), "status": 200}

    async def buy(self, code: str, qty: int, price: float, name: str = "") -> dict:
        return await self._place("buy", code, qty, "limit", price)

    async def sell(self, code: str, qty: int, kind: str, price: float = 0, name: str = "") -> dict:
        return await self._place("sell", code, qty, kind, price)

    async def open_orders(self) -> list[dict]:
        t = datetime.now(market.KST).strftime("%Y%m%d")
        return [r for r in await orders.fetch_orders(t, t, "02") if r["left"] > 0 and r["status"] != "취소됨"]

    async def cancel(self, no: str) -> bool:
        try:
            await orders.cancel(no)
            return True
        except HTTPException:
            return False


class ShadowBroker(RealBroker):
    """'주문 멈춤': 시세는 진짜를 읽고, 주문은 가짜 장부에 즉시 체결한 것으로 친다 (매수는 최우선 매도호가, 매도는 최우선 매수호가).
    상태는 st = {"cash": 원, "pos": {코드: {qty, avg, name}}, "n": 주문 수}. 진짜 주문 길은 부르지 않는다."""

    kind = "shadow"

    def __init__(self, st: dict, is_etf: Callable[[str], bool]) -> None:
        self.st = st
        self.is_etf = is_etf

    async def snapshot(self) -> dict:
        pos = {}
        for code, p in self.st["pos"].items():
            px = (market.quotes.get(code) or {}).get("price") or p["avg"]
            pos[code] = {"code": code, "name": p.get("name") or code, "qty": p["qty"], "sellable": p["qty"], "avg": p["avg"], "price": px}
        cash = int(self.st["cash"])
        return {"cash": cash, "cashTotal": cash, "positions": pos, "at": time.time()}

    def _no(self) -> str:
        self.st["n"] = int(self.st.get("n", 0)) + 1
        return f"S{self.st['n']}"

    async def buy(self, code: str, qty: int, price: float, name: str = "") -> dict:
        cost = price * qty
        fee = cost * FEE
        if qty < 1 or cost + fee > self.st["cash"]:
            return {"ok": False, "msg": "가상 현금이 모자랍니다", "status": 400}
        self.st["cash"] -= cost + fee
        p = self.st["pos"].get(code)
        if p:
            n = p["qty"] + qty
            p["avg"] = (p["avg"] * p["qty"] + price * qty) / n
            p["qty"] = n
        else:
            self.st["pos"][code] = {"qty": qty, "avg": float(price), "name": name or market.NAMES.get(code) or code}
        return {"ok": True, "no": self._no(), "msg": "가상 체결", "status": 200, "price": price}

    async def sell(self, code: str, qty: int, kind: str, price: float = 0, name: str = "") -> dict:
        p = self.st["pos"].get(code)
        if not p or qty < 1 or qty > p["qty"]:
            return {"ok": False, "msg": "가상 보유가 모자랍니다", "status": 400}
        if price <= 0:
            return {"ok": False, "msg": "가상 체결 가격을 모릅니다", "status": 400}
        self.st["cash"] += price * qty - sell_costs(price, qty, self.is_etf(code))
        p["qty"] -= qty
        if p["qty"] <= 0:
            self.st["pos"].pop(code)
        return {"ok": True, "no": self._no(), "msg": "가상 체결", "status": 200, "price": price}

    async def open_orders(self) -> list[dict]:
        return []

    async def cancel(self, no: str) -> bool:
        return True

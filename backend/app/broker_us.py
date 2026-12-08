"""미국 증권사 창구 (2026-12-03, 실계좌 미국 봇 autotrade_us.py 용). broker.py 와 같은 모양이고 단위는 달러.

진짜(RealUSBroker)와 '주문 멈춤'용 가짜(ShadowUSBroker)가 같은 모양이라, 엔진은 어느 쪽인지 모르고 같은 규칙으로 움직인다.
미국 주문이 나가는 길(usorders.place · usorders.cancel)은 이 파일과 화면(main.py)에서만 부른다. 개미·하네스 쪽은 못 부른다.

- snapshot(): {"cash": 주문가능 달러, "cashTotal": 같은 값, "positions": {티커: {code, name, qty, sellable, avg, price, excd}}, "at": 시각}
  주문가능 달러는 한투의 매수가능금액 조회 값이다 (통합증거금이면 원화 예수금으로 살 수 있는 만큼이 달러로 계산돼 온다. 달러 예수금만 보면 0 으로 나온다)
- quote(티커): {code, name, price, prev, open, high, low, ask, bid, askQty, bidQty, at}   ask·bid = 최우선 매도·매수 호가 (1호가)
- buy / sell: {"ok": 접수 여부, "no": 주문번호, "msg": 글, "status": 거절이면 HTTP 상태, "price": 체결가(가짜만)}  미국은 지정가만
"""

import time

from fastapi import HTTPException

from . import harness, market, usorders, views
from .kis import KISError, kis

FEE = harness.FEE_US  # 한 방향 수수료 가정 (한투 온라인 약 0.25%)
ASK = "/uapi/overseas-price/v1/quotations/inquire-asking-price"  # 해외주식 현재가 1호가 HHDFS76200100 (공식 예제 overseas_stock/inquire_asking_price 로 확인)
BENCH = "QQQ"  # 주문가능금액을 물을 때 쓰는 종목 (금액은 종목과 상관없다)


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


class RealUSBroker:
    """한투 실계좌. 주문은 usorders.place 를 지나므로 기존 주문 검사(비상 정지·정규장·호가 단위·1회 한도·하루 횟수·하루 총액·주문가능금액)를 그대로 받는다"""

    kind = "real"

    async def snapshot(self) -> dict:
        bal = await market.fetch_balance()
        pos = {}
        for h in bal.get("overseas", []):
            qty = int(h.get("qty") or 0)
            if qty < 1:
                continue
            pos[h["symbol"]] = {"code": h["symbol"], "name": h.get("name") or h["symbol"], "qty": qty, "sellable": int(h.get("sellable") or qty), "avg": float(h.get("avg") or 0), "price": float(h.get("price") or 0), "excd": h.get("excd") or ""}
        usd_cash = float(bal.get("usdCash") or 0)
        try:
            px = (views._us_px.get(BENCH) or {}).get("price") or 100.0
            cash = (await usorders.buyable(BENCH, "NAS", px))["usd"]
        except KISError:
            cash = usd_cash  # 주문할 때 주문 검사가 한 번 더 막는다
        return {"cash": round(cash, 2), "cashTotal": round(cash, 2), "positions": pos, "at": time.time()}

    async def quote(self, sym: str) -> dict:
        d = await views.us_detail(sym)
        ask = bid = askq = bidq = 0.0
        try:
            r = await kis.get(ASK, "HHDFS76200100", {"AUTH": "", "EXCD": d["excd"], "SYMB": sym})
            o2 = r.get("output2")
            if isinstance(o2, list):
                o2 = o2[0] if o2 else {}
            o2 = o2 or {}
            ask, bid = _f(o2.get("pask1")), _f(o2.get("pbid1"))
            askq, bidq = int(_f(o2.get("vask1"))), int(_f(o2.get("vbid1")))
        except KISError:
            pass  # 호가를 못 받으면 0 으로 두고, 엔진이 '호가 없음'으로 새 매수를 거절한다
        return {"code": sym, "name": d.get("name") or sym, "price": d["price"], "prev": d["prev"], "open": d.get("open") or 0, "high": d.get("high") or 0, "low": d.get("low") or 0, "ask": ask, "bid": bid, "askQty": askq, "bidQty": bidq, "at": time.time(), "excd": d.get("excd", "")}

    async def _place(self, side: str, sym: str, qty: int, price: float) -> dict:
        try:
            o = usorders.USOrderIn(symbol=sym, side=side, price=round(price, 2 if price >= 1 else 4), qty=int(qty))
            res = await usorders.place(o, by="봇")
        except HTTPException as e:
            return {"ok": False, "msg": str(e.detail), "status": e.status_code}
        except Exception as e:  # noqa: BLE001 - 입력 검사 실패 등
            return {"ok": False, "msg": f"{e.__class__.__name__}: {e}", "status": 0}
        return {"ok": True, "no": res.get("orderNo", ""), "msg": res.get("msg", ""), "status": 200}

    async def buy(self, sym: str, qty: int, price: float, name: str = "") -> dict:
        return await self._place("buy", sym, qty, price)

    async def sell(self, sym: str, qty: int, kind: str, price: float = 0, name: str = "") -> dict:
        return await self._place("sell", sym, qty, price)  # 미국은 지정가만 (kind 는 모양을 맞추려고 받는다)

    async def open_orders(self) -> list[dict]:
        return [{"no": r["no"], "code": r["symbol"], "name": r["name"], "side": r["side"], "left": r["left"], "price": r["price"], "date": r["date"], "time": r["time"]} for r in await usorders.list_open()]

    async def cancel(self, no: str) -> bool:
        try:
            await usorders.cancel(no, by="봇")
            return True
        except HTTPException:
            return False


class ShadowUSBroker(RealUSBroker):
    """'주문 멈춤': 시세는 진짜를 읽고, 주문은 가짜 장부에 즉시 체결한 것으로 친다 (매수는 최우선 매도호가에, 매도는 최우선 매수호가에).
    상태는 st = {"cash": 달러, "pos": {티커: {qty, avg, name}}, "n": 주문 수}. 진짜 주문 길은 부르지 않는다."""

    kind = "shadow"

    def __init__(self, st: dict) -> None:
        self.st = st

    async def snapshot(self) -> dict:
        pos = {}
        for sym, p in self.st["pos"].items():
            px = (views._us_px.get(sym) or {}).get("price") or p["avg"]
            pos[sym] = {"code": sym, "name": p.get("name") or sym, "qty": p["qty"], "sellable": p["qty"], "avg": p["avg"], "price": px, "excd": ""}
        cash = round(float(self.st["cash"]), 2)
        return {"cash": cash, "cashTotal": cash, "positions": pos, "at": time.time()}

    def _no(self) -> str:
        self.st["n"] = int(self.st.get("n", 0)) + 1
        return f"S{self.st['n']}"

    async def buy(self, sym: str, qty: int, price: float, name: str = "") -> dict:
        cost = price * qty
        fee = cost * FEE
        if qty < 1 or cost + fee > self.st["cash"]:
            return {"ok": False, "msg": "가상 현금이 모자랍니다", "status": 400}
        self.st["cash"] -= cost + fee
        p = self.st["pos"].get(sym)
        if p:
            n = p["qty"] + qty
            p["avg"] = (p["avg"] * p["qty"] + price * qty) / n
            p["qty"] = n
        else:
            self.st["pos"][sym] = {"qty": qty, "avg": float(price), "name": name or sym}
        return {"ok": True, "no": self._no(), "msg": "가상 체결", "status": 200, "price": price}

    async def sell(self, sym: str, qty: int, kind: str, price: float = 0, name: str = "") -> dict:
        p = self.st["pos"].get(sym)
        if not p or qty < 1 or qty > p["qty"]:
            return {"ok": False, "msg": "가상 보유가 모자랍니다", "status": 400}
        if price <= 0:
            return {"ok": False, "msg": "가상 체결 가격을 모릅니다", "status": 400}
        self.st["cash"] += price * qty * (1 - FEE)
        p["qty"] -= qty
        if p["qty"] <= 0:
            self.st["pos"].pop(sym)
        return {"ok": True, "no": self._no(), "msg": "가상 체결", "status": 200, "price": price}

    async def open_orders(self) -> list[dict]:
        return []

    async def cancel(self, no: str) -> bool:
        return True


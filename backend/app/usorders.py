"""해외(미국) 주식 주문 (2026-12-03 사용자: 해외주식 거래도 해야지).

- 공식 예제(koreainvestment/open-trading-api examples_llm/overseas_stock)로 확인한 TR:
  주문 /uapi/overseas-stock/v1/trading/order   실전 매수 TTTT1002U · 매도 TTTT1006U (모의 VTTT1002U · VTTT1001U)
  정정·취소 .../order-rvsecncl  TTTT1004U (모의 VTTT1004U)
  매수가능금액 .../inquire-psamount  TTTS3007R (모의 VTTS3007R) · 미체결 .../inquire-nccs  TTTS3018R (실전만)
- 지정가만 낸다 (미국은 시장가 매수가 막힌 계좌가 많고, 봇도 '바로 살 수 있는 가격의 지정가'를 쓴다). 정규장에서만
- 한도는 국내 주문과 같은 설정(1회 금액·하루 횟수·하루 총액)을 원화로 환산해서 건다. 기록은 data/orders.jsonl 에 market=us 로 같이 남아,
  하루 횟수·총액은 국내 주문과 합쳐서 센다
- 진짜 한투 응답으로는 아직 시험하지 못했다. 응답 항목 이름은 문서 기준이고, 없으면 거절하는 쪽으로 간다 (backend/README.md '해외 주문 점검')
- 이 파일의 place·cancel 은 화면(main.py)과 미국 봇(broker_us.py)만 부른다. 개미·하네스 쪽은 못 부른다 (tests/test_autotrade.py 가 확인)
"""

from datetime import datetime

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import activity, config, market, orders, prices, views
from .kis import KISError, kis

ORDER = "/uapi/overseas-stock/v1/trading/order"
RVSECNCL = "/uapi/overseas-stock/v1/trading/order-rvsecncl"
PSAMOUNT = "/uapi/overseas-stock/v1/trading/inquire-psamount"
NCCS = "/uapi/overseas-stock/v1/trading/inquire-nccs"
EXCH = {"NAS": "NASD", "NYS": "NYSE", "AMS": "AMEX"}  # 시세 쪽 거래소 코드 → 주문 쪽
BAND_PCT = 5.0  # 현재가에서 이 % 넘게 벗어난 지정가는 거절 (손가락 실수 방지)


class USOrderIn(BaseModel):
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9.\-]{0,9}$")
    side: str = Field(pattern=r"^(buy|sell)$")
    price: float = Field(gt=0, le=1_000_000)
    qty: int = Field(ge=1, le=100_000)


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def price_ok(p: float) -> bool:
    """호가 단위: 1달러 이상은 0.01달러, 그 아래는 0.0001달러"""
    step = 100 if p >= 1 else 10_000
    return abs(p * step - round(p * step)) < 1e-6


def fmt_price(p: float) -> str:
    return f"{p:.2f}" if p >= 1 else f"{p:.4f}"


def _now() -> datetime:
    return datetime.now(market.KST)


async def buyable(sym: str, excd: str, price: float) -> dict:
    """주문가능금액(달러)과 최대 수량. 통합증거금이면 원화 예수금으로 살 수 있는 만큼까지 한투가 계산해 준다"""
    d = await kis.get(
        PSAMOUNT,
        config.tr("VTTS3007R"),
        {"CANO": config.KIS_CANO, "ACNT_PRDT_CD": config.KIS_ACNT_PRDT_CD, "OVRS_EXCG_CD": EXCH.get(excd, "NASD"), "OVRS_ORD_UNPR": fmt_price(price), "ITEM_CD": sym},
    )
    o = d.get("output") or {}
    amt = _f(o.get("ovrs_ord_psbl_amt")) or _f(o.get("ord_psbl_frcr_amt"))
    qty = int(_f(o.get("max_ord_psbl_qty")) or _f(o.get("ord_psbl_qty")))
    return {"usd": amt, "qty": qty}


async def place(o: USOrderIn, by: str = "화면") -> dict:
    rec = {"at": _now().isoformat(timespec="seconds"), "mode": config.KIS_MODE, "market": "us", **o.model_dump(), "by": activity.who(by)}

    def refuse(msg: str, status: int = 400):
        orders._log({**rec, "result": "거절", "reason": msg})
        raise HTTPException(status, msg)

    from . import settings

    lim = settings.load()
    if lim["emergency"]:
        refuse("비상 정지 중이라 주문하지 않습니다 (설정에서 풀 수 있음)", 423)
    sess = market.us_session()
    if sess["code"] != "regular":
        refuse(f"미국 정규장에만 주문할 수 있습니다 (지금 {sess['label']}. 한국 시간 23:30~06:00, 서머타임 22:30~05:00)")
    done = [r for r in orders.today_log() if r.get("result") == "접수" and not r.get("action")]
    if len(done) >= lim["dailyMaxOrders"]:
        refuse(f"오늘 주문 {lim['dailyMaxOrders']}회를 넘었습니다")
    if not price_ok(o.price):
        refuse("호가 단위는 1달러 이상 0.01달러, 그 아래 0.0001달러입니다")

    try:
        d = await views.us_detail(o.symbol)
    except KISError as e:
        refuse(f"시세를 확인하지 못해 주문하지 않았습니다: {e}", 502)
    last = d["price"]
    if d.get("tradable") is False:
        refuse(f"{o.symbol} 은 지금 한투에서 거래할 수 없는 종목으로 나옵니다")
    if abs(o.price / last - 1) * 100 > BAND_PCT:
        refuse(f"현재가 ${last:,.2f} 에서 {BAND_PCT:g}% 넘게 벗어난 가격입니다 (${last * (1 - BAND_PCT / 100):,.2f} ~ ${last * (1 + BAND_PCT / 100):,.2f})")
    fx = d.get("fx") or prices.fx.get("usd") or 0
    if fx <= 0:
        refuse("환율을 받지 못해 원화 한도를 계산할 수 없습니다", 502)
    usd = o.price * o.qty
    amount = round(usd * fx)
    if amount > lim["orderLimit"]:
        refuse(f"1회 주문 한도 {lim['orderLimit']:,}원을 넘습니다 (이 주문은 약 {amount:,}원)")
    if sum(r.get("amount", 0) for r in done) + amount > lim["dailyMaxAmount"]:
        refuse(f"하루 주문 총액 {lim['dailyMaxAmount']:,}원을 넘습니다")
    ex = d.get("excd") or prices._excd.get(o.symbol) or "NAS"
    try:
        if o.side == "buy":
            b = await buyable(o.symbol, ex, o.price)
            if (b["qty"] and o.qty > b["qty"]) or usd > b["usd"] + 1e-9:
                refuse(f"주문가능금액 ${b['usd']:,.2f}(최대 {b['qty']:,}주)가 모자랍니다")
        else:
            bal = await market.fetch_balance()
            h = next((x for x in bal.get("overseas", []) if x["symbol"] == o.symbol), None)
            have = int((h or {}).get("sellable") or (h or {}).get("qty") or 0)
            if o.qty > have:
                refuse(f"매도가능수량은 {have:,}주입니다")
        res = await kis.post(
            ORDER,
            config.tr("VTTT1002U" if o.side == "buy" else "VTTT1001U"),
            {
                "CANO": config.KIS_CANO,
                "ACNT_PRDT_CD": config.KIS_ACNT_PRDT_CD,
                "OVRS_EXCG_CD": EXCH.get(ex, "NASD"),
                "PDNO": o.symbol,
                "ORD_QTY": str(o.qty),
                "OVRS_ORD_UNPR": fmt_price(o.price),
                "CTAC_TLNO": "",
                "MGCO_APTM_ODNO": "",
                "SLL_TYPE": "" if o.side == "buy" else "00",
                "ORD_SVR_DVSN_CD": "0",
                "ORD_DVSN": "00",  # 지정가
            },
        )
    except KISError as e:
        refuse(f"한투가 주문을 받지 않았습니다: {e}", 502)
    out = res.get("output") or {}
    done_rec = {**rec, "result": "접수", "orderNo": out.get("ODNO", ""), "orderTime": out.get("ORD_TMD", ""), "msg": res.get("msg1", "").strip(), "amount": amount, "usd": round(usd, 4), "fx": fx, "excd": ex, "name": d.get("name", "")}
    orders._log(done_rec)
    try:  # 잔고는 다음 갱신 때 바뀐다. 바로 한 번 더 받아 둔다
        await market.fetch_balance()
    except KISError:
        pass
    return done_rec


# ---------- 미체결 보기·취소 ----------
def _norm(r: dict) -> dict:
    qty = int(_f(r.get("ft_ord_qty")))
    filled = int(_f(r.get("ft_ccld_qty")))
    left = int(_f(r["nccs_qty"])) if "nccs_qty" in r else max(0, qty - filled)
    t = r.get("ord_tmd", "") or ""
    dt = r.get("ord_dt", "") or ""
    return {
        "no": r.get("odno", ""), "orig": r.get("orgn_odno", ""), "symbol": (r.get("pdno") or "").strip(), "name": r.get("prdt_name", "") or "",
        "side": "sell" if r.get("sll_buy_dvsn_cd") == "01" else "buy", "price": _f(r.get("ft_ord_unpr3")), "qty": qty, "filled": filled, "left": left,
        "date": f"{dt[:4]}-{dt[4:6]}-{dt[6:]}" if len(dt) == 8 else dt, "time": f"{t[:2]}:{t[2:4]}:{t[4:6]}" if len(t) >= 6 else t,
        "excd": r.get("ovrs_excg_cd", ""),
    }


async def list_open() -> list[dict]:
    """미국 미체결 주문. 한투 미체결 조회는 실전만 된다 (모의는 빈 목록)"""
    if not config.REAL:
        return []
    rows, fk, nk, cont = [], "", "", ""
    for _ in range(5):
        d = await kis.get(
            NCCS,
            "TTTS3018R",
            {"CANO": config.KIS_CANO, "ACNT_PRDT_CD": config.KIS_ACNT_PRDT_CD, "OVRS_EXCG_CD": "NASD", "SORT_SQN": "DS", "CTX_AREA_FK200": fk, "CTX_AREA_NK200": nk},
            tr_cont=cont,
        )
        rows += d.get("output") or []
        if d.get("_tr_cont") not in ("M", "F"):
            break
        fk, nk, cont = d.get("ctx_area_fk200", ""), d.get("ctx_area_nk200", ""), "N"
    return [x for x in (_norm(r) for r in rows) if x["no"] and x["left"] > 0]


async def cancel(no: str, by: str = "화면") -> dict:
    rec = {"at": _now().isoformat(timespec="seconds"), "mode": config.KIS_MODE, "market": "us", "action": "취소", "orderNo": no, "by": activity.who(by)}
    o = next((x for x in await list_open() if x["no"] == no), None)
    if not o:
        orders._log({**rec, "result": "거절", "reason": "미체결 주문을 찾지 못함"})
        raise HTTPException(404, "미체결 주문을 찾지 못했습니다 (이미 체결됐거나 취소됐을 수 있습니다)")
    ex = {"NASD": "NASD", "NYSE": "NYSE", "AMEX": "AMEX"}.get(o["excd"]) or EXCH.get(prices._excd.get(o["symbol"], ""), "NASD")
    try:
        d = await kis.post(
            RVSECNCL,
            config.tr("VTTT1004U"),
            {
                "CANO": config.KIS_CANO,
                "ACNT_PRDT_CD": config.KIS_ACNT_PRDT_CD,
                "OVRS_EXCG_CD": ex,
                "PDNO": o["symbol"],
                "ORGN_ODNO": o["no"],
                "RVSE_CNCL_DVSN_CD": "02",
                "ORD_QTY": str(o["left"]),
                "OVRS_ORD_UNPR": "0",
                "MGCO_APTM_ODNO": "",
                "ORD_SVR_DVSN_CD": "0",
            },
        )
    except KISError as e:
        orders._log({**rec, "symbol": o["symbol"], "result": "거절", "reason": str(e)})
        raise HTTPException(502, f"한투가 취소를 받지 않았습니다: {e}") from None
    res = {**rec, "symbol": o["symbol"], "qty": o["left"], "result": "접수", "msg": d.get("msg1", "").strip()}
    orders._log(res)
    return res

"""종목 화면(토스 모양)이 쓰는 시세 자료 (2026-12-03): 체결·분봉·투자자·뉴스(국내), 1호가·분봉·뉴스(미국).

- 한투 호출 이름은 공식 예제(koreainvestment/open-trading-api examples_llm)로 확인했다:
  국내 체결 inquire-ccnl FHKST01010300 · 당일분봉 inquire-time-itemchartprice FHKST03010200 · 투자자 inquire-investor FHKST01010900 · 뉴스 news-title FHKST01011800
  미국 1호가 inquire-asking-price HHDFS76200100 · 분봉 inquire-time-itemchartprice HHDFS76950200 · 뉴스 news-title HHPSTH60100C1
- 응답 항목 이름은 문서·기존 코드(alerts.py) 기준이고 진짜 응답으로 다 확인하지는 못했다. 읽는 쪽은 없는 항목을 0·빈 글로 두고 죽지 않는다
- 받은 값은 잠깐 기억해 둔다 (같은 화면이 몇 초마다 다시 물어도 한투를 매번 부르지 않게). 장이 닫혀 있으면 오래 기억한다
"""

import time
from datetime import datetime

from . import market, views
from .kis import kis

CCNL = "/uapi/domestic-stock/v1/quotations/inquire-ccnl"
KR_MIN = "/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice"
INVESTOR = "/uapi/domestic-stock/v1/quotations/inquire-investor"
KR_NEWS = "/uapi/domestic-stock/v1/quotations/news-title"
US_ASK = "/uapi/overseas-price/v1/quotations/inquire-asking-price"
US_MIN = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
US_NEWS = "/uapi/overseas-price/v1/quotations/news-title"

_cache: dict[tuple, tuple[float, object]] = {}


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _i(v) -> int:
    return int(_f(v))


async def _cached(key: tuple, ttl: float, make):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    v = await make()
    _cache[key] = (time.time(), v)
    return v


def _hms(t: str) -> str:
    t = (t or "").strip()
    return f"{t[:2]}:{t[2:4]}:{t[4:6]}" if len(t) >= 6 else t


# ---------- 국내 ----------
async def kr_ccnl(code: str) -> list[dict]:
    """최근 체결 (최대 30건, 최신 먼저)"""

    async def make():
        d = await kis.get(CCNL, "FHKST01010300", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
        rows = d.get("output") or []
        if isinstance(rows, dict):
            rows = [rows]
        return [{"t": _hms(r.get("stck_cntg_hour", "")), "p": _i(r.get("stck_prpr")), "v": _i(r.get("cntg_vol")), "d": _i(r.get("prdy_vrss"))} for r in rows if _i(r.get("stck_prpr"))][:30]

    return await _cached(("ccnl", code), 3, make)


def _bars(rows: list[dict], t: str, o: str, h: str, l: str, c: str, v: str) -> list[dict]:
    out = {}
    for r in rows:
        tm = (r.get(t) or "").strip()
        if len(tm) < 4 or not _f(r.get(c)):
            continue
        out[tm[:4]] = {"t": f"{tm[:2]}:{tm[2:4]}", "o": _f(r.get(o)) or _f(r.get(c)), "h": _f(r.get(h)) or _f(r.get(c)), "l": _f(r.get(l)) or _f(r.get(c)), "c": _f(r.get(c)), "v": _i(r.get(v))}
    return [out[k] for k in sorted(out)]


async def kr_minute(code: str) -> list[dict]:
    """오늘 분봉 (1분, 오래된 것부터). 한 번에 30개라 30분씩 거슬러 올라가며 받는다 (장 시작까지, 최대 14번)"""

    async def make():
        now = datetime.now(market.KST)
        hhmm = min(now.hour * 100 + now.minute, 1530)
        hour = f"{hhmm // 100:02d}{hhmm % 100:02d}00"
        rows: list[dict] = []
        for _ in range(14):
            d = await kis.get(KR_MIN, "FHKST03010200", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_HOUR_1": hour, "FID_PW_DATA_INCU_YN": "Y", "FID_ETC_CLS_CODE": ""})
            part = d.get("output2") or []
            if not part:
                break
            rows += part
            first = min((r.get("stck_cntg_hour") or "999999") for r in part)
            if first <= "090100":
                break
            m = int(first[:2]) * 60 + int(first[2:4]) - 1
            hour = f"{m // 60:02d}{m % 60:02d}00"
        today = max((r.get("stck_bsop_date") or "" for r in rows), default="")
        rows = [r for r in rows if (r.get("stck_bsop_date") or "") == today] if today else rows
        return _bars(rows, "stck_cntg_hour", "stck_oprc", "stck_hgpr", "stck_lwpr", "stck_prpr", "cntg_vol")

    return await _cached(("kmin", code), 20 if market.kr_active() else 600, make)


async def kr_investor(code: str) -> list[dict]:
    """투자자별 순매수 수량, 최근 5거래일 (최신 먼저)"""

    async def make():
        d = await kis.get(INVESTOR, "FHKST01010900", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
        rows = d.get("output") or []
        out = []
        for r in rows[:5]:
            dt = (r.get("stck_bsop_date") or "").strip()
            if len(dt) != 8:
                continue
            out.append({"date": f"{dt[:4]}-{dt[4:6]}-{dt[6:]}", "person": _i(r.get("prsn_ntby_qty")), "foreign": _i(r.get("frgn_ntby_qty")), "inst": _i(r.get("orgn_ntby_qty"))})
        return out

    return await _cached(("inv", code), 60 if market.kr_active() else 1800, make)


def _stamp(dt: str, tm: str) -> str:
    dt, tm = (dt or "").strip(), (tm or "").strip()
    return f"{dt[4:6]}/{dt[6:]} {tm[:2]}:{tm[2:4]}" if len(dt) == 8 and len(tm) >= 4 else ""


async def kr_news(code: str) -> list[dict]:
    async def make():
        p = {"FID_NEWS_OFER_ENTP_CODE": "", "FID_COND_MRKT_CLS_CODE": "", "FID_INPUT_ISCD": code, "FID_TITL_CNTT": "", "FID_INPUT_DATE_1": "", "FID_INPUT_HOUR_1": "", "FID_RANK_SORT_CLS_CODE": "", "FID_INPUT_SRNO": ""}
        rows = (await kis.get(KR_NEWS, "FHKST01011800", p)).get("output") or []
        return [{"at": _stamp(r.get("data_dt", ""), r.get("data_tm", "")), "title": (r.get("hts_pbnt_titl_cntt") or "").strip(), "src": (r.get("dorg") or "").strip()} for r in rows if (r.get("hts_pbnt_titl_cntt") or "").strip()][:30]

    return await _cached(("knews", code), 120, make)


# ---------- 미국 ----------
async def us_book(sym: str) -> dict:
    """미국 1호가 (무료 시세는 최우선 한 줄뿐). asks·bids 모양은 국내 호가와 같다 ({p, q})"""
    d = await views.us_detail(sym)

    async def make():
        r = await kis.get(US_ASK, "HHDFS76200100", {"AUTH": "", "EXCD": d["excd"], "SYMB": sym})
        o2 = r.get("output2")
        if isinstance(o2, list):
            o2 = o2[0] if o2 else {}
        o2 = o2 or {}
        ask, bid = _f(o2.get("pask1")), _f(o2.get("pbid1"))
        return {"asks": [{"p": ask, "q": _i(o2.get("vask1"))}] if ask else [], "bids": [{"p": bid, "q": _i(o2.get("vbid1"))}] if bid else [], "at": time.time()}

    return await _cached(("ubook", sym), 3, make)


async def us_minute(sym: str) -> list[dict]:
    """오늘(가장 최근 거래일) 분봉. 시각은 뉴욕 현지 (오래된 것부터)"""
    d = await views.us_detail(sym)

    async def make():
        r = await kis.get(US_MIN, "HHDFS76950200", {"AUTH": "", "EXCD": d["excd"], "SYMB": sym, "NMIN": "1", "PINC": "1", "NEXT": "", "NREC": "120", "FILL": "", "KEYB": ""})
        rows = r.get("output2") or []
        day = max((x.get("xymd") or "" for x in rows), default="")
        rows = [x for x in rows if (x.get("xymd") or "") == day] if day else rows
        return _bars(rows, "xhms", "open", "high", "low", "last", "evol")

    return await _cached(("umin", sym), 20 if market.us_session()["code"] != "closed" else 600, make)


async def us_news(sym: str) -> list[dict]:
    d = await views.us_detail(sym)

    async def make():
        rows = (await kis.get(US_NEWS, "HHPSTH60100C1", {"INFO_GB": "", "CLASS_CD": "", "NATION_CD": "", "EXCHANGE_CD": d["excd"], "SYMB": sym, "DATA_DT": "", "DATA_TM": "", "CTS": ""})).get("outblock1") or []
        return [{"at": _stamp(r.get("data_dt", ""), r.get("data_tm", "")), "title": (r.get("title") or "").strip(), "src": (r.get("source") or "").strip()} for r in rows if (r.get("title") or "").strip()][:30]

    return await _cached(("unews", sym), 180, make)


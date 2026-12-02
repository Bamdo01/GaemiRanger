"""시장 히트맵의 보기와 미국 종목 화면 (2026-11-24, 트레이딩뷰 목록을 참고해 지수별로).

- 코스피 50 은 market.py 의 UNIVERSE·quotes 를 그대로 쓴다
- 코스피 200·코스닥 150·S&P 500·나스닥 100·다우 30 은 members.py 의 구성종목
  - 국내 가격: 한투 멀티 시세 (30종목씩)
  - 미국 가격: 한투 해외 시가총액 순위를 쪽마다 넘겨 한꺼번에 (나스닥·뉴욕 각 최대 8쪽). 순위에 없는 종목만 종목별로
- 거래대금 30 은 한투 순위 API (코스피·코스닥 합쳐 ETF 빼고)
- 화면이 보고 있는 보기만 갱신한다 (안 보는 보기로 한투 호출을 쓰지 않게)
- 국내 업종은 종목별 조회로 조금씩 받아 data/sectors.json 에 둔다 (한 번에 많이 부르면 잔고·주문 조회가 밀린다)
- 미국 종목은 시세만. 주문은 아직 국내만
- 2026-12-03 속도 (사용자: 히트맵 불러오는 게 느림): 받은 값을 data/views_cache.json 에 두어 서버를 다시 켜도 바로 보이고,
  처음 여는 보기는 3초 안에 받은 만큼(partial)을 먼저 보여 주며, 최근에 본 보기는 뒤에서 미리 새로 받아 둔다 (warm_forever)
"""

import asyncio
import json
import os
import re
import time
from bisect import bisect_right

from . import config, market, members, prices, searchdata
from .guard import is_etf
from .kis import KISError, kis
from .universe import NAMES, SECTORS, UNIVERSE

VIEWS = {
    "kospi50": "코스피 상위 50",
    "kospi200": "코스피 200",
    "kosdaq150": "코스닥 150",
    "value30": "거래대금 상위 30",
    "sp500": "S&P 500",
    "ndx": "나스닥 100",
    "dji": "다우존스 30",
}
US_VIEWS = ("sp500", "ndx", "dji")
KR_INDEX = ("kospi200", "kosdaq150")
lists: dict[str, dict] = {}  # 보기 → {"at": 받은 시각, "stocks": [...]}
_locks: dict[str, asyncio.Lock] = {}
CACHE = config.DATA / "views_cache.json"
FIRST_WAIT = 3.0  # 처음 여는 보기는 이 초 안에 받은 만큼을 먼저 보여 준다
_seen: dict[str, float] = {}  # 보기 → 마지막으로 화면이 본 시각 (미리 받아 둘 보기를 고르려고)
_inflight: dict[str, "asyncio.Task"] = {}
_cache_state = {"loaded": False, "saved": 0.0}
SEC_FILE = config.DATA / "sectors.json"
_sec: dict[str, str] = {}
_us_names: dict[str, str] = {}  # 티커 → 한글 이름 (순위에서 본 것)
_us_px: dict[str, dict] = {}  # 티커 → 순위에서 받은 시세 {"price","prev","cap","name","excd","at"}
_us_px_at = [0.0]
_us_cache: dict[tuple, tuple[float, object]] = {}
EXCHANGES = ("NAS", "NYS", "AMS")
EX_NAME = {"NAS": "나스닥", "NYS": "뉴욕", "AMS": "아멕스"}
SECTOR_FILL_PER_ROUND = 12  # 국내 업종을 한 번 갱신할 때 새로 묻는 종목 수


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _lock_for(view: str) -> asyncio.Lock:
    """미국 보기는 같은 순위 쪽을 같이 쓰니 한 잠금, 나머지는 보기마다 (보고 있는 보기가 다른 보기 갱신 뒤에 줄 서지 않게)"""
    key = "us" if view in US_VIEWS else view
    if key not in _locks:
        _locks[key] = asyncio.Lock()
    return _locks[key]


def _load_cache() -> None:
    """서버를 다시 켠 뒤 첫 요청에서 한 번: 마지막으로 받은 값을 읽어 둔다 (낡았으면 뒤에서 새로 받고, 그동안은 이 값을 보여 준다)"""
    if _cache_state["loaded"]:
        return
    _cache_state["loaded"] = True
    try:
        d = json.loads(CACHE.read_text("utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(d, dict):
        return
    for v, hit in (d.get("lists") or {}).items():
        if v in VIEWS and isinstance(hit, dict) and hit.get("stocks") and v not in lists:
            lists[v] = {"at": _f(hit.get("at")), "stocks": hit["stocks"]}
    for sym, px in (d.get("usPx") or {}).items():
        if isinstance(px, dict) and px.get("price") and sym not in _us_px:
            _us_px[sym] = px
            if px.get("name"):
                _us_names.setdefault(sym, px["name"])
            if px.get("excd"):
                prices._excd.setdefault(sym, px["excd"])
    _us_px_at[0] = max(_us_px_at[0], _f(d.get("usPxAt")))
    for v, t in (d.get("seen") or {}).items():
        if v in VIEWS:
            _seen.setdefault(v, _f(t))


def _save_cache(force: bool = False) -> None:
    now = time.time()
    if not force and now - _cache_state["saved"] < 20:
        return  # 보기마다 자주 쓰면 파일이 바쁘다: 20초에 한 번
    _cache_state["saved"] = now
    try:
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"lists": lists, "usPx": _us_px, "usPxAt": _us_px_at[0], "seen": _seen}, ensure_ascii=False), "utf-8")
        os.replace(tmp, CACHE)
    except OSError:
        pass


def _sectors() -> dict[str, str]:
    if not _sec and SEC_FILE.exists():
        try:
            _sec.update(json.loads(SEC_FILE.read_text("utf-8")))
        except (OSError, ValueError):
            pass
    return _sec


def _save_sectors() -> None:
    try:
        SEC_FILE.write_text(json.dumps(_sec, ensure_ascii=False), "utf-8")
    except OSError:
        pass


def sector_of(code: str) -> str:
    return SECTORS.get(code) or _sectors().get(code) or (market.quotes.get(code) or {}).get("sector") or "기타"


async def _fill_kr_sectors(codes: list[str]) -> None:
    for code in codes:
        try:
            q = await market.fetch_quote(code)
        except KISError:
            continue
        _sec[code] = q.get("sector") or "기타"
    _save_sectors()


def _queue_kr_sectors(codes: list[str]) -> None:
    need = [c for c in codes if c not in SECTORS and c not in _sectors() and (market.quotes.get(c) or {}).get("sector") in (None, "", "기타")]
    if need:
        market._later("sec:kr", _fill_kr_sectors(need[:SECTOR_FILL_PER_ROUND]))


# ---------- 국내 ----------
async def _value30() -> list[dict]:
    """거래대금: 한 번에 30개라 ETF 를 빼면 모자라서 코스피·코스닥을 따로 받아 합친다"""
    rows: list[dict] = []
    for mk in ("0001", "1001"):
        part = await kis.get(
            "/uapi/domestic-stock/v1/quotations/volume-rank",
            "FHPST01710000",
            {"FID_COND_MRKT_DIV_CODE": "J", "FID_COND_SCR_DIV_CODE": "20171", "FID_INPUT_ISCD": mk, "FID_DIV_CLS_CODE": "1", "FID_BLNG_CLS_CODE": "3", "FID_TRGT_CLS_CODE": "111111111", "FID_TRGT_EXLS_CLS_CODE": "0000000000", "FID_INPUT_PRICE_1": "", "FID_INPUT_PRICE_2": "", "FID_VOL_CNT": "", "FID_INPUT_DATE_1": ""},
        )
        rows += part.get("output") or []
    rows.sort(key=lambda r: -_f(r.get("acml_tr_pbmn")))
    out = []
    for r in rows:
        if len(out) >= 30:
            break
        code = r.get("mksc_shrn_iscd", "")
        price = _f(r.get("stck_prpr"))
        if not code or not price or is_etf(r.get("hts_kor_isnm") or ""):
            continue  # 레버리지·인버스 ETF 는 히트맵에서 뺀다 (종목만)
        prev = price - _f(r.get("prdy_vrss"))
        out.append({"code": code, "name": NAMES.get(code) or r.get("hts_kor_isnm") or code, "sector": sector_of(code), "price": price, "prev": prev or price, "cap": _f(r.get("lstn_stcn")) * (prev or price) / 1e12, "vol": int(_f(r.get("acml_vol"))), "val": int(_f(r.get("acml_tr_pbmn"))) or None, "at": time.time()})
    _queue_kr_sectors([s["code"] for s in out])
    return out


async def _kr_index(view: str) -> list[dict]:
    mem = members.get(view)
    if not mem:
        return []
    codes = [m["code"] for m in mem]
    # 시세 캐시(quotes)를 30종목씩 채운다. 초당 건수 초과로 한 묶음이 실패하면 1초 쉬고 한 번 더 (2026-11-24 확인)
    for k in range(0, len(codes), 30):
        part = codes[k : k + 30]
        try:
            await market.fetch_multi(part)
        except KISError:
            await asyncio.sleep(1.1)
            try:
                await market.fetch_multi(part)
            except KISError:
                pass
    return _kr_rows(view)


def _kr_rows(view: str) -> list[dict]:
    """지금까지 받아 둔 시세로 보기를 만든다 (받는 중이면 받은 만큼)"""
    out = []
    for m in members.get(view):
        q = market.quotes.get(m["code"])
        if not q or not q.get("price"):
            continue
        # 업종은 한투 마스터의 지수업종 (한 보기 안에서 같은 기준으로 묶이게)
        out.append({"code": m["code"], "name": NAMES.get(m["code"]) or m["name"], "sector": m.get("sector") or sector_of(m["code"]), "price": q["price"], "prev": q.get("prev") or q["price"], "cap": m.get("cap") or q.get("cap") or 0, "vol": q.get("vol"), "val": q.get("val"), "at": q.get("at", time.time())})
    return out


# ---------- 미국 ----------
async def _us_rank_pages(want: set[str]) -> None:
    """한투 해외 시가총액 순위를 쪽마다 (KEYB 에 받은 개수, tr_cont N. 2026-11-24 확인). 원하는 종목을 다 찾으면 멈춘다"""
    fx = prices.fx.get("usd") or 0
    found: set[str] = set()
    for ex in ("NAS", "NYS"):
        got = 0
        for page in range(8):
            args = ("/uapi/overseas-stock/v1/ranking/market-cap", "HHDFS76350100", {"EXCD": ex, "VOL_RANG": "0", "KEYB": str(got) if got else "", "AUTH": "", "CURR_GB": "0"})
            try:
                d = await kis.get(*args, tr_cont="N" if got else "")
            except KISError:
                await asyncio.sleep(1.1)  # 초당 건수 초과면 한 번 더
                d = await kis.get(*args, tr_cont="N" if got else "")
            fx = fx or _f((d.get("output1") or {}).get("t_rate"))
            rows = d.get("output2") or []
            now = time.time()
            for r in rows:
                sym, last, rate = r.get("symb", ""), _f(r.get("last")), _f(r.get("rate"))
                if not sym or not last:
                    continue
                _us_names[sym] = r.get("name") or sym
                prices._excd.setdefault(sym, r.get("excd") or ex)
                _us_px[sym] = {"price": last, "prev": last / (1 + rate / 100) if rate > -100 else last, "cap": _f(r.get("tomv")) * fx / 1e12, "name": r.get("name") or sym, "excd": r.get("excd") or ex, "vol": int(_f(r.get("tvol"))), "at": now}
                found.add(sym)
            got += len(rows)
            if len(rows) < 100 or want <= found:
                break
        if want <= found:
            break
    _us_px_at[0] = time.time()


async def _us_missing(syms: list[str]) -> None:
    """순위에 없던 종목 (작은 종목·아멕스 등)은 종목별 상세로 조금씩"""
    for s in syms[:10]:
        try:
            d = await us_detail(s)
        except KISError:
            continue
        fx = d.get("fx") or prices.fx.get("usd") or 0
        _us_px[s] = {"price": d["price"], "prev": d["prev"], "cap": d.get("capUsd", 0) * fx / 1e12, "name": d["name"], "excd": d["excd"], "vol": 0, "at": time.time()}


async def _us_index(view: str) -> list[dict]:
    mem = members.get(view)
    if not mem:
        return []
    want = {m["code"] for m in mem}
    moving = market.us_session()["code"] != "closed"
    if time.time() - _us_px_at[0] > (60 if moving else 1800) or not want <= set(_us_px):
        await _us_rank_pages(want)
    missing = [s for s in want if s not in _us_px]
    if missing:
        market._later(f"usmiss:{view}", _us_missing(missing))
    return _us_rows(view)


def _us_rows(view: str) -> list[dict]:
    """지금까지 받아 둔 순위 시세로 보기를 만든다 (받는 중이면 받은 만큼)"""
    out = []
    for m in members.get(view):
        p = _us_px.get(m["code"])
        if not p:
            continue
        sector = m.get("sector") or members.us_sector(m["code"]) or _sectors().get(f"us:{m['code']}") or "기타"
        out.append({"code": m["code"], "name": p["name"] or m["name"], "sector": sector, "price": p["price"], "prev": p["prev"], "cap": p["cap"], "vol": p.get("vol"), "cur": "USD", "excd": p["excd"], "at": p["at"]})
    return out


# ---------- 보기 ----------
def _kospi50() -> list[dict]:
    return [market.quotes[c] for c, _, _ in UNIVERSE if c in market.quotes]


def _stale(view: str) -> bool:
    hit = lists.get(view)
    if not hit:
        return True
    moving = market.us_session()["code"] != "closed" if view in US_VIEWS else market.kr_active()
    return time.time() - hit["at"] > (60 if moving else 1800)


async def refresh(view: str) -> None:
    await members.refresh()  # 하루 한 번 (오늘 받았으면 바로 끝)
    async with _lock_for(view):
        if not _stale(view):
            return
        if view == "value30":
            stocks = await _value30()
        elif view in KR_INDEX:
            stocks = await _kr_index(view)
        else:
            stocks = await _us_index(view)
        if stocks:
            lists[view] = {"at": time.time(), "stocks": stocks}
            _save_cache()


def _start(view: str) -> "asyncio.Task":
    """보기 하나를 뒤에서 새로 받는다. 이미 받는 중이면 그것을 돌려준다"""
    t = _inflight.get(view)
    if t is not None and not t.done():
        return t

    async def run() -> None:
        try:
            await refresh(view)
        except Exception:  # noqa: BLE001 - 실패는 kis.last_error 에 남고, 다음 요청·미리 받기 때 다시
            pass

    t = asyncio.get_running_loop().create_task(run())
    _inflight[view] = t
    t.add_done_callback(lambda done: _inflight.pop(view, None) if _inflight.get(view) is done else None)
    return t


def _so_far(view: str) -> list[dict]:
    """처음 여는 보기를 아직 다 못 받았을 때 보여 줄, 지금까지 받은 만큼"""
    if view in US_VIEWS:
        return _us_rows(view)
    if view in KR_INDEX:
        return _kr_rows(view)
    return []


async def get_view(view: str) -> dict:
    """화면이 고른 보기의 종목. 처음이면 3초까지 기다려 받은 만큼(partial)을 먼저 주고, 그 뒤는 낡았으면 뒤에서 새로"""
    if view not in VIEWS:
        view = "kospi50"
    partial = False
    if view == "kospi50":
        stocks = _kospi50()
    else:
        _load_cache()
        _seen[view] = time.time()
        if view not in lists:
            done, _ = await asyncio.wait({_start(view)}, timeout=FIRST_WAIT)
            partial = not done
        elif _stale(view):
            _start(view)
        stocks = (lists.get(view) or {}).get("stocks") or (_so_far(view) if partial else [])
        if view not in US_VIEWS:
            # 시세 캐시에 더 새 값이 있으면 그것으로 (보유 종목은 실시간으로 받고 있다)
            stocks = [{**s, **{k: market.quotes[s["code"]][k] for k in ("price", "prev") if s["code"] in market.quotes and market.quotes[s["code"]].get("at", 0) > s["at"]}, "sector": s["sector"] if view in KR_INDEX else sector_of(s["code"])} for s in stocks]
    total = len(members.get(view)) if view in KR_INDEX or view in US_VIEWS else len(stocks)
    return {"view": view, "views": VIEWS, "stocks": stocks, "total": total, "partial": partial, "at": max([s.get("at", 0) for s in stocks], default=None)}


async def warm_once(first: bool = False) -> list[str]:
    """최근에 본 보기 중 낡은 것을 미리 새로 받는다. first 는 서버를 막 켠 때: 하루 안에 본 보기까지, 그 뒤는 30분 안에 본 것만"""
    _load_cache()
    now = time.time()
    done = []
    for v, t in sorted(_seen.items(), key=lambda x: -x[1]):
        if v == "kospi50" or v not in VIEWS or now - t > (86400 if first else 1800) or not _stale(v):
            continue
        try:
            await refresh(v)
            done.append(v)
        except Exception:  # noqa: BLE001
            pass
    if done:
        _save_cache(force=True)
    return done


async def warm_forever() -> None:
    await asyncio.sleep(25)
    first = True
    while True:
        try:
            if config.kis_configured():
                await warm_once(first)
                first = False
        except Exception:  # noqa: BLE001 - 미리 받기가 죽지 않게
            pass
        await asyncio.sleep(30)


def kr_name(code: str) -> str:
    """국내 종목 이름: 단건 시세 응답에는 이름이 없어서 순위·잔고에서 본 이름으로"""
    for s in (lists.get("value30") or {}).get("stocks", []) + members.get("kospi200") + members.get("kosdaq150"):
        if s["code"] == code:
            return s["name"]
    for h in market.balance.get("holdings", []):
        if h.get("code") == code and h.get("name"):
            return h["name"]
    return ""


# ---------- 미국 종목 ----------
def is_us_symbol(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][A-Z0-9.\-/]{0,9}", s or ""))


async def _cached(key: tuple, ttl: float, make):
    hit = _us_cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    v = await make()
    _us_cache[key] = (time.time(), v)
    return v


async def us_detail(sym: str) -> dict:
    sym = sym.upper()
    moving = market.us_session()["code"] != "closed"

    async def make():
        tries = [prices._excd[sym]] if prices._excd.get(sym) else list(EXCHANGES)
        for ex in tries:
            try:
                o = (await kis.get("/uapi/overseas-price/v1/quotations/price-detail", "HHDFS76200200", {"AUTH": "", "EXCD": ex, "SYMB": sym})).get("output") or {}
            except KISError:
                continue
            last = _f(o.get("last"))
            if last <= 0:
                continue
            prices._excd[sym] = ex
            name = _us_names.get(sym) or _held_name(sym) or await _us_name(sym, ex)
            return {
                "code": sym,
                "name": name,
                "excd": ex,
                "exName": EX_NAME.get(ex, ex),
                "sector": (o.get("e_icod") or "").strip(),
                "price": last,
                "prev": _f(o.get("base")) or last,
                "open": _f(o.get("open")),
                "high": _f(o.get("high")),
                "low": _f(o.get("low")),
                "w52h": _f(o.get("h52p")),
                "w52l": _f(o.get("l52p")),
                "per": _f(o.get("perx")),
                "pbr": _f(o.get("pbrx")),
                "eps": _f(o.get("epsx")),
                "capUsd": _f(o.get("tomv")),
                "fx": _f(o.get("t_rate")) or prices.fx.get("usd") or 0,
                "priceKrw": _f(o.get("t_xprc")),
                "tradable": "가능" in (o.get("e_ordyn") or ""),
                "cur": "USD",
                "at": time.time(),
            }
        return {}

    d = await _cached(("d", sym), 5 if moving else 60, make)
    if not d:
        raise KISError(f"{sym}: 나스닥·뉴욕·아멕스에서 찾지 못했습니다", "NOTFOUND")
    return d


def _held_name(sym: str) -> str:
    for o in market.balance.get("overseas", []):
        if o.get("symbol") == sym and o.get("name"):
            return o["name"]
    return ""


async def _us_name(sym: str, ex: str) -> str:
    code = {"NAS": "512", "NYS": "513", "AMS": "529"}.get(ex, "512")
    try:
        o = (await kis.get("/uapi/overseas-price/v1/quotations/search-info", "CTPF1702R", {"PRDT_TYPE_CD": code, "PDNO": sym})).get("output") or {}
    except KISError:
        return sym
    n = (o.get("prdt_name") or o.get("ovrs_item_name") or o.get("prdt_eng_name") or sym).strip()
    _us_names[sym] = n
    return n


async def us_candles(sym: str, period: str) -> list[dict]:
    """일(D)·주(W)·월(M)봉. 한 번에 100개, 일봉은 두 번 (약 200일)"""
    sym = sym.upper()
    if not prices._excd.get(sym):
        await us_detail(sym)
    ex = prices._excd.get(sym) or "NAS"
    gubn = {"D": "0", "W": "1", "M": "2"}[period]

    async def make():
        rows: dict[str, dict] = {}
        bymd = ""
        for _ in range(2 if period == "D" else 1):
            d = await kis.get("/uapi/overseas-price/v1/quotations/dailyprice", "HHDFS76240000", {"AUTH": "", "EXCD": ex, "SYMB": sym, "GUBN": gubn, "BYMD": bymd, "MODP": "1"})
            part = [r for r in d.get("output2") or [] if r.get("xymd") and _f(r.get("clos")) > 0]
            for r in part:
                t = r["xymd"]
                rows[t] = {"t": f"{t[:4]}-{t[4:6]}-{t[6:]}", "o": _f(r.get("open")), "h": _f(r.get("high")), "l": _f(r.get("low")), "c": _f(r.get("clos")), "v": int(_f(r.get("tvol")))}
            if len(part) < 100:
                break
            bymd = min(r["xymd"] for r in part)
        return [rows[k] for k in sorted(rows)]

    moving = market.us_session()["code"] != "closed"
    return await _cached(("c", sym, period), 60 if moving else 600, make)


# ---------- 검색 (국내 + 미국) ----------
_pool_memo: dict = {}  # {"key": 명단이 바뀌었는지 보는 값, "pool": [...]}


def reset_search_cache() -> None:
    _pool_memo.clear()


_LATIN_LEAD = re.compile(r"^[A-Za-z0-9&]+\s*(?=[가-힣])")


def _alias_codes() -> set[str]:
    return set(searchdata.ALIASES.values())


def _pool_key() -> tuple:
    return (
        members.load().get("at"),
        len(members.get("kospi_all")) + len(members.get("kosdaq_all")) + len(members.get("us_all")),
        sum(len(members.get(k)) for k in ("kospi200", "kosdaq150", *US_VIEWS)),
        len(_us_names),
        len((lists.get("value30") or {}).get("stocks", [])),
    )


def _build_pool() -> "_Pool":
    """검색할 수 있는 모든 종목: (코드, 보여 줄 이름, 시장, 순서, 정리한 코드, 정리한 이름들, 줄임말들, 이름표를 뗀 이름들). 순서가 작을수록 앞 (큰 종목·자주 보는 종목)"""
    from . import harness

    norm = searchdata.norm
    info: dict[str, dict] = {}

    def put(code: str, name: str, mk: str, rank: float, alts: tuple | list = ()) -> None:
        if not code or not name:
            return
        cur = info.get(code)
        if cur is None:  # 먼저 넣은 쪽이 보여 줄 이름 (직접 고른 이름 → 마스터 순)
            info[code] = {"name": name, "mk": mk, "rank": rank, "alts": [a for a in alts if a and a != name]}
            return
        cur["rank"] = min(cur["rank"], rank)
        for a in (name, *alts):
            if a and a != cur["name"] and a not in cur["alts"]:
                cur["alts"].append(a)

    # 1) 직접 고른 이름이 있는 종목 (큰 종목 → 앞)
    for i, (c, n, _) in enumerate(UNIVERSE):
        put(c, n, "코스피", i)
    for i, s in enumerate(sorted(members.get("kospi200"), key=lambda x: -x.get("cap", 0))):
        put(s["code"], NAMES.get(s["code"]) or s["name"], "코스피", 100 + i)
    for i, s in enumerate((lists.get("value30") or {}).get("stocks", [])):
        put(s["code"], NAMES.get(s["code"]) or s["name"], "국내", 200 + i)
    for i, s in enumerate(sorted(members.get("kosdaq150"), key=lambda x: -x.get("cap", 0))):
        put(s["code"], s["name"], "코스닥", 300 + i)
    for code, n in harness.KR_ETF.items():
        put(code, n, "ETF", 450)
    # 미국: 마스터의 한글·영어 이름을 먼저 모아 둔다
    ovs = {r[0]: r for r in members.get("us_all")}
    big_us = {sym: i for i, sym in enumerate(searchdata.US_KO)}  # 큰 종목 순
    fallback_ko = {} if ovs else searchdata.US_KO
    for v in US_VIEWS:
        for j, s in enumerate(members.get(v)):
            sym = s["code"]
            r = ovs.get(sym)
            ko = _us_names.get(sym) or (r[1] if r and r[1] else "") or fallback_ko.get(sym) or s["name"]
            put(sym, ko, "미국", 1000 + big_us.get(sym, 100 + j), [s["name"], r[2] if r else "", fallback_ko.get(sym, "")])
    for i, (sym, n) in enumerate(searchdata.US_ETF_NAMES.items()):  # 이름표의 순서가 큰 ETF 순
        r = ovs.get(sym)
        put(sym, n, "미국 ETF", 3500 + i, [*(searchdata.US_ETF_ALTS.get(sym) or []), *([r[1], r[2]] if r else [])])
    for sym, n in _us_names.items():
        r = ovs.get(sym)
        put(sym, n, "미국", 4000, [r[2]] if r else [])
    for sym, n in fallback_ko.items():  # 명단을 아직 못 받았을 때도 주요 종목은 한글 이름으로 찾게
        put(sym, n, "미국", 4500)
    # 2) 마스터의 나머지 전 종목
    for key, mk, base in (("kospi_all", "코스피", 5000), ("kosdaq_all", "코스닥", 6000)):
        for s in members.get(key):
            if config.is_kr_code(s["code"]):  # 화면에서 열 수 없는 코드(ETN 등)는 뺀다
                put(s["code"], s["name"], "ETF" if s["name"].upper().startswith(tuple(b.upper() for b in searchdata.ETF_BRANDS)) else mk, base)
    for sym, ko, en, kind in members.get("us_all"):
        put(sym, ko or en, "미국 ETF" if kind == "3" else "미국", 7000, [en])
    entries = []
    for code, v in info.items():
        raw = [v["name"], *v["alts"]]
        names = tuple(dict.fromkeys(x for x in map(norm, raw) if x))
        ali = tuple(a for a, c in searchdata.ALIASES.items() if c == code and a not in names) if code in _alias_codes() else ()
        # 앞의 영문 이름표를 뗀 이름 (SK스퀘어 → 스퀘어, KODEX 코스닥150 → 코스닥150). 초성·앞부분·포함 검색에만 쓴다
        weak: list[str] = []
        for x in raw:
            m = _LATIN_LEAD.match(x)
            w = norm(x[m.end() :]) if m else ""
            if len(w) >= 2 and w not in names and w not in ali and w not in weak:
                weak.append(w)
        weak = tuple(weak)
        entries.append((code, v["name"], v["mk"], v["rank"], norm(code), names, ali, weak))
    return _Pool(entries)


class _Pool:
    """검색 명단. 모든 이름·코드를 줄바꿈으로 이어 붙인 긴 글 하나에서 한 번에 찾고(빠름), 찾은 자리를 종목으로 되돌린다"""

    __slots__ = ("entries", "big", "starts", "owner", "index")

    def __init__(self, entries: list[tuple]) -> None:
        self.entries = entries
        self.index = {e[0]: i for i, e in enumerate(entries)}
        segs: list[str] = []
        self.starts: list[int] = []
        self.owner: list[int] = []
        pos = 0
        for i, e in enumerate(entries):
            for s in dict.fromkeys((e[4], *e[5], *e[6], *e[7])):
                segs.append(s)
                self.starts.append(pos)
                self.owner.append(i)
                pos += len(s) + 1
        self.big = "\n".join(segs)

    def candidates(self, nq: str, rx) -> set[int]:
        """검색어가 들어 있는 이름·코드가 있는 종목 번호들 (초성이 있으면 정규식으로)"""
        out: set[int] = set()
        if rx is None:
            i = self.big.find(nq)
            while i >= 0:
                out.add(self.owner[bisect_right(self.starts, i) - 1])
                i = self.big.find(nq, i + 1)
        else:
            for m in rx.finditer(self.big):
                out.add(self.owner[bisect_right(self.starts, m.start()) - 1])
        return out


def _pool() -> _Pool:
    key = _pool_key()
    if _pool_memo.get("key") != key:
        _pool_memo["pool"] = _build_pool()
        _pool_memo["key"] = key
    return _pool_memo["pool"]


def _score(pool: "_Pool", extra: list[tuple], held: dict, nq: str) -> dict[str, tuple[tuple, tuple]]:
    """검색어 하나에 맞는 종목 → (정렬 열쇠, 종목). 열쇠가 작을수록 앞"""
    rx = searchdata.jamo_pattern(nq)
    out: dict[str, tuple[tuple, tuple]] = {}
    for e in (*(pool.entries[i] for i in pool.candidates(nq, rx)), *extra):
        code, name, mk, rank, nc, names, ali, weak = e
        loose = ali + weak  # 줄임말, 이름표를 뗀 이름: 정확히 같음은 진짜 이름보다 뒤
        if nc == nq or (nq in names and config.is_kr_code(code)):
            tier = 0  # 코드가 같음. 국내는 이름이 같아도 여기 (KT·DB·SBS 는 같은 글자의 미국 티커보다 앞)
        elif nq in names or nq in ali:
            tier = 1
        elif nc.startswith(nq) or any(n.startswith(nq) for n in names + loose):
            tier = 2
        elif any(nq in n for n in names + loose):
            tier = 3
        elif rx and any(rx.match(n) for n in names + loose):
            tier = 2
        elif rx and any(rx.search(n) for n in names + loose):
            tier = 3
        else:
            continue
        out[code] = ((tier, -1 if code in held else rank, len(name), code), e)
    return out


def _score_tokens(pool: "_Pool", tokens: list[str]) -> dict[str, tuple[tuple, tuple]]:
    """띄어 쓴 검색어(나스닥 레버리지)의 토막이 한 종목의 이름에 모두 들어 있으면 맞는 것으로 (붙여 쓴 것보다는 뒤)"""
    out: dict[str, tuple[tuple, tuple]] = {}
    for i in pool.candidates(max(tokens, key=len), None):
        code, name, mk, rank, nc, names, ali, weak = e = pool.entries[i]
        allv = names + ali + weak
        if all(any(t in n for n in allv) for t in tokens):
            out[code] = ((3, rank, len(name), code), e)
    return out


def search(q: str) -> list[dict]:
    """종목 검색 (2026-12-01 다시 씀). 공백·기호·대소문자를 가리지 않고, 줄임말(삼전·하닉·엔비)·초성(ㅅㅅㅈㅈ)·코덱스200 도 찾는다.
    순서: 코드가 같음(국내는 이름이 같아도) → 이름이 같음(줄임말 포함) → 이름·코드가 이걸로 시작 → 이름에 들어 있음. 같은 단계에서는 큰 종목이 앞"""
    q = (q or "").strip()
    nq = searchdata.norm(q)
    if not nq:
        return []
    qu = q.upper()
    # 아직 한 번도 안 받은 명단은 뒤에서 받아 둔다 (다음 글자부터 이름으로 찾힌다)
    if not members.get("sp500") or not members.get("kospi_all") or not members.get("us_all"):
        market._later("members", members.refresh())
    held = {h["code"]: h.get("name") or h["code"] for h in market.balance.get("holdings", [])}
    held.update({o["symbol"]: o.get("name") or o["symbol"] for o in market.balance.get("overseas", [])})
    pool = _pool()
    extra = [(c, n, "국내" if config.is_kr_code(c) else "미국", 0, searchdata.norm(c), (searchdata.norm(n),), (), ()) for c, n in held.items() if c not in pool.index]
    best = _score(pool, extra, held, nq)
    fx = searchdata.fix_query(nq)  # 코덱스200 → kodex200. 원래 말로 찾은 것(에이스침대)도 그대로 둔다
    if fx != nq:
        for c, v in _score(pool, extra, held, fx).items():
            if c not in best or v[0] < best[c][0]:
                best[c] = v
    tokens = [t for t in map(searchdata.norm, q.split()) if t]
    if len(tokens) >= 2:
        for c, v in _score_tokens(pool, tokens).items():
            if c not in best or v[0] < best[c][0]:
                best[c] = v
    scored = sorted(best.values(), key=lambda x: x[0])
    out = [{"code": e[0], "name": e[1], "market": e[2]} for _, e in scored[:10]]
    # 명단에 없어도 코드·티커를 그대로 열 수 있게 (새로 상장한 종목). 미국 티커는 아무것도 못 찾았을 때만
    if not any(k[0] == 0 for k, _ in scored):
        if config.is_kr_code(qu):
            out.insert(0, {"code": qu, "name": qu, "market": "국내"})
        elif is_us_symbol(qu) and not scored:
            out.append({"code": qu, "name": f"{qu} (티커로 열기)", "market": "미국"})
    return out

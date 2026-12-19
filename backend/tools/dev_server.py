"""화면 확인용 시험 서버 (2026-12-01. 옛 임시 test_server.py 를 저장소로 옮기고 더 안전하게 고침)

    python backend/tools/dev_server.py            # 가짜 데이터 (한투 키·AI·텔레그램 없음)
    python backend/tools/dev_server.py --live     # 한투 시세만 진짜로 읽기 (backend/.env 의 키). 주문은 여전히 막힘

- 127.0.0.1 에서만 열리고, 로그인 비밀번호는 시험용 고정값(backend/tests/test.env 의 APP_PASSWORD)이다
- 데이터는 임시 폴더에 두고 끝나면 지운다. 진짜 backend/data 는 건드리지 않는다
  (--live 는 한투 토큰 캐시 파일 하나만 임시 폴더로 복사해 쓴다. 캐시가 없거나 낡았으면 토큰을 새로 받아 알림톡이 올 수 있다)
- 주문·취소·정정(한투에 보내는 POST), 텔레그램 보내기, 진짜 AI 호출은 항상 막혀 있다 (--live 여도)
- 감시·알림·하네스·본부 같은 백그라운드 반복 작업은 꺼 둔다. 화면의 단추를 직접 누를 때만 움직인다
- frontend/dist 를 같이 내보낸다. 화면을 고쳤으면 먼저 `npm run build` (python check.py 가 해 준다). 주소는 해시 방식 (/#/ants)
"""

import argparse
import asyncio
import atexit
import os
import pathlib
import secrets
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
BACK = HERE.parent
TEST_ENV = BACK / "tests" / "test.env"
PASSWORD = "test-password-1234"  # tests/test.env 와 같은 가짜 값
PREFIXES = ("KIS_", "TELEGRAM_", "APP_PASSWORD", "ANTHROPIC_", "CLAUDE_", "DART_", "SESSION_SECRET")


def prepare_env(live: bool) -> pathlib.Path:
    """app 을 불러오기 전에 부른다. 임시 데이터 폴더를 돌려준다"""
    for k in list(os.environ):
        if k.startswith(PREFIXES):
            del os.environ[k]
    data = pathlib.Path(tempfile.mkdtemp(prefix="gaemi-dev-"))
    atexit.register(shutil.rmtree, data, True)
    os.environ["GR_DATA_DIR"] = str(data)
    os.environ["GR_ENV_FILE"] = str(BACK / ".env") if live else str(TEST_ENV)
    os.environ["APP_PASSWORD"] = PASSWORD
    os.environ["COOKIE_SECURE"] = "false"
    os.environ["SESSION_SECRET"] = secrets.token_hex(32)
    if not live:
        # 화면은 "한투가 설정됨" 일 때만 서버 기능(하네스·개미 등)을 보여 준다. 가짜 값이고 통신은 막는다 (apply_offline)
        os.environ.update(KIS_MODE="mock", KIS_APP_KEY="fake-app-key-000000", KIS_APP_SECRET="fake-app-secret", KIS_ACCOUNT="00000000-01")
    if live:
        tok = BACK / "data" / "kis_token.json"
        if tok.exists():
            shutil.copy(tok, data / "kis_token.json")
    if str(BACK) not in sys.path:
        sys.path.insert(0, str(BACK))
    return data


def apply_safety(setter=setattr) -> None:
    """주문·텔레그램·진짜 AI 가 나갈 길을 모두 막는다. setter 로 monkeypatch.setattr 을 주면 시험이 끝나고 되돌아간다"""
    from fastapi import HTTPException

    from app import config, kis, orders, telegram

    async def no_order(*a, **k):
        raise HTTPException(403, "시험 서버에서는 주문·정정·취소를 할 수 없습니다")

    async def no_post(*a, **k):
        raise HTTPException(403, "시험 서버에서는 한투에 주문을 보낼 수 없습니다")

    async def silent(*a, **k):
        return 0

    for name in ("place", "cancel", "cancel_all", "modify", "_rvsecncl"):
        setter(orders, name, no_order)
    setter(kis.kis, "post", no_post)
    for name in ("send", "edit", "notify", "call"):
        setter(telegram, name, silent)
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_BIN", "DART_API_KEY"):
        setter(config, name, "")


def apply_offline(setter=setattr) -> None:
    """가짜 모드: 밖으로 나가는 모든 HTTP 를 막는다 (가짜 한투 키가 진짜 한투에 닿지 않게)"""
    import httpx

    def blocked(*a, **k):
        raise RuntimeError("시험 서버(가짜 모드)에서는 밖으로 나가는 통신이 막혀 있습니다")

    async def blocked_async(*a, **k):
        blocked()

    setter(httpx.HTTPTransport, "handle_request", blocked)
    setter(httpx.AsyncHTTPTransport, "handle_async_request", blocked_async)


DATA_MODE = "normal"  # normal | empty(보유·돈·기록 0) | full(보유 100·소식 300·규칙 50·봇 30·기록 500)


def fake_market() -> None:
    """가짜 모드의 시세·잔고를 한 번 채운다 (보유 종목 몇 개와 히트맵 종목). 실제 값이 아님"""
    import random
    import time

    from app import market
    from app.universe import UNIVERSE

    now = time.time()
    for code, name, sector in UNIVERSE:
        r = random.Random(code)
        price = round(r.uniform(20_000, 300_000), -2)
        chg = r.uniform(-0.04, 0.05)
        market.quotes[code] = {"code": code, "name": name, "sector": sector, "price": price, "prev": round(price / (1 + chg), -1), "cap": round(r.uniform(5, 400), 1), "vol": int(r.uniform(1e5, 5e6)), "at": now, "live": True}
    held = [("005930", 40), ("000660", 5), ("373220", 8)]
    if DATA_MODE == "full":  # 보유 100종목: 히트맵 50종목 + 가짜 종목 50개
        for i in range(50):
            code = f"9{i:05d}"
            r = random.Random(code)
            price = round(r.uniform(1_000, 90_000), -1)
            market.quotes[code] = {"code": code, "name": f"시험종목{i + 1}", "sector": ["반도체", "금융", "바이오", "자동차", "통신"][i % 5], "price": price, "prev": round(price / (1 + r.uniform(-0.05, 0.06)), -1), "cap": 1.0, "vol": 1000, "at": now, "live": True}
        held = [(c, 3 + i % 40) for i, c in enumerate([u[0] for u in UNIVERSE] + [f"9{i:05d}" for i in range(50)])]
    if DATA_MODE == "empty":
        held = []
    holdings = []
    for code, qty in held:
        q = market.quotes[code]
        holdings.append({"code": code, "name": q["name"], "sector": q["sector"], "qty": qty, "sellable": qty, "avg": round(q["price"] * 0.93, -2), "price": q["price"], "prev": q["prev"]})
    from app import prices

    prices.fx.update(usd=1400.0, prev=1390.0, at=now)
    # 해외 보유 하나 (나스닥100 ETF): 내 자산에서 눌러 종목 화면으로 가는 길을 시험 서버에서 볼 수 있게
    overseas = [{"symbol": "QQQM", "name": "나스닥 100", "qty": 3.0, "avg": 205.0, "price": 214.5, "excd": "NAS", "sellable": 3.0}]
    market.balance.clear()
    if DATA_MODE == "empty":
        overseas = []
    market.balance.update({"holdings": holdings, "cash": 0 if DATA_MODE == "empty" else 3_000_000, "overseas": overseas, "usdCash": 0.0, "at": now})


async def fake_market_poll() -> None:
    while True:
        fake_market()
        await asyncio.sleep(5)


def apply_idle(live: bool, setter=setattr) -> None:
    """백그라운드 반복 작업을 멈춘다 (실시간 소켓, 감시, 알림, 지킴이, 하네스, 텔레그램). 가짜 모드는 시세 수집도 멈춘다"""
    from app import alerts, autotrade, autotrade_us, company, guard, harness, market, prices, realtime, routines, rules, telegram, views

    async def idle(*a, **k):
        while True:
            await asyncio.sleep(3600)

    for mod, name in ((realtime, "kis_forever"), (realtime, "upbit_forever"), (rules, "run_forever"), (alerts, "run_forever"), (guard, "run_forever"), (harness, "run_forever"), (routines, "run_forever"), (autotrade, "run_forever"), (autotrade_us, "run_forever"), (company, "run_forever"), (views, "warm_forever"), (telegram, "poll_forever")):
        setter(mod, name, idle)
    if not live:
        setter(market, "poll_forever", fake_market_poll)  # 시세·잔고를 5초마다 새로 찍는다 (낡은 값 방지)
        setter(prices, "poll_forever", idle)


def apply_fakes(live: bool, setter=setattr) -> None:
    """가짜 AI. 가짜 모드는 가짜 시세·투자 범위·장 시간도 (--live 는 시세만 진짜)"""
    from app import ai, evolve, harness
    from tools import fakes

    setter(ai, "ask_system", fakes.make_ai())
    setter(ai, "ask_once", fakes.ask_once)
    setter(ai, "brief", fakes.brief)
    setter(ai, "answer", fakes.answer)
    setter(ai, "configured", lambda: True)
    setter(ai, "_claude_code", fakes.claude_code)  # 비서 세션도 진짜 Claude 를 띄우지 않게
    setter(ai, "backend", lambda: "claude-code")
    if not live:
        setter(harness, "price_of", fakes.price_of)
        setter(harness, "session_open", lambda asset: True)
        setter(harness, "in_universe", lambda asset, code, wide=False: wide or code in fakes.PX)
        setter(harness, "_fx", lambda: 1400.0)
        setter(harness, "_context", fakes.context)
        setter(evolve, "_real_ctx", lambda: "[실제 계좌] 시험 데이터: 삼성전자 48%, 현금 3%")
        apply_stock_fakes(setter)


def apply_stock_fakes(setter=setattr) -> None:
    """종목 화면(토스 모양)용 가짜 자료: 일·주·월봉, 분봉, 호가, 체결, 투자자, 뉴스, 미국 종목. 값은 종목 코드로 정해져 같은 모양이 늘 나온다 (실제 값이 아님)"""
    import random
    import time
    from datetime import date, timedelta

    from app import market, orders, stockdata, usorders, views

    US = {"AAPL": ("애플", 200.0, "NAS"), "MSFT": ("마이크로소프트", 410.0, "NAS"), "QQQ": ("인베스코 QQQ", 505.0, "NAS"), "SOXL": ("디렉시온 반도체 3배", 42.0, "NYS"), "NVDA": ("엔비디아", 138.0, "NAS"), "META": ("메타 플랫폼스", 640.0, "NAS")}

    def walk(seed: str, n: int, start: float, step: float) -> list[float]:
        r = random.Random(seed)
        out, v = [], start
        for _ in range(n):
            v = max(1.0, v * (1 + r.uniform(-step, step)))
            out.append(v)
        return out

    def candles(seed: str, last: float, period: str) -> list[dict]:
        n = {"D": 200, "W": 100, "M": 100}[period]
        step = {"D": 0.018, "W": 0.04, "M": 0.08}[period]
        raw = walk(seed + period, n, last * 0.85, step)
        scale = last / raw[-1]
        days = {"D": 1, "W": 7, "M": 30}[period]
        d0 = date.today() - timedelta(days=days * (n - 1))
        rows = []
        for i, c in enumerate(raw):
            c *= scale
            rows.append({"t": (d0 + timedelta(days=days * i)).isoformat(), "o": round(c * 0.995, 2), "h": round(c * 1.01, 2), "l": round(c * 0.99, 2), "c": round(c, 2), "v": 100000 + i * 100})
        return rows

    def minutes(seed: str, last: float, start: str, count: int) -> list[dict]:
        raw = walk(seed + "m", count, last * 0.99, 0.0015)
        scale = last / raw[-1]
        h, m = int(start[:2]), int(start[3:])
        rows = []
        for i, c in enumerate(raw):
            c *= scale
            t = h * 60 + m + i
            rows.append({"t": f"{t // 60:02d}:{t % 60:02d}", "o": round(c, 2), "h": round(c * 1.001, 2), "l": round(c * 0.999, 2), "c": round(c, 2), "v": 1000 + i})
        return rows

    async def kr_candles(code, period):
        q = market.quotes.get(code) or {"price": 70000}
        return candles(code, q["price"], period)

    async def kr_book(code):
        q = market.quotes.get(code) or {"price": 70000, "prev": 69000}
        p, tk = int(q["price"]), 100
        return {"asks": [{"p": p + tk * i, "q": 1000 + 137 * i} for i in range(10, 0, -1)], "bids": [{"p": p - tk * i, "q": 900 + 211 * i} for i in range(0, 10)], "at": time.time()}

    async def kr_ccnl(code):
        q = market.quotes.get(code) or {"price": 70000, "prev": 69000}
        return [{"t": f"10:{59 - i // 2:02d}:{(59 - i * 7) % 60:02d}", "p": int(q["price"]) + (i % 3 - 1) * 100, "v": 3 + i, "d": int(q["price"] - q["prev"])} for i in range(12)]

    async def kr_minute(code):
        q = market.quotes.get(code) or {"price": 70000}
        return minutes(code, q["price"], "09:01", 330)

    async def kr_investor(code):
        r = random.Random(code)
        return [{"date": (date.today() - timedelta(days=i)).isoformat(), "person": r.randint(-90000, 90000), "foreign": r.randint(-90000, 90000), "inst": r.randint(-90000, 90000)} for i in range(5)]

    async def kr_news(code):
        return [{"at": "12/03 09:30", "title": "시험 뉴스: 이 종목의 새 소식 (가짜 자료)", "src": "시험"}, {"at": "12/02 18:10", "title": "시험 뉴스: 외국인 순매수 이어져 (가짜 자료)", "src": "시험"}]

    async def us_detail(sym):
        name, px, ex = US.get(sym, (sym, 100.0, "NAS"))
        return {"code": sym, "name": name, "excd": ex, "exName": {"NAS": "나스닥", "NYS": "뉴욕"}[ex], "sector": "시험", "price": px, "prev": round(px * 0.99, 2), "open": px, "high": round(px * 1.01, 2), "low": round(px * 0.985, 2), "w52h": round(px * 1.3, 2),
                "w52l": round(px * 0.6, 2), "per": 27.5, "pbr": 8.1, "eps": round(px / 27.5, 2), "capUsd": 3.1e12, "fx": 1400.0, "priceKrw": round(px * 1400), "tradable": True, "cur": "USD", "at": time.time()}

    async def us_candles(sym, period):
        return candles(sym, US.get(sym, ("", 100.0, ""))[1], period)

    async def us_book(sym):
        px = US.get(sym, ("", 100.0, ""))[1]
        return {"asks": [{"p": round(px * 1.0005, 2), "q": 300}], "bids": [{"p": round(px * 0.9995, 2), "q": 500}], "at": time.time()}

    async def us_minute(sym):
        return minutes(sym, US.get(sym, ("", 100.0, ""))[1], "09:30", 390)

    async def us_news(sym):
        return [{"at": "12/03 08:30", "title": f"시험 뉴스: {sym} 관련 소식 (가짜 자료)", "src": "시험"}]

    async def buyable(sym, excd, price):
        return {"usd": 412.5, "qty": int(412.5 // price)}

    async def no_orders(*a, **k):
        return []  # 시험 서버에는 낸 주문이 없다 (주문 화면이 한투를 부르다 500 을 내지 않게)

    for mod, name, fn in (
        (market, "fetch_candles", kr_candles), (market, "fetch_book", kr_book),
        (stockdata, "kr_ccnl", kr_ccnl), (stockdata, "kr_minute", kr_minute), (stockdata, "kr_investor", kr_investor), (stockdata, "kr_news", kr_news),
        (views, "us_detail", us_detail), (views, "us_candles", us_candles),
        (stockdata, "us_book", us_book), (stockdata, "us_minute", us_minute), (stockdata, "us_news", us_news), (usorders, "buyable", buyable),
        (orders, "fetch_orders", no_orders),
    ):
        setter(mod, name, fn)


def apply_autotrade_fakes(setter=setattr) -> None:
    """실계좌 봇 화면용 가짜: 한투 잔고(예시 예수금과 내가 가진 대한항공 1주)와 텔레그램 연결. 주문 길은 apply_safety 가 막아 둔다"""
    import time

    from app import autotrade, broker, telegram

    async def snap(self):
        return {"cash": 512_340, "cashTotal": 512_340, "positions": {"003490": {"code": "003490", "name": "대한항공", "qty": 1, "sellable": 1, "avg": 24_000, "price": 23_500}}, "at": time.time()}

    setter(broker.RealBroker, "snapshot", snap)
    setter(telegram, "configured", lambda: True)  # send 는 apply_safety 가 조용히 만들어 둠


def seed_autotrade() -> None:
    """실계좌 봇 카드의 예시 상태 (자동 운전 중인 것처럼). 시험 서버는 반복 작업을 안 돌려서 이 값이 그대로 보인다"""
    from app import autotrade, harness, market

    now = datetime.now(market.KST)
    iso = lambda m: (now - timedelta(minutes=m)).isoformat(timespec="seconds")  # noqa: E731
    harness.load()
    autotrade.set_team("paper2")
    st = autotrade.load()
    st["mode"] = "live"
    st["liveDays"] = ["2026-12-01", "2026-12-02"]
    st["day"] = {"day": now.strftime("%Y-%m-%d"), "start": 512_340, "orders": 4, "buys": 2, "soft": False, "realized": -1_240.0, "closed": 1}
    st["peak"] = 515_600
    st["stats"] = {"n": 3, "win": 1, "pnl": -2_100.0}
    st["last"] = {
        "at": iso(0), "equity": 511_480, "cash": 363_380, "pnlDay": -860, "dd": 4_120, "kind": "real",
        "positions": [{"code": "069500", "name": "KODEX 200", "qty": 2, "avg": 74_100, "price": 74_600, "stopPct": 2.0, "targetPct": 3.0, "since": iso(25)}],
        "foreign": [{"code": "003490", "name": "대한항공", "qty": 1}],
    }
    mk = lambda m, side, code, name, qty, price, kind, by, why, **x: {"at": iso(m), "side": side, "code": code, "name": name, "qty": qty, "price": price, "kind": kind, "ok": True, "no": f"F{m}", "msg": "접수", "by": by, "reason": why, "shadow": False, "who": "", **x}  # noqa: E731
    st["orders"] = [
        mk(95, "buy", "102110", "TIGER 200", 3, 38_050, "limit", "ai", "장 초반 눌림 뒤 반등 확인", stopPct=1.5, targetPct=2.5),
        mk(70, "sell", "102110", "TIGER 200", 3, 37_480, "market", "stop", "손절 -1.5% 도달 (진입 38,050원 → 37,480원)"),
        mk(25, "buy", "069500", "KODEX 200", 2, 74_100, "limit", "ai", "코스피 상승 추세에서 대표 ETF 로 분산", stopPct=2.0, targetPct=3.0),
        {**mk(24, "buy", "005930", "삼성전자", 1, 194_300, "limit", "ai", "대형주 추가"), "ok": False, "msg": "한도 안에서 살 수 있는 수량이 없음 (1주 194,300원, 가장 좁은 한도 '종목당 한도' 150,000원)"},
    ]
    st["decisions"] = [
        {"at": iso(40), "view": "지수는 강보합, 거래대금이 줄어 추격은 피한다. 보유 없이 지켜본다.", "orders": [], "results": [], "error": "", "manager": "균형 결정자", "limitsIgnored": False},
        {"at": iso(26), "view": "코스피200 ETF 가 시가 위에서 버틴다. 작은 크기로 진입한다.", "orders": [{"side": "buy", "code": "069500", "amountKrw": 150_000}], "results": ["접수: KODEX 200 2주 매수 (지정가 74,100원, 손절 -2.0% · 목표 +3.0%)"], "error": "", "manager": "균형 결정자", "limitsIgnored": True},
    ]
    autotrade._save()


def seed_company() -> None:
    """조직도·검증·회의 화면용 예시 (가짜 값). 팀 하나는 검증을 거의 다 채운 모양, 하나는 막 시작한 모양. 대기 사원·휴직 사원·텔레그램 기록도"""
    from app import ants, autotrade, harness, market, notify
    from tools import fakes

    d = harness.load()
    solo, team = d["accounts"][:2]
    today = datetime.now(market.KST)

    def history(a: dict, days: int, drift: float, wobble: list[float], kospi0=2480.0, sp0=5000.0) -> None:
        v, eq = float(a["start"]), []
        for i in range(days):
            day = (today - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d")
            v *= 1 + drift + wobble[i % len(wobble)] / 100
            row = {"day": day, "value": round(v)}
            if i >= days - 14:  # 지수는 최근 2주만 기록돼 있는 것처럼
                row["kospi"] = round(kospi0 * (1 + 0.0009 * i), 2)
                row["sp500"] = round(sp0 * (1 + 0.0007 * i), 2)
            eq.append(row)
        a["equity"] = eq
        a["createdAt"] = (today - timedelta(days=days - 1)).replace(hour=9, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")

    # 새 사원: 추세 개미는 팀에 넣고, 배당 개미는 대기, 쉬는 개미는 휴직
    trend = ants.create({"role": "analyst", "persona": "momentum", "temper": "aggr", "name": "추세 개미"})
    ants.create({"role": "analyst", "persona": "bogle", "temper": "cons", "name": "배당 개미"})
    rest = ants.create({"role": "risk", "persona": "graham", "temper": "cons", "name": "쉬는 개미"})
    ants.set_status(rest, "rest")
    third = harness.create("추세 2인", [solo["team"][0]["ant"], trend["id"]])
    history(team, 31, 0.0016, [0.35, -0.2, 0.5, -0.45, 0.25, 0.1, -1.4, 0.8])
    history(third, 33, 0.0021, [0.3, -0.25, 0.45, -0.3, 0.2, 0.15, -0.9])
    history(solo, 9, 0.0004, [0.6, -0.9, 0.3, -0.5, 0.4])
    t = today.isoformat(timespec="seconds")
    mk = lambda side, code, name, realized=None: {"at": t, "side": side, "market": "us", "code": code, "name": name, "qty": 3, "price": 100.0, "fx": 1400.0, "amount": 420_000, "fee": 1_050, "tax": 0, "by": "ai", "reason": "시험 매매", **({"realized": realized} if realized is not None else {})}  # noqa: E731
    gains = (42_000, -18_000, 65_000, 31_000, -9_000, 54_000, 12_000, 28_000, -22_000, 47_000, 19_000)
    team["trades"] += [mk("sell", "MSFT", "마이크로소프트", r) for r in gains]
    third["trades"] += [mk("sell", "NVDA", "엔비디아", r) for r in gains[::-1]]
    solo["trades"] += [mk("sell", "AAPL", "애플", r) for r in (-30_000, 12_000, -8_000)]
    for a in (team, third):
        mgr = a["team"][-1]["ant"] if a is team else a["team"][0]["ant"]
        a["decisions"] += [{"at": (today - timedelta(days=i, hours=2)).isoformat(timespec="seconds"), "market": "us", "why": "정기", "view": "시험: 조용한 장", "orders": [], "results": [], "error": "", "managerId": mgr, "manager": "결정 개미"} for i in range(1, 12)]
    team["decisions"].append({"at": (today - timedelta(hours=1)).isoformat(timespec="seconds"), "market": "kr", "why": "정기", "view": "시험: 오후에도 같은 판단", "orders": [], "results": [], "error": "", "managerId": team["team"][-1]["ant"], "manager": "결정 개미", "debateAt": t})
    harness._save()
    # 실전 부서의 회의: 가짜 AI 가 쓴 팀 토론을 그대로 (진짜 주문 없음)
    st = autotrade.load()
    talk = (team["decisions"][0].get("debate") or [])[:4]
    if st["decisions"]:
        st["decisions"][-1]["debate"] = talk
        st["decisions"][-1]["block"] = ["QQQ"]
    autotrade._save()
    # 텔레그램: 최근에 보낸 것과 앱에만 남긴 것의 기록 (가짜)
    for cat, text, sent, why in (
        ("bot_order", "[봇] 매수 접수 · KODEX 200 2주 · 손절 -2.0% · 목표 +3.0%", True, ""),
        ("news", "삼성전자: 시험 뉴스 제목", False, "앱에만 남김 (텔레그램 알림 설정에서 꺼져 있음)"),
        ("news", "SK하이닉스: 시험 뉴스 제목", False, "앱에만 남김 (텔레그램 알림 설정에서 꺼져 있음)"),
        ("move", "삼성전자 5분 사이 -3.6% (96,500원)", False, "앱에만 남김 (텔레그램 알림 설정에서 꺼져 있음)"),
        ("move_big", "카카오 5분 사이 -9.1% (41,200원)", True, ""),
        ("paper", "[가상 하네스] 국내 장 마감 보고", False, "앱에만 남김 (텔레그램 알림 설정에서 꺼져 있음)"),
    ):
        notify.record(cat, text, sent, why)


def seed() -> None:
    """처음 켤 때 예시 기록을 만든다: 판단·토론·채점·교훈·본부 보고·알림. 가짜 AI·가짜 시세로"""
    import json

    from app import alerts, evolve, harness, market
    from tools import fakes

    d = harness.load()
    solo, team = d["accounts"][:2]
    by = {x["name"]: x["id"] for x in d["ants"]}
    now = datetime.now(market.KST)
    old = (now - timedelta(days=2)).isoformat(timespec="seconds")
    px = fakes.PX
    for code, kind in [("MSFT", "buy"), ("QQQ", "buy"), ("AAPL", "buy"), ("KO", "buy"), ("AMD", "sell"), ("BND", "buy")]:
        harness.add_call(solo, by["혼자 개미"], "us", kind, code, px[code], code)
    for name, items in {
        "버핏 개미": [("KO", "buy"), ("MSFT", "buy"), ("AAPL", "buy"), ("BND", "buy"), ("AMD", "buy")],
        "린치 개미": [("AMD", "buy"), ("QQQ", "buy"), ("AAPL", "buy"), ("MSFT", "buy"), ("KO", "sell")],
        "그레이엄 개미": [("QQQ", "block"), ("AMD", "block"), ("AAPL", "block"), ("KO", "block"), ("MSFT", "block")],
    }.items():
        for code, kind in items:
            harness.add_call(team, by[name], "us", kind, code, px[code], code)
    harness.add_call(team, by["달리오 개미"], "us", "stance", "sp500", 5000.0, "S&P 500", "늘림")
    for a in (solo, team):
        for c in a["calls"]:
            c["at"] = old

    async def go() -> None:
        await evolve.review(solo)  # 2일 전 판단을 채점하고 교훈을 쓴다
        await evolve.review(team)
        for a in (solo, team):
            await harness.decide(a, "us", "시험 데이터")  # 토론·판단 기록
        await evolve.hq_run("시험 데이터")

    asyncio.run(go())
    harness._save()
    stamp = now.isoformat(timespec="seconds")
    sample = [
        {"id": "s1", "at": stamp, "kind": "move", "code": "005930", "name": "삼성전자", "title": "삼성전자 5분 사이 -3.6% (96,500원)", "detail": "보유 종목", "link": "", "ai": "- 삼성전자가 5분 사이 3.6% 떨어졌습니다.\n- 총자산의 48% 라 오늘 약 18만원 줄었습니다."},
        {"id": "s2", "at": stamp, "kind": "news", "code": "000660", "name": "SK하이닉스", "title": "SK하이닉스: 시험 뉴스 제목", "detail": "시험 09:35", "link": "", "ai": ""},
    ]
    alerts.FILE.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in sample), "utf-8")
    alerts.recent.clear()
    alerts._load()


def seed_full() -> None:
    """가득 찬 상태 (D1): 봇 30마리, 소식 300개, 규칙 50개, 알림·활동 기록 500줄"""
    import json

    from app import activity, alerts, ants, harness, market, rules
    from tools import fakes

    harness.load()
    roles = ["strategist", "analyst", "risk", "manager"]
    personas = list(harness.PERSONAS)
    for i in range(27):
        ants.create({"name": f"시험 봇 {i + 1}", "role": roles[i % 4], "persona": personas[i % len(personas)], "temper": ["cons", "mid", "aggr"][i % 3], "color": i % 8, "tagline": "가득 찬 상태 시험용 봇 " * 2}, by="개발자")
    a = ants.get_by_name("혼자 개미") or ants.all_()[0]
    for i in range(300):
        ants.add_feed(a, "chat_ant" if i % 2 else "chat_user", f"시험 대화 {i + 1}: " + "아주 긴 글을 넣어도 화면이 깨지지 않아야 합니다. " * (1 + i % 4))
    harness._save()
    now = datetime.now(market.KST)
    rows = []
    for i in range(500):
        at = (now - timedelta(minutes=i * 7)).isoformat(timespec="seconds")
        rows.append({"id": f"f{i}", "at": at, "kind": "move" if i % 2 else "news", "code": "005930", "name": "삼성전자", "title": f"시험 알림 {i + 1}: 삼성전자 5분 사이 {(-1) ** i * (1 + i % 4)}% " + "긴 제목 " * (i % 5), "detail": "시험", "link": "", "ai": ""})
        activity.log("settings", f"시험 활동 {i + 1}")
    alerts.FILE.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), "utf-8")
    alerts.recent.clear()
    alerts._load()
    fake_market()  # 보유 100종목을 먼저 채워야 규칙을 걸 수 있다
    codes = [h["code"] for h in market.balance["holdings"]]

    async def go() -> None:
        for i in range(50):
            code = codes[i % len(codes)]
            kind = ["stop", "take", "trail", "alert"][i % 4]
            body = {"code": code, "kind": kind, "days": 30}
            if kind in ("stop", "take"):
                body.update(mode="notify", qty=None, pct=3 + i % 9)
            elif kind == "trail":
                body.update(mode="confirm", qty=None, pct=4)
            else:
                body.update(dir="above", price=1_000_000 + i)
            await rules.add(rules.RuleIn(**body))

    asyncio.run(go())


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="화면 확인용 시험 서버")
    ap.add_argument("--live", action="store_true", help="한투 시세만 진짜로 읽기 (backend/.env). 주문은 막힘")
    ap.add_argument("--port", type=int, default=8002)
    ap.add_argument("--no-seed", action="store_true", help="예시 기록을 만들지 않음 (--live 는 항상 안 만듦)")
    ap.add_argument("--data", choices=["normal", "empty", "full"], default="normal", help="empty: 보유·돈·기록 없음 / full: 보유 100종목·소식 300·규칙 50·봇 30·기록 500줄")
    args = ap.parse_args(argv)
    prepare_env(args.live)
    from app import config, main as app_main, market

    if args.live and not config.kis_configured():
        print("경고: backend/.env 에 한투 키가 없어 --live 여도 가짜 데이터처럼 보입니다")
    global DATA_MODE
    DATA_MODE = args.data
    if args.data == "empty":
        args.no_seed = True
    apply_safety()
    if not args.live:
        apply_offline()
    apply_idle(args.live)
    apply_fakes(args.live)
    if not args.live:
        apply_autotrade_fakes()
        market.indices["sp500"] = {"id": "sp500", "name": "S&P 500", "value": 5100.0, "prev": 5050}
    if not args.no_seed and not args.live:  # --live 에서는 예시 기록을 만들지 않는다 (만드는 데 쓴 별도 이벤트 루프가 한투 연결을 망가뜨림)
        try:
            seed()
            seed_autotrade()
            seed_company()
            if args.data == "full":
                seed_full()
        except Exception as e:  # noqa: BLE001 - 시드가 깨져도 서버는 띄우되 눈에 띄게 알린다
            print(f"경고: 예시 기록을 만들지 못했습니다 ({e.__class__.__name__}: {e})")
    if not (BACK.parent / "frontend" / "dist").exists():
        print("경고: frontend/dist 가 없습니다. 먼저 frontend 에서 npm run build 를 하세요")
    import uvicorn

    print(f"시험 서버: http://127.0.0.1:{args.port}/#/ants  비밀번호 {PASSWORD}  ({'한투 시세 진짜' if args.live else '전부 가짜'}, 주문·텔레그램·진짜 AI 막힘)", flush=True)
    uvicorn.run(app_main.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

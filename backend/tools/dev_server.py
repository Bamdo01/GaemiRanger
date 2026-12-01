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
    holdings = []
    for code, qty in held:
        q = market.quotes[code]
        holdings.append({"code": code, "name": q["name"], "sector": q["sector"], "qty": qty, "sellable": qty, "avg": round(q["price"] * 0.93, -2), "price": q["price"], "prev": q["prev"]})
    market.balance.clear()
    market.balance.update({"holdings": holdings, "cash": 3_000_000, "overseas": [], "usdCash": 0.0, "at": now})


async def fake_market_poll() -> None:
    while True:
        fake_market()
        await asyncio.sleep(5)


def apply_idle(live: bool, setter=setattr) -> None:
    """백그라운드 반복 작업을 멈춘다 (실시간 소켓, 감시, 알림, 지킴이, 하네스, 텔레그램). 가짜 모드는 시세 수집도 멈춘다"""
    from app import alerts, guard, harness, market, prices, realtime, routines, rules, telegram

    async def idle(*a, **k):
        while True:
            await asyncio.sleep(3600)

    for mod, name in ((realtime, "kis_forever"), (realtime, "upbit_forever"), (rules, "run_forever"), (alerts, "run_forever"), (guard, "run_forever"), (harness, "run_forever"), (routines, "run_forever"), (telegram, "poll_forever")):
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
    if not live:
        setter(harness, "price_of", fakes.price_of)
        setter(harness, "session_open", lambda asset: True)
        setter(harness, "in_universe", lambda asset, code, wide=False: wide or code in fakes.PX)
        setter(harness, "_fx", lambda: 1400.0)
        setter(harness, "_context", fakes.context)
        setter(evolve, "_real_ctx", lambda: "[실제 계좌] 시험 데이터: 삼성전자 48%, 현금 3%")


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


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="화면 확인용 시험 서버")
    ap.add_argument("--live", action="store_true", help="한투 시세만 진짜로 읽기 (backend/.env). 주문은 막힘")
    ap.add_argument("--port", type=int, default=8002)
    ap.add_argument("--no-seed", action="store_true", help="예시 기록을 만들지 않음 (--live 는 항상 안 만듦)")
    args = ap.parse_args(argv)
    prepare_env(args.live)
    from app import config, main as app_main, market

    if args.live and not config.kis_configured():
        print("경고: backend/.env 에 한투 키가 없어 --live 여도 가짜 데이터처럼 보입니다")
    apply_safety()
    if not args.live:
        apply_offline()
    apply_idle(args.live)
    apply_fakes(args.live)
    if not args.live:
        market.indices["sp500"] = {"id": "sp500", "name": "S&P 500", "value": 5100.0, "prev": 5050}
    if not args.no_seed and not args.live:  # --live 에서는 예시 기록을 만들지 않는다 (만드는 데 쓴 별도 이벤트 루프가 한투 연결을 망가뜨림)
        try:
            seed()
        except Exception as e:  # noqa: BLE001 - 시드가 깨져도 서버는 띄우되 눈에 띄게 알린다
            print(f"경고: 예시 기록을 만들지 못했습니다 ({e.__class__.__name__}: {e})")
    if not (BACK.parent / "frontend" / "dist").exists():
        print("경고: frontend/dist 가 없습니다. 먼저 frontend 에서 npm run build 를 하세요")
    import uvicorn

    print(f"시험 서버: http://127.0.0.1:{args.port}/#/ants  비밀번호 {PASSWORD}  ({'한투 시세 진짜' if args.live else '전부 가짜'}, 주문·텔레그램·진짜 AI 막힘)", flush=True)
    uvicorn.run(app_main.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

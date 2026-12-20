"""자동 시험 공통 준비 (2026-11-26).

실제 돈·실제 데이터를 절대 건드리지 않게 하는 것이 이 파일의 일이다.
- app 을 불러오기 전에 환경을 바꾼다: 데이터는 임시 폴더, 설정은 tests/test.env (가짜 값), 비밀 값은 지운다
- 밖으로 나가는 모든 HTTP 를 막는다 (KIS 주문·시세, 텔레그램, Anthropic). 막힌 호출은 시험 실패가 된다
- AI 는 시험마다 가짜로 바꿔 끼운다 (기본은 부르면 실패)
"""

import os
import pathlib
import tempfile

HERE = pathlib.Path(__file__).parent
for k in list(os.environ):
    if k.startswith(("KIS_", "TELEGRAM_", "APP_PASSWORD", "ANTHROPIC_", "CLAUDE_", "DART_", "SESSION_SECRET")):
        del os.environ[k]
os.environ["GR_PAPER"] = "1"  # 가짜 거래 엔진 시험은 그대로 (실서버는 꺼짐)
os.environ["GR_ENV_FILE"] = str(HERE / "test.env")
os.environ["GR_DATA_DIR"] = tempfile.mkdtemp(prefix="gaemi-test-")

import httpx  # noqa: E402
import pytest  # noqa: E402

from app import config  # noqa: E402

assert pathlib.Path(config.DATA).resolve() != (config.BASE / "data").resolve(), "시험이 진짜 데이터 폴더를 쓰려 함"
assert not config.kis_configured() and not config.REAL, "시험에 KIS 설정이 들어옴"
assert not config.TELEGRAM_BOT_TOKEN and not config.ANTHROPIC_API_KEY and not config.CLAUDE_CODE_OAUTH_TOKEN

PASSWORD = "test-password-1234"


def _no_net(*a, **k):
    raise RuntimeError("시험 중에는 밖으로 나가는 통신이 막혀 있습니다")


async def _no_net_async(*a, **k):
    _no_net()


httpx.HTTPTransport.handle_request = _no_net
httpx.AsyncHTTPTransport.handle_async_request = _no_net_async

from app import activity, ai, alerts, assistant, autotrade, autotrade_us, feeds, guard, harness, ledger, market, notify, orders, prices, rules, settings, views  # noqa: E402

# 모듈마다 데이터 파일 이름. 시험마다 tmp_path 로 옮긴다
FILES = [
    (activity, "FILE"), (alerts, "FILE"), (alerts, "SETTINGS"), (alerts, "SEEN"), (guard, "FILE"),
    (autotrade, "FILE"), (autotrade_us, "FILE"), (harness, "FILE"), (ledger, "FILE"), (notify, "FILE"), (notify, "LOG"), (orders, "LOG"), (rules, "FILE"), (rules, "EVENTS"), (settings, "FILE"),
    (ai, "LIMITS_FILE"), (ai, "STATS_FILE"), (views, "CACHE"), (feeds, "FILE"), (assistant, "FILE"),
]


async def _ai_forbidden(*a, **k):
    raise AssertionError("이 시험은 AI 를 부르면 안 됩니다 (가짜 AI 를 끼우세요)")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for mod, name in FILES:
        if hasattr(mod, name):
            monkeypatch.setattr(mod, name, tmp_path / f"{mod.__name__.split('.')[-1]}_{name}{pathlib.Path(getattr(mod, name)).suffix}")
    harness.data.clear()
    autotrade.data.clear()
    autotrade._deciding["on"] = False
    autotrade_us.data.clear()
    autotrade_us._deciding["on"] = False
    notify.recent.clear()
    notify._loaded["log"] = False
    ai._lim.update(loaded=False, windows={}, alerted={}, at=0.0)
    ai._stats.update(loaded=False, hours={})
    ai._count.update(day="", n=0)
    ai.on_limit = None
    views._cache_state.update(loaded=False, saved=0.0)
    feeds._state.update(loaded=False, data={})
    assistant.reset_for_tests()
    views._seen.clear()
    views._inflight.clear()
    monkeypatch.setattr(ai, "ask_system", _ai_forbidden)
    monkeypatch.setattr(ai, "ask_once", _ai_forbidden, raising=False)
    # 시세·잔고 같은 모듈 안 값은 시험 하나가 바꿔도 다음 시험에 새지 않게 되돌린다 (시험 서버용 가짜 값 채우기가 다른 시험을 흔들던 것)
    saved = [(d, dict(d)) for d in (market.balance, market.quotes, market.indices, prices.fx, prices.overseas, prices._excd)]
    yield tmp_path
    for d, snap in saved:
        d.clear()
        d.update(snap)
    harness.data.clear()
    autotrade.data.clear()
    autotrade_us.data.clear()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app import main

    c = TestClient(main.app)
    assert c.post("/api/login", json={"password": PASSWORD}).status_code == 200
    return c


@pytest.fixture
def fake_harness(monkeypatch):
    """하네스 판단·복기를 가짜 AI·가짜 시세로 돌릴 때 (시험 서버와 같은 가짜들)"""
    from tools import dev_server

    dev_server.apply_fakes(False, monkeypatch.setattr)

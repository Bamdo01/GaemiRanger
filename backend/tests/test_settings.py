"""로그인·한도 설정·비상 정지·활동 기록·모든 기기 로그아웃 시험. 주문은 검사에서 막히는 것만 본다"""

from fastapi.testclient import TestClient

from app import main, market, rules
from conftest import PASSWORD


def ok(name, cond):
    assert cond, name


def test_settings_flow(monkeypatch):
    from app import config

    # 주문 검사까지 가게 키가 있는 척만 한다. 밖으로 나가는 통신은 conftest 가 막아 실주문은 불가능
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    c = TestClient(main.app)
    ok("wrong login logged", c.post("/api/login", json={"password": "x"}).status_code == 401)
    c.post("/api/login", json={"password": PASSWORD})
    st = c.get("/api/settings").json(); ok(f"defaults {st['orderLimit']} {st['dailyMaxOrders']}", st["orderLimit"] == 3_000_000 and not st["emergency"] and "sessionNonce" not in st)
    body = {"orderLimit": 5_000_000, "dailyMaxOrders": 10, "dailyMaxAmount": 20_000_000, "allowMarket": False}
    ok("limits need password", c.put("/api/settings", json={**body, "password": "nope"}).status_code == 403)
    ok("bad range", c.put("/api/settings", json={**body, "orderLimit": 1, "password": PASSWORD}).status_code == 400)
    ok("set limits", c.put("/api/settings", json={**body, "password": PASSWORD}).json()["orderLimit"] == 5_000_000)
    # 주문 검사가 새 한도를 쓰는지
    monkeypatch.setattr(market, "market_open", lambda now=None: True)
    async def fq(code): return {"price": 100000, "upper": 130000, "lower": 70000}
    monkeypatch.setattr(market, "fetch_quote", fq)
    r = c.post("/api/orders", json={"code": "005930", "side": "buy", "kind": "market", "price": 0, "qty": 1}); ok(f"market refused ({r.json()['detail']})", r.status_code == 400 and "시장가" in r.json()["detail"])
    r = c.post("/api/orders", json={"code": "005930", "side": "buy", "kind": "limit", "price": 100000, "qty": 60}); ok(f"limit 5M ({r.json()['detail']})", "5,000,000" in r.json()["detail"])
    # 비상 정지: 비밀번호 없이 켜짐, 주문 막힘, 규칙 멈춤, 풀 때는 비밀번호
    ok("emergency on", c.post("/api/settings/emergency", json={"on": True}).json()["emergency"])
    r = c.post("/api/orders", json={"code": "005930", "side": "buy", "kind": "limit", "price": 100000, "qty": 1}); ok(f"order blocked ({r.status_code})", r.status_code == 423)
    ok("rules halted", rules.load()["halted"])
    ok("release needs password", c.post("/api/settings/emergency", json={"on": False}).status_code == 403)
    ok("release", not c.post("/api/settings/emergency", json={"on": False, "password": PASSWORD}).json()["emergency"])
    # 기록
    a = c.post("/api/ledger/accounts", json={"name": "키움"}).json()
    c.post("/api/ledger/records", json={"kind": "value", "date": "2026-11-23", "account": a["id"], "asset": "cash", "name": "예금", "amount": 1000})
    lg = c.get("/api/log?days=7").json(); types = {x["type"] for x in lg["items"]}
    ok(f"log types {sorted(types)}", {"order", "rule", "login", "setting", "ledger"} <= types)
    ok(f"today summary {lg['today']}", lg["today"]["refused"] >= 3 and lg["today"]["logins"] >= 2)
    ok("setting log text", any("1회 주문 금액 3000000 → 5000000" in x["text"] for x in lg["items"]))
    # 모든 기기 로그아웃
    ok("logout-all needs pw", c.post("/api/settings/logout-all", json={"password": "x"}).status_code == 403)
    old = dict(c.cookies)
    ok("logout-all", c.post("/api/settings/logout-all", json={"password": PASSWORD}).status_code == 200)
    c2 = TestClient(main.app); c2.cookies.update(old)
    ok("old cookie invalid", c2.get("/api/settings").status_code == 401)

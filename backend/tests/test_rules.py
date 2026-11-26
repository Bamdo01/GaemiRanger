"""손절·익절·추적 손절·조건부 매수·알림 규칙 시험. 주문은 가짜 (실주문 없음)"""

import asyncio
import time

from app import market, orders, rules


def ok(name, cond):
    assert cond, name


def test_rules_flow(client, monkeypatch):
    from app import config

    # 한투 계좌가 붙은 척만 한다. 밖으로 나가는 통신은 conftest 가 막는다
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    monkeypatch.setattr(rules, "pending", {}, raising=False)
    monkeypatch.setitem(market.balance, "holdings", [{"code": "005930", "name": "삼성전자", "sector": "반도체", "qty": 10, "sellable": 10, "avg": 100000, "price": 100000}])
    monkeypatch.setitem(market.balance, "cash", 1_000_000)
    monkeypatch.setitem(market.balance, "at", time.time())

    def px(code, p, prev=100000):
        market.quotes[code] = {"code": code, "name": code, "price": p, "prev": prev, "at": time.time(), "live": True}

    px("005930", 100000)
    px("000660", 200000, 200000)
    placed = []

    async def fake_place(o, by="화면"):
        placed.append((o.side, o.kind, o.qty, o.price, by))
        return {"orderNo": f"9{len(placed)}", "msg": "ok"}

    monkeypatch.setattr(orders, "place", fake_place)
    monkeypatch.setattr(market, "market_open", lambda now=None: True)
    c = client
    def ok(n, cond): print(("OK  " if cond else "FAIL") + " " + n); assert cond
    P = lambda **k: c.post("/api/rules", json=k)
    ok("sell rule on not-held refused", P(code="000660", kind="stop", pct=5).status_code == 400)
    ok("bad pct refused", P(code="005930", kind="stop", pct=150).status_code == 400)
    ok("buy over limit refused", P(code="000660", kind="buy", price=200000, qty=100).status_code == 400)
    stop = P(code="005930", kind="stop", pct=5, mode="auto").json()           # 95,000 이하 → 자동 매도 전부
    take = P(code="005930", kind="take", price=110000, qty=3, mode="confirm").json()
    trail = P(code="005930", kind="trail", pct=10, mode="notify").json()
    buy = P(code="000660", kind="buy", price=190000, qty=1, mode="auto").json()  # 매수는 auto 를 줘도 confirm
    alert = P(code="000660", kind="alert", dir="day", pct=-3).json()
    ok(f"buy forced confirm ({buy['mode']})", buy["mode"] == "confirm")
    ok(f"trail high starts at now ({trail['high']})", trail["high"] == 100000)
    run = lambda: asyncio.run(rules.tick())
    v = c.get("/api/rules").json(); d = {r["id"]: r for r in v["rules"]}
    ok(f"stop trigger 95000 dist {d[stop['id']]['dist']:.2f}%", d[stop["id"]]["trigger"] == 95000 and round(d[stop["id"]]["dist"], 1) == -5.0)
    # 1) 올라감: 익절 발동 (확인 대기), 추적 손절 최고가 갱신
    px("005930", 112000); run()
    v = c.get("/api/rules").json(); d = {r["id"]: r for r in v["rules"]}
    ok("take fired → pending", d[take["id"]]["state"] == "fired" and len(v["pending"]) == 1)
    ok(f"trail high 112000 ({d[trail['id']]['high']})", d[trail["id"]]["high"] == 112000)
    ok("no order yet", placed == [])
    pid = v["pending"][0]["id"]
    r = c.post(f"/api/rules/pending/{pid}/go"); ok("confirm → sell 3 market", r.status_code == 200 and placed[-1][:3] == ("sell", "market", 3))
    # 2) 추적 손절: 112000 의 −10% = 100800 이하 → 알림만
    px("005930", 100500); run(); d = {r["id"]: r for r in c.get("/api/rules").json()["rules"]}
    ok("trail fired notify only", d[trail["id"]]["state"] == "fired" and d[trail["id"]]["result"] == "알림" and len(placed) == 1)
    # 3) 모두 정지 중에는 손절이 안 나감
    c.post("/api/rules/halt", json={"on": True}); px("005930", 90000); run()
    d = {r["id"]: r for r in c.get("/api/rules").json()["rules"]}; ok("halted: stop not fired", d[stop["id"]]["state"] == "watching" and len(placed) == 1)
    c.post("/api/rules/halt", json={"on": False}); run()
    d = {r["id"]: r for r in c.get("/api/rules").json()["rules"]}
    ok(f"stop auto sold all ({placed[-1]})", d[stop["id"]]["state"] == "fired" and placed[-1][:3] == ("sell", "market", 10) and "자동" in placed[-1][4])
    # 4) 매수·알림: 000660 −4% → 알림 발동, 190000 이하 → 확인 대기, 무시
    px("000660", 191000, 200000); run()
    v = c.get("/api/rules").json(); d = {r["id"]: r for r in v["rules"]}
    ok("day alert fired (−4.5%)", d[alert["id"]]["state"] == "fired")
    ok("buy not yet (191000)", d[buy["id"]]["state"] == "watching")
    px("000660", 189000, 200000); run(); v = c.get("/api/rules").json()
    p2 = [p for p in v["pending"] if p["rule"] == buy["id"]][0]
    ok("dismiss", c.post(f"/api/rules/pending/{p2['id']}/dismiss").status_code == 200 and len(placed) == 2)
    # 5) 장 밖 발동 안 함, 시세 오래되면 발동 안 함, 다시 켜기, 만료, 확인 5분 지남
    monkeypatch.setattr(market, "market_open", lambda now=None: False)
    c.put(f"/api/rules/{take['id']}", json={"state": "watching"}); px("005930", 120000); run()
    ok("closed market: no fire", {r["id"]: r for r in c.get("/api/rules").json()["rules"]}[take["id"]]["state"] == "watching")
    monkeypatch.setattr(market, "market_open", lambda now=None: True)
    market.quotes["005930"]["at"] = time.time() - 120; run()
    ok("stale quote: no fire", {r["id"]: r for r in c.get("/api/rules").json()["rules"]}[take["id"]]["state"] == "watching")
    px("005930", 120000); run(); v = c.get("/api/rules").json()
    pp = v["pending"][0]; rules.pending[pp["id"]]["until"] = time.time() - 1; run()
    ok("pending expired", c.get("/api/rules").json()["pending"] == [] and {r["id"]: r for r in c.get("/api/rules").json()["rules"]}[take["id"]]["result"] == "5분 지나 취소")
    d0 = rules.load(); d0["rules"][0]["state"] = "watching"; d0["rules"][0]["expires"] = time.time() - 1; rules._save(d0); run()
    ok("expired", rules.load()["rules"][0]["state"] == "expired")
    ok("delete", c.delete(f"/api/rules/{alert['id']}").status_code == 200 and len(rules.load()["rules"]) == 4)
    ok("events logged", len(rules.EVENTS.read_text("utf-8").splitlines()) >= 10)

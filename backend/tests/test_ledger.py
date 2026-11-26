"""수동 기록 장부 (다른 증권사·코인·현금·기타 자산) API 시험"""

import time

from app import ledger, market


def ok(name, cond):
    assert cond, name


def test_ledger_flow(client, monkeypatch):
    from app import config

    # 한투 계좌가 붙은 척만 한다. 밖으로 나가는 통신은 conftest 가 막는다
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    monkeypatch.setitem(market.balance, "holdings", [{"code": "005930", "name": "삼성전자", "sector": "반도체", "qty": 10, "sellable": 10, "avg": 70000, "price": 70000}])
    monkeypatch.setitem(market.balance, "cash", 1_000_000)
    monkeypatch.setitem(market.balance, "at", time.time())
    monkeypatch.setitem(market.quotes, "005930", {"code": "005930", "name": "삼성전자", "sector": "반도체", "price": 80000, "prev": 79000, "at": time.time()})
    c = client
    def ok(name, cond): print(("OK  " if cond else "FAIL") + " " + name); assert cond
    a = c.post("/api/ledger/accounts", json={"name": "키움"}).json(); up = c.post("/api/ledger/accounts", json={"name": "업비트"}).json()
    ok("dup account rejected", c.post("/api/ledger/accounts", json={"name": "키움"}).status_code == 400)
    R = lambda **k: c.post("/api/ledger/records", json=k)
    ok("kr buy", R(kind="buy", date="2026-01-05", account=a["id"], asset="kr", symbol="005930", qty=10, price=60000, fee=1000).status_code == 200)
    ok("kr buy 2", R(kind="buy", date="2026-02-05", account=a["id"], asset="kr", symbol="005930", qty=10, price=70000).status_code == 200)
    r = R(kind="sell", date="2026-03-05", account=a["id"], asset="kr", symbol="005930", qty=5, price=75000, fee=500); ok("kr sell", r.status_code == 200)
    ok("oversell rejected", R(kind="sell", date="2026-03-06", account=a["id"], asset="kr", symbol="005930", qty=100, price=75000).status_code == 400)
    ok("sell from other account rejected", R(kind="sell", date="2026-03-06", account=up["id"], asset="kr", symbol="005930", qty=1, price=75000).status_code == 400)
    ok("us buy", R(kind="buy", date="2026-04-01", account=a["id"], asset="us", symbol="aapl", name="애플", qty=2, price=200, currency="USD").status_code == 200)
    ok("coin buy fractional", R(kind="buy", date="2026-04-02", account=up["id"], asset="coin", symbol="BTC", name="비트코인", qty=0.01, price=100_000_000).status_code == 200)
    ok("cash value", R(kind="value", date="2026-04-03", account=a["id"], asset="cash", name="예수금", amount=500_000).status_code == 200)
    ok("etc value", R(kind="value", date="2026-04-03", account=a["id"], asset="etc", name="전세보증금", amount=100_000_000).status_code == 200)
    ok("etc value later", R(kind="value", date="2026-05-03", account=a["id"], asset="etc", name="전세보증금", amount=110_000_000).status_code == 200)
    ok("div", R(kind="div", date="2026-05-04", account=a["id"], asset="kr", symbol="005930", amount=3000).status_code == 200)
    ok("future date rejected", R(kind="div", date="2099-01-01", account=a["id"], amount=1).status_code == 400)
    ok("bad kr code", R(kind="buy", date="2026-01-05", account=a["id"], asset="kr", symbol="12", qty=1, price=1).status_code == 400)
    c.put("/api/ledger/fx", json={"value": 1500}); c.put("/api/ledger/price", json={"key": "us:AAPL", "price": 250})
    p = c.get("/api/portfolio").json(); hs = {h["code"]: h for h in p["holdings"]}
    s = hs["005930"]; ok(f"merged samsung qty 25 (got {s['qty']})", s["qty"] == 25)
    # 키움 평균: (10*60000+1000 + 10*70000)/20 = 65050, 5주 팔고 15주 원가 975750. 한투 10주 70000 → (700000+975750)/25 = 67030
    ok(f"merged avg 67030 (got {s['avg']:.0f})", round(s["avg"]) == 67030)
    ok("samsung accounts 2", len(s["accounts"]) == 2)
    ok(f"aapl price 250*1500 (got {hs['us:AAPL']['price']})", hs["us:AAPL"]["price"] == 375000 and hs["us:AAPL"]["avg"] == 300000 and hs["us:AAPL"]["sector"] == "해외주식")
    ok("btc qty 0.01", hs["coin:BTC"]["qty"] == 0.01)
    etc = [h for h in p["holdings"] if h["asset"] == "etc"][0]; ok("etc avg first, price latest", etc["avg"] == 100_000_000 and etc["price"] == 110_000_000)
    ok(f"cash 1,500,000 (got {p['cash']})", p["cash"] == 1_500_000)
    # 실현: 5*(75000-65050) - 500 = 49250
    ok(f"realized 49250 (got {p['realized']})", round(p["realized"]) == 49250 and p["dividends"] == 3000)
    ok("accounts list", [x["name"] for x in p["accounts"]] == ["한투 모의", "키움", "업비트"])
    pk = c.get("/api/portfolio?account=kis").json(); ok("kis only", len(pk["holdings"]) == 1 and pk["cash"] == 1_000_000)
    pu = c.get(f"/api/portfolio?account={up['id']}").json(); ok("upbit only", [h["code"] for h in pu["holdings"]] == ["coin:BTC"] and pu["cash"] == 0)
    ok("bad account 400", c.get("/api/portfolio?account=zzz").status_code == 400)
    v = c.get("/api/ledger").json(); ok("view manual prices", {m["key"] for m in v["manual"]} == {"us:AAPL", "coin:BTC"} and v["fx"] == 1500)
    first_buy = [r for r in v["records"] if r["kind"] == "buy" and r["symbol"] == "005930"][-1]
    sell = [r for r in v["records"] if r["kind"] == "sell"][0]
    F = ('kind','date','account','asset','symbol','name','qty','price','fee','amount','currency')
    ok("edit sell to oversell rejected", c.put(f"/api/ledger/records/{sell['id']}", json={**{k: sell[k] for k in F}, "qty": 30}).status_code == 400)
    ok("edit sell qty ok", c.put(f"/api/ledger/records/{sell['id']}", json={**{k: sell[k] for k in F}, "qty": 3}).status_code == 200)
    buys = [r for r in v["records"] if r["kind"] == "buy" and r["symbol"] == "005930"]
    ok("delete one buy ok", c.delete(f"/api/ledger/records/{buys[0]['id']}").status_code == 200)
    ok("delete last buy (sell needs it) rejected", c.delete(f"/api/ledger/records/{buys[1]['id']}").status_code == 400)
    ok("delete account with records rejected", c.delete(f"/api/ledger/accounts/{a['id']}").status_code == 400)
    ok("kr codes for poller", ledger.kr_codes() == ["005930"])

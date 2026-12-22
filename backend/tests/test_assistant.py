"""비서: 세션 하나를 이어 가고(--resume), 길어지면 요약하고 새 세션으로 (2026-12-19)"""
import asyncio

import pytest

from app import ai, assistant


class FakeClaude:
    """ai._claude_code 대신. 부른 세션·이어 쓰기 여부와 받은 글을 남긴다"""

    def __init__(self, reply="네", fail=False):
        self.calls = []
        self.reply = reply
        self.fail = fail

    async def __call__(self, system, msgs, session=None, resume=False):
        self.calls.append({"session": session, "resume": resume, "prompt": msgs[-1]["content"]})
        if self.fail:
            yield "\n[AI 오류: 막힘]"
            return
        yield self.reply


@pytest.fixture
def fake(monkeypatch):
    f = FakeClaude()
    monkeypatch.setattr(ai, "_claude_code", f)
    monkeypatch.setattr(ai, "backend", lambda: "claude-code")
    monkeypatch.setattr(ai, "configured", lambda: True)
    return f


def say(text, ctx="- 국내 자동매매: 꺼짐", page="/market"):
    async def run():
        return "".join([t async for t in assistant.chat(text, page, ctx)])

    return asyncio.run(run())


def test_first_call_starts_session_then_resumes_same_one(fake):
    assert say("안녕") == "네"
    assert say("아까 뭐라고 했지?") == "네"
    a, b = fake.calls
    assert a["session"] and not a["resume"]
    assert b["session"] == a["session"] and b["resume"]
    assert "[지금 상태]" in b["prompt"] and "/market" in b["prompt"] and "아까 뭐라고 했지?" in b["prompt"]
    v = assistant.view()
    assert [m["role"] for m in v["messages"]] == ["user", "assistant", "user", "assistant"]


def test_session_survives_restart(fake):
    say("안녕")
    first = fake.calls[0]["session"]
    assistant.reset_for_tests()  # 서버 재시작: 메모리를 비우고 파일에서 다시 읽는다
    say("나 기억해?")
    assert fake.calls[1]["session"] == first and fake.calls[1]["resume"]


def test_failed_first_answer_does_not_keep_a_broken_session(fake):
    fake.fail = True
    say("안녕")
    assert assistant.load()["session"] is None
    fake.fail = False
    say("다시")
    assert not fake.calls[1]["resume"]


def test_long_session_is_summarized_into_a_new_one(fake, monkeypatch):
    monkeypatch.setattr(assistant, "LIMIT_CHARS", 50)
    fake.reply = "- 사용자는 배당주를 좋아함"
    say("배당주가 좋아. 길게 " + "가" * 60)
    old = fake.calls[0]["session"]
    st = assistant.load()
    assert st["session"] is None and st["chars"] == 0 and "배당주" in st["summary"]
    assert fake.calls[1]["session"] == old and fake.calls[1]["resume"]  # 요약은 그 세션에게 받는다
    fake.reply = "네"
    say("이어서")
    new = fake.calls[2]
    assert new["session"] != old and not new["resume"] and "[앞 세션 요약]" in new["prompt"]
    assert any(m["role"] == "note" for m in assistant.view()["messages"])


def test_api_needs_login_and_text(client, fake):
    assert client.post("/api/assistant", json={"text": "  "}).status_code == 400
    r = client.post("/api/assistant", json={"text": "내 계좌 어때?", "page": "/ants"})
    assert r.status_code == 200 and r.text == "네"
    assert "국내 자동매매" in fake.calls[0]["prompt"] and "[계좌·팀]" in fake.calls[0]["prompt"]
    v = client.get("/api/assistant").json()
    assert v["messages"][-1]["text"] == "네" and v["limit"] == assistant.LIMIT_CHARS


# ---------- 실행 (2026-12-20): 답 안의 ```action``` 을 서버가 기존 기능으로 바로 실행 ----------
import json  # noqa: E402
import time  # noqa: E402

from conftest import PASSWORD  # noqa: E402

from app import activity, ants, autotrade, autotrade_us, config, harness, ledger, market, orders, rules, settings, usorders  # noqa: E402


def block(*acts, text="실행합니다"):
    return text + "\n```action\n" + json.dumps(list(acts) if len(acts) > 1 else acts[0], ensure_ascii=False) + "\n```"


def do(fake, *acts, text="실행합니다"):
    fake.reply = block(*acts, text=text)
    say("해 줘")
    return [dict(m) for m in assistant.view()["messages"] if m["role"] == "action"][-len(acts):]


def last_actions():
    return [m for m in assistant.view()["messages"] if m["role"] == "action"]


def log_lines():
    return activity.FILE.read_text("utf-8") if activity.FILE.exists() else ""


def test_upbit_account_and_btc_record_are_made_and_the_result_stays_in_the_chat(fake):
    fake.reply = block(
        {"type": "ledger_account_add", "name": "업비트"},
        {"type": "ledger_record_add", "account": "업비트", "kind": "buy", "asset": "coin", "symbol": "btc", "qty": 0.01407048, "price": 106553026},
        text="업비트 계좌를 만들고 BTC 를 넣습니다.",
    )
    shown = say("업비트 수기 계좌 만들고 BTC 0.01407048개 평단 106,553,026원으로 넣어줘")
    assert "```action" in shown  # 스트림은 그대로, 화면이 블록을 가린다
    d = ledger.load()
    acc = next(a for a in d["accounts"] if a["name"] == "업비트")
    r = d["records"][0]
    assert (r["account"], r["asset"], r["symbol"], r["qty"], r["price"], r["currency"]) == (acc["id"], "coin", "BTC", 0.01407048, 106553026.0, "KRW")
    msgs = assistant.view()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "action", "action"]
    assert msgs[1]["text"] == "업비트 계좌를 만들고 BTC 를 넣습니다." and "```" not in msgs[1]["text"]
    assert all(m["ok"] for m in msgs[2:]) and "업비트" in msgs[2]["text"] and "BTC" in msgs[3]["text"]
    log = log_lines()
    assert "비서가 함: 수기 계좌 만듦: 업비트" in log and '"by": "비서"' in log
    assert all(json.loads(x)["by"] == "비서" for x in log.splitlines())  # 기존 기록 줄도 '비서'로
    fake.reply = "네"
    say("됐어?")
    p = fake.calls[-1]["prompt"]
    assert "[지난 실행 결과]" in p and "수기 기록 추가" in p and "0.01407048" in p  # 결과가 다음 프롬프트에
    from app import main

    ids = main._assistant_ctx().split("[이름표]")[1]
    assert f"업비트({acc['id']})" in ids and r["id"] in ids  # 고칠 때 가리킬 id
    say("또")
    assert "[지난 실행 결과]" not in fake.calls[-1]["prompt"]  # 한 번만 전한다


def test_bad_json_and_unknown_types_are_ignored(fake):
    fake.reply = "해 볼게요\n```action\n{\"type\": \"ledger_account_add\", name\n```\n```action\n{\"type\": \"rm_rf\"}\n```\n끝"
    say("아무거나")
    msgs = assistant.view()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["text"] == "해 볼게요\n\n끝"
    assert ledger.load()["accounts"] == []
    fake.reply = "네"
    say("다음")
    assert "형식이 잘못된 할 일 2개" in fake.calls[-1]["prompt"]


def test_unclosed_block_is_hidden_and_not_run(fake):
    fake.reply = "합니다\n```action\n{\"type\": \"ledger_account_add\", \"name\": \"x\"}"
    say("해")
    assert ledger.load()["accounts"] == [] and assistant.view()["messages"][-1]["text"] == "합니다"


def test_ledger_edit_rename_delete_and_refusal(fake):
    do(fake, {"type": "ledger_account_add", "name": "업비트"}, {"type": "ledger_record_add", "account": "업비트", "asset": "coin", "symbol": "ETH", "qty": 1, "price": 5000000})
    rid = ledger.load()["records"][0]["id"]
    m = do(fake, {"type": "ledger_record_edit", "id": rid, "qty": 2})[0]
    assert m["ok"] and ledger.load()["records"][0]["qty"] == 2 and ledger.load()["records"][0]["symbol"] == "ETH"
    assert do(fake, {"type": "ledger_account_rename", "account": "업비트", "name": "빗썸"})[0]["ok"]
    assert ledger.load()["accounts"][0]["name"] == "빗썸"
    bad = do(fake, {"type": "ledger_record_add", "account": "빗썸", "kind": "sell", "asset": "coin", "symbol": "ETH", "qty": 5, "price": 1})[0]
    assert not bad["ok"] and "실패" in bad["text"] and len(ledger.load()["records"]) == 1  # 가진 것보다 많이 팔기
    nope = do(fake, {"type": "ledger_record_add", "account": "없는계좌", "asset": "coin", "symbol": "BTC", "qty": 1, "price": 1})[0]
    assert not nope["ok"] and "없는계좌" in nope["text"]
    assert do(fake, {"type": "ledger_record_delete", "id": rid})[0]["ok"] and ledger.load()["records"] == []
    assert do(fake, {"type": "ledger_account_delete", "account": "빗썸"})[0]["ok"] and ledger.load()["accounts"] == []
    assert "비서가 함: 수기 계좌 만듦" in log_lines() and "실패" in log_lines()


def test_skills_teams_and_manager(fake):
    harness.load()
    m = do(fake, {"type": "skill_add", "name": "새결정", "role": "manager", "persona": "buffett", "temper": "cons"},
           {"type": "skill_add", "name": "새분석", "role": "analyst"})
    assert all(x["ok"] for x in m) and ants.get_by_name("새결정")["role"] == "manager"
    assert not do(fake, {"type": "skill_add", "name": "새분석", "role": "analyst"})[0]["ok"]  # 같은 이름
    assert do(fake, {"type": "skill_edit", "skill": "새분석", "motto": "싸게 산다"})[0]["ok"] and ants.get_by_name("새분석")["motto"] == "싸게 산다"
    bad = do(fake, {"type": "team_add", "name": "결정자없음", "skills": ["새분석"]})[0]
    assert not bad["ok"] and "결정자" in bad["text"]
    assert do(fake, {"type": "team_add", "name": "새팀", "skills": ["새분석", "새결정"]})[0]["ok"]
    tm = next(a for a in harness.load()["accounts"] if a["name"] == "새팀")
    other_mgr = next(x for x in ants.all_() if x["role"] == "manager" and x["name"] != "새결정" and x["status"] == "active")
    assert do(fake, {"type": "team_manager", "team": "새팀", "skill": other_mgr["name"]})[0]["ok"]
    assert [m["ant"] for m in tm["team"]] == [ants.get_by_name("새분석")["id"], other_mgr["id"]]
    assert not do(fake, {"type": "team_manager", "team": "새팀", "skill": "새분석"})[0]["ok"]  # 결정자 역할 아님
    assert do(fake, {"type": "team_set", "team": tm["id"], "skills": ["새결정"]})[0]["ok"] and len(tm["team"]) == 1
    assert do(fake, {"type": "team_rename", "team": "새팀", "name": "바뀐팀"})[0]["ok"] and tm["name"] == "바뀐팀"
    assert not do(fake, {"type": "skill_status", "skill": "새결정", "status": "rest"})[0]["ok"]  # 팀에 있으면 못 쉼
    assert do(fake, {"type": "skill_status", "skill": "새분석", "status": "rest"})[0]["ok"] and ants.get_by_name("새분석")["status"] == "rest"


def test_promote_runs_at_once_when_the_bot_is_off_and_needs_the_password_when_live(fake, client):
    tm = harness.load()["accounts"][1]
    assert do(fake, {"type": "team_promote", "team": tm["name"]})[0]["ok"] and autotrade.load()["teamFrom"] == tm["id"]
    assert do(fake, {"type": "team_demote", "team": tm["name"]})[0]["ok"] and autotrade.load()["teamFrom"] == ""
    autotrade.load()["mode"] = "live"
    m = do(fake, {"type": "team_promote", "team": tm["name"]})[0]
    assert m["pending"] and autotrade.load()["teamFrom"] == ""
    r = client.post("/api/assistant/run", json={"id": m["pending"], "password": "틀림"})
    assert r.status_code == 403 and last_actions()[-1]["pending"] == m["pending"]  # 틀리면 그대로 기다림
    r = client.post("/api/assistant/run", json={"id": m["pending"], "password": PASSWORD})
    assert r.status_code == 200 and r.json()["ok"] and autotrade.load()["teamFrom"] == tm["id"]
    assert "pending" not in last_actions()[-1] and last_actions()[-1]["ok"]
    assert client.post("/api/assistant/run", json={"id": m["pending"], "password": PASSWORD}).status_code == 404  # 한 번만


@pytest.fixture
def kis_on(monkeypatch):
    monkeypatch.setattr(config, "kis_configured", lambda: True)
    monkeypatch.setattr(market, "market_open", lambda now=None: True)
    monkeypatch.setitem(market.balance, "holdings", [{"code": "005930", "name": "삼성전자", "sector": "반도체", "qty": 10, "sellable": 10, "avg": 70000, "price": 70000}])
    monkeypatch.setitem(market.balance, "at", time.time())
    market.quotes["005930"] = {"code": "005930", "name": "삼성전자", "price": 70000, "prev": 70000, "at": time.time(), "live": True}


def test_rules_add_pause_delete_halt(fake, kis_on):
    m = do(fake, {"type": "rule_add", "code": "005930", "kind": "stop", "pct": 5, "mode": "notify"})[0]
    assert m["ok"] and rules.load()["rules"][0]["pct"] == 5.0
    rid = rules.load()["rules"][0]["id"]
    assert do(fake, {"type": "rule_add", "code": "000660", "kind": "stop", "pct": 5})[0]["ok"] is False  # 안 가진 종목
    assert do(fake, {"type": "rule_add", "code": "005930", "kind": "buy", "price": 70000, "qty": 10000})[0]["ok"] is False  # 1회 한도
    assert do(fake, {"type": "rule_add", "code": "005930", "kind": "alert", "dir": "above", "price": 80000})[0]["ok"]
    assert do(fake, {"type": "rule_state", "id": rid, "state": "paused"})[0]["ok"] and rules.load()["rules"][0]["state"] == "paused"
    assert do(fake, {"type": "rules_halt", "on": True})[0]["ok"] and rules.load()["halted"]
    assert do(fake, {"type": "rule_delete", "id": rid})[0]["ok"] and len(rules.load()["rules"]) == 1


def test_kr_order_goes_through_the_same_checks(fake, kis_on, monkeypatch):
    sent = []

    async def quote(code):
        return {"code": code, "name": "삼성전자", "price": 70000, "upper": 91000, "lower": 49000}

    async def buyable(code, price, mkt):
        return 1_000_000

    async def post(path, tr, body):
        sent.append(body)
        return {"output": {"ODNO": "0000123", "ORD_TMD": "100000"}, "msg1": "접수"}

    async def bal():
        return market.balance

    monkeypatch.setattr(market, "fetch_quote", quote)
    monkeypatch.setattr(market, "fetch_buyable", buyable)
    monkeypatch.setattr(market, "fetch_balance", bal)
    monkeypatch.setattr(orders.kis, "post", post)
    m = do(fake, {"type": "order", "market": "kr", "code": "005930", "side": "buy", "price": 70000, "qty": 1})[0]
    assert m["ok"] and "0000123" in m["text"] and sent[0]["ORD_QTY"] == "1"
    big = do(fake, {"type": "order", "market": "kr", "code": "005930", "side": "buy", "price": 70000, "qty": 1000})[0]
    assert not big["ok"] and "1회 주문 한도" in big["text"] and len(sent) == 1
    log = [json.loads(x) for x in orders.LOG.read_text("utf-8").splitlines()]
    assert [x["by"] for x in log] == ["비서", "비서"] and log[-1]["result"] == "거절"
    settings._save({**settings.load(), "emergency": True})
    stop = do(fake, {"type": "order", "market": "kr", "code": "005930", "side": "sell", "price": 70000, "qty": 1})[0]
    assert not stop["ok"] and "비상 정지" in stop["text"] and len(sent) == 1


def test_modify_cancel_and_us_orders(fake, kis_on, monkeypatch):
    done = []

    async def cancel(no, by="화면"):
        done.append(("cancel", no))
        return {"ok": True}

    async def modify(no, m):
        done.append(("modify", no, m.price, m.qty))
        return {"ok": True}

    async def us_place(o, by="화면"):
        done.append(("us", o.symbol, o.side, o.price, o.qty))
        return {"orderNo": "777"}

    monkeypatch.setattr(orders, "cancel", cancel)
    monkeypatch.setattr(orders, "modify", modify)
    monkeypatch.setattr(usorders, "cancel", cancel)
    monkeypatch.setattr(usorders, "place", us_place)
    assert do(fake, {"type": "order_modify", "no": "123", "price": 69000, "qty": 2})[0]["ok"]
    assert do(fake, {"type": "order_cancel", "market": "kr", "no": "123"})[0]["ok"]
    assert not do(fake, {"type": "order_cancel", "market": "kr", "no": "12a"})[0]["ok"]  # 기존 검사 그대로
    assert do(fake, {"type": "order_cancel", "market": "us", "no": "55"})[0]["ok"]
    assert do(fake, {"type": "order", "market": "us", "symbol": "aapl", "side": "buy", "price": 190.5, "qty": 1})[0]["ok"]
    assert not do(fake, {"type": "order", "market": "us", "symbol": "AAPL", "side": "buy", "price": 190.5, "qty": 0})[0]["ok"]  # 형식
    assert done == [("modify", "123", 69000, 2), ("cancel", "123"), ("cancel", "55"), ("us", "AAPL", "buy", 190.5, 1)]


def test_bot_mode_halt_resume_flatten_limits(fake, client, kis_on, monkeypatch):
    async def ok_pf(st=None):
        return {"ok": True, "checks": []}

    async def quiet(*a, **k):
        return None

    async def flat(why=""):
        return ["005930 청산"]

    for mod in (autotrade, autotrade_us):
        monkeypatch.setattr(mod, "preflight", ok_pf)
        monkeypatch.setattr(mod, "notify", quiet)
    monkeypatch.setattr(autotrade, "flatten", flat)
    on = do(fake, {"type": "bot_mode", "market": "kr", "mode": "live"})[0]
    assert on["pending"] and autotrade.load()["mode"] == "off"
    assert client.post("/api/assistant/run", json={"id": on["pending"], "password": PASSWORD}).json()["ok"]
    assert autotrade.load()["mode"] == "live"
    assert do(fake, {"type": "bot_halt", "market": "kr"})[0]["ok"] and autotrade.load()["halt"]
    res = do(fake, {"type": "bot_resume", "market": "kr"})[0]
    assert res["pending"]
    assert client.post("/api/assistant/run", json={"id": res["pending"], "password": PASSWORD}).json()["ok"] and not autotrade.load()["halt"]
    assert "005930 청산" in do(fake, {"type": "bot_flatten", "market": "kr"})[0]["text"]
    lim = do(fake, {"type": "bot_limits", "market": "us", "limits": {"maxOpenPos": 2}})[0]
    assert lim["pending"]
    assert client.post("/api/assistant/run", json={"id": lim["pending"], "password": PASSWORD}).json()["ok"]
    assert autotrade_us.limits(autotrade_us.load())["maxOpenPos"] == 2
    over = do(fake, {"type": "bot_limits", "market": "kr", "limits": {"maxOpenPos": 99}})[0]
    r = client.post("/api/assistant/run", json={"id": over["pending"], "password": PASSWORD}).json()
    assert not r["ok"] and "실패" in r["text"] and last_actions()[-1]["ok"] is False  # 한도 범위 밖
    assert do(fake, {"type": "bot_mode", "market": "kr", "mode": "off", "force": True})[0]["ok"] and autotrade.load()["mode"] == "off"


def test_limits_and_emergency_need_the_password_which_never_reaches_the_ai(fake, client):
    m = do(fake, {"type": "limits", "orderLimit": 2_000_000, "password": "ai-made-this-up"})[0]
    assert m["pending"] and "ai-made-this-up" not in assistant.FILE.read_text("utf-8")
    assert client.post("/api/assistant/run", json={"id": m["pending"], "password": "wrong-pass"}).status_code == 403
    assert settings.get("orderLimit") != 2_000_000
    r = client.post("/api/assistant/run", json={"id": m["pending"], "password": PASSWORD})
    assert r.json()["ok"] and settings.get("orderLimit") == 2_000_000
    over = do(fake, {"type": "limits", "orderLimit": 5})[0]
    r = client.post("/api/assistant/run", json={"id": over["pending"], "password": PASSWORD}).json()
    assert not r["ok"] and "orderLimit" in r["text"] and settings.get("orderLimit") == 2_000_000
    assert do(fake, {"type": "emergency", "on": True})[0]["ok"] and settings.get("emergency")  # 켜기는 바로
    off = do(fake, {"type": "emergency", "on": False})[0]
    assert off["pending"] and settings.get("emergency")
    client.post("/api/assistant/run", json={"id": off["pending"], "password": PASSWORD})
    assert not settings.get("emergency")
    fake.reply = "네"
    say("끝")
    everything = json.dumps(fake.calls, ensure_ascii=False) + assistant.FILE.read_text("utf-8") + log_lines()
    assert PASSWORD not in everything and "wrong-pass" not in everything


def test_cancel_a_pending_job(fake, client):
    m = do(fake, {"type": "limits", "orderLimit": 3_000_000})[0]
    assert client.post("/api/assistant/cancel", json={"id": m["pending"]}).status_code == 200
    assert "pending" not in last_actions()[-1] and "안 함" in last_actions()[-1]["text"]
    assert client.post("/api/assistant/run", json={"id": m["pending"], "password": PASSWORD}).status_code == 404


def test_open_returns_a_screen_address_only(fake):
    harness.load()
    tm = harness.load()["accounts"][0]
    m = do(fake, {"type": "open", "stock": "005930"}, {"type": "open", "page": "규칙"}, {"type": "open", "team": tm["name"]}, {"type": "open", "path": "https://evil.example"})
    assert [x.get("nav") for x in m] == ["/stock/005930", "/rules", f"/ants/team/{tm['id']}", None]
    assert not m[3]["ok"] and "비서가 함" not in log_lines()  # 화면 이동은 기록하지 않는다


def test_changed_instructions_move_to_a_new_session(fake, monkeypatch):
    """지시문이 바뀌면 옛 세션을 이어 쓰지 않는다 (옛 지시문대로 "직접 못 합니다"만 답하던 것). 대화는 요약으로 넘긴다"""
    say("배당주가 좋아")
    old = fake.calls[0]["session"]
    monkeypatch.setattr(assistant, "SYSTEM", assistant.SYSTEM + " 바뀜")
    fake.reply = "- 배당주를 좋아함"
    say("이어서")
    ask, new = fake.calls[1], fake.calls[2]
    assert ask["session"] == old and ask["resume"]
    assert new["session"] != old and not new["resume"] and "배당주를 좋아함" in new["prompt"]
    say("또")
    assert fake.calls[3]["session"] == new["session"] and fake.calls[3]["resume"]


def test_assistant_leaves_the_bot_share_of_daily_calls(client, fake):
    """비서가 자동매매 판단 몫의 AI 호출까지 쓰지 않는다"""
    ai.usage()
    ai._count["n"] = ai.config.AI_DAILY_LIMIT - ai.HARNESS_RESERVE
    r = client.post("/api/assistant", json={"text": "안녕"})
    assert r.status_code == 429 and "자동매매 몫" in r.json()["detail"]
    assert not fake.calls and assistant.view()["messages"] == []


# ---------- 2026-12-22 사용자: "팀 삭제는 안 되던데" → 쓰기 API 를 모두 잇고, 빠지면 시험이 잡는다 ----------
from app import alerts, assistant_actions, guard, notify  # noqa: E402


def test_every_write_api_is_an_assistant_action_or_left_out_on_purpose():
    from app import main

    writes = {f"{m} {r.path}" for r in main.app.routes for m in getattr(r, "methods", ()) if m in ("POST", "PUT", "DELETE", "PATCH") and r.path.startswith("/api/") and "{rest:path}" not in r.path}
    covered = {x for v in assistant_actions.ROUTES.values() for x in v}
    assert writes - covered - set(assistant_actions.NOT_ACTIONS) == set(), "비서가 못 하는 쓰기 API 가 있습니다"
    assert covered <= writes and set(assistant_actions.ROUTES) <= set(assistant_actions.NAMES)
    assert set(assistant_actions.NAMES) - {"open"} == set(assistant_actions.ROUTES)
    for t in assistant_actions.NAMES:
        assert t in assistant.SYSTEM, f"AI 에게 알려 주지 않은 할 일: {t}"


def test_team_and_skill_delete(fake, client):
    harness.load()
    do(fake, {"type": "skill_add", "name": "지울결정", "role": "manager"}, {"type": "team_add", "name": "지울팀", "skills": ["지울결정"]})
    assert not do(fake, {"type": "skill_delete", "skill": "지울결정"})[0]["ok"]  # 팀에 들어 있음
    tm = next(a for a in harness.load()["accounts"] if a["name"] == "지울팀")
    assert do(fake, {"type": "team_promote", "team": "지울팀"})[0]["ok"]
    bad = do(fake, {"type": "team_delete", "team": "지울팀"})[0]
    assert not bad["ok"] and "연결" in bad["text"] and harness.account(tm["id"])
    do(fake, {"type": "team_demote", "team": "지울팀"})
    assert do(fake, {"type": "team_delete", "team": "지울팀"})[0]["ok"] and not harness.account(tm["id"])
    assert do(fake, {"type": "skill_delete", "skill": "지울결정"})[0]["ok"] and not ants.get_by_name("지울결정")
    assert "팀 지움: 지울팀" in log_lines() and "스킬 지움: 지울결정" in log_lines()
    assert not do(fake, {"type": "team_delete", "team": "없는팀"})[0]["ok"]
    # 화면에서도 같은 API
    do(fake, {"type": "skill_add", "name": "화면스킬"})
    assert client.delete(f"/api/ants/{ants.get_by_name('화면스킬')['id']}").status_code == 200
    accts = harness.load()["accounts"]
    for a in accts[1:]:
        if autotrade.load()["teamFrom"] != a["id"]:
            assert client.delete(f"/api/harness/{a['id']}").status_code == 200
    last = harness.load()["accounts"]
    if len(last) == 1:
        assert client.delete(f"/api/harness/{last[0]['id']}").status_code == 409  # 하나는 남는다


def test_ledger_fx_and_manual_price(fake):
    assert do(fake, {"type": "ledger_fx", "value": 1450})[0]["ok"] and ledger.load()["fx"]["USD"] == 1450
    assert not do(fake, {"type": "ledger_fx", "value": 5})[0]["ok"]
    assert do(fake, {"type": "ledger_price", "asset": "etc", "symbol": "art", "price": 3000})[0]["ok"] and ledger.load()["prices"]["etc:ART"]["price"] == 3000


def test_routines(fake):
    harness.load()
    x = next(a for a in ants.all_() if a["status"] == "active")
    m = do(fake, {"type": "routine_add", "skill": x["name"], "name": "아침 정리", "when": {"type": "daily", "time": "07:30"}, "task": "어제 시장 정리"})[0]
    assert m["ok"], m["text"]
    rid = x["routines"][-1]["id"]
    assert not do(fake, {"type": "routine_add", "skill": x["name"], "name": "틀림", "when": {"type": "daily", "time": "25시"}, "task": "x"})[0]["ok"]
    assert do(fake, {"type": "routine_edit", "skill": x["name"], "id": rid, "enabled": False})[0]["ok"] and x["routines"][-1]["enabled"] is False
    assert do(fake, {"type": "routine_delete", "skill": x["name"], "id": rid})[0]["ok"] and not any(r["id"] == rid for r in x.get("routines") or [])
    assert not do(fake, {"type": "routine_run", "skill": x["name"], "id": rid})[0]["ok"]  # 없는 루틴
    assert not do(fake, {"type": "routine_draft_drop", "skill": x["name"], "feed": "없음"})[0]["ok"]


def test_team_limits_graph_note(fake):
    tm = harness.load()["accounts"][1]
    assert do(fake, {"type": "team_limits", "team": tm["name"], "limits": {"maxTradesDay": 5}})[0]["ok"] and harness.lim(tm)["maxTradesDay"] == 5
    ids = [m["id"] for m in harness.team_of(tm)]
    mgr = next(m for m in harness.team_of(tm) if m["role"] == "manager")
    other = next(m for m in harness.team_of(tm) if m["role"] != "manager")
    assert do(fake, {"type": "team_graph", "team": tm["name"], "edges": [{"from": other["name"], "to": mgr["name"], "w": 3}]})[0]["ok"]
    assert not do(fake, {"type": "team_graph", "team": tm["name"], "edges": [{"from": mgr["name"], "to": other["name"]}]})[0]["ok"]  # 결정자에서 나감
    assert do(fake, {"type": "team_graph", "team": tm["name"], "reset": True})[0]["ok"] and len(ids) > 1
    m = do(fake, {"type": "team_note", "team": tm["name"], "text": "이번 주는 현금 비중을 늘려"})[0]
    assert m["ok"], m["text"]
    assert not do(fake, {"type": "team_note", "team": tm["name"], "text": " "})[0]["ok"]


def test_rule_confirm_queue(fake, kis_on, monkeypatch):
    monkeypatch.setattr(rules, "pending", {"p1": {"id": "p1", "rule": "u1", "code": "005930", "name": "삼성전자", "kind": "stop", "text": "손절", "price": 70000, "at": time.time(), "until": time.time() + 60}})
    assert do(fake, {"type": "rule_dismiss", "id": "p1"})[0]["ok"] and "p1" not in rules.pending
    assert not do(fake, {"type": "rule_go", "id": "없음"})[0]["ok"]


def test_bot_team_decide_and_settings_pages(fake, client, kis_on, monkeypatch):
    tm = harness.load()["accounts"][1]
    assert do(fake, {"type": "bot_team", "market": "us", "team": tm["name"]})[0]["ok"] and autotrade_us.load()["teamFrom"] == tm["id"]
    autotrade.load()["mode"] = "live"
    m = do(fake, {"type": "bot_team", "market": "kr", "team": tm["name"]})[0]
    assert m["pending"]
    assert client.post("/api/assistant/run", json={"id": m["pending"], "password": PASSWORD}).json()["ok"] and autotrade.load()["teamFrom"] == tm["id"]
    autotrade.load()["mode"] = "off"
    bad = do(fake, {"type": "bot_decide", "market": "kr"})[0]
    assert not bad["ok"] and "꺼져" in bad["text"]
    assert do(fake, {"type": "alerts", "movePct": 4})[0]["ok"] and alerts.settings()["movePct"] == 4
    assert not do(fake, {"type": "alerts", "movePct": 99})[0]["ok"]
    assert do(fake, {"type": "notify", "quietNight": False})[0]["ok"] and notify.settings()["quietNight"] is False
    off = do(fake, {"type": "notify", "on": False})[0]
    assert off["pending"] and notify.settings()["on"]
    assert client.post("/api/assistant/run", json={"id": off["pending"], "password": PASSWORD}).json()["ok"] and not notify.settings()["on"]
    lo = do(fake, {"type": "logout_all"})[0]
    assert lo["pending"]
    assert client.post("/api/assistant/run", json={"id": lo["pending"], "password": PASSWORD}).json()["ok"]
    assert client.get("/api/assistant").status_code == 401  # 모든 기기 로그아웃 = 지금 이 창도


def test_guard_answer(fake):
    key = next(iter(guard.QUESTIONS))
    val = guard.QUESTIONS[key]["options"][0][0]
    g = do(fake, {"type": "guard", "key": key, "value": val})[0]
    assert g["ok"], g["text"]
    assert guard.load()["answers"][key] == val
    assert not do(fake, {"type": "guard", "key": key, "value": "없는값"})[0]["ok"]

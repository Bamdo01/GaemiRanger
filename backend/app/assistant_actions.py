"""비서 실행 (2026-12-20 사용자: 비서가 말로 시킨 일을 직접 한다, 확인 버튼 없이).

- AI 에게 도구는 주지 않는다. AI 는 답 안에 ```action {...}``` 블록으로 할 일을 내고, 서버가 그것을 기존 API 함수로 실행한다.
- 새 우회 길을 만들지 않는다: main.py 의 엔드포인트 함수를 그대로 부르므로 한도·장 시간·잔고·비상 정지 검사가 그대로 걸린다.
- 비밀번호가 필요한 일(자동매매 켜기·한도 바꾸기·정지 풀기, 도는 중 연결 팀 바꾸기)은 바로 하지 않고 대기시켜 두고,
  화면의 비밀번호 칸 → 서버로만 비밀번호를 받아 실행한다. 비밀번호는 AI·대화 기록·활동 기록에 남지 않는다.
- 활동 기록에는 '비서'가 한 것으로 남는다 (activity.ACTOR).
"""

import inspect
import json
import re
from datetime import date

from fastapi import HTTPException
from pydantic import ValidationError

from . import activity, ants, autotrade, autotrade_us, harness, ledger, orders, rules, settings, usorders, views
from .kis import KISError

MAX = 10  # 한 답에서 실행할 할 일 수
BLOCK = re.compile(r"```action[^\n]*\n?(.*?)```", re.S)
OPEN_BLOCK = re.compile(r"```action.*\Z", re.S)  # 닫히지 않은 블록 (스트림 중간·잘린 답)
SECRET_KEYS = {"password", "pw", "passwd", "비밀번호"}

NAMES = {
    "ledger_account_add": "수기 계좌 만들기",
    "ledger_account_rename": "수기 계좌 이름 바꾸기",
    "ledger_account_delete": "수기 계좌 지우기",
    "ledger_record_add": "수기 기록 넣기",
    "ledger_record_edit": "수기 기록 고치기",
    "ledger_record_delete": "수기 기록 지우기",
    "skill_add": "스킬 만들기",
    "skill_edit": "스킬 고치기",
    "skill_status": "스킬 쉬기·복귀",
    "team_add": "팀 만들기",
    "team_set": "팀 구성 바꾸기",
    "team_manager": "결정자 정하기",
    "team_rename": "팀 이름 바꾸기",
    "team_promote": "자동매매 연결 팀 바꾸기",
    "team_demote": "자동매매 연결 팀 빼기",
    "rule_add": "규칙 걸기",
    "rule_state": "규칙 멈춤·다시 켬",
    "rule_delete": "규칙 풀기",
    "rules_halt": "규칙 모두 정지·다시 시작",
    "order": "주문",
    "order_modify": "주문 정정",
    "order_cancel": "주문 취소",
    "order_cancel_all": "국내 미체결 모두 취소",
    "bot_mode": "자동매매 켜기·끄기",
    "bot_halt": "자동매매 정지",
    "bot_resume": "자동매매 정지 풀기",
    "bot_flatten": "자동매매 전량 청산",
    "bot_limits": "자동매매 한도 바꾸기",
    "limits": "주문 한도 바꾸기",
    "emergency": "비상 정지",
    "open": "화면 이동",
    # 2026-12-22 사용자: "팀 삭제는 안 되던데" → 사이트의 쓰기 기능을 모두 잇는다 (test_assistant 가 빠진 것을 잡는다)
    "team_delete": "팀 지우기",
    "skill_delete": "스킬 지우기",
    "ledger_fx": "환율 직접 넣기",
    "ledger_price": "현재가 직접 넣기",
    "routine_add": "루틴 만들기",
    "routine_edit": "루틴 고치기",
    "routine_delete": "루틴 지우기",
    "routine_run": "루틴 지금 돌리기",
    "routine_draft_drop": "루틴 초안 버리기",
    "skill_chat": "스킬에게 말하기",
    "team_limits": "팀 한도 바꾸기",
    "team_graph": "팀 연결 바꾸기",
    "team_note": "팀에 지시 남기기",
    "team_review": "팀 지금 복기",
    "hq_run": "운용 본부 지금 실행",
    "rule_go": "규칙 주문 확인",
    "rule_dismiss": "규칙 주문 넘기기",
    "bot_decide": "자동매매 지금 판단",
    "bot_team": "자동매매 결정 팀 정하기",
    "alerts": "알림 기준 바꾸기",
    "alerts_test": "알림 시험 보내기",
    "notify": "텔레그램 알림 바꾸기",
    "guard": "자산 지킴이 기준 정하기",
    "guard_ask": "자산 지킴이 질문 보내기",
    "logout_all": "모든 기기 로그아웃",
}

# 사이트의 쓰기 API 마다 비서가 그것을 하는 할 일. 시험이 main.py 의 쓰기 API 와 맞춰 본다 (새 API 가 생기면 여기도)
ROUTES = {
    "ledger_account_add": ["POST /api/ledger/accounts"], "ledger_account_rename": ["PUT /api/ledger/accounts/{aid}"], "ledger_account_delete": ["DELETE /api/ledger/accounts/{aid}"],
    "ledger_record_add": ["POST /api/ledger/records"], "ledger_record_edit": ["PUT /api/ledger/records/{rid}"], "ledger_record_delete": ["DELETE /api/ledger/records/{rid}"],
    "ledger_fx": ["PUT /api/ledger/fx"], "ledger_price": ["PUT /api/ledger/price"],
    "skill_add": ["POST /api/ants"], "skill_edit": ["PUT /api/ants/{ant_id}"], "skill_status": ["POST /api/ants/{ant_id}/status"], "skill_delete": ["DELETE /api/ants/{ant_id}"],
    "skill_chat": ["POST /api/ants/{ant_id}/chat"],
    "routine_add": ["POST /api/ants/{ant_id}/routines"], "routine_edit": ["PUT /api/ants/{ant_id}/routines/{rid}"], "routine_delete": ["DELETE /api/ants/{ant_id}/routines/{rid}"],
    "routine_run": ["POST /api/ants/{ant_id}/routines/{rid}/run"], "routine_draft_drop": ["DELETE /api/ants/{ant_id}/feed/{fid}/routine"],
    "team_add": ["POST /api/harness"], "team_set": ["PUT /api/harness/{aid}/team"], "team_manager": ["PUT /api/harness/{aid}/team"], "team_delete": ["DELETE /api/harness/{aid}"],
    "team_rename": ["PUT /api/teams/{tid}/name"], "team_limits": ["PUT /api/harness/{aid}/limits"], "team_graph": ["PUT /api/teams/{tid}/graph"], "team_note": ["POST /api/teams/{tid}/notes"],
    "team_review": ["POST /api/harness/{aid}/review"], "hq_run": ["POST /api/harness/hq/run"],
    "team_promote": ["POST /api/teams/{tid}/promote"], "team_demote": ["POST /api/teams/{tid}/demote"],
    "rule_add": ["POST /api/rules"], "rule_state": ["PUT /api/rules/{rid}"], "rule_delete": ["DELETE /api/rules/{rid}"], "rules_halt": ["POST /api/rules/halt"],
    "rule_go": ["POST /api/rules/pending/{pid}/go"], "rule_dismiss": ["POST /api/rules/pending/{pid}/dismiss"],
    "order": ["POST /api/orders", "POST /api/us/orders"], "order_modify": ["POST /api/orders/{no}/modify"],
    "order_cancel": ["POST /api/orders/{no}/cancel", "POST /api/us/orders/{no}/cancel"], "order_cancel_all": ["POST /api/orders/cancel-all"],
    "bot_mode": ["POST /api/autotrade/mode", "POST /api/autotrade-us/mode"], "bot_halt": ["POST /api/autotrade/halt", "POST /api/autotrade-us/halt"],
    "bot_resume": ["POST /api/autotrade/resume", "POST /api/autotrade-us/resume"], "bot_flatten": ["POST /api/autotrade/flatten", "POST /api/autotrade-us/flatten"],
    "bot_limits": ["PUT /api/autotrade/limits", "PUT /api/autotrade-us/limits"], "bot_decide": ["POST /api/autotrade/decide", "POST /api/autotrade-us/decide"],
    "bot_team": ["PUT /api/autotrade/team", "PUT /api/autotrade-us/team"],
    "limits": ["PUT /api/settings"], "emergency": ["POST /api/settings/emergency"], "logout_all": ["POST /api/settings/logout-all"],
    "alerts": ["PUT /api/alerts/settings"], "alerts_test": ["POST /api/alerts/test"], "notify": ["PUT /api/notify"],
    "guard": ["PUT /api/guard"], "guard_ask": ["POST /api/guard/ask"],
}
# 비서가 하지 않는 쓰기 API 와 까닭
NOT_ACTIONS = {
    "POST /api/login": "로그인", "POST /api/login/wait": "로그인", "POST /api/login/recovery": "로그인", "POST /api/logout": "로그아웃",
    "POST /api/ai/chat": "다른 AI 대화 (비서가 직접 답한다)", "POST /api/ants/generate": "초안만 만든다 (비서가 직접 써서 skill_add)",
    "POST /api/assistant": "비서 자신", "POST /api/assistant/run": "비서 자신", "POST /api/assistant/cancel": "비서 자신",
    "POST /api/harness/{aid}/enabled": "가짜 거래 (실전만 해서 꺼짐)", "POST /api/harness/{aid}/start": "가짜 거래 (실전만 해서 꺼짐)",
    "POST /api/harness/{aid}/decide": "가짜 거래 (실전만 해서 꺼짐)", "POST /api/harness/transfer": "가짜 거래 (실전만 해서 꺼짐)",
}


class Bad(Exception):
    """할 일 내용이 모자라거나 잘못됨"""


# ---------- 답에서 떼어 내기 ----------
def parse(text: str) -> tuple[str, list[dict], int]:
    """답에서 할 일 블록을 떼어 낸다 → (보일 글, 할 일들, 형식이 잘못된 블록 수). 비밀번호 같은 칸은 버린다"""
    acts: list[dict] = []
    bad = 0
    for m in BLOCK.finditer(text or ""):
        try:
            v = json.loads(m.group(1).strip())
        except ValueError:
            bad += 1
            continue
        for x in v if isinstance(v, list) else [v]:
            if isinstance(x, dict) and x.get("type") in NAMES:
                acts.append({k: val for k, val in x.items() if str(k).lower() not in SECRET_KEYS})
            else:
                bad += 1
    shown = OPEN_BLOCK.sub("", BLOCK.sub("", text or ""))
    shown = re.sub(r"\n{3,}", "\n\n", shown).strip()
    return shown, acts[:MAX], bad + max(0, len(acts) - MAX)


def needs_password(a: dict) -> bool:
    t = a.get("type")
    if t in ("limits", "bot_limits", "bot_resume", "logout_all"):
        return True
    if t == "notify":  # 텔레그램 알림 전체 끄기만
        return a.get("on") is False or str(a.get("on")).lower() in ("false", "off", "끄기")
    if t == "bot_team":
        return (autotrade_us if _mk(a) == "us" else autotrade).load()["mode"] == "live"
    if t == "bot_mode":
        return _mode(a) == "live"
    if t == "emergency":
        return not _on(a)
    if t == "team_promote":  # 자동매매가 도는 중이면 누가 진짜 돈을 판단하느냐가 바뀐다
        return autotrade.load()["mode"] == "live" or autotrade_us.load()["mode"] == "live"
    return False


def label(a: dict) -> str:
    t = a.get("type", "")
    name = NAMES.get(t, t)
    if t == "bot_mode":
        return f"{_mk_name(a)} 자동매매 {'켜기' if _mode(a) == 'live' else '끄기'}"
    if t in ("bot_halt", "bot_resume", "bot_flatten", "bot_limits", "bot_decide", "bot_team"):
        return f"{_mk_name(a)} {name}"
    if t == "emergency":
        return f"비상 정지 {'켜기' if _on(a) else '풀기'}"
    if t == "team_promote" and a.get("team"):
        return f"{name}: {a['team']}"
    return name


# ---------- 값 꺼내기 ----------
def _s(a: dict, *keys: str) -> str:
    for k in keys:
        v = a.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _need(a: dict, *keys: str, what: str = "") -> str:
    v = _s(a, *keys)
    if not v:
        raise Bad(f"{what or keys[0]} 을(를) 알려 주세요")
    return v


def _num(a: dict, k: str, default: float = 0) -> float:
    v = a.get(k, default)
    if v in (None, ""):
        return default
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        raise Bad(f"{k} 숫자가 잘못됐습니다: {v}") from None


def _on(a: dict) -> bool:
    v = a.get("on", True)
    return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "on", "켜기", "켬")


def _mode(a: dict) -> str:
    m = str(a.get("mode", "")).lower()
    return "live" if m in ("live", "on", "auto", "켜기", "켬", "자동") else "off" if m in ("off", "끄기", "끔", "꺼짐") else m


def _mk(a: dict) -> str:
    m = str(a.get("market", "kr")).lower()
    return "us" if m in ("us", "미국", "usa") else "kr"


def _mk_name(a: dict) -> str:
    return "미국" if _mk(a) == "us" else "국내"


def _ledger_acct(ref: str) -> dict:
    accts = ledger.load()["accounts"]
    a = next((x for x in accts if x["id"] == ref), None) or next((x for x in accts if x["name"] == ref), None)
    if not a:
        raise Bad(f"수기 계좌 '{ref}' 가 없습니다")
    return a


def _team(ref: str) -> dict:
    accts = harness.load()["accounts"]
    a = next((x for x in accts if x["id"] == ref), None) or next((x for x in accts if x["name"] == ref), None)
    if not a:
        raise Bad(f"팀 '{ref}' 이 없습니다")
    return a


def _skill(ref: str) -> dict:
    harness.load()
    x = ants.get(ref) or next((x for x in ants.all_() if x["name"] == ref), None)
    if not x:
        raise Bad(f"스킬 '{ref}' 이 없습니다")
    return x


def _skills(a: dict) -> list[str]:
    v = a.get("skills") or a.get("members") or a.get("ants")
    if not isinstance(v, list) or not v:
        raise Bad("팀에 넣을 스킬 목록(skills)을 알려 주세요")
    return [_skill(str(x))["id"] for x in v]


def _kr_code(a: dict) -> str:
    q = _need(a, "code", "stock", "name", what="종목")
    from . import config

    if config.is_kr_code(q.upper()):
        return q.upper()
    hit = next((h for h in views.search(q) if h["market"] == "국내"), None)
    if not hit:
        raise Bad(f"국내 종목 '{q}' 를 찾지 못했습니다")
    return hit["code"]


# ---------- 실행 ----------
async def _call(fn, *args):
    r = fn(*args)
    return await r if inspect.isawaitable(r) else r


def _main():
    from . import main

    return main


async def _do(a: dict, pw: str) -> tuple[str, str]:
    """(결과 글, 화면 이동 주소)"""
    M = _main()
    t = a["type"]
    if t == "ledger_account_add":
        r = await M.post_account(M.NameIn(name=_need(a, "name", what="계좌 이름")))
        return f"수기 계좌 만듦: {r['name']}", ""
    if t == "ledger_account_rename":
        acc = _ledger_acct(_need(a, "account", "id", what="계좌"))
        r = await M.put_account(acc["id"], M.NameIn(name=_need(a, "name", what="새 이름")))
        return f"수기 계좌 이름 바꿈: {acc['name']} → {r['name']}", ""
    if t == "ledger_account_delete":
        acc = _ledger_acct(_need(a, "account", "id", what="계좌"))
        await M.del_account(acc["id"])
        return f"수기 계좌 지움: {acc['name']}", ""
    if t in ("ledger_record_add", "ledger_record_edit"):
        base: dict = {"kind": "buy", "date": date.today().isoformat(), "currency": ""}
        rid = ""
        if t == "ledger_record_edit":
            rid = _need(a, "id", what="기록 id")
            old = next((r for r in ledger.load()["records"] if r["id"] == rid), None)
            if not old:
                raise Bad(f"기록 '{rid}' 이 없습니다")
            base = {k: old[k] for k in ledger.RecordIn.model_fields if k in old}
        f = {**base, **{k: a[k] for k in ledger.RecordIn.model_fields if k in a and a[k] is not None}}
        f["account"] = _ledger_acct(_need(f, "account", what="계좌"))["id"]
        f["asset"] = str(f.get("asset") or "").lower()
        f["symbol"] = str(f.get("symbol") or "").strip().upper()
        if not f.get("currency"):
            f["currency"] = "USD" if f["asset"] == "us" else "KRW"
        b = ledger.RecordIn(**f)
        r = await (M.post_record(b) if not rid else M.put_record(rid, b))
        return f"수기 기록 {'추가' if not rid else '고침'}: {M._rec_text(r)}", ""
    if t == "ledger_record_delete":
        rid = _need(a, "id", what="기록 id")
        await M.del_record(rid)
        return f"수기 기록 지움: {rid}", ""

    if t == "skill_add":
        f = {k: a[k] for k in M.AntIn.model_fields if k in a}
        f.setdefault("role", "analyst")
        f.setdefault("persona", "neutral")
        if "risk" not in f:
            f.setdefault("temper", "mid")
        r = M.new_ant(M.AntIn(**f))
        return f"스킬 만듦: {r['name']}", ""
    if t == "skill_edit":
        x = _skill(_need(a, "skill", "id", what="스킬"))
        f = {k: a[k] for k in M.AntIn.model_fields if k in a and k != "name"}
        if a.get("newName") or a.get("rename"):
            f["name"] = a.get("newName") or a.get("rename")
        r = M.put_ant(x["id"], M.AntIn(**f))
        return f"스킬 고침: {r['name']}", ""
    if t == "skill_status":
        x = _skill(_need(a, "skill", "id", what="스킬"))
        st = str(a.get("status", "rest")).lower()
        st = "active" if st in ("active", "복귀", "일함", "on") else "rest" if st in ("rest", "휴직", "쉬기", "off") else st
        M.ant_status(x["id"], M.AntStatus(status=st))
        return f"스킬 {'쉬게 함' if st == 'rest' else '복귀'}: {x['name']}", ""

    if t == "team_add":
        r = M.new_harness(M.HarnessNew(name=_s(a, "name"), ants=_skills(a)))
        return f"팀 만듦: {_team(r['id'])['name']}", ""
    if t == "team_set":
        tm = _team(_need(a, "team", "id", what="팀"))
        M.put_harness_team(tm["id"], M.HarnessTeam(team=_skills(a)))
        return f"{tm['name']} 팀 구성 바꿈: " + ", ".join(harness.agent_name(m) for m in harness.team_of(tm)), ""
    if t == "team_manager":
        tm = _team(_need(a, "team", "id", what="팀"))
        x = _skill(_need(a, "skill", "manager", what="결정자 스킬"))
        if x["role"] != "manager":
            raise Bad(f"{x['name']} 은 결정자 역할이 아닙니다. 먼저 스킬 역할을 결정자(manager)로 바꾸세요")
        ids = [m["ant"] for m in tm["team"] if m.get("ant") != x["id"] and (ants.get(m.get("ant", "")) or {}).get("role") != "manager"]
        M.put_harness_team(tm["id"], M.HarnessTeam(team=ids + [x["id"]]))
        return f"{tm['name']} 결정자: {x['name']}", ""
    if t == "team_rename":
        tm = _team(_need(a, "team", "id", what="팀"))
        r = M.put_team_name(tm["id"], M.TeamName(name=_need(a, "name", what="새 이름")))
        return f"팀 이름: {r['name']}", ""
    if t == "team_promote":
        tm = _team(_need(a, "team", "id", what="팀"))
        M.post_team_promote(tm["id"], M.TeamPromote(password=pw))
        return f"자동매매 연결 팀: {tm['name']}", ""
    if t == "team_demote":
        tm = _team(_need(a, "team", "id", what="팀"))
        M.post_team_demote(tm["id"])
        return f"자동매매 연결 팀에서 뺌: {tm['name']}", ""

    if t == "rule_add":
        M.need_kis()
        f = {k: a[k] for k in rules.RuleIn.model_fields if k in a and a[k] is not None}
        f["code"] = _kr_code(a)
        r = await M.post_rule(rules.RuleIn(**f))
        return f"규칙 걸음: {r['name']} {rules.describe(r)}", ""
    if t == "rule_state":
        rid = _need(a, "id", what="규칙 id")
        st = str(a.get("state", "paused"))
        st = "watching" if st in ("watching", "on", "켜기", "다시 켬") else "paused" if st in ("paused", "off", "멈춤") else st
        await M.put_rule(rid, M.StateIn(state=st))
        return f"규칙 {rid} {'다시 켬' if st == 'watching' else '멈춤'}", ""
    if t == "rule_delete":
        rid = _need(a, "id", what="규칙 id")
        await M.del_rule(rid)
        return f"규칙 풂: {rid}", ""
    if t == "rules_halt":
        await M.post_halt(M.HaltIn(on=_on(a)))
        return "규칙 모두 정지" if _on(a) else "규칙 다시 시작", ""

    if t == "order":
        M.need_kis()
        side = {"매수": "buy", "매도": "sell"}.get(str(a.get("side")), str(a.get("side", "")))
        qty = int(_num(a, "qty"))
        if _mk(a) == "us":
            sym = _need(a, "symbol", "code", what="티커").upper()
            r = await M.post_us_order(usorders.USOrderIn(symbol=sym, side=side, price=_num(a, "price"), qty=qty))
            return f"미국 {sym} {'매수' if side == 'buy' else '매도'} {qty:,}주 {_num(a, 'price'):,.2f}달러 접수 (주문번호 {r.get('orderNo', '')})", ""
        code = _kr_code(a)
        kind = "market" if str(a.get("kind")) in ("market", "시장가") else "limit"
        r = await M.post_order(orders.OrderIn(code=code, side=side, kind=kind, price=int(_num(a, "price")) if kind == "limit" else 0, qty=qty))
        px = "시장가" if kind == "market" else f"{int(_num(a, 'price')):,}원"
        return f"국내 {code} {'매수' if side == 'buy' else '매도'} {qty:,}주 {px} 접수 (주문번호 {r.get('orderNo', '')})", ""
    if t == "order_modify":
        M.need_kis()
        no = _need(a, "no", "orderNo", what="주문번호")
        await M.post_modify(no, orders.ModifyIn(price=int(_num(a, "price")), qty=int(_num(a, "qty"))))
        return f"주문 {no} 정정: {int(_num(a, 'price')):,}원 {int(_num(a, 'qty')):,}주", ""
    if t == "order_cancel":
        M.need_kis()
        no = _need(a, "no", "orderNo", what="주문번호")
        await (M.post_us_cancel(no) if _mk(a) == "us" else M.post_cancel(no))
        return f"{_mk_name(a)} 주문 {no} 취소", ""
    if t == "order_cancel_all":
        M.need_kis()
        r = await M.post_cancel_all()
        return f"국내 미체결 취소 {len(r['canceled'])}건" + (f", 실패 {len(r['failed'])}건" if r["failed"] else ""), ""

    if t.startswith("bot_"):
        us = _mk(a) == "us"
        mk = _mk_name(a)
        if t == "bot_mode":
            mode = _mode(a)
            M.need_kis()
            fn = M.post_autotrade_us_mode if us else M.post_autotrade_mode
            await fn(M.AutoModeIn(mode=mode, password=pw, force=bool(a.get("force"))))
            return f"{mk} 자동매매 {'켬' if mode == 'live' else '끔'}", ""
        if t == "bot_halt":
            r = (M.post_autotrade_us_halt if us else M.post_autotrade_halt)()
            return f"{mk} 자동매매: {r['msg']}", ""
        if t == "bot_resume":
            await (M.post_autotrade_us_resume if us else M.post_autotrade_resume)(M.AutoResumeIn(password=pw))
            return f"{mk} 자동매매 정지 풂", ""
        if t == "bot_flatten":
            M.need_kis()
            r = await (M.post_autotrade_us_flatten if us else M.post_autotrade_flatten)()
            return f"{mk} 자동매매 전량 청산: " + ("; ".join(r["events"]) or "청산할 보유 없음"), ""
        if t == "bot_limits":
            new = a.get("limits")
            if not isinstance(new, dict) or not new:
                raise Bad("바꿀 한도(limits)를 알려 주세요")
            mod = autotrade_us if us else autotrade
            fn = M.put_autotrade_us_limits if us else M.put_autotrade_limits
            r = fn(M.AutoLimitsIn(password=pw, limits={**mod.limits(mod.load()), **new}))
            ch = r["changed"]
            names = {x[0]: x[1] for x in mod.FIELDS}
            return f"{mk} 자동매매 한도 " + (("바꿈: " + ", ".join(f"{names.get(k, k)} {x} → {y}" for k, (x, y) in ch.items())) if ch else "그대로"), ""

    if t == "limits":
        cur = settings.load()
        f = {k: a.get(k, cur[k]) for k in ("orderLimit", "dailyMaxOrders", "dailyMaxAmount", "allowMarket")}
        M.put_settings(settings.LimitsIn(password=pw, **f))
        names = {"orderLimit": "1회 주문 금액", "dailyMaxOrders": "하루 주문 횟수", "dailyMaxAmount": "하루 주문 총액", "allowMarket": "시장가 허용"}
        ch = [f"{names[k]} {cur[k]:,} → {f[k]:,}" if not isinstance(f[k], bool) else f"{names[k]} {'켬' if f[k] else '끔'}" for k in f if f[k] != cur[k]]
        return ("주문 한도 바꿈: " + ", ".join(ch)) if ch else "주문 한도 그대로", ""
    if t == "emergency":
        on = _on(a)
        await M.post_emergency(M.EmergencyIn(on=on, password=pw))
        return "비상 정지 켬" if on else "비상 정지 풂", ""
    if t == "open":
        return _open(a)
    return await _do_more(M, a, pw)


async def _do_more(M, a: dict, pw: str) -> tuple[str, str]:
    t = a["type"]
    if t == "team_delete":
        tm = _team(_need(a, "team", "id", what="팀"))
        M.del_harness(tm["id"])
        return f"팀 지움: {tm['name']}", ""
    if t == "skill_delete":
        x = _skill(_need(a, "skill", "id", what="스킬"))
        M.del_ant(x["id"])
        return f"스킬 지움: {x['name']}", ""
    if t == "ledger_fx":
        v = _num(a, "value") or _num(a, "usd")
        await M.put_fx(M.ValueIn(value=v))
        return f"환율 직접 입력: 1달러 {v:,.2f}원", ""
    if t == "ledger_price":
        key = _s(a, "key") or ledger.key_of(str(a.get("asset") or "").lower(), _need(a, "symbol", what="종목").upper())
        await M.put_price(M.PriceIn(key=key, price=_num(a, "price")))
        return f"현재가 직접 입력: {key} {_num(a, 'price'):,}", ""

    if t.startswith("routine_"):
        x = _skill(_need(a, "skill", what="스킬"))
        if t == "routine_draft_drop":
            M.drop_routine_draft(x["id"], _need(a, "feed", "id", what="초안 소식 id"))
            return f"{x['name']} 루틴 초안 버림", ""
        f = {k: a[k] for k in M.RoutineIn.model_fields if k in a and k != "fromFeed"}
        if "telegram" in a:
            f["deliver"] = {"app": True, "telegram": bool(a["telegram"])}
        if t == "routine_add":
            r = M.add_routine(x["id"], M.RoutineIn(**f))
            return f"루틴 만듦: {x['name']} · {r['name']} ({r['text']})", ""
        rid = _need(a, "id", what="루틴 id")
        if t == "routine_edit":
            r = M.put_routine(x["id"], rid, M.RoutineIn(**f))
            return f"루틴 고침: {x['name']} · {r['name']} ({r['text']}{'' if r.get('enabled', True) else ', 꺼짐'})", ""
        if t == "routine_delete":
            M.del_routine(x["id"], rid)
            return f"루틴 지움: {x['name']} · {rid}", ""
        r = await M.run_routine(x["id"], rid)
        run = r.get("run") or {}
        return f"루틴 돌림: {x['name']} · {r['routine']['name']}" + (f"\n{str(run.get('text') or run.get('error') or '')[:600]}" if run else ""), ""
    if t == "skill_chat":
        x = _skill(_need(a, "skill", what="스킬"))
        r = await M.ant_chat(x["id"], M.AntChat(text=_need(a, "text", what="할 말")))
        return f"{x['name']}: {str((r.get('reply') or {}).get('text') or '')[:800]}", ""

    if t.startswith("team_"):
        tm = _team(_need(a, "team", "id", what="팀"))
        if t == "team_limits":
            if not isinstance(a.get("limits"), dict) or not a["limits"]:
                raise Bad("바꿀 한도(limits)를 알려 주세요")
            r = M.put_harness_limits(tm["id"], M.HarnessLimits(limits=a["limits"]))
            return f"{tm['name']} 한도 " + (("바꿈: " + ", ".join(r["changes"])) if r["changes"] else "그대로"), ""
        if t == "team_graph":
            edges = None if a.get("reset") else a.get("edges")
            if edges is not None and not isinstance(edges, list):
                raise Bad("연결(edges)은 목록입니다")
            if edges:  # 이름으로 준 연결을 id 로
                edges = [{**e, "from": _skill(str(e.get("from")))["id"], "to": _skill(str(e.get("to")))["id"]} if isinstance(e, dict) else e for e in edges]
            M.put_team_graph(tm["id"], M.GraphIn(edges=edges))
            return f"{tm['name']} 연결 " + ("기본으로 되돌림" if edges is None else f"{len(edges)}줄로 바꿈"), ""
        if t == "team_note":
            n = await M.post_team_note(tm["id"], M.NoteIn(text=_need(a, "text", what="지시")))
            reply = (n.get("reply") or {}).get("text") if isinstance(n.get("reply"), dict) else n.get("reply")
            return f"{tm['name']} 에 지시 남김" + (f"\n결정자: {str(reply)[:600]}" if reply else ""), ""
        if t == "team_review":
            M.need_kis()
            r = await M.harness_review(tm["id"])
            return f"{tm['name']} 복기함: " + (", ".join(r["reviewed"]) or "복기할 것 없음"), ""
    if t == "hq_run":
        M.need_kis()
        await M.harness_hq_run()
        return "운용 본부 실행함", ""
    if t in ("rule_go", "rule_dismiss"):
        pid = _need(a, "id", what="확인 대기 id")
        if t == "rule_go":
            M.need_kis()
            await M.post_pending_go(pid)
            return f"규칙 주문 확인: {pid}", ""
        await M.post_pending_dismiss(pid)
        return f"규칙 주문 넘김: {pid}", ""
    if t in ("bot_decide", "bot_team"):
        us = _mk(a) == "us"
        if t == "bot_decide":
            M.need_kis()
            r = await (M.post_autotrade_us_decide if us else M.post_autotrade_decide)()
            return f"{_mk_name(a)} 자동매매 판단: {str(r.get('view') or r.get('msg') or '')[:400]}".rstrip(": "), ""
        tm = _team(_need(a, "team", what="팀"))
        (M.put_autotrade_us_team if us else M.put_autotrade_team)(M.AutoTeamIn(source=tm["id"], password=pw))
        return f"{_mk_name(a)} 자동매매 결정 팀: {tm['name']}", ""
    if t == "alerts":
        from . import alerts

        cur = alerts.settings()
        f = {k: a.get(k, cur[k]) for k in alerts.SettingsIn.model_fields}
        M.put_alert_settings(alerts.SettingsIn(**f))
        return "알림 기준 바꿈: " + ", ".join(f"{k} {f[k]}" for k in f if f[k] != cur[k]) if any(f[k] != cur[k] for k in f) else "알림 기준 그대로", ""
    if t == "alerts_test":
        await M.post_alert_test()
        return "알림 시험 보냄", ""
    if t == "notify":
        f = {k: a[k] for k in ("on", "quietNight", "moveTgPct", "dayTgPct", "cats") if k in a}
        if "on" in f and not isinstance(f["on"], bool):
            f["on"] = _on(f)
        M.put_notify(M.NotifyIn(**f, password=pw))
        return "텔레그램 알림 바꿈: " + ", ".join(f"{k} {v}" for k, v in f.items()), ""
    if t == "guard":
        from . import guard

        M.put_guard(guard.AnswerIn(key=_need(a, "key", what="기준"), value=_need(a, "value", what="값")))
        return f"자산 지킴이 기준: {guard.QUESTIONS.get(a['key'], {}).get('title', a['key'])} {a['value']}", ""
    if t == "guard_ask":
        await M.post_guard_ask()
        return "자산 지킴이 질문 보냄", ""
    if t == "logout_all":
        from fastapi import Response

        M.post_logout_all(M.PasswordIn(password=pw), Response())
        return "모든 기기 로그아웃", ""
    raise Bad("모르는 할 일입니다")


PAGES = {"시장": "/market", "자산": "/assets", "내 자산": "/assets", "주문": "/order", "규칙": "/rules", "기록": "/log", "팀": "/ants", "설정": "/settings", "종목": "/stock"}
PATHS = ("/market", "/assets", "/order", "/rules", "/log", "/ants", "/settings", "/stock")


def _open(a: dict) -> tuple[str, str]:
    """화면 이동은 서버가 하지 않는다. 화면에 갈 주소만 돌려준다"""
    from . import config

    if _s(a, "stock", "code", "symbol"):
        q = _s(a, "stock", "code", "symbol")
        if config.is_kr_code(q.upper()) or (views.is_us_symbol(q.upper()) and q.isascii() and q.upper() == q):
            return f"종목 열기: {q.upper()}", f"/stock/{q.upper()}"
        hit = next(iter(views.search(q)), None)
        if not hit:
            raise Bad(f"종목 '{q}' 를 찾지 못했습니다")
        return f"종목 열기: {hit['name']}", f"/stock/{hit['code']}"
    if _s(a, "team"):
        tm = _team(_s(a, "team"))
        return f"팀 열기: {tm['name']}", f"/ants/team/{tm['id']}"
    p = _s(a, "path", "page")
    path = PAGES.get(p, p)
    if not path.startswith("/") or path.startswith("//") or not any(path == x or path.startswith(x + "/") or path.startswith(x + "?") for x in PATHS):
        raise Bad(f"열 수 없는 화면입니다: {p}")
    return f"화면 이동: {p}", path


def _msg(e: Exception) -> str:
    if isinstance(e, HTTPException):
        d = e.detail
        return str(d.get("msg") if isinstance(d, dict) else d)
    if isinstance(e, ValidationError):
        return "형식이 잘못됨: " + "; ".join(f"{'.'.join(map(str, x['loc']))} {x['msg']}" for x in e.errors()[:3])
    if isinstance(e, (Bad, ValueError, KISError)):
        return str(e)
    return f"실패 ({type(e).__name__})"


async def run(a: dict, pw: str = "") -> dict:
    """할 일 하나를 실행한다 → {ok, text, nav, wrongPassword}. 활동 기록에 '비서'로 남긴다"""
    tok = activity.ACTOR.set("비서")
    name = label(a)
    try:
        text, nav = await _do(a, pw)
        out = {"ok": True, "text": text, "nav": nav}
    except Exception as e:  # noqa: BLE001 - 무엇이 실패해도 대화에 이유를 남긴다
        wrong = isinstance(e, HTTPException) and e.status_code == 403
        out = {"ok": False, "text": f"{name} 실패: {_msg(e)}", "nav": "", "wrongPassword": wrong}
    finally:
        activity.ACTOR.reset(tok)
    if a.get("type") != "open" and not out.get("wrongPassword"):
        activity.log("assistant", f"비서가 함: {out['text']}", by="비서", result="성공" if out["ok"] else "실패")
    return out

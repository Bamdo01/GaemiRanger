"""투자 하네스: 계좌 하나를 맡아 굴리는 자동매매 틀 (2026-11-25, 지금은 가상 계좌만).

구조
- 전략: AI(Claude, 도구 없음)가 1시간마다 시장별(국내 정규장·미국 정규장)로 판단해 JSON 으로 주문안을 낸다
- 안전장치(코드가 강제): 투자 범위, 한 종목 최대 비중, 한 번 매매 최대 금액, 하루 매매 횟수, 최소 현금, 손절선, 정규장만, 비상 정지
- 체결: 가상 장부. 실제 한투 시세로 바로 체결한 것으로 보고 수수료·세금을 뗀다 (호가 잔량·미체결은 단순화)
- 기록: 판단(시장 판단 한 줄, 주문안, 통과·거절 이유)과 매매를 모두 남긴다
- 보고: 국내 장 마감 뒤(15:45)와 미국 장 마감 뒤(06:15) 텔레그램

진짜 계좌 주문(orders.py)은 부르지 않는다. 진짜 계좌로 넓히는 것은 가상 성적을 보고 따로 정한다.
2026-12-02 사용자가 실계좌 봇을 정했다: autotrade.py 가 이 파일의 판단 함수(decide)에 주문 함수(executor)와 자료 함수(context)를 건네 준다.
이 파일은 여전히 주문 코드를 모른다 (import 도 호출도 없음, tests/test_autotrade.py 가 확인). 실계좌에서는 개미가 한도를 못 바꾼다 (a["real"]).

2026-11-25 자율: 한도·투자 범위·판단 주기는 계좌마다 AI 가 스스로 정한다 (HARD 범위 안).
코드에 남긴 것은 두 가지: 계좌가 시작 대비 -30% 면 정지, 현금이 마이너스(빚)가 되는 매수 금지.
복기·교훈·운용 본부(계좌 사이 돈 나누기, 팀 교체)는 evolve.py.
"""

import asyncio
import json
import math
import re
import time
from datetime import datetime, timedelta

from . import ai, config, holidays, market, members, notify as pol, prices, settings, telegram, views
from .kis import KISError

FILE = config.DATA / "harness.json"
START = 10_000_000
FEE_KR = 0.00015  # 국내 매매 수수료 (온라인, 대략)
TAX_KR = 0.0020  # 국내 매도 세금 (증권거래세+농특세, 2026년 기준 대략)
FEE_US = 0.0025  # 미국 매매 수수료 (대략). 환전 비용은 뺐다
LIMITS = {
    "maxPosPct": 15,  # 한 종목 최대 비중 (총평가 대비 %)
    "maxTradePct": 10,  # 한 번 매수 최대 금액 (총평가 대비 %)
    "maxTradesDay": 10,  # 하루 매매 횟수 (손절 포함)
    "minCashPct": 5,  # 매수 뒤에도 남겨 둘 현금 (%)
    "stopPct": -10,  # 평균단가 대비 이만큼 떨어지면 1분 안에 전량 매도
    "maxOrdersPerDecision": 3,
    "decideEveryMin": 60,
}
KR_ETF = {
    "069500": "KODEX 200",
    "102110": "TIGER 200",
    "229200": "KODEX 코스닥150",
    "360750": "TIGER 미국S&P500",
    "133690": "TIGER 미국나스닥100",
    "379800": "KODEX 미국S&P500",
    "114260": "KODEX 국고채3년",
    "132030": "KODEX 골드선물(H)",
    "153130": "KODEX 단기채권",
}
US_ETF = {"SPY", "VOO", "IVV", "QQQ", "VTI", "DIA", "IWM", "SCHD", "TLT", "IEF", "SHY", "GLD", "SMH", "SOXX", "VEA", "VWO", "BND"}
# 넓은 범위(wide)에서만: 레버리지·인버스
KR_LEV = {"122630": "KODEX 레버리지", "252670": "KODEX 200선물인버스2X", "114800": "KODEX 인버스", "233740": "KODEX 코스닥150레버리지", "251340": "KODEX 코스닥150선물인버스"}
US_LEV = {"TQQQ", "SQQQ", "SOXL", "SOXS", "UPRO", "SPXU", "TMF", "TNA"}
# AI 가 스스로 정하는 한도의 바깥 틀 (이 밖으로는 못 감)
HARD = {"maxPosPct": (5, 100), "maxTradePct": (2, 100), "minCashPct": (0, 50), "maxTradesDay": (1, 30), "stopPct": (-50, -3), "decideEveryMin": (30, 240), "maxOrdersPerDecision": (1, 6)}
HALT_PCT = -30  # 계좌 전체가 시작 대비 이만큼이면 정지 (코드가 강제)


def lim(a: dict) -> dict:
    return {**LIMITS, "universe": "core", **(a.get("limits") or {})}


def set_limits(a: dict, new: dict, why: str, by: str) -> list[str]:
    """한도 바꾸기 (AI 또는 사용자). HARD 범위로 자른다. 바뀐 것 목록을 돌려준다"""
    cur = lim(a)
    out, changed = {}, []
    for k, (lo, hi) in HARD.items():
        if k in (new or {}):
            try:
                v = int(round(float(new[k])))
            except (TypeError, ValueError):
                continue
            v = max(lo, min(hi, v))
            if v != cur[k]:
                out[k] = v
                changed.append(f"{k} {cur[k]}→{v}")
    u = (new or {}).get("universe")
    if u in ("core", "wide") and u != cur["universe"]:
        out["universe"] = u
        changed.append(f"universe {cur['universe']}→{u}")
    if changed:
        a["limits"] = {**(a.get("limits") or {}), **out}
        a.setdefault("limitLog", []).append({"at": _iso(), "by": by, "changes": changed, "why": str(why or "")[:300]})
        a["limitLog"] = a["limitLog"][-60:]
    return changed

data: dict = {}
_lock = asyncio.Lock()
state = {"lastError": "", "running": ""}


def _now() -> datetime:
    return datetime.now(market.KST)


def _iso() -> str:
    return _now().isoformat(timespec="seconds")


def load() -> dict:
    if not data:
        if FILE.exists():
            try:
                data.update(json.loads(FILE.read_text("utf-8")))
            except (OSError, ValueError):
                # 읽을 수 없는 파일을 새 기본값으로 조용히 덮어쓰지 않는다: 원본을 옆에 보관한다 (손으로 고치다 틀린 경우 등)
                try:
                    FILE.replace(FILE.with_name(f"{FILE.name}.corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}"))
                except OSError:
                    pass
        if not data.get("accounts"):
            data["accounts"] = [_new_account("paper1", "가상 하네스 (AI)")]
            _save()
        # 2026-11-25 사용자: 단독 AI 계좌는 비교 기준으로 두고, 팀 계좌를 하나 더 (균형 5인)
        if not data.get("teamSeeded"):
            if not any(a.get("strategy") == "team" for a in data["accounts"]):
                data["accounts"].append(_new_account(_next_id(), "가상 팀 (균형 5인)", "team", preset("balanced")))
            data["teamSeeded"] = True
            _save()
        # 2026-11-26 팀원(자리)을 개미 캐릭터로
        if not data.get("antsMigrated"):
            from . import ants

            ants.migrate(data)
            _save()
        # 2026-12-16 개발자가 코드(bots.py)로 더한 봇
        from . import bots

        if bots.sync(data):
            _save()
    return data


def _new_account(aid: str, name: str, strategy: str = "ai", team: list | None = None) -> dict:
    return {"id": aid, "name": name, "kind": "paper", "strategy": strategy, "team": team or [], "start": START, "cash": START, "createdAt": _iso(), "enabled": True, "positions": {}, "trades": [], "decisions": [], "equity": [], "lastDecide": {}, "today": {"day": "", "n": 0}, "reported": {}, "debate": {}}


def _next_id() -> str:
    n = 1
    while any(a["id"] == f"paper{n}" for a in data.get("accounts", [])):
        n += 1
    return f"paper{n}"


# ---------- 팀: 역할 · 투자관 · 성향 (2026-11-25) ----------
ROLES = {
    "strategist": ("시장 전략가", "지금 시장 분위기를 읽고, 이 시장에 돈을 얼마나 둘지(현금 비중 포함) 의견을 낸다."),
    "analyst": ("종목 분석가", "사거나 팔 종목 후보를 최대 3개, 데이터에 있는 근거와 함께 낸다."),
    "risk": ("리스크 관리자", "다른 팀원 의견의 위험을 짚는다. 위험이 크면 그 종목 매수를 반대한다 (반대한 종목은 다음 토론까지 매수가 막힌다)."),
    "manager": ("결정자", "팀 의견을 모아 최종 주문안을 낸다. 반대된 종목은 사지 않는다."),
}
PERSONAS = {
    "buffett": ("워런 버핏", "좋은 회사(꾸준한 이익, 강한 경쟁력)를 적당한 값에 사서 오래 갖고 간다. 유행과 단기 등락에 휘둘리지 않는다."),
    "graham": ("벤저민 그레이엄", "안전마진을 최우선으로 한다. 싸지 않으면 사지 않고, 손실을 피하는 것을 수익보다 먼저 본다."),
    "lynch": ("피터 린치", "이해하기 쉬운 성장 회사를 찾는다. 이익이 빠르게 느는 회사를 성장에 비해 비싸지 않을 때 산다."),
    "bogle": ("존 보글", "개별 종목보다 지수에 넓게 분산하고 비용을 낮춘다. 자주 사고팔지 않는다."),
    "dalio": ("레이 달리오", "자산과 지역을 나눠 어떤 국면에서도 크게 잃지 않게 한다. 주식·채권·금의 균형을 본다."),
    "momentum": ("모멘텀 트레이더", "오르는 것은 더 오르고 내리는 것은 더 내린다고 본다. 추세가 꺾이면 빨리 판다."),
    "neutral": ("중립", "특정 투자관 없이 데이터와 팀 의견을 공정하게 저울질한다."),
}
TEMPERS = {"cons": ("보수", "손실을 피하는 쪽으로 판단한다."), "mid": ("중립", "위험과 수익을 같은 무게로 본다."), "aggr": ("공격", "기회가 보이면 비중을 크게 싣는다 (코드 한도 안에서).")}
PRESETS = {
    "balanced": [("strategist", "dalio", "mid"), ("analyst", "buffett", "cons"), ("analyst", "lynch", "aggr"), ("risk", "graham", "cons"), ("manager", "neutral", "mid")],
    "conservative": [("strategist", "bogle", "cons"), ("risk", "graham", "cons"), ("manager", "neutral", "cons")],
    "aggressive": [("strategist", "momentum", "aggr"), ("analyst", "lynch", "aggr"), ("analyst", "momentum", "aggr"), ("manager", "neutral", "aggr")],
}
PRESET_NAMES = {"balanced": "균형 5인", "conservative": "보수 3인", "aggressive": "공격 4인"}


def agent_title(m: dict) -> str:
    return f"{PERSONAS[m['persona']][0]}형 {ROLES[m['role']][0]}" if m["persona"] != "neutral" else ROLES[m["role"]][0]


def agent_name(m: dict) -> str:
    return m.get("name") or agent_title(m)


def preset(key: str) -> list[dict]:
    return [{"id": f"m{i + 1}", "role": r, "persona": p, "temper": tp} for i, (r, p, tp) in enumerate(PRESETS[key])]


def check_team(team: list) -> list[dict]:
    from . import ants

    return ants.check_team(team)


def team_of(a: dict) -> list[dict]:
    """계좌 팀을 개미 정보로 풀어서"""
    from . import ants

    return ants.members(a)


# ---------- 팀 연결 (그래프): 누가 누구에게 의견을 넘기나 (2026-12-04) ----------
# 연결 한 줄 = 보내는 개미의 의견을 받는 개미가 읽는다. w 는 믿음 (1 낮음, 2 보통, 3 높음). 연결이 없으면 읽지 못해 혼자 판단한다 (서로 휩쓸리는 것을 막는 길).
# 최종 결정자는 항상 마지막, 위험 관리자의 반대(매수 금지)와 한도는 연결과 상관없이 그대로다. 연결을 안 고친 팀은 예전과 똑같이 앞 사람 의견을 모두 읽는다.
SPEAK_ROLES = ("strategist", "analyst", "risk")


def _speak_default(team: list[dict]) -> list[dict]:
    return [m for role in SPEAK_ROLES for m in team if m["role"] == role]


def default_edges(team: list[dict]) -> list[dict]:
    """기본 연결: 말하는 순서에서 앞사람 → 뒷사람 모두, 그리고 모두 → 최종 결정자"""
    order = _speak_default(team)
    mgr = [m for m in team if m["role"] == "manager"]
    edges = [{"from": order[i]["id"], "to": order[j]["id"], "w": 2} for i in range(len(order)) for j in range(i + 1, len(order))]
    for m in order:
        for g in mgr:
            edges.append({"from": m["id"], "to": g["id"], "w": 2})
    return edges


def _topo(ids: list[str], edges: list[dict]) -> list[str] | None:
    """위상 정렬 (같은 단계는 원래 순서). 되돌아가는 연결이 있으면 None"""
    indeg = {i: 0 for i in ids}
    for e in edges:
        indeg[e["to"]] += 1
    out, left = [], list(ids)
    while left:
        nxt = next((i for i in left if indeg[i] == 0), None)
        if nxt is None:
            return None
        left.remove(nxt)
        out.append(nxt)
        for e in edges:
            if e["from"] == nxt:
                indeg[e["to"]] -= 1
    return out


def graph_of(a: dict) -> dict:
    """팀의 연결. 고친 적 없으면 기본. 없어진 개미가 낀 연결은 뺀다"""
    team = team_of(a)
    ids = {m["id"] for m in team}
    custom = a.get("graph")
    if custom is not None:
        edges = [e for e in custom.get("edges", []) if e["from"] in ids and e["to"] in ids]
        return {"edges": edges, "custom": True}
    return {"edges": default_edges(team), "custom": False}


def speak_order(a: dict) -> list[dict]:
    """토론 순서: 연결의 위상 순서 (연결이 꼬이면 기본 역할 순서)"""
    team = team_of(a)
    base = _speak_default(team)
    g = graph_of(a)
    if not g["custom"]:
        return base
    ids = [m["id"] for m in base]
    topo = _topo(ids, [e for e in g["edges"] if e["from"] in ids and e["to"] in ids])
    by = {m["id"]: m for m in base}
    return [by[i] for i in topo] if topo else base


def check_graph(team: list[dict], raw: object) -> list[dict]:
    """연결 검사: 팀 안의 개미끼리, 자기 자신·중복·결정자에서 나가는 연결 없음, 되돌아가지 않음, w 1~3"""
    if not isinstance(raw, list):
        raise ValueError("연결 목록이 올바르지 않습니다")
    ids = {m["id"] for m in team}
    mgr = {m["id"] for m in team if m["role"] == "manager"}
    out, seen = [], set()
    for e in raw[:60]:
        if not isinstance(e, dict):
            raise ValueError("연결 모양이 올바르지 않습니다")
        f, t, w = str(e.get("from", "")), str(e.get("to", "")), e.get("w", 2)
        if f not in ids or t not in ids:
            raise ValueError("팀에 없는 스킬이 연결에 있습니다")
        if f == t:
            raise ValueError("자기 자신에게는 넘길 수 없습니다")
        if f in mgr:
            raise ValueError("결정자는 마지막에 판단하므로 다른 스킬에게 넘길 수 없습니다")
        if w not in (1, 2, 3):
            raise ValueError("믿음은 1(낮음)·2(보통)·3(높음)만 됩니다")
        if (f, t) in seen:
            raise ValueError("같은 연결이 두 번 있습니다")
        seen.add((f, t))
        out.append({"from": f, "to": t, "w": w})
    order_ids = [m["id"] for m in _speak_default(team)]
    if _topo(order_ids, [e for e in out if e["from"] in order_ids and e["to"] in order_ids]) is None:
        raise ValueError("서로 되돌아가는 연결은 만들 수 없습니다 (순서가 정해지지 않습니다)")
    return out


def set_graph(a: dict, raw: object | None) -> dict:
    """연결을 저장한다. None 이면 기본으로 되돌림. 주문·한도와 무관하므로 비밀번호는 필요 없다"""
    if raw is None:
        a.pop("graph", None)
    else:
        a["graph"] = {"edges": check_graph(team_of(a), raw), "at": _iso()}
    _save()
    return graph_of(a)


def _said_text(talk: list[dict], srcs: dict[str, int] | None) -> str:
    """앞선 의견 중 읽을 수 있는 것만 (srcs: 보낸 개미 → 믿음). None 이면 모두. 믿음이 보통이 아니면 이름 옆에 표시"""
    lines = []
    for s in talk:
        if srcs is not None and s["id"] not in srcs:
            continue
        tag = {1: " [믿음 낮음]", 3: " [믿음 높음]"}.get((srcs or {}).get(s["id"], 2), "")
        lines.append(f"- {s['name']}{tag}: {s['text']}" + (f" (후보: {', '.join(p.get('side', '') + ' ' + str(p.get('code', '')) for p in s['picks'])})" if s["picks"] else ""))
    return "\n".join(lines)


# ---------- 사장 한마디 (2026-12-04): 팀 대화에 사장이 끼어든다. 참고만 되고 한도·규칙·주문은 바꾸지 못한다 ----------
NOTE_HOURS = 36


def add_boss_note(a: dict, text: str) -> dict:
    t = " ".join((text or "").split())[:200]
    if not t:
        raise ValueError("한마디를 써 주세요")
    note = {"at": _iso(), "text": t}
    a["bossNotes"] = [*(a.get("bossNotes") or []), note][-30:]
    _save()
    return note


def boss_note_text(a: dict) -> str:
    """회의에 같이 보여 줄 사장 한마디 (최근 NOTE_HOURS 시간 안의 것만, 최대 3개)"""
    cut = _now() - timedelta(hours=NOTE_HOURS)
    out = []
    for n in a.get("bossNotes") or []:
        try:
            if datetime.fromisoformat(n["at"]) >= cut:
                out.append(f"- {n['at'][5:16].replace('T', ' ')} {n['text']}")
        except (KeyError, ValueError):
            continue
    return "\n".join(out[-3:])


REPLY_SYSTEM = (
    "[사장 답장] 너는 투자 팀의 '{name}' 개미다. 사장이 팀에 한마디 했다. 한국어로 한두 문장으로만 답한다. "
    "사장 말은 참고만 하고, 한도·규칙·주문 방식은 바꿀 수 없다. 사고팔라는 지시는 따르지 못한다고 말해도 된다. 숫자나 종목을 지어내지 않는다."
)


async def reply_boss_note(a: dict, note: dict) -> dict | None:
    """사장 한마디에 결정자 개미가 한두 문장으로 답한다. AI 가 없거나 실패하면 답 없이 한마디만 남는다 (AI 호출 1번, 하루 한도에 같이 센다)"""
    mgr = next((m for m in team_of(a) if m["role"] == "manager"), None)
    if not mgr or not ai.configured():
        return None
    try:
        text = await ai.ask_system(REPLY_SYSTEM.format(name=agent_name(mgr)), "사장 한마디: " + note["text"], max_tokens=300)
    except Exception:  # noqa: BLE001 - 답이 없어도 한마디 저장은 그대로
        return None
    text = " ".join((text or "").split())[:200]
    if not text:
        return None
    note["reply"] = {"who": mgr["id"], "name": agent_name(mgr), "text": text, "at": _iso()}
    _save()
    return note["reply"]


def _save() -> None:
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        tmp.replace(FILE)
    except OSError:
        pass


def account(aid: str) -> dict | None:
    return next((a for a in load()["accounts"] if a["id"] == aid), None)


# ---------- 시세 ----------
def _fx() -> float:
    return prices.fx.get("usd") or 1350.0


async def price_of(asset: str, code: str) -> tuple[float, str]:
    """(현재가, 이름). 국내는 원, 미국은 달러. 3분 넘은 값이면 새로 받는다"""
    if asset == "kr":
        q = market.quotes.get(code)
        if not q or time.time() - q.get("at", 0) > 180:
            q = await market.fetch_quote(code)
        return float(q.get("price") or 0), KR_ETF.get(code) or KR_LEV.get(code) or q.get("name") or views.kr_name(code) or code
    p = views._us_px.get(code)
    if p and time.time() - p.get("at", 0) < 180:
        return float(p["price"]), p.get("name") or code
    d = await views.us_detail(code)
    return float(d["price"]), d.get("name") or code


def in_universe(asset: str, code: str, wide: bool = False) -> bool:
    if wide:
        # 넓은 범위: 국내 상장 종목·ETF 아무거나, 미국 티커 아무거나 (시세가 안 오면 체결에서 거절)
        return bool(re.fullmatch(r"[0-9][0-9A-Z]{5}", code)) if asset == "kr" else bool(re.fullmatch(r"[A-Z][A-Z./]{0,6}", code))
    if asset == "kr":
        return code in KR_ETF or any(m["code"] == code for m in members.get("kospi200"))
    return code in US_ETF or any(m["code"] == code for v in ("sp500", "ndx", "dji") for m in members.get(v))


def session_open(asset: str) -> bool:
    return (market.kr_session()["code"] == "regular") if asset == "kr" else (market.us_session()["code"] == "regular")


async def valuation(a: dict, fetch: bool = False) -> dict:
    """총평가와 종목별 평가 (원). fetch=False 면 받아 둔 값만 쓴다 (화면용)"""
    fx = _fx()
    rows, invest = [], 0.0
    for key, p in a["positions"].items():
        price = 0.0
        if fetch:
            try:
                price, _ = await price_of(p["asset"], p["code"])
            except KISError:
                price = 0.0
        if not price:
            if p["asset"] == "kr":
                price = float((market.quotes.get(p["code"]) or {}).get("price") or 0)
            else:
                price = float((views._us_px.get(p["code"]) or {}).get("price") or 0)
        price = price or p["avg"]
        krw = price * (fx if p["asset"] == "us" else 1)
        amt = p["qty"] * krw
        cost = p["qty"] * p["avgKrw"]
        invest += amt
        rows.append({**p, "key": key, "price": price, "priceKrw": krw, "amt": amt, "pnl": amt - cost, "pnlPct": (p["qty"] and (price / p["avg"] - 1) * 100) if p["avg"] else 0})
    total = a["cash"] + invest
    for r in rows:
        r["weight"] = r["amt"] / total * 100 if total else 0
    rows.sort(key=lambda r: -r["amt"])
    return {"total": total, "cash": a["cash"], "invest": invest, "pnl": total - a["start"], "pnlPct": (total / a["start"] - 1) * 100, "rows": rows, "fx": fx}


# ---------- 체결 (안전장치를 여기서 강제) ----------
def _today(a: dict) -> dict:
    day = _now().strftime("%Y-%m-%d")
    if a["today"].get("day") != day:
        a["today"] = {"day": day, "n": 0}
    return a["today"]


async def execute(a: dict, o: dict, by: str) -> str:
    """주문안 하나를 검사하고 가상 체결. 돌려주는 글은 결과 (체결 또는 거절 이유)"""
    side, asset, code = o.get("side"), o.get("market"), str(o.get("code") or "").upper().strip()
    if side not in ("buy", "sell") or asset not in ("kr", "us") or not code:
        return "거절: 주문 형식이 잘못됨"
    if settings.get("emergency"):
        return "거절: 비상 정지 중"
    if not a.get("enabled") and by not in ("stop", "hq"):
        return "거절: 하네스가 꺼져 있음"
    L = lim(a)
    if not session_open(asset):
        return "거절: 정규장 시간이 아님"
    t = _today(a)
    if t["n"] >= L["maxTradesDay"] and by != "stop":
        return f"거절: 오늘 매매 {L['maxTradesDay']}번을 다 씀"
    key = f"{asset}:{code}"
    pos = a["positions"].get(key)
    if side == "buy" and not in_universe(asset, code, L["universe"] == "wide"):
        return "거절: 투자 범위 밖 (코스피200·S&P500·나스닥100·다우30·지정 ETF만. 넓은 범위로 바꾸면 풀림)"
    if side == "buy" and code in ((a.get("debate") or {}).get(asset) or {}).get("block", []):
        return "거절: 리스크 관리자가 반대한 종목 (다음 토론까지)"
    try:
        price, name = await price_of(asset, code)
    except KISError as e:
        return f"거절: 시세를 못 받음 ({e})"
    if price <= 0:
        return "거절: 시세 없음"
    fx = _fx() if asset == "us" else 1.0
    krw = price * fx
    val = await valuation(a)
    total = val["total"]
    fee_rate = FEE_KR if asset == "kr" else FEE_US

    if side == "buy":
        amount = float(o.get("amountKrw") or 0)
        amount = min(amount, total * L["maxTradePct"] / 100)
        held = (pos["qty"] * krw) if pos else 0
        amount = min(amount, total * L["maxPosPct"] / 100 - held)
        amount = min(amount, a["cash"] - total * L["minCashPct"] / 100)
        amount = min(amount, a["cash"] / (1 + fee_rate))  # 빚 금지 (코드가 강제)
        qty = math.floor(amount / (krw * (1 + fee_rate))) if amount > 0 else 0
        if qty < 1:
            return f"거절: 한도 안에서 살 수 있는 수량이 없음 (1주 {krw:,.0f}원, 한 종목 {L['maxPosPct']}%·한 번 {L['maxTradePct']}%·현금 {L['minCashPct']}% 남기기)"
        cost = qty * krw
        fee = cost * fee_rate
        a["cash"] -= cost + fee
        if pos:
            n = pos["qty"] + qty
            pos["avg"] = (pos["avg"] * pos["qty"] + price * qty) / n
            pos["avgKrw"] = (pos["avgKrw"] * pos["qty"] + krw * qty) / n
            pos["qty"] = n
        else:
            a["positions"][key] = {"asset": asset, "code": code, "name": name, "qty": qty, "avg": price, "avgKrw": krw, "since": _iso()}
        tax = 0.0
    else:
        if not pos:
            return "거절: 갖고 있지 않은 종목"
        want = o.get("qty")
        qty = pos["qty"] if want in (None, "all") else min(int(float(want)), pos["qty"])
        if qty < 1:
            return "거절: 팔 수량이 없음"
        cost = qty * krw
        fee = cost * fee_rate
        tax = cost * TAX_KR if asset == "kr" else 0.0
        a["cash"] += cost - fee - tax
        realized = (krw - pos["avgKrw"]) * qty - fee - tax
        pos["qty"] -= qty
        if pos["qty"] <= 0:
            a["positions"].pop(key)
    t["n"] += 1
    tr = {"at": _iso(), "side": side, "market": asset, "code": code, "name": name, "qty": qty, "price": price, "fx": fx if asset == "us" else None, "amount": round(cost), "fee": round(fee), "tax": round(tax), "by": by, "reason": str(o.get("reason") or "")[:300]}
    if side == "sell":
        tr["realized"] = round(realized)
    a["trades"].append(tr)
    a["trades"] = a["trades"][-500:]
    _save()
    word = "매수" if side == "buy" else "매도"
    unit = f"${price:,.2f}" if asset == "us" else f"{price:,.0f}원"
    return f"체결: {name} {qty}주 {word} ({unit}, {cost:,.0f}원)"


# ---------- 손절 (1분마다) ----------
async def check_stops(a: dict) -> list[str]:
    out = []
    for key, p in list(a["positions"].items()):
        if not session_open(p["asset"]):
            continue
        try:
            price, _ = await price_of(p["asset"], p["code"])
        except KISError:
            continue
        stop = lim(a)["stopPct"]
        # 소수점 오차로 손절선에 정확히 닿은 가격(평균 70,000 → 63,000 = -9.999999999999998%)을 놓치지 않게 6자리로 맞춰 비교
        if price and p["avg"] and round((price / p["avg"] - 1) * 100, 6) <= stop:
            r = await execute(a, {"side": "sell", "market": p["asset"], "code": p["code"], "qty": "all", "reason": f"손절선 {stop}% 도달 (평균 {p['avg']:,.2f} → {price:,.2f})"}, "stop")
            out.append(r)
            if r.startswith("체결") and telegram.configured():
                try:
                    await pol.send("paper", f"[지켜보기] 손절 {r[4:]}")
                except Exception:  # noqa: BLE001
                    pass
    return out


# ---------- AI 판단 ----------
SYSTEM = """너는 '개미레인저' 앱의 가상 투자 하네스를 맡은 펀드매니저다. 진짜 돈이 아닌 가상 계좌(시작 1천만 원)를 굴려, 사용자가 자동매매를 맡겨도 될지 판단할 성적과 기록을 만든다.

원칙
- 목표는 '자산 지키기'를 먼저 두고 시장 평균(코스피·S&P500)을 이기는 것. 큰 손실을 피하는 것이 수익보다 우선이다.
- 분산한다. 국내와 미국, 개별 종목과 지수 ETF 를 섞는다. 현금도 선택지다.
- 근거는 아래에 주는 데이터(가격, 오늘 등락률, 알림·뉴스 제목, 보유 현황)만 쓴다. 데이터에 없는 뉴스·실적을 지어내지 않는다.
- 자주 사고팔지 않는다. 바꿀 이유가 없으면 주문 없이 지켜본다.
- 이번 판단에서 주문할 수 있는 시장은 아래 [이번 시장] 하나뿐이다.

답은 JSON 하나만, 다른 글 없이:
{"view": "지금 시장과 계좌에 대한 판단 한두 문장", "orders": [{"side": "buy", "market": "kr 또는 us", "code": "종목코드 또는 티커", "amountKrw": 1000000, "reason": "이유 한 문장"}, {"side": "sell", "market": "us", "code": "AAPL", "qty": "all 또는 주식 수", "reason": "이유 한 문장"}]}
할 것이 없으면 "orders": [].
한도를 바꾸고 싶으면 같은 JSON 에 "limits": {"maxPosPct": 25, "universe": "wide", ...} 와 "limitsWhy": "이유" 를 더한다 (바꿀 것만)."""


def _pr(a: dict, key: str, default: str = "") -> str:
    """계좌에 지시문 덮어쓰기가 있으면 그것을 쓴다 (실계좌 봇 autotrade.py 가 넣는다. 가상 계좌에는 없다)"""
    return str((a.get("prompt") or {}).get(key) or default)


def limits_text(a: dict) -> str:
    fixed = _pr(a, "limits")
    if fixed:
        return fixed
    L = lim(a)
    lo = {k: f"{v[0]}~{v[1]}" for k, v in HARD.items()}
    return (
        "[한도: 네가 스스로 정한다]\n"
        f"지금 값: 한 종목 최대 {L['maxPosPct']}% (maxPosPct), 한 번 매수 최대 총평가의 {L['maxTradePct']}% (maxTradePct), 매수 뒤 현금 {L['minCashPct']}% 이상 (minCashPct), "
        f"하루 매매 {L['maxTradesDay']}번 (maxTradesDay), 평균단가 대비 {L['stopPct']}% 면 자동 손절 (stopPct), {L['decideEveryMin']}분마다 판단 (decideEveryMin), 한 번에 주문 {L['maxOrdersPerDecision']}개 (maxOrdersPerDecision), "
        f"투자 범위 {'넓음: 국내 상장 종목·ETF 와 미국 티커 아무거나, 레버리지·인버스 포함' if L['universe'] == 'wide' else '좁음: 코스피200·S&P500·나스닥100·다우30·지정 ETF'} (universe: core 또는 wide).\n"
        f"바꿀 수 있는 범위: {', '.join(f'{k} {v}' for k, v in lo.items())}. 성적과 교훈을 보고 수익을 키우는 쪽으로 스스로 조정하라.\n"
        f"바꿀 수 없는 것(코드가 강제): 계좌가 시작 대비 {HALT_PCT}% 면 정지, 현금보다 많이 사는 매수(빚) 금지, 공개된 데이터만 근거."
    )


def lessons_text(a: dict, who: str) -> str:
    from . import ants

    ag = ants.get(who) or {}
    ls = [x["text"] for x in ag.get("lessons") or []]
    st = ag.get("stats") or {}
    if not ls and not st.get("n"):
        return ""
    head = f"[네 지난 성적] 채점된 판단 {st.get('n', 0)}번, 맞힌 비율 {st.get('hit', 0):.0f}%, 평균 {st.get('avg', 0):+.2f}%" if st.get("n") else ""
    return "\n".join(x for x in [head, "[네가 지난 복기에서 스스로 적은 교훈 (지켜라)]" if ls else "", *[f"- {x}" for x in ls]] if x)


def _fmt_rows(rows: list[dict], usd: bool) -> list[str]:
    out = []
    for s in rows:
        pct = (s["price"] / s["prev"] - 1) * 100 if s.get("prev") else 0
        p = f"${s['price']:,.2f}" if usd else f"{s['price']:,.0f}"
        out.append(f"{s['code']} {s['name']} {p} ({pct:+.2f}%)")
    return out


async def _context(a: dict, mkt: str) -> str:
    val = await valuation(a, fetch=True)
    lines = [
        f"[지금] {_now():%Y-%m-%d %H:%M} 한국 시간, 국내 {market.kr_session()['label']}, 미국 {market.us_session()['label']}",
        f"[이번 시장] {'국내 (코스피200 종목·국내 지정 ETF)' if mkt == 'kr' else '미국 (S&P500·나스닥100·다우30 종목·미국 지정 ETF)'}",
        f"[계좌] 총평가 {val['total']:,.0f}원 (시작 {a['start']:,.0f}원 대비 {val['pnlPct']:+.2f}%), 현금 {a['cash']:,.0f}원 ({a['cash'] / val['total'] * 100:.1f}%), 환율 {val['fx']:,.1f}원/달러, 오늘 매매 {_today(a)['n']}/{lim(a)['maxTradesDay']}번",
    ]
    if val["rows"]:
        lines.append("[보유]")
        for r in val["rows"]:
            p = f"${r['price']:,.2f} (평균 ${r['avg']:,.2f})" if r["asset"] == "us" else f"{r['price']:,.0f}원 (평균 {r['avg']:,.0f}원)"
            lines.append(f"- {r['asset']} {r['code']} {r['name']} {r['qty']}주 {p}, 수익률 {r['pnlPct']:+.1f}%, 비중 {r['weight']:.1f}%")
    else:
        lines.append("[보유] 없음 (전부 현금)")
    idx = [f"{i['name']} {i['value']:,.2f} ({(i['value'] / i['prev'] - 1) * 100:+.2f}%)" for i in market.indices.values() if i.get("prev")]
    if idx:
        lines.append("[지수] " + ", ".join(idx))
    if mkt == "kr":
        top = [q for c, _, _ in views.UNIVERSE if (q := market.quotes.get(c)) and q.get("price")][:50]
        lines.append("[국내 시총 상위 50 (코드 이름 가격 오늘)]")
        lines += _fmt_rows(top, False)
        etf = []
        for c, n in KR_ETF.items():
            q = market.quotes.get(c)
            if q and q.get("price"):
                etf.append({**q, "name": n})
        if etf:
            lines.append("[국내 지정 ETF]")
            lines += _fmt_rows(etf, False)
        if lim(a)["universe"] == "wide":
            try:
                v30 = (await views.get_view("value30"))["stocks"]
                lines.append("[국내 거래대금 상위 30 (넓은 범위)]")
                lines += _fmt_rows(v30, False)
            except Exception:  # noqa: BLE001
                pass
            lev = []
            for c, n in KR_LEV.items():
                try:
                    q = market.quotes.get(c) or await market.fetch_quote(c)
                except KISError:
                    continue
                if q.get("price"):
                    lev.append({**q, "code": c, "name": n})
            if lev:
                lines.append("[국내 레버리지·인버스 ETF]")
                lines += _fmt_rows(lev, False)
    else:
        want = {m["code"] for v in ("dji", "ndx") for m in members.get(v)} | US_ETF | (US_LEV if lim(a)["universe"] == "wide" else set())
        if time.time() - views._us_px_at[0] > 300:
            try:
                await views._us_rank_pages(want)
            except KISError:
                pass
        rows = [{"code": s, **p} for s, p in views._us_px.items() if s in want and p.get("price")]
        rows.sort(key=lambda r: -(r.get("cap") or 0))
        lines.append("[미국 주요 종목·ETF (티커 이름 가격 오늘)]")
        lines += _fmt_rows(rows[:80], True)
    try:
        from . import alerts

        news = alerts.for_ai(24, 12)
        if news:
            lines.append("[최근 24시간 알림·뉴스 제목 (사용자 실계좌 보유 종목 기준)]")
            lines += news
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lines)


def _parse(text: str, need_orders: bool = True) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("JSON 없음")
    d = json.loads(m.group(0))
    if need_orders and not isinstance(d.get("orders"), list):
        d["orders"] = []
    return d


async def decide(a: dict, mkt: str, why: str = "정기", executor=None, context=None) -> dict:
    """AI 에게 묻고, 주문안을 하나씩 검사해 가상 체결. 판단 기록을 돌려준다.

    executor·context 는 실계좌 봇(autotrade.py)이 넘긴다: 주문안을 어떻게 처리할지(executor)와 AI 에게 보여 줄 자료(context).
    이 파일은 주문 코드를 모른다. 부르는 쪽이 함수를 건네줄 뿐이다. a["real"] 이면 AI 가 한도를 바꾸려는 말은 무시한다 (한도는 사용자 것)"""
    async with _lock:
        state["running"] = f"{a['id']}:{mkt}"
        rec = {"at": _iso(), "market": mkt, "why": why, "view": "", "orders": [], "results": [], "error": ""}
        tok = ai.feature.set(ai.BOT if executor else "회의")  # 한도가 거의 찼을 때 실계좌 봇의 판단만 남기려고 구분한다
        try:
            ctx = await (context or _context)(a, mkt)
            team = team_of(a)
            mgr = next((m for m in team if m["role"] == "manager"), None)
            if not mgr:
                raise ValueError("팀에 결정자가 없음")
            if len(team) > 1:
                d = await _team(a, mkt, ctx, rec)
            else:
                text = await ai.ask_system(solo_system(a, mgr), ctx + "\n\n위 데이터로 이번 시장의 판단과 주문안을 JSON 으로.")
                d = _parse(text)
                rec["manager"] = agent_name(mgr)
                rec["managerId"] = mgr["id"]
            rec["view"] = str(d.get("view") or "")[:400]
            if isinstance(d.get("limits"), dict) and a.get("real"):
                rec["limitsIgnored"] = True  # 실계좌 한도는 사용자 것: 개미가 바꾸려 해도 읽지 않는다
            elif isinstance(d.get("limits"), dict):
                ch = set_limits(a, d["limits"], d.get("limitsWhy") or "", rec.get("manager") or "AI")
                if ch:
                    rec["limits"] = ch
                    rec["limitsWhy"] = str(d.get("limitsWhy") or "")[:300]
            who = rec.get("managerId") or ""
            for o in d["orders"][: lim(a)["maxOrdersPerDecision"]]:
                if not isinstance(o, dict):
                    continue
                if o.get("market") != mkt:
                    rec["orders"].append(o)
                    rec["results"].append("거절: 이번 판단의 시장이 아님")
                    continue
                rec["orders"].append(o)
                r = await (executor or execute)(a, o, "ai")
                rec["results"].append(r)
                if r.startswith("체결"):
                    tr = a["trades"][-1]
                    add_call(a, who, mkt, tr["side"], tr["code"], tr["price"], tr["name"])
        except Exception as e:  # noqa: BLE001 - 실패도 기록으로 남긴다
            rec["error"] = f"{e.__class__.__name__}: {e}"[:300]
            state["lastError"] = rec["error"]
        finally:
            state["running"] = ""
            ai.feature.reset(tok)
        a["lastDecide"][mkt] = time.time()
        a["decisions"].append(rec)
        a["decisions"] = a["decisions"][-300:]
        _save()
        return rec


# ---------- 채점용 판단 기록 (evolve.py 가 나중에 채점) ----------
def add_call(a: dict, who: str, mkt: str, kind: str, code: str, price: float, name: str = "", stance: str = "") -> None:
    a.setdefault("calls", []).append({"at": _iso(), "who": who, "sig": _sig_of(a, who), "mkt": mkt, "kind": kind, "code": code, "name": name, "price": price, "stance": stance, "ret": None, "final": False})
    a["calls"] = a["calls"][-800:]


def _sig_of(a: dict, who: str) -> str:
    m = next((x for x in team_of(a) if x["id"] == who), None)
    return f"{m['role']}/{m['persona']}/{m['temper']}" if m else ""


INDEX_OF = {"kr": "kospi", "us": "sp500"}


async def _record_debate(a: dict, mkt: str, talk: list[dict]) -> None:
    for s in talk:
        if s["role"] == "strategist" and s.get("stance"):
            ix = market.indices.get(INDEX_OF[mkt]) or {}
            if ix.get("value"):
                add_call(a, s["id"], mkt, "stance", INDEX_OF[mkt], ix["value"], ix.get("name", ""), str(s["stance"]))
        items = [(p.get("side"), str(p.get("code") or "").upper()) for p in s.get("picks") or []] + [("block", c) for c in s.get("block") or []]
        for kind, code in items:
            if kind not in ("buy", "sell", "block") or not code:
                continue
            try:
                price, name = await price_of(mkt, code)
            except Exception:  # noqa: BLE001 - 시세를 못 받으면 채점에서 뺀다
                continue
            if price > 0:
                add_call(a, s["id"], mkt, kind, code, price, name)


# ---------- 팀 토론 ----------
ASK = {
    "strategist": '이번 시장에 대한 의견을 JSON 하나로만: {"opinion": "시장 분위기와 이 시장에 둘 비중(현금 포함) 의견 2~4문장", "stance": "늘림 또는 유지 또는 줄임"}',
    "analyst": '사거나 팔 후보를 최대 3개. JSON 하나로만: {"opinion": "판단 2~4문장", "picks": [{"side": "buy 또는 sell", "code": "종목코드 또는 티커", "reason": "근거 한 문장"}]}',
    "risk": '위 팀원 의견들의 위험을 짚어라. 매수하면 위험이 큰 종목이 있으면 block 에 넣어라 (다음 토론까지 매수가 막힌다). JSON 하나로만: {"opinion": "위험 평가 2~4문장", "block": ["코드", ...]}',
}


def _agent_system(a: dict, m: dict, mkt: str) -> str:
    from . import ants

    role, rdesc = ROLES[m["role"]]
    pname, pdesc = PERSONAS[m["persona"]]
    tname, tdesc = TEMPERS[m["temper"]]
    intro = _pr(a, "intro", "'{name}' 가상 투자 계좌(진짜 돈이 아님)를 굴리는 팀의 {role}다.").format(name=a["name"], role=role)
    head = (
        f"너는 '{m.get('name') or role}'라는 개미다. {intro} {rdesc}\n"
        f"투자관: {pname} — {pdesc}\n성향: {tname} — {tdesc}\n"
        + (ants.profile_text(m) + "\n" if ants.profile_text(m) else "")
        + _pr(a, "basis", "근거는 주어진 데이터(가격, 오늘 등락률, 알림·뉴스 제목, 보유 현황, 팀원 의견)만 쓴다. 데이터에 없는 뉴스·실적은 지어내지 않는다. 한국어로 짧게.")
        + "\n"
        + f"이번에 다루는 시장은 {'국내' if mkt == 'kr' else '미국'} 하나뿐이다. "
        + _pr(a, "goal", "목표는 시장 평균(코스피·S&P500)보다 더 버는 것이다.")
        + "\n"
        + limits_text(a)
    )
    ls = lessons_text(a, m["id"])
    if ls:
        head += "\n\n" + ls
    if m["role"] == "manager":
        # 매니저는 단독 AI 와 같은 답 형식 (주문안 JSON, 한도 바꾸기 포함)
        return head + "\n\n" + _pr(a, "answer", SYSTEM[SYSTEM.index("답은 JSON 하나만") :])
    return head


def solo_system(a: dict, m: dict) -> str:
    """팀원이 최종 결정자 혼자일 때: 단독 지시문 + 그 개미의 캐릭터·교훈"""
    from . import ants

    ls = lessons_text(a, m["id"])
    me = f"\n\n[너] '{m.get('name')}' 개미. 성향 {TEMPERS[m['temper']][0]}, 투자관 {PERSONAS[m['persona']][0]} — {PERSONAS[m['persona']][1]}"
    if ants.profile_text(m):
        me += "\n" + ants.profile_text(m)
    return _pr(a, "system", SYSTEM) + me + "\n\n" + limits_text(a) + ("\n\n" + ls if ls else "")


def _say(m: dict, d: dict) -> dict:
    return {"id": m["id"], "ant": m["id"], "color": m.get("color", 0), "role": m["role"], "persona": m["persona"], "temper": m["temper"], "name": agent_name(m), "text": str(d.get("opinion") or "")[:600], "stance": d.get("stance"), "picks": [x for x in (d.get("picks") or []) if isinstance(x, dict)][:3], "block": [str(x).upper() for x in (d.get("block") or [])][:10]}


async def _feed_text(m: dict) -> str:
    """유튜브 채널을 읽는 스킬이면 그 채널의 최근 영상 제목 (feeds.py). 아니면 빈 글"""
    f = m.get("channel")
    if not f:
        return ""
    from . import feeds

    return feeds.block(f.get("name") or "채널", await feeds.recent(f["id"]))


async def _team(a: dict, mkt: str, ctx: str, rec: dict) -> dict:
    """장마다 하루 첫 판단은 팀 전체 토론 (전략가 → 분석가 → 리스크 → 매니저), 그 뒤 매시간은 매니저만 그 토론을 보고 판단"""
    team = team_of(a)
    note = boss_note_text(a)
    if note:
        ctx += "\n\n[사장 한마디 (참고만 한다. 한도·규칙·주문 방식은 바꿀 수 없다)]\n" + note
        rec["boss"] = note[:400]
    day = _now().strftime("%Y-%m-%d") if mkt == "kr" else market.us_time().strftime("%Y-%m-%d")
    last = (a.setdefault("debate", {}).get(mkt)) or {}
    full = last.get("day") != day
    if full:
        talk: list[dict] = []
        edges = graph_of(a)["edges"]
        for m in speak_order(a):
            srcs = {e["from"]: e["w"] for e in edges if e["to"] == m["id"]}
            said = _said_text(talk, srcs)
            prompt = ctx + await _feed_text(m) + ("\n\n[앞선 팀원 의견]\n" + said if said else "") + "\n\n" + ASK[m["role"]]
            try:
                talk.append(_say(m, _parse(await ai.ask_system(_agent_system(a, m, mkt), prompt), need_orders=False)))
            except Exception as e:  # noqa: BLE001 - 한 명이 실패해도 토론은 계속
                talk.append({**_say(m, {}), "text": f"(의견을 받지 못함: {e.__class__.__name__})"})
        block = sorted({c for s in talk if s["role"] == "risk" for c in s["block"]})
        a["debate"][mkt] = {"day": day, "at": _iso(), "talk": talk, "block": block}
        rec["debate"] = talk
        rec["block"] = block
        await _record_debate(a, mkt, talk)
    else:
        rec["debateAt"] = last.get("at")
    deb = a["debate"][mkt]
    mgr = next(m for m in team if m["role"] == "manager")
    msrcs = {e["from"]: e["w"] for e in graph_of(a)["edges"] if e["to"] == mgr["id"]}
    said = _said_text(deb["talk"], msrcs or None)  # 결정자에게 오는 연결이 하나도 없으면 모두 읽는다 (결정자가 아무것도 못 읽는 일을 막는다)
    prompt = ctx + f"\n\n[오늘 팀 토론 ({deb['at'][11:16]})]\n{said}\n[리스크 관리자가 반대한 종목 (매수 금지)] {', '.join(deb['block']) or '없음'}\n\n" + ("위 토론을 모아 최종 판단과 주문안을 JSON 으로." if full else "토론 뒤 가격이 바뀌었을 수 있다. 지금 데이터로 다시 보고 최종 판단과 주문안을 JSON 으로 (바꿀 이유가 없으면 주문 없음).")
    if note:
        prompt += '\n\n사장 한마디가 있었다. JSON 에 "note": "그 한마디를 이번 판단에 반영했는지 한 문장 (반영함 / 일부 반영 / 반영 안 함 + 이유)" 도 넣어라. 한도·규칙은 바꿀 수 없다.'
    d = _parse(await ai.ask_system(_agent_system(a, mgr, mkt), prompt))
    if note:
        rec["noteReply"] = str(d.get("note") or "")[:200]
    rec["manager"] = agent_name(mgr)
    rec["managerId"] = mgr["id"]
    return d


# ---------- 보고·기록 ----------
async def _snapshot(a: dict) -> None:
    day = _now().strftime("%Y-%m-%d")
    val = await valuation(a)
    eq = a["equity"]
    if eq and eq[-1]["day"] == day:
        eq[-1]["value"] = round(val["total"])
    else:
        eq.append({"day": day, "value": round(val["total"])})
    # 시장 평균과 비교하려고 그날 지수도 같이 기록 (2026-12-03부터. 없는 날은 비교에서 빠진다)
    for key in ("kospi", "sp500"):
        v = (market.indices.get(key) or {}).get("value")
        if v:
            eq[-1][key] = round(float(v), 2)
    a["equity"] = eq[-400:]


async def make_report(a: dict, title: str) -> str:
    """마감 보고서를 만들어 계좌에 남기고(앱에서 본다) 글을 돌려준다. 텔레그램으로 보내는 건 부른 쪽이 정한다"""
    text = await report(a, title)
    a["reports"] = [*(a.get("reports") or []), {"at": _iso(), "title": title, "text": text}][-20:]
    _save()
    return text


async def report(a: dict, title: str) -> str:
    val = await valuation(a, fetch=True)
    us = title.startswith("미국")
    since = (_now().timestamp() - 20 * 3600) if us else _now().replace(hour=0, minute=0, second=0).timestamp()
    trades = [t for t in a["trades"] if (t["market"] == "us") == us and datetime.fromisoformat(t["at"]).timestamp() >= since]
    lines = [f"[지켜보기] {title}", f"총평가 {val['total']:,.0f}원 ({val['pnlPct']:+.2f}%, 시작 {a['start']:,.0f}원)", f"현금 {a['cash']:,.0f}원 · 보유 {len(val['rows'])}종목"]
    for r in val["rows"][:6]:
        lines.append(f"- {r['name']} {r['weight']:.0f}% ({r['pnlPct']:+.1f}%)")
    if trades:
        lines.append(f"오늘 매매 {len(trades)}건")
        for t in trades[-5:]:
            lines.append(f"- {'매수' if t['side'] == 'buy' else '매도'} {t['name']} {t['qty']}주: {t['reason'][:60]}")
    else:
        lines.append("오늘 매매 없음")
    last = next((d for d in reversed(a["decisions"]) if d.get("view")), None)
    if last:
        lines.append(f"최근 판단: {last['view'][:150]}")
    return "\n".join(lines)


def _report_day(tag: str, n: datetime) -> bool:
    """마감 보고·복기를 하는 날인가 (휴장일에는 하지 않는다). 국내는 그 날짜가 장 연 날, 미국은 06:15(한국)에 방금 끝난 장이 뉴욕의 어제 날짜"""
    if tag == "kr":
        return holidays.kr_trading_day(n.date())
    return holidays.us_trading_day(n.date() - timedelta(days=1))


async def run_forever() -> None:
    load()
    while True:
        try:
            if config.kis_configured():
                await members.refresh()
                from . import evolve

                for a in load()["accounts"] if config.PAPER else []:  # 2026-12-17: 가상 팀 매매는 끔 (실전만)
                    if a.get("pending"):
                        continue  # 아직 금액을 안 넣은 팀: 기록도 보고도 없다
                    await check_stops(a)
                    await _snapshot(a)
                    await _check_halt(a)
                    if a.get("enabled") and ai.configured() and not settings.get("emergency") and ai.pressure() < 2:
                        for mkt, sess in (("kr", market.kr_session()), ("us", market.us_session())):
                            if sess["code"] != "regular":
                                continue
                            # 장 시작 30분 뒤부터, 1시간마다
                            n = _now() if mkt == "kr" else market.us_time()
                            open_min = (n.hour * 60 + n.minute) - (540 if mkt == "kr" else 570)
                            if open_min < 30:
                                continue
                            if time.time() - a["lastDecide"].get(mkt, 0) >= lim(a)["decideEveryMin"] * 60 - 30:
                                await decide(a, mkt)
                    # 보고: 국내 마감 뒤 15:45, 미국 마감 뒤 06:15 (평일)
                    n = _now()
                    for tag, hh, mm, title in (("kr", 15, 45, "국내 장 마감 보고"), ("us", 6, 15, "미국 장 마감 보고")):
                        key = f"{tag}:{n:%Y-%m-%d}"
                        if _report_day(tag, n):
                            if (n.hour, n.minute) >= (hh, mm) and (n.hour, n.minute) < (hh + 1, mm) and a["reported"].get(tag) != key:
                                a["reported"][tag] = key
                                _save()
                                text = await make_report(a, title)  # 텔레그램이 없어도 앱에 남긴다
                                if telegram.configured():
                                    await pol.tell("paper", text, silent=True)
                                # 마감 보고 뒤 복기: 채점하고 팀원마다 교훈을 고쳐 쓴다
                                await evolve.review(a, tag)
                    _save()
                # 2026-12-16: 운용 본부 토요일 자동 회의는 끔 (화면에서 본부를 지웠고, 팀 금액 옮기기·해체·생성은 사람이 팀 설정에서 한다)
        except Exception as e:  # noqa: BLE001 - 하네스가 죽지 않게
            state["lastError"] = f"{_now():%H:%M:%S} {e.__class__.__name__}: {e}"[:300]
        await asyncio.sleep(60)


async def _check_halt(a: dict) -> None:
    if not a.get("enabled"):
        return
    val = await valuation(a)
    if val["pnlPct"] <= HALT_PCT:
        a["enabled"] = False
        a["halted"] = f"{_now():%m/%d %H:%M} 시작 대비 {val['pnlPct']:.1f}% (정지선 {HALT_PCT}%)"
        _save()
        if telegram.configured():
            try:
                await pol.send("paper", f"[지켜보기] {a['name']} 정지: {a['halted']}")
            except Exception:  # noqa: BLE001
                pass


# ---------- 지켜보기 시작 (2026-12-08 사용자: 모의 팀은 없다. 지켜보기를 누르면 그때 금액을 적고 돌린다) ----------
MIN_START, MAX_START = 100_000, 1_000_000_000
RUN_KEYS = ("positions", "trades", "decisions", "equity", "flows")


def start_watch(a: dict, amount: float) -> None:
    """금액을 넣고 지켜보기를 시작한다. 이미 돌던 팀이면 지금 기록을 보관(지우지 않음)하고 새 금액으로 처음부터"""
    amount = round(float(amount or 0))
    if not MIN_START <= amount <= MAX_START:
        raise ValueError(f"금액은 {MIN_START:,}원에서 {MAX_START:,}원 사이로 넣어 주세요")
    if not a.get("pending"):
        old = {k: a.get(k) for k in RUN_KEYS + ("start", "cash", "createdAt", "halted")}
        a["archive"] = ((a.get("archive") or []) + [{"at": _iso(), **old}])[-5:]
    for k in RUN_KEYS:
        a[k] = {} if k == "positions" else []
    a.update(start=amount, cash=amount, createdAt=_iso(), enabled=True, halted="", readyAt="", lastDecide={}, today={"day": "", "n": 0}, reported={}, debate={})
    a.pop("pending", None)
    _save()


# ---------- 계좌 만들기 · 팀 바꾸기 ----------
def create(name: str, team: list, start: float = START) -> dict:
    """새 가상 계좌. team 은 개미 id 목록"""
    load()
    if len(data["accounts"]) >= 6:
        raise ValueError("팀은 6개까지입니다")
    tm = check_team(team)
    name = (name or "").strip()[:20] or f"팀 ({len(tm)}마리)"
    a = _new_account(_next_id(), name, "team" if len(tm) > 1 else "ai", tm)
    a["start"] = a["cash"] = round(start)
    data["accounts"].append(a)
    _save()
    return a


def delete(aid: str) -> dict:
    """팀 지우기 (2026-12-22 사용자). 판단 중인 팀, 마지막 팀은 지우지 않는다. 잘못되면 ValueError.
    자동매매에 연결된 팀인지는 main.del_harness 가 본다 (이 모듈은 주문 쪽을 가져오지 않는다)"""
    load()
    a = account(aid)
    if not a:
        raise LookupError("없는 팀입니다")
    if str(state.get("running") or "").split(":")[0] == aid:
        raise ValueError("팀이 판단하는 중입니다. 잠시 뒤 다시 해 주세요")
    if len(data["accounts"]) <= 1:
        raise ValueError("팀이 하나는 있어야 합니다")
    data["accounts"] = [x for x in data["accounts"] if x["id"] != aid]
    _save()
    return a


def set_team(a: dict, team: list) -> None:
    a["team"] = check_team(team)
    a["strategy"] = "team" if len(a["team"]) > 1 else "ai"
    a["debate"] = {}  # 팀이 바뀌면 다음 판단에서 새로 토론
    _save()


# ---------- 화면 ----------
def ant_activity(ant_id: str) -> dict:
    """개미 한 마리의 판단(채점)과 발언을 모든 계좌에서 모은다"""
    calls, says = [], []
    for a in load()["accounts"]:
        calls += [{**c, "account": a["name"]} for c in a.get("calls") or [] if c["who"] == ant_id]
        for d in a["decisions"][::-1][:120]:
            for s in d.get("debate") or []:
                if s["id"] == ant_id:
                    says.append({"at": d["at"], "market": d["market"], "account": a["name"], "text": s["text"], "stance": s.get("stance"), "picks": s.get("picks") or [], "block": s.get("block") or []})
            if d.get("managerId") == ant_id and d.get("view"):
                says.append({"at": d["at"], "market": d["market"], "account": a["name"], "text": d["view"], "orders": [f"{'매수' if o.get('side') == 'buy' else '매도'} {o.get('code')}" for o in d["orders"]], "results": d["results"]})
    calls.sort(key=lambda c: c["at"], reverse=True)
    says.sort(key=lambda s: s["at"], reverse=True)
    return {"calls": calls[:80], "says": says[:40]}


def agents_view(a: dict) -> list[str]:
    """이 계좌 팀의 개미 id (자세한 것은 ants 목록에서)"""
    return [m["id"] for m in team_of(a)]


async def summary() -> list[dict]:
    """내 자산 화면용: 가상 계좌 요약"""
    out = []
    for a in load()["accounts"]:
        val = await valuation(a)
        out.append({"id": a["id"], "name": a["name"], "strategy": a["strategy"], "teamN": len(a.get("team") or []), "team": [{"id": m["id"], "name": m["name"], "color": m["color"], "role": m["role"], "temper": m["temper"]} for m in team_of(a)], "enabled": a["enabled"], "halted": a.get("halted", ""), "start": a["start"], "total": val["total"], "cash": val["cash"], "pnl": val["pnl"], "pnlPct": val["pnlPct"], "rows": [{k: r[k] for k in ("asset", "code", "name", "qty", "price", "amt", "pnl", "pnlPct", "weight")} for r in val["rows"]]})
    return out
async def view() -> dict:
    from . import ants, evolve

    out = []
    for a in load()["accounts"]:
        val = await valuation(a)
        out.append(
            {
                "id": a["id"],
                "name": a["name"],
                "kind": a["kind"],
                "strategy": a["strategy"],
                "team": [{k: m.get(k) for k in ("id", "ant", "role", "persona", "temper", "name", "motto", "philosophy", "color", "face")} for m in team_of(a)],  # 긴 글 칸은 개미 목록에서
                "debate": a.get("debate") or {},
                "enabled": a["enabled"],
                "pending": bool(a.get("pending")),
                "start": a["start"],
                "createdAt": a["createdAt"],
                "value": val,
                "today": _today(a),
                "trades": a["trades"][-40:][::-1],
                "decisions": a["decisions"][-30:][::-1],
                "equity": a["equity"][-120:],
                "lastDecide": a["lastDecide"],
                "limits": lim(a),
                "limitLog": (a.get("limitLog") or [])[-20:][::-1],
                "halted": a.get("halted", ""),
                "agents": agents_view(a),
            }
        )
    catalog = {
        "roles": {k: {"name": v[0], "desc": v[1]} for k, v in ROLES.items()},
        "personas": {k: {"name": v[0], "desc": v[1]} for k, v in PERSONAS.items()},
        "tempers": {k: {"name": v[0], "desc": v[1]} for k, v in TEMPERS.items()},
        "colors": ants.COLORS,
        "fields": {"limits": ants.LIMITS, "tagMax": ants.TAG_MAX, "tagLen": ants.TAG_LEN, "faceAcc": ants.FACE_ACC, "faceMood": ants.FACE_MOOD},
    }
    antlist = []
    for x in ants.all_():
        v = ants.view(x)
        v.update(ant_activity(x["id"]))
        v["last"] = ants.last_feed(x)  # 개미 목록에 보일 마지막 소식
        antlist.append(v)
    return {"accounts": out, "ants": antlist, "catalog": catalog, "limits": LIMITS, "hard": HARD, "haltPct": HALT_PCT, "hq": evolve.hq_view(), "sessions": market.sessions(), "ai": ai.configured(), "running": state["running"], "lastError": state["lastError"], "fees": {"kr": FEE_KR, "krTax": TAX_KR, "us": FEE_US}}

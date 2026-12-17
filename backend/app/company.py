"""회사 (2026-12-03 사용자: 사원은 개미, 개미를 모아 팀을 만들고, 팀은 가상 돈으로 검증하다가 쓸만하면 실전에).

- 사원 = 개미(ants.py), 팀 = 개미 모임 + 가상 계좌(harness.py 의 계좌), 부서 = 팀이 있는 단계: 모의 부서(가상 돈) / 실전 부서(진짜 돈, 실계좌 봇)
- 이 파일은 읽어서 모아 보여 주는 일을 한다: 조직도, 팀 검증 성적과 점검표, 회의록(개미들의 대화), 규칙 모음.
- 주문 코드를 모른다 (broker·orders 를 부르지 않는다). 실전 부서로 보내는 promote 만 autotrade.set_team 을 부른다 (봇의 팀 지정일 뿐 주문이 아니다).
- 점검표는 참고다. 실전에 넣을지는 사용자가 정한다 (못 채운 것을 보여 주고 한 번 더 묻는다).
"""

import asyncio
import time
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import HTTPException

from . import activity, ai, ants, autotrade, autotrade_us, config, evolve, harness, market, notify as pol, rules, settings, telegram

# ---------- 검증 점검표 ----------
# (키, 이름, 기준). 숫자는 화면에도 그대로 보인다. 4주 · 청산 10건은 "운이 아니라고 말하기 시작할 최소한"의 표본이라는 뜻이다
CRITERIA = [
    ("days", "충분히 오래 지켜봤다", 28),  # 일
    ("sells", "청산한 매매가 충분하다", 10),  # 건
    ("ret", "수수료·세금을 떼고도 번다", 0.0),  # %
    ("vs", "시장 평균보다 낫다", 0.0),  # %p
    ("mdd", "고점에서 크게 안 빠졌다", -10.0),  # %
    ("worst", "하루 최악이 너무 나쁘지 않다", -3.0),  # %
    ("clean", "정지되거나 판단이 자주 실패한 적이 없다", 0.10),  # 오류 비율
]
MIN_DECISIONS = 10  # 판단이 이만큼은 있어야 오류 비율을 따진다


def _now() -> datetime:
    return datetime.now(market.KST)


# ---------- 성적 곡선 ----------
def _flows_by_day(a: dict) -> dict[str, float]:
    """본부가 계좌 사이로 옮긴 돈 (들어온 것 +, 나간 것 -). 성적에서 빼야 옮긴 돈이 수익률을 흔들지 않는다"""
    out: dict[str, float] = defaultdict(float)
    for f in a.get("flows") or []:
        d = str(f.get("at", ""))[:10]
        if f.get("to") == a["id"]:
            out[d] += float(f.get("amount") or 0)
        if f.get("from") == a["id"]:
            out[d] -= float(f.get("amount") or 0)
    return out


def curve(a: dict) -> list[dict]:
    """하루 단위 성적 곡선. idx 는 첫 기록일을 100 으로 한 값 (옮긴 돈을 뺀 시간가중 수익률). kospi·sp500 은 그날 지수 값(있을 때만)"""
    eq = sorted(a.get("equity") or [], key=lambda e: e["day"])
    fl = _flows_by_day(a)
    out: list[dict] = []
    idx, prev = 100.0, None
    for e in eq:
        v = float(e["value"])
        if prev and prev > 0:
            idx *= (v - fl.get(e["day"], 0.0)) / prev
        out.append({"day": e["day"], "idx": round(idx, 3), "value": round(v), "kospi": e.get("kospi"), "sp500": e.get("sp500")})
        prev = v
    return out


def _mdd(pts: list[dict]) -> float:
    peak, dd = 0.0, 0.0
    for p in pts:
        peak = max(peak, p["idx"])
        if peak:
            dd = min(dd, (p["idx"] / peak - 1) * 100)
    return round(dd, 2)


def _daily(pts: list[dict]) -> list[float]:
    return [(b["idx"] / a["idx"] - 1) * 100 for a, b in zip(pts, pts[1:]) if a["idx"]]


def _bench(pts: list[dict]) -> tuple[float | None, float | None, int]:
    """지수 값이 처음 기록된 날부터 지금까지: (팀 수익률, 코스피·S&P500 평균 등락률, 일수). 지수 기록이 2일 미만이면 None"""
    rows = [p for p in pts if p.get("kospi") and p.get("sp500")]
    if len(rows) < 2:
        return None, None, 0
    first, last = rows[0], rows[-1]
    bench = ((last["kospi"] / first["kospi"] - 1) + (last["sp500"] / first["sp500"] - 1)) / 2 * 100
    team = (last["idx"] / first["idx"] - 1) * 100 if first["idx"] else 0.0
    return round(team, 2), round(bench, 2), len(rows)


def metrics(a: dict, val: dict | None = None) -> dict:
    """팀(가상 계좌) 하나의 검증 성적. val 은 harness.valuation 결과 (있으면 지금 평가를 같이 담는다)"""
    pts = curve(a)
    daily = _daily(pts)
    trades = a.get("trades") or []
    sells = [t for t in trades if t.get("side") == "sell" and t.get("realized") is not None]
    wins = [t for t in sells if t["realized"] > 0]
    decs = a.get("decisions") or []
    errs = [d for d in decs if d.get("error")]
    team_w, bench, bdays = _bench(pts)
    try:
        created = datetime.fromisoformat(a["createdAt"])
        days = max(1, (_now().date() - created.date()).days + 1)
    except (KeyError, ValueError):
        days = len(pts)
    hits = []
    for m in harness.team_of(a):
        st = (ants.get(m["id"]) or {}).get("stats") or {}
        if (st.get("n") or 0) >= 5:
            hits.append(st["hit"])
    return {
        "days": days, "points": len(pts),
        "ret": round(pts[-1]["idx"] - 100, 2) if len(pts) >= 2 else None,
        "mdd": _mdd(pts) if len(pts) >= 2 else None,
        "worst": round(min(daily), 2) if daily else None, "best": round(max(daily), 2) if daily else None,
        "sells": len(sells), "wins": len(wins), "winRate": round(len(wins) / len(sells) * 100, 1) if sells else None,
        "trades": len(trades), "fees": round(sum((t.get("fee") or 0) + (t.get("tax") or 0) for t in trades)),
        "decisions": len(decs), "errors": len(errs), "errRate": round(len(errs) / len(decs), 3) if decs else None,
        "halted": bool(a.get("halted")),
        "bench": bench, "benchTeam": team_w, "vs": round(team_w - bench, 2) if bench is not None and team_w is not None else None, "benchDays": bdays,
        "hit": round(sum(hits) / len(hits), 1) if hits else None,
        "total": round(val["total"]) if val else None, "start": round(a["start"]), "pnl": round(val["pnl"]) if val else None, "pnlPct": round(val["pnlPct"], 2) if val else None,
    }


def checklist(m: dict) -> list[dict]:
    """실전 투입 점검표. state: ok 채움 / no 못 채움 / wait 기록이 아직 모자라 모름"""
    out = []

    def add(key, label, need, have, state, note=""):
        out.append({"key": key, "label": label, "need": need, "have": have, "state": state, "note": note})

    n = dict((k, v) for k, _, v in CRITERIA)
    lab = {k: lb for k, lb, _ in CRITERIA}
    add("days", lab["days"], f"{n['days']}일 이상", f"{m['days']}일", "ok" if m["days"] >= n["days"] else "no", "달력 기준. 장이 열린 날은 이보다 적습니다")
    add("sells", lab["sells"], f"{n['sells']}건 이상", f"{m['sells']}건", "ok" if m["sells"] >= n["sells"] else "no", "판 것만 셉니다 (산 뒤 들고 있는 것은 아직 결과가 아님)")
    if m["ret"] is None:
        add("ret", lab["ret"], "0% 이상", "기록 모으는 중", "wait", "하루 기록이 2개 이상 쌓이면 계산합니다")
    else:
        add("ret", lab["ret"], "0% 이상", f"{_sp(m['ret'], 2)}%", "ok" if m["ret"] >= n["ret"] else "no", "옮긴 돈은 뺀 수익률. 수수료·세금은 이미 뺐습니다")
    if m["vs"] is None:
        add("vs", lab["vs"], "코스피·S&P500 평균 이상", "지수 기록 모으는 중", "wait", "오늘부터 지수를 같이 기록합니다. 이틀 뒤부터 비교할 수 있습니다")
    else:
        add("vs", lab["vs"], "코스피·S&P500 평균 이상", f"{_sp(m['vs'], 2)}%p ({m['benchDays']}일)", "ok" if m["vs"] >= n["vs"] else "no", f"같은 기간 팀 {_sp(m['benchTeam'], 2)}% / 지수 평균 {_sp(m['bench'], 2)}% (환율 변동 제외)")
    if m["mdd"] is None:
        add("mdd", lab["mdd"], f"{n['mdd']:.0f}% 이내", "기록 모으는 중", "wait")
        add("worst", lab["worst"], f"{n['worst']:.0f}% 이내", "기록 모으는 중", "wait")
    else:
        add("mdd", lab["mdd"], f"{n['mdd']:.0f}% 이내", f"{m['mdd']:.2f}%", "ok" if m["mdd"] >= n["mdd"] else "no", "최고점에서 가장 크게 빠진 폭 (하루 단위)")
        add("worst", lab["worst"], f"{n['worst']:.0f}% 이내", f"{m['worst']:.2f}%", "ok" if m["worst"] >= n["worst"] else "no", "하루 중 가장 나빴던 날")
    if m["halted"]:
        add("clean", lab["clean"], "정지 없음, 판단 실패 10% 이하", "정지된 적 있음", "no", "정지선(-30%)에 걸린 적이 있습니다")
    elif m["decisions"] < MIN_DECISIONS:
        add("clean", lab["clean"], "정지 없음, 판단 실패 10% 이하", f"판단 {m['decisions']}번", "wait", f"판단이 {MIN_DECISIONS}번은 쌓여야 따집니다")
    else:
        add("clean", lab["clean"], "정지 없음, 판단 실패 10% 이하", f"실패 {m['errRate'] * 100:.0f}% ({m['errors']}/{m['decisions']})", "ok" if m["errRate"] <= n["clean"] else "no")
    return out


def summary(cl: list[dict]) -> dict:
    ok = sum(1 for c in cl if c["state"] == "ok")
    return {"passed": ok, "total": len(cl), "ready": ok == len(cl), "unmet": [c["label"] for c in cl if c["state"] != "ok"]}


# ---------- 조직도 ----------
def _member(m: dict) -> dict:
    st = (ants.get(m["id"]) or {}).get("stats") or {}  # 복기 때 채점한 성적 (없으면 비어 있음)
    return {"id": m["id"], "name": m["name"], "role": m["role"], "temper": m["temper"], "color": m.get("color", 0), "face": m.get("face"),
            "job": harness.ROLES.get(m["role"], ("", ""))[1], "n": st.get("n", 0), "hit": round(st["hit"]) if st.get("n") else None}


def _us_brief(live_id: str) -> dict:
    """미국 봇 한 줄 (2026-12-07: 국내·미국은 한 팀이 맡고, 팀 방 '실전' 탭에서 시장마다 켜고 끈다)"""
    u = autotrade_us.load()
    return {"mode": u["mode"], "modeName": autotrade_us.MODES[u["mode"]], "halt": u["halt"], "same": u["teamFrom"] == live_id and bool(u["team"])}


def next_meeting(a: dict) -> str:
    """팀 카드에 붙는 '다음 회의' 한 줄. 장이 닫혀 있거나 꺼진 팀이면 빈 글자"""
    if not config.PAPER or not a.get("enabled") or not ai.configured() or settings.get("emergency"):
        return ""
    now = datetime.now(market.KST)
    out = []
    for mkt, sess in (("kr", market.kr_session()), ("us", market.us_session())):
        if sess["code"] != "regular":
            continue
        n = now if mkt == "kr" else market.us_time()
        open_min = (n.hour * 60 + n.minute) - (540 if mkt == "kr" else 570)
        nxt = max(a["lastDecide"].get(mkt, 0) + harness.lim(a)["decideEveryMin"] * 60, time.time() + max(0, 30 - open_min) * 60)
        out.append(f"다음 {KR_NAME[mkt]} 회의 {_hhmm(nxt) if nxt > time.time() + 60 else '곧'}")
    return " · ".join(out)


def _live_team_id() -> str:
    st = autotrade.load()
    return st["teamFrom"] if st["team"] else ""


def _last_meeting(a: dict) -> dict | None:
    for d in reversed(a.get("decisions") or []):
        if d.get("view") or d.get("error"):
            return {"at": d["at"], "market": d.get("market", "kr"), "view": str(d.get("view") or "")[:140], "error": bool(d.get("error"))}
    return None


async def overview() -> dict:
    """조직도: 실전 부서(봇의 팀) · 모의 부서(가상 계좌 팀들)"""
    d = harness.load()
    st = autotrade.load()
    live_id = _live_team_id()
    teams = []
    for a in d["accounts"]:
        val = await harness.valuation(a)
        m = metrics(a, val)
        cl = checklist(m)
        teams.append({
            "id": a["id"], "name": a["name"], "strategy": a["strategy"], "stage": "live" if a["id"] == live_id else "paper",
            "members": [_member(x) for x in harness.team_of(a)], "enabled": a["enabled"], "pending": bool(a.get("pending")), "halted": a.get("halted", ""), "createdAt": a["createdAt"],
            "m": {k: m[k] for k in ("days", "ret", "mdd", "worst", "winRate", "sells", "trades", "vs", "total", "start", "pnl", "pnlPct")},
            "check": summary(cl), "last": _last_meeting(a), "readyAt": a.get("readyAt", ""), "next": next_meeting(a),
        })
    live = None
    if st["team"]:
        src = next((t for t in teams if t["id"] == live_id), None)
        mine = {m["ant"] for m in st["team"]}
        la = st["last"] or {}
        live = {
            "mode": st["mode"], "modeName": autotrade.MODES[st["mode"]], "halt": st["halt"], "teamFrom": live_id, "teamName": src["name"] if src else "(없어진 팀)", "since": st.get("teamAt", ""),
            "members": [_member(x) for x in harness.team_of({"team": st["team"]})],
            "drift": bool(src) and mine != {m["ant"] for m in (harness.account(live_id) or {}).get("team", [])},
            "equity": la.get("equity"), "pnlDay": la.get("pnlDay"), "stats": st["stats"], "liveDays": len(st["liveDays"]),
            "us": _us_brief(live_id),
        }
    return {
        "live": live,
        "botMode": st["mode"], "botModeName": autotrade.MODES[st["mode"]],
        "teams": teams,
        "ants": sum(1 for x in ants.all_() if x["status"] == "active"),  # 쉬는 개미는 빼고. 같은 개미가 여러 팀에 있을 수 있어 '대기 사원' 목록은 두지 않는다
        "hq": evolve.hq_view(),
        "ai": ai.configured(),
        "agenda": agenda(),
        "inbox": inbox(),
    }


def verify(aid: str) -> dict:
    """팀 하나의 검증 화면: 성적, 점검표, 곡선, 실전 부서로 보내기 정보"""
    a = harness.account(aid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    m = metrics(a)
    cl = checklist(m)
    st = autotrade.load()
    live_id = _live_team_id()
    live_a = harness.account(live_id) if live_id else None
    pts = curve(a)
    step = max(1, -(-len(pts) // 120))  # 올림: 최대 120개 안팎으로 솎는다
    return {
        "id": a["id"], "name": a["name"], "m": m, "checklist": cl, "check": summary(cl),
        "curve": pts[::step] + ([pts[-1]] if pts and (len(pts) - 1) % step else []),
        "promote": {
            "live": aid == live_id, "mode": st["mode"], "modeName": autotrade.MODES[st["mode"]], "needPassword": st["mode"] == "live" or autotrade_us.load()["mode"] == "live",
            "liveTeam": live_a["name"] if live_a else None, "since": st.get("teamAt", ""), "hasHalt": bool(st["halt"]),
            "style": "지켜보기는 1시간마다 판단하고 며칠 들고 가는 방식이고, 실전 봇은 15분마다 판단하고 하루 안에 모두 정리하는 방식이라 성적이 그대로 이어지지 않습니다. 실전으로 바꾼 뒤 봇의 '주문 멈춤'에서 실전 방식으로 한 번 더 확인하세요.",
        },
    }


def rename(aid: str, name: str) -> str:
    a = harness.account(aid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    name = " ".join((name or "").split())[:20]
    if not name:
        raise HTTPException(400, "팀 이름을 써 주세요")
    old, a["name"] = a["name"], name
    harness._save()
    activity.log("harness", f"팀 이름 바꿈: {old} → {name}")
    return name


def promote(aid: str, password: str = "") -> dict:
    """팀을 실전 부서로 보낸다 = 실계좌 봇의 결정 팀으로 지정. 봇을 켜는 것(주문 멈춤·자동)은 따로, 사용자가 직접"""
    a = harness.account(aid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    team = autotrade.set_team(aid, password)
    autotrade_us.set_team(aid, password)  # 국내·미국은 한 팀이 맡는다 (2026-12-07 사용자)
    activity.log("autotrade", f"실전으로 바꿈: {a['name']}")
    return {"team": team, "mode": autotrade.load()["mode"]}


def demote(aid: str) -> dict:
    """실전 팀을 모의로 돌린다 = 국내·미국 봇의 결정 팀을 비운다. 두 봇 모두 꺼져 있어야 한다 (2026-12-07 사용자: 모의·실전은 팀 설정)"""
    a = harness.account(aid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    if _live_team_id() != aid and autotrade_us.load()["teamFrom"] != aid:
        raise HTTPException(400, "이 팀은 이미 모의입니다")
    kr, us = autotrade.load(), autotrade_us.load()
    on = [n for n, s in (("국내", kr), ("미국", us)) if s["mode"] != "off" and s["teamFrom"] == aid]
    if on:
        raise HTTPException(409, f"{'·'.join(on)} 자동매매가 켜져 있습니다. 먼저 꺼짐으로 돌리세요")
    if kr["teamFrom"] == aid:
        autotrade.clear_team()
    if us["teamFrom"] == aid:
        autotrade_us.clear_team()
    activity.log("autotrade", f"실전에서 내림: {a['name']}")
    return {"ok": True}


# ---------- 팀 연결 (그래프) ----------
def _graph_team(tid: str) -> tuple[dict, bool]:
    """연결을 볼 팀. 'live' 는 실전 부서가 보낸 원래 팀 (실전 봇은 아직 연결을 쓰지 않고 기본 순서) → 고칠 수 없음"""
    if tid == "live":
        src = autotrade.load()["teamFrom"]
        a = harness.account(src) if src else None
        if not a:
            raise HTTPException(404, "실전 팀이 없습니다")
        return {"id": "live", "name": a["name"], "team": autotrade.load()["team"]}, False
    a = harness.account(tid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    return a, True


def graph(tid: str) -> dict:
    a, editable = _graph_team(tid)
    g = harness.graph_of(a)
    team = harness.team_of(a)
    order = [m["id"] for m in harness.speak_order(a)] + [m["id"] for m in team if m["role"] == "manager"]
    return {"id": tid, "name": a["name"], "editable": editable, "custom": g["custom"], "edges": g["edges"], "order": order, "nodes": [_member(m) for m in team],
            "note": "" if editable else "실전 봇은 아직 연결을 쓰지 않고 기본 순서로 회의합니다 (연결을 고친 팀을 실전으로 바꿔도 그대로입니다)"}


def set_graph(tid: str, edges: object | None) -> dict:
    a, editable = _graph_team(tid)
    if not editable:
        raise HTTPException(400, "실전 팀의 연결은 고칠 수 없습니다. 지켜보기 팀에서 고치세요")
    try:
        harness.set_graph(a, edges)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    activity.log("harness", f"팀 연결 {'기본으로' if edges is None else '고침'}: {a['name']}")
    return graph(tid)


def notes(tid: str) -> dict:
    a = harness.account(tid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    return {"items": list(a.get("bossNotes") or [])[-30:], "hours": harness.NOTE_HOURS}


def add_note(tid: str, text: str) -> dict:
    a = harness.account(tid)
    if not a:
        raise HTTPException(404, "없는 팀입니다")
    try:
        n = harness.add_boss_note(a, text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    activity.log("harness", f"사장 한마디: {a['name']}")
    return n


# ---------- 회의록: 개미들의 대화 ----------
def _talk(s: dict) -> dict:
    ant = ants.get(s.get("id", "")) or {}
    return {"who": s.get("id", ""), "name": s.get("name", ""), "role": s.get("role", ""), "persona": s.get("persona", ""), "temper": s.get("temper", "mid"), "color": ant.get("color", s.get("color", 0)),
            "face": ant.get("face"), "text": s.get("text", ""), "stance": s.get("stance"), "picks": s.get("picks") or [], "block": s.get("block") or []}


def _outcomes(a: dict | None, d: dict) -> list[dict]:
    """이 회의에서 나온 판단(의견·제안·반대·매수)의 그 뒤 성적. 채점은 evolve.score 가 실제 가격으로 한다. ret 이 없으면 아직 채점 전"""
    if not a:
        return []
    t0 = d["at"]
    try:
        cut = (datetime.fromisoformat(t0) + timedelta(minutes=15)).isoformat(timespec="seconds")
    except ValueError:
        return []
    out = []
    for c in a.get("calls") or []:
        if t0 <= c["at"] <= cut:
            who = ants.get(c["who"]) or {}
            out.append({"who": c["who"], "name": who.get("name", ""), "kind": c["kind"], "code": c["code"], "cname": c.get("name", ""), "stance": c.get("stance", ""),
                        "ret": c.get("ret"), "hit": evolve.hit(c) if c.get("ret") is not None else None})
    return out


def _meeting(d: dict, a: dict | None = None) -> dict:
    mgr = ants.get(d.get("managerId", "")) or {}
    orders = []
    for i, o in enumerate(d.get("orders") or []):
        orders.append({"side": o.get("side"), "code": o.get("code"), "market": o.get("market"), "amountKrw": o.get("amountKrw"), "qty": o.get("qty"), "reason": str(o.get("reason") or "")[:200], "result": (d.get("results") or [""] * (i + 1))[i] if i < len(d.get("results") or []) else ""})
    talk = [_talk(s) for s in d.get("debate") or []]
    return {
        "id": d["at"], "at": d["at"], "market": d.get("market", "kr"), "why": d.get("why", "정기"),
        "kind": "full" if talk else ("follow" if d.get("debateAt") else "solo"), "debateAt": d.get("debateAt"),
        "talk": talk, "block": d.get("block") or [], "outcomes": _outcomes(a, d),
        "decision": {
            "who": d.get("managerId", ""), "name": d.get("manager") or mgr.get("name", ""), "color": mgr.get("color", 0), "face": mgr.get("face"), "temper": mgr.get("temper", "mid"),
            "view": d.get("view", ""), "error": d.get("error", ""), "orders": orders, "boss": d.get("boss", ""), "noteReply": d.get("noteReply", ""), "limits": d.get("limits") or [], "limitsWhy": d.get("limitsWhy", ""), "limitsIgnored": bool(d.get("limitsIgnored")),
        },
    }


def meetings(tid: str, before: str = "", limit: int = 10) -> dict:
    """팀 회의 기록 (새것부터). tid 가 'live' 면 실전 부서(봇)의 기록"""
    a = None
    if tid == "live":
        src = autotrade.load()["decisions"]
    else:
        a = harness.account(tid)
        if not a:
            raise HTTPException(404, "없는 팀입니다")
        src = a.get("decisions") or []
    rows = sorted(src, key=lambda d: d["at"], reverse=True)
    if before:
        rows = [d for d in rows if d["at"] < before]
    limit = max(1, min(limit, 30))
    page = rows[:limit]
    return {"items": [_meeting(d, a) for d in page], "next": page[-1]["at"] if page and len(rows) > limit else ""}


# ---------- 검증 통과 알림 ----------
async def notify_ready() -> list[str]:
    """모의 팀이 점검표를 모두 채우면 한 번 알린다 (텔레그램 종류 team_ready, 앱 활동 기록에도)"""
    out = []
    live_id = _live_team_id()
    for a in harness.load()["accounts"]:
        if a.get("readyAt") or a["id"] == live_id:
            continue
        m = metrics(a)
        if not summary(checklist(m))["ready"]:
            continue
        a["readyAt"] = harness._iso()
        harness._save()
        text = f"[팀] {a['name']} 이(가) 검증 기준을 모두 채웠습니다 ({m['days']}일 · 수익률 {_sp(m['ret'], 2)}% · 낙폭 {m['mdd']:.1f}%). 실전 투입은 사이트에서 직접 정하세요."
        activity.log("harness", text, by="회사")
        await pol.tell("team_ready", text, silent=True)
        out.append(a["id"])
    return out


async def run_forever() -> None:
    await asyncio.sleep(90)
    while True:
        try:
            if config.kis_configured():
                await notify_ready()
        except Exception as e:  # noqa: BLE001 - 알림 확인이 죽지 않게
            telegram.last_error = f"{telegram.now_text()} 팀 검증 확인 {e.__class__.__name__}"
        await asyncio.sleep(600)


# ---------- 규칙 모음 ----------
WHO = {"user": "내가 정함", "ant": "개미가 정함", "code": "코드가 지킴"}


def _sp(v: float, d: int = 1) -> str:
    """부호 붙은 수 글자. 반올림해 0 이면 부호 없이 (+0.0, -0.0 이 안 나오게)"""
    t = f"{abs(v):.{d}f}"
    return ("+" if v > 0 else "-" if v < 0 else "") + t if any(c in "123456789" for c in t) else t


def _won(n) -> str:
    return f"{int(n):,}원"


def _fmt_limit(f: tuple, v) -> str:
    key, _label, unit, _grp, _lo, _hi, _step, kind = f
    if kind == "time":
        return str(v)
    if unit == "원":
        return _won(v)
    return f"{v:g}{unit}" if kind == "float" else f"{int(v):,}{unit}"


def rulebook() -> dict:
    """지금 적용 중인 규칙 전부 (값은 서버가 실제로 쓰는 값). who: user 내가 정함(비밀번호) / ant 개미가 범위 안에서 정함 / code 코드가 강제"""
    g = settings.load()
    st = autotrade.load()
    L = autotrade.limits(st)
    d = harness.load()
    rv = rules.view()
    nt = pol.view(0)
    emergency = bool(g["emergency"])
    mode = st["mode"]
    watching = sum(1 for r in rv["rules"] if r.get("state") == "watching")

    def row(k, v, who, note="", to="", tone=""):
        r = {"k": k, "v": v, "who": who}
        if note:
            r["note"] = note
        if to:
            r["to"] = to
        if tone:
            r["tone"] = tone
        return r

    chips = [
        {"k": "비상 정지", "v": "켜짐 — 새 주문이 모두 막힘" if emergency else "꺼짐", "tone": "bad" if emergency else "ok", "to": "/settings"},
        {"k": "실계좌 봇", "v": autotrade.MODES[mode] + (" · 정지" if st["halt"] else ""), "tone": "bad" if st["halt"] else ("warn" if mode == "live" else "ok"), "to": "/ants"},
        {"k": "내 매매 규칙", "v": ("모두 정지" if rv["halted"] else f"감시 {watching}개") + (f" · 확인 대기 {len(rv['pending'])}" if rv["pending"] else ""), "tone": "bad" if rv["halted"] else "ok", "to": "/rules?tab=mine"},
        {"k": "텔레그램", "v": ("연결됨" if telegram.configured() else "연결 안 됨") + (f" · 오늘 {nt['todaySent']}건 보냄" if telegram.configured() else ""), "tone": "ok" if telegram.configured() and nt["on"] else "warn", "to": "/settings#telegram"},
        {"k": "AI", "v": "연결됨" if ai.configured() else "연결 안 됨", "tone": "ok" if ai.configured() else "warn", "to": ""},
    ]

    bot_groups = []
    names = []
    for f in autotrade.FIELDS:
        if f[3] not in names:
            names.append(f[3])
    for gname in names:
        rows = []
        for f in autotrade.FIELDS:
            if f[3] != gname:
                continue
            v = L[f[0]]
            dv = autotrade.DEFAULT_LIMITS[f[0]]
            rows.append(row(f[1], _fmt_limit(f, v), "user", note="" if v == dv else f"기본값 {_fmt_limit(f, dv)}"))
        bot_groups.append({"name": gname, "rows": rows})

    cap = L["capital"]
    stops = [
        row("하루 손실이 한도에 닿음", f"평가 손실 {_won(L['dailyLossWon'])} (운용금의 {L['dailyLossWon'] / cap * 100:.1f}%)", "code", f"전량 시장가 청산 + 그날 정지, 다음 거래일에 자동 재개. 연속 {autotrade.KILL_CONFIRM}바퀴(약 1분) 확인돼야 발동 (잔고가 한 순간 어긋나 보이는 것에 속지 않으려고)"),
        row("경고선", f"하루 한도의 {L['softPct']}% ({_won(L['dailyLossWon'] * L['softPct'] / 100)})", "code", "새 매수 크기를 절반으로 줄임"),
        row("연속 손실", f"{L['streakStop']}번 연속 → {L['coolMin']}분 쉼", "code", "쉬는 동안 새 매수 없음, 보유 손절·청산은 계속"),
        row("고점 대비 누적 손실", f"{_won(L['ddWon'])} (운용금의 {L['ddWon'] / cap * 100:.1f}%)", "code", "정지 + 비밀번호로만 다시 켬. 정지선에서 전량 청산"),
        row("주문 연속 실패", f"{L['failStop']}번 → 정지", "code", "비상 정지·장 시간 거절은 실패로 세지 않음"),
        row("잔고·시세를 못 받음", f"{autotrade.DATA_FAIL_STOP}번 연속(약 2분) → 정지", "code", f"보유 종목 시세만 {autotrade.BLIND_MISS}번 못 받으면 그 종목은 시장가로 정리"),
        row("안 체결된 주문", f"{L['buyTimeoutMin']}분 뒤 취소", "code", "내가 직접 낸 미체결 주문은 건드리지 않음"),
        row("비상 정지 (설정)", "켜면 새 주문·정정이 모두 막힘", "user", "비밀번호 없이 켜고, 풀 때만 비밀번호"),
    ]
    iron = [
        row("개미는 글만 씁니다", "주문안(JSON)만 만들고, 진짜 주문은 서버가 한도표로 걸러서 냅니다", "code", "개미·AI·하네스 코드는 주문 코드를 부를 수 없음 (자동 시험으로 확인)"),
        row("한도는 내 것입니다", "개미가 한도를 바꾸려는 말은 읽지 않습니다", "code", "손절폭은 개미가 더 좁게만 정할 수 있음"),
        row("내 보유는 건드리지 않습니다", "봇이 산 종목만 사고팝니다. 시작 때 있던 종목과 내가 직접 산 종목은 그대로", "code"),
        row("비밀번호가 필요한 것", "자동으로 켜기 · 한도 바꾸기 · 정지 풀기 · 자동 중 팀 바꾸기 · 텔레그램 전체 끄기", "code", "정지는 비밀번호 없이 누구나 한 번에 (텔레그램 /정지)"),
        row("주문 전 검사", "가격 띠 · 호가 차이 · 중복 주문 · 하루 주문 수 · 청산 몫 남기기", "code", "봇 주문도 설정의 전역 주문 한도를 거칩니다"),
        row("정규장에만", "새 판단과 주문은 국내 정규장에서만", "code", "마감 청산은 flatFrom 시각부터"),
    ]
    HARD, hl = harness.HARD, harness.LIMITS
    paper = [
        row("지켜보기 금액", "시작할 때 직접 넣은 금액", "user", "진짜 돈이 아님. 실제 시세로 바로 체결한 것으로 계산"),
        row("비용 반영", f"수수료 국내 {harness.FEE_KR * 100:.3f}% · 매도세 {harness.TAX_KR * 100:.2f}% · 미국 {harness.FEE_US * 100:.2f}%", "code", "환전 비용과 호가 차이는 빠짐"),
        row("한도", "한 종목·한 번 매수·현금·하루 매매·손절·판단 주기·투자 범위", "ant", "성적을 보고 팀이 스스로 정함. 바꿀 수 있는 폭: " + ", ".join(f"{k} {v[0]}~{v[1]}" for k, v in HARD.items())),
        row("정지선", f"맡은 돈 대비 {harness.HALT_PCT}%", "code", "닿으면 팀 정지 (다시 켜면 그때 값이 새 기준)"),
        row("빚 없음", "현금보다 많이 사는 주문은 줄이거나 거절", "code"),
        row("리스크 관리자 반대", "반대한 종목은 다음 토론까지 매수 금지", "code"),
        row("판단 시각", f"장 시작 30분 뒤부터 {hl['decideEveryMin']}분 안팎 간격 (팀이 조정)", "ant", "하루 첫 판단은 팀 전체 토론, 그 뒤는 결정자만"),
        row("복기", "장 마감 보고 뒤 판단을 실제 가격으로 채점, 5번 넘게 채점된 개미는 교훈을 스스로 고쳐 씀", "code"),
        row("운용 본부", "매주 토요일 10:00 계좌 사이 돈 옮기기·팀원 교체·2주 넘은 꼴찌 해체", "code", "계좌는 2~6개, 한 번에 절반까지만, 실계좌는 조언만"),
        row("비상 정지", "켜져 있으면 팀 매매가 멈춤", "code"),
    ]
    crit = []
    for key, label, need in CRITERIA:
        unit = {"days": "일 이상", "sells": "건 이상", "ret": "% 이상", "vs": "%p 이상 (지수 평균 대비)", "mdd": "% 이내", "worst": "% 이내", "clean": "(판단 실패 비율) 이하, 정지 없음"}[key]
        crit.append(row(label, f"{need:g}{unit}" if key != "clean" else "정지 없음 · 판단 실패 10% 이하", "user", "참고용입니다. 실전에 넣을지는 내가 정합니다" if key == "days" else ""))
    tg_on = [c for grp in nt["groups"] for c in grp["cats"] if c["on"]]
    tg_off = [c for grp in nt["groups"] for c in grp["cats"] if not c["on"]]
    tg = [
        row("텔레그램으로 오는 것", ", ".join(c["label"] for c in tg_on) or "없음", "user"),
        row("앱에만 남는 것", ", ".join(c["label"] for c in tg_off) or "없음", "user", "알림함에는 그대로 쌓입니다"),
        row("큰 변동 기준", f"급락·급등 {nt['moveTgPct']:g}% · 오늘 손익 {nt['dayTgPct']:g}%", "user"),
        row("밤 무음", "23시~07시 소리 없이 (돈·보안 알림은 소리 그대로)" if nt["quietNight"] else "끔", "user"),
    ]
    order = [
        row("1회 주문 금액", _won(g["orderLimit"]), "user"),
        row("하루 주문 횟수", f"{g['dailyMaxOrders']}번", "user"),
        row("하루 주문 총액", _won(g["dailyMaxAmount"]), "user"),
        row("시장가 주문", "허용" if g["allowMarket"] else "막음 (손절·익절 규칙의 시장가 매도도 막힘)", "user"),
    ]
    sections = [
        {"id": "order", "title": "주문 한도", "sub": "모든 주문(규칙·봇 포함)에 서버가 강제합니다. 바꿀 때 비밀번호", "rows": order, "to": "/settings"},
        {"id": "bot", "title": "실계좌 봇 한도표", "sub": "당일 청산 트레이딩. 한도는 내 것이고 개미는 못 바꿉니다", "groups": bot_groups, "to": "/ants"},
        {"id": "stops", "title": "봇이 스스로 멈추는 조건", "sub": "사람 손을 거치지 않고 코드가 합니다", "rows": stops},
        {"id": "iron", "title": "코드가 지키는 것", "sub": "설정으로 바꿀 수 없습니다", "rows": iron},
        {"id": "paper", "title": "지켜보기 규칙", "sub": f"팀 {len(d['accounts'])}개 · 진짜 돈이 아닙니다", "rows": paper},
        {"id": "criteria", "title": "실전 투입 점검표 기준", "sub": "팀 방의 '검증' 탭에서 팀마다 채점합니다", "rows": crit},
        {"id": "telegram", "title": "텔레그램 알림", "sub": f"정말 중요한 것만 옵니다. 오늘 {nt['todaySent']}건 보냈고 {nt['todayHeld']}건은 앱에만 남겼습니다", "rows": tg, "to": "/settings#telegram"},
        {"id": "mine", "title": "내 매매 규칙", "sub": "내가 만든 손절·익절 규칙", "rows": [row("감시 중", f"{watching}개", "user"), row("확인 대기", f"{len(rv['pending'])}건", "user", "5분 안에 확인하지 않으면 취소")], "to": "/rules?tab=mine"},
    ]
    return {"at": _now().isoformat(timespec="seconds"), "chips": chips, "sections": sections, "who": WHO}


# ---------- 회사 현황 (2026-12-04 사용자: 화면만 봐도 회사처럼 돌아가는 게 보여야 한다) ----------
KR_NAME = {"kr": "국내", "us": "미국"}


def _hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts, market.KST).strftime("%H:%M")


def _running_text() -> str:
    r = harness.state.get("running") or ""
    if not r:
        return ""
    if r == "hq":
        return "운용 본부가 회의 중입니다"
    aid, _, tail = r.partition(":")
    a = harness.account(aid)
    name = a["name"] if a else aid
    return f"{name} 복기 중입니다" if tail == "review" else f"{name} {KR_NAME.get(tail, '')} 회의 중입니다"


def agenda() -> list[dict]:
    """지금 하는 일과 다음 일정 (서버가 실제로 돌리는 일정 그대로: 장이 열린 동안 판단 주기마다, 마감 보고, 주간 본부 회의)"""
    now = datetime.now(market.KST)
    out: list[dict] = []
    run = _running_text()
    if run:
        out.append({"tone": "now", "text": run})
    kr, us = market.kr_session(), market.us_session()
    out.append({"tone": "", "text": f"국내 {kr['label']} · 미국 {us['label']}"})
    if ai.configured() and not settings.get("emergency"):
        for a in harness.load()["accounts"]:
            if not config.PAPER or not a.get("enabled"):
                continue
            for mkt, sess in (("kr", kr), ("us", us)):
                if sess["code"] != "regular":
                    continue
                n = now if mkt == "kr" else market.us_time()
                open_min = (n.hour * 60 + n.minute) - (540 if mkt == "kr" else 570)
                nxt = max(a["lastDecide"].get(mkt, 0) + harness.lim(a)["decideEveryMin"] * 60, time.time() + max(0, 30 - open_min) * 60)
                out.append({"tone": "", "text": f"{a['name']} 다음 {KR_NAME[mkt]} 회의 {_hhmm(nxt) if nxt > time.time() + 60 else '곧'}"})
    elif not ai.configured():
        out.append({"tone": "warn", "text": "AI 가 연결되지 않아 회의를 열지 않습니다"})
    nxt_rep = None
    for hh, mm, title in ((15, 45, "국내 장 마감 보고"), (6, 15, "미국 장 마감 보고")):
        t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if t <= now:
            t += timedelta(days=1)
        if nxt_rep is None or t < nxt_rep[0]:
            nxt_rep = (t, title)
    if nxt_rep:
        out.append({"tone": "", "text": f"{nxt_rep[0]:%m/%d %H:%M} {nxt_rep[1]}"})
    out.append({"tone": "", "text": f"운용 본부 회의 {evolve.hq_view()['next'][5:16].replace('T', ' ')}"})
    st = autotrade.load()
    if st["mode"] != "off":
        out.append({"tone": "warn" if st["halt"] else "", "text": f"한투 자동매매 {autotrade.MODES[st['mode']]}" + (f" · 정지: {st['halt']['why']}" if st["halt"] else "")})
    return out


def inbox() -> list[dict]:
    """사장이 봐야 할 것 한곳에 (확인할 주문, 정지, 검증 통과, 본부 조언). to 는 화면 주소"""
    out: list[dict] = []
    pend = len(rules.view()["pending"])
    if pend:
        out.append({"kind": "order", "text": f"확인을 기다리는 주문 {pend}건", "to": "/rules?tab=mine"})
    st = autotrade.load()
    if st["halt"]:
        out.append({"kind": "halt", "text": f"자동매매 정지: {st['halt']['why']}", "to": "/ants?bot=1"})
    live_id = _live_team_id()
    for a in harness.load()["accounts"]:
        if a["id"] == live_id:
            continue
        if a.get("halted"):
            out.append({"kind": "halt", "text": f"{a['name']} 정지: {a['halted']}", "to": f"/ants/team/{a['id']}?tab=perf"})
        elif a.get("readyAt"):
            out.append({"kind": "ready", "text": f"{a['name']} 이(가) 검증 기준을 모두 채웠습니다. 실전에 보낼지는 직접 정하세요", "to": f"/ants/team/{a['id']}?tab=perf"})
    runs = evolve.hq_view()["runs"]
    if runs and runs[0].get("real") and runs[0]["at"] >= (datetime.now(market.KST) - timedelta(days=7)).isoformat(timespec="seconds"):
        for x in runs[0]["real"][:3]:
            out.append({"kind": "advice", "text": f"본부 조언: {x}", "to": "/ants?hq=1"})
    return out


HR_WORDS = ("개미", "휴직", "해체", "새 팀", "교체")


def journal(limit: int = 60) -> list[dict]:
    """업무 일지: 회의·매매·마감 보고·복기·본부 결정·인사를 시간순으로 한 줄씩 (이미 쌓인 기록을 합칠 뿐 새로 만들지 않는다)"""
    rows: list[dict] = []
    d = harness.load()
    for a in d["accounts"]:
        for r in (a.get("decisions") or [])[-40:]:
            n = len(r.get("orders") or [])
            text = f"{KR_NAME.get(r.get('market'), '')} 회의: " + (f"판단 실패 ({r['error'][:60]})" if r.get("error") else (r.get("view") or "(글 없음)")[:120]) + (f" · 주문 {n}건" if n else "")
            rows.append({"at": r["at"], "kind": "meeting", "team": a["name"], "tid": a["id"], "text": text, "detail": ""})
        for t in (a.get("trades") or [])[-40:]:
            stop = t.get("by") == "stop" or "손절" in str(t.get("reason", ""))
            side = "손절" if stop else ("매수" if t["side"] == "buy" else "매도")
            rows.append({"at": t["at"], "kind": "trade", "team": a["name"], "tid": a["id"], "text": f"{side} {t.get('name') or t['code']} {t['qty']}주" + (f" · {t['reason'][:80]}" if t.get("reason") else ""), "detail": ""})
        for r in (a.get("reports") or [])[-10:]:
            rows.append({"at": r["at"], "kind": "report", "team": a["name"], "tid": a["id"], "text": r["title"], "detail": r["text"]})
    for x in ants.all_():
        for lg in (x.get("log") or [])[-10:]:
            if lg.get("added") or lg.get("removed") or lg.get("note"):
                rows.append({"at": lg["at"], "kind": "review", "team": "", "tid": "", "text": f"{x['name']} 복기: " + (lg.get("note") or f"교훈 +{len(lg.get('added') or [])} -{len(lg.get('removed') or [])}")[:120], "detail": ""})
    hq = evolve.hq_view()
    for r in hq["runs"]:
        rows.append({"at": r["at"], "kind": "hq", "team": "운용 본부", "tid": "", "text": f"본부 회의: {r.get('view') or '(글 없음)'}"[:140], "detail": ""})
        for act in r.get("actions") or []:
            rows.append({"at": r["at"], "kind": "hr" if any(w in act for w in HR_WORDS) else "hq", "team": "운용 본부", "tid": "", "text": str(act)[:140], "detail": ""})
    for r in hq["retired"]:
        rows.append({"at": r["at"], "kind": "hr", "team": "운용 본부", "tid": "", "text": f"팀 해체: {r['name']} ({_sp(r['pnlPct'])}%) {r.get('reason', '')}"[:140], "detail": ""})
    rows.sort(key=lambda x: x["at"], reverse=True)
    return rows[: max(1, min(limit, 200))]


# ---------- 오늘 (2026-12-07 사용자: 혁신적으로. 내 진짜 돈이 오늘 벌었나, 개미들이 방금 뭘 했나, 어느 팀이 잘하나) ----------
def _face(m: dict | None) -> dict | None:
    return {k: m.get(k) for k in ("id", "name", "role", "temper", "color", "face")} if m else None


def _manager(members: list[dict], mid: str = "") -> dict | None:
    for m in members:
        if mid and m["id"] == mid:
            return m
    return next((m for m in reversed(members) if m["role"] == "manager"), members[-1] if members else None)


BOT_BY = {"stop": "손절", "target": "목표가", "time": "시간 정리", "eod": "마감 청산", "kill": "한도 청산", "user": "직접 청산", "blind": "시세 끊김"}


def _bot_block(mod, st: dict, live_id: str) -> dict:
    return {"mode": st["mode"], "modeName": mod.MODES[st["mode"]], "halt": st["halt"]["why"] if st["halt"] else "", "same": st["teamFrom"] == live_id and bool(st["team"])}


async def today() -> dict:
    d = harness.load()
    kr, us = autotrade.load(), autotrade_us.load()
    live_id = _live_team_id()
    live = None
    if live_id:
        src = harness.account(live_id)
        la = kr["last"] or {}
        start, eq = kr["day"].get("start"), la.get("equity")
        it = kr.get("intraday") or {}
        live = {
            "tid": live_id, "name": src["name"] if src else "(없어진 팀)", "equity": eq, "pnlDay": la.get("pnlDay"),
            "pnlPct": round((eq / start - 1) * 100, 2) if eq and start else None, "at": la.get("at", ""),
            "holding": len(la.get("positions") or []), "intraday": it.get("pts", []) if it.get("day") == kr["day"].get("day") else [],
            "kr": _bot_block(autotrade, kr, live_id), "us": _bot_block(autotrade_us, us, live_id),
        }
    rank, feed = [], []
    for a in d["accounts"] if config.PAPER else []:  # 2026-12-17: 가상 팀은 순위·소식에서 뺀다 (실전만)
        val = await harness.valuation(a)
        m = metrics(a, val)
        members = harness.team_of(a)
        if a.get("pending"):
            continue  # 아직 시작 전인 팀은 순위·소식이 없다
        rank.append({"tid": a["id"], "name": a["name"], "live": a["id"] == live_id, "enabled": a["enabled"], "halted": bool(a.get("halted")),
                     "ret": m["ret"], "faces": [_face(x) for x in members][:5]})
        held = {r["code"]: r["pnlPct"] for r in val["rows"]} if val else {}
        mgr = _manager(members)
        for t in (a.get("trades") or [])[-20:]:
            bot = BOT_BY.get(t.get("by", ""))
            res = None
            if t["side"] == "sell" and t.get("realized") is not None:
                res = {"text": f"{t['realized']:+,}원", "v": t["realized"]}
            elif t["side"] == "buy" and t["code"] in held:
                res = {"text": f"지금 {_sp(held[t['code']])}%", "v": held[t["code"]]}
            feed.append({"at": t["at"], "kind": "trade", "tid": a["id"], "team": a["name"], "live": False, "who": None if bot else _face(mgr),
                         "text": f"{t.get('name') or t['code']} {t['qty']}주 {'샀어요' if t['side'] == 'buy' else '팔았어요'}" + (f" · {bot}" if bot else ""), "result": res})
        for r in (a.get("decisions") or [])[-10:]:
            if r.get("orders") or not (r.get("view") or r.get("error")):
                continue
            feed.append({"at": r["at"], "kind": "meeting", "tid": a["id"], "team": a["name"], "live": False, "who": _face(_manager(members, r.get("managerId", ""))),
                         "text": "판단 실패" if r.get("error") else f"안 샀어요 · {str(r['view'])[:70]}", "result": None})
    if live_id:
        lm = harness.team_of({"team": kr["team"]})
        mgr = _manager(lm)
        for mod, st in ((autotrade, kr), (autotrade_us, us)):
            if st["teamFrom"] != live_id:
                continue
            pos = {p["code"]: p for p in (st["last"] or {}).get("positions") or []}
            for o in st["orders"][-20:]:
                if o.get("shadow") and not config.PAPER:
                    continue
                bot = BOT_BY.get(o.get("by", ""))
                p = pos.get(o["code"])
                res = {"text": f"지금 {_sp((p['price'] / p['avg'] - 1) * 100)}%", "v": p["price"] / p["avg"] - 1} if o["side"] == "buy" and p and p.get("avg") else None
                feed.append({"at": o["at"], "kind": "order", "tid": live_id, "team": live["name"], "live": True, "shadow": bool(o.get("shadow")), "who": None if bot else _face(mgr),
                             "text": f"{o.get('name') or o['code']} {o['qty']}주 {'샀어요' if o['side'] == 'buy' else '팔았어요'}" + (f" · {bot}" if bot else "") + ("" if o.get("ok") else " · 거절됨"), "result": res})
    rank.sort(key=lambda r: (r["ret"] is None, -(r["ret"] or 0)))
    feed.sort(key=lambda x: x["at"], reverse=True)
    return {"live": live, "rank": rank, "feed": feed[:40]}

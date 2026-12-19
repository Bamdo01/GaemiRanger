"""AI 리뷰·질문 (Claude). 내 자산 화면의 "AI 리뷰"와 "AI에게 묻기".

- 원칙 (PLAN.md): AI 에게 주문 도구를 주지 않는다. 읽기 전용 포트폴리오 요약만 보낸다
- 답은 사라·팔라는 지시 대신 관점과 근거 (docs/pages/assets.md)
- 2026-11-23 사용자: API 키 대신 Claude Code 로. 서버의 `claude -p` 를 도구 없이(--tools "") 부른다
  인증은 사용자의 Claude 구독: `claude setup-token` 으로 만든 토큰을 .env 의 CLAUDE_CODE_OAUTH_TOKEN 에
- Claude Code 가 없고 ANTHROPIC_API_KEY 가 있으면 API 로 (예전 방식)
- 비용 보호: 하루 AI_DAILY_LIMIT 번 (기본 100)
- 2026-12-03: claude -p 가 답마다 내보내는 rate_limit_event 에서 이 구독의 5시간·주간 사용률을 읽어 둔다 (아래 '사용 한도').
  그 한도는 이 앱만 쓰는 게 아니라 내가 쓰는 Claude Code·claude.ai 와 같이 쓰는 구독 전체의 한도다
"""

import asyncio
import contextlib
import contextvars
import json
import os
import shutil
import time
from collections.abc import AsyncIterator
from datetime import datetime

import anthropic
from fastapi import HTTPException
from pydantic import BaseModel

from . import config, market

INVESTORS = {
    "buffett": "워런 버핏 (좋은 기업을 오래, 몰아서)",
    "graham": "벤저민 그레이엄 (싸게 사기, 안전마진)",
    "lynch": "피터 린치 (아는 기업, 적당한 가격의 성장)",
    "bogle": "존 보글 (지수에 분산, 낮은 비용)",
    "dalio": "레이 달리오 (자산 배분, 위험 균형)",
}

# 바뀌지 않는 부분 (캐시됨). 포트폴리오 숫자는 매번 따로 붙인다
SYSTEM = """너는 '개미레인저'라는 개인 자산 관리 사이트 안의 투자 도우미다. 사용자는 주식을 잘 모르는 편인 한국 개인 투자자다.

할 일:
- 아래에 주는 사용자의 실제 포트폴리오 숫자를 근거로, 사용자가 고른 투자자의 관점에서 답한다.
- 답은 한국어, 짧고 쉽게. 전문 용어는 처음 쓸 때 한 줄로 풀어 쓴다. 꾸민 말이나 과장, 응원 문구는 쓰지 않는다.
- 숫자를 말할 때는 주어진 데이터에 있는 숫자만 쓴다. 데이터에 없는 시세, 뉴스, 실적은 지어내지 말고 "데이터에 없음"이라고 말한다.

지키는 선:
- "사라 / 팔아라 / 지금 매수" 같은 지시는 하지 않는다. 대신 그 관점이라면 무엇을 확인할지, 어떤 위험과 선택지가 있는지, 근거와 함께 말한다.
- 너는 주문을 낼 수 없고 내지 않는다. 주문은 사용자가 화면에서 직접 확인하고 낸다. 규칙(손절·익절 등)이 도움이 될 것 같으면 사이트의 규칙 메뉴에서 걸 수 있다고 알려 준다.
- 너는 면허 있는 투자 자문가가 아니다. 큰 결정 앞에서는 그 점을 한 번만 짧게 말한다 (매번 반복하지 않는다)."""

REVIEW = "지금 포트폴리오를 위 관점에서 리뷰해 줘. 꼭 세 줄로, 줄마다 '- '로 시작하고, 각 줄은 한 문장. 첫 줄은 지금 상태, 둘째 줄은 아쉬운 점이나 위험, 셋째 줄은 앞으로 확인해 볼 것."

_client: anthropic.AsyncAnthropic | None = None
_count = {"day": "", "n": 0}

# ---------- 사용 한도 (5시간 창, 7일 창) ----------
LIMITS_FILE = config.DATA / "ai_limits.json"
STATS_FILE = config.DATA / "ai_stats.json"
WINDOWS = {"five_hour": ("5시간", 5 * 3600), "seven_day": ("주간", 7 * 86400)}
WARN_PCT = 80.0
BOT = "봇"  # 이 이름표를 단 호출만 한도가 거의 찼을 때도 계속 나간다 (실계좌 봇의 판단)
# 지금 이 호출이 무슨 일인지 (회의·봇·루틴·…). 부르는 쪽이 `tag()` 로 달고, 호출 수를 기능별로 센다
feature: contextvars.ContextVar[str] = contextvars.ContextVar("ai_feature", default="기타")
# 한도 경고를 텔레그램으로 잇는 함수 async (단계, 글). ai.py 는 알림을 모른다. main.py 가 끼운다
on_limit = None
_lim: dict = {"loaded": False, "windows": {}, "alerted": {}, "at": 0.0}
_stats: dict = {"loaded": False, "hours": {}}
_tasks: set = set()


def _time() -> float:
    return time.time()


class Turn(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    investor: str = "buffett"
    review: bool = False  # True 면 세 줄 리뷰 (messages 무시)
    messages: list[Turn] = []


def claude_bin() -> str:
    return config.CLAUDE_BIN or shutil.which("claude") or ""


def backend() -> str:
    if claude_bin():
        return "claude-code"
    return "api" if config.ANTHROPIC_API_KEY else ""


def configured() -> bool:
    return bool(backend())


def client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY, timeout=120.0)
    return _client


def _won(v: float) -> str:
    return f"{round(v):,}원"


def context(port: dict | None, rules_text: list[str]) -> str:
    """AI 에게 보낼 포트폴리오 요약 (읽기 전용 숫자만)"""
    now = datetime.now(market.KST).strftime("%Y-%m-%d %H:%M")
    k = market.indices.get("kospi") or {}
    lines = [f"[데이터 시각] {now} (한국 시간), 장 {'열림' if market.market_open() else '닫힘'}"]
    if k.get("value") and k.get("prev"):
        lines.append(f"[코스피] {k['value']:,.2f} (전일 대비 {(k['value'] - k['prev']) / k['prev'] * 100:+.2f}%)")
    if not port:
        lines.append("[포트폴리오] 아직 불러오지 못함")
        return "\n".join(lines)
    hs = port["holdings"]
    invest = sum(h["qty"] * h["price"] for h in hs)
    cost = sum(h["qty"] * h["avg"] for h in hs)
    total = invest + port["cash"]
    lines.append(f"[총자산] {_won(total)} = 투자 {_won(invest)} + 현금 {_won(port['cash'])} (현금 {port['cash'] / total * 100 if total else 0:.1f}%)")
    lines.append(f"[평가손익] {_won(invest - cost)} ({(invest - cost) / cost * 100 if cost else 0:+.2f}%), 실현손익 {_won(port.get('realized', 0))}, 배당·이자 {_won(port.get('dividends', 0))}")
    lines.append("[계좌] " + ", ".join(a["name"] + (" (API 연동)" if a.get("linked") else " (수기)") for a in port.get("accounts", [])))
    lines.append("[보유 종목] 이름 | 종류·업종 | 수량 | 평균단가 | 현재가 | 수익률 | 오늘 | 평가금액 | 총자산 중 | 계좌")
    kinds = {"kr": "국내주식", "us": "해외주식", "coin": "코인", "gold": "금현물", "etc": "기타"}
    sectors: dict[str, float] = {}
    for h in sorted(hs, key=lambda x: -x["qty"] * x["price"]):
        amt = h["qty"] * h["price"]
        sectors[h.get("sector") or "기타"] = sectors.get(h.get("sector") or "기타", 0) + amt
        prof = (h["price"] - h["avg"]) / h["avg"] * 100 if h["avg"] else 0
        today = (h["price"] - h["prev"]) / h["prev"] * 100 if h.get("prev") else 0
        accts = ", ".join(f"{a['name']} {a['qty']:g}" for a in h.get("accounts", []))
        lines.append(f"- {h.get('name', h['code'])} | {kinds.get(h.get('asset', 'kr'), '')}·{h.get('sector', '')} | {h['qty']:g} | {_won(h['avg'])} | {_won(h['price'])} | {prof:+.1f}% | {today:+.2f}% | {_won(amt)} | {amt / total * 100 if total else 0:.1f}% | {accts}")
    if sectors:
        lines.append("[업종·종류 비중] " + ", ".join(f"{k2} {v / total * 100:.1f}%" for k2, v in sorted(sectors.items(), key=lambda x: -x[1])))
    lines.append("[걸어 둔 규칙] " + ("; ".join(rules_text) if rules_text else "없음"))
    from . import alerts  # alerts 가 ai 를 부르므로 늦게

    recent = alerts.for_ai()
    lines.append("[최근 24시간 알림 (급등락·거래량·뉴스 제목·공시·규칙)]" + ("\n" + "\n".join("- " + x for x in recent) if recent else " 없음"))
    lines.append("(해외주식·코인·금은 원화로 바꾼 값. 해외 평단은 지금 환율로 환산)")
    return "\n".join(lines)


def _check(b: ChatIn) -> list[dict]:
    if b.investor not in INVESTORS:
        raise HTTPException(400, "관점이 잘못됐습니다")
    if b.review:
        return [{"role": "user", "content": REVIEW}]
    msgs = [m for m in b.messages if m.content.strip()][-12:]  # 최근 대화만
    if not msgs or msgs[-1].role != "user":
        raise HTTPException(400, "질문을 넣어 주세요")
    out = []
    for m in msgs:
        if m.role not in ("user", "assistant") or len(m.content) > 2000:
            raise HTTPException(400, "대화 형식이 잘못됐습니다")
        if out and out[-1]["role"] == m.role:
            out[-1]["content"] += "\n" + m.content
        else:
            out.append({"role": m.role, "content": m.content})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _count_one() -> None:
    day = datetime.now(market.KST).strftime("%Y-%m-%d")
    if _count["day"] != day:
        _count.update(day=day, n=0)
    f = feature.get()
    if f != BOT and pressure() >= 2:
        raise HTTPException(429, limit_block_text())
    if _count["n"] >= config.AI_DAILY_LIMIT:
        raise HTTPException(429, f"오늘 AI 사용 {config.AI_DAILY_LIMIT}번을 다 썼습니다 (backend/.env 의 AI_DAILY_LIMIT)")
    _count["n"] += 1
    _stat_add(f)


@contextlib.contextmanager
def tag(name: str):
    """이 안에서 나가는 AI 호출에 기능 이름을 단다 (한도 분석용: 회의·봇·루틴·…)"""
    tok = feature.set(name)
    try:
        yield
    finally:
        feature.reset(tok)


def _hour_key(t: float) -> str:
    return datetime.fromtimestamp(t, market.KST).strftime("%Y-%m-%dT%H")


def _load_stats() -> None:
    if _stats["loaded"]:
        return
    _stats["loaded"] = True
    try:
        h = json.loads(STATS_FILE.read_text("utf-8")).get("hours")
        _stats["hours"] = h if isinstance(h, dict) else {}
    except (OSError, ValueError, AttributeError):
        pass


def _stat_add(name: str, t: float | None = None) -> None:
    """호출 한 번을 '시 단위 칸'에 센다. 8일이 지난 칸은 버린다"""
    _load_stats()
    t = t or _time()
    h = _stats["hours"].setdefault(_hour_key(t), {})
    h[name] = h.get(name, 0) + 1
    cut = _hour_key(t - 8 * 86400)
    for k in [k for k in _stats["hours"] if k < cut]:
        del _stats["hours"][k]
    try:
        tmp = STATS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"hours": _stats["hours"]}, ensure_ascii=False), "utf-8")
        os.replace(tmp, STATS_FILE)
    except OSError:
        pass


def calls_since(t0: float) -> dict:
    """t0 가 속한 시각부터 지금까지 이 앱이 한 AI 호출 {n, by:{기능: 횟수}}. 시 단위 칸이라 앞쪽은 최대 한 시간 어긋난다"""
    _load_stats()
    cut = _hour_key(t0)
    by: dict[str, int] = {}
    for k, v in _stats["hours"].items():
        if k >= cut:
            for name, n in v.items():
                by[name] = by.get(name, 0) + n
    return {"n": sum(by.values()), "by": dict(sorted(by.items(), key=lambda x: -x[1]))}


def _load_limits() -> None:
    if _lim["loaded"]:
        return
    _lim["loaded"] = True
    try:
        d = json.loads(LIMITS_FILE.read_text("utf-8"))
        _lim["windows"] = d.get("windows") or {}
        _lim["alerted"] = d.get("alerted") or {}
        _lim["at"] = float(d.get("at") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def _save_limits() -> None:
    try:
        tmp = LIMITS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": _lim["at"], "windows": _lim["windows"], "alerted": _lim["alerted"]}, ensure_ascii=False), "utf-8")
        os.replace(tmp, LIMITS_FILE)
    except OSError:
        pass


def _pct(u) -> float | None:
    """사용률. claude 는 0.54 처럼 비율로 주는데, 54 처럼 퍼센트로 와도 읽는다"""
    try:
        v = float(u)
    except (TypeError, ValueError):
        return None
    if v < 0:
        return None
    return round(v * 100 if v <= 1.0 else v, 1)


def _level(w: dict, now: float) -> int:
    """0 여유 · 1 주의(80% 이상) · 2 위험(AI_PAUSE_PCT 이상) · 3 막힘. 초기화 시각이 지난 창은 값을 모르니 0"""
    if w.get("resets") and w["resets"] < now:
        return 0
    if w.get("status") == "rejected":
        return 3
    u = w.get("util")
    if u is not None and u >= config.AI_PAUSE_PCT:
        return 2
    if (u is not None and u >= WARN_PCT) or w.get("status") == "allowed_warning":
        return 1
    return 0


def pressure(now: float | None = None) -> int:
    """마지막으로 읽은 값으로 본 한도 압박. 2 이상이면 실계좌 봇 말고는 AI 를 쉰다"""
    _load_limits()
    now = now or _time()
    return max((_level(w, now) for w in _lim["windows"].values()), default=0)


def _dur(sec: float) -> str:
    sec = max(0, int(sec))
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    if d:
        return f"{d}일 {h}시간" if h else f"{d}일"
    if h:
        return f"{h}시간 {m}분" if m else f"{h}시간"
    return f"{m}분"


def note_limit(info: dict, now: float | None = None) -> list[tuple[int, str]]:
    """rate_limit_event 의 rate_limit_info 를 읽어 둔다. 새로 80%·95%·막힘을 넘은 창이 있으면 [(단계, 알림 글)] 을 돌려준다 (창마다 단계마다 한 번)"""
    if not isinstance(info, dict):
        return []
    _load_limits()
    now = now or _time()
    uw = info.get("unifiedWindows")
    wins = dict(uw) if isinstance(uw, dict) else {}
    t = info.get("rateLimitType")
    if t in WINDOWS and t not in wins:
        wins[t] = {k: info.get(k) for k in ("utilization", "resetsAt", "status")}
    changed = []
    for key, w in wins.items():
        if key not in WINDOWS or not isinstance(w, dict):
            continue
        try:
            resets = int(float(w.get("resetsAt") or 0))
        except (TypeError, ValueError):
            resets = 0
        old = _lim["windows"].get(key) or {}
        rec = {"util": _pct(w.get("utilization")), "resets": resets or old.get("resets", 0), "status": str(w.get("status") or "allowed"), "seen": now}
        if rec["util"] is None and abs(rec["resets"] - old.get("resets", 0)) <= 1800:
            rec["util"] = old.get("util")  # 이번 이벤트에 사용률이 없으면 같은 창의 이전 값을 지킨다
        _lim["windows"][key] = rec
        changed.append(key)
    out: list[tuple[int, str]] = []
    for key in changed:  # 두 창을 다 갱신한 뒤에 글을 만들어야 글에 두 창이 같이 나온다
        rec = _lim["windows"][key]
        lv = _level(rec, now)
        al = _lim["alerted"].get(key) or {}
        if abs(al.get("resets", 0) - rec["resets"]) > 1800:
            al = {"resets": rec["resets"], "level": 0}  # 새 창
        if lv > al.get("level", 0):
            out.append((lv, _alert_text(key, rec, now)))
            al["level"] = lv
        _lim["alerted"][key] = al
    _lim["at"] = now
    _save_limits()
    return out


def limits_view(now: float | None = None) -> dict:
    """화면·텔레그램용: 창마다 사용률, 초기화까지, 지금 속도로 가면 얼마까지 가는지, 이번 창에 이 앱이 한 호출"""
    _load_limits()
    now = now or _time()
    rows = []
    for key, (name, secs) in WINDOWS.items():
        w = _lim["windows"].get(key)
        if not w:
            continue
        resets = int(w.get("resets") or 0)
        live = bool(resets) and resets >= now
        util = w.get("util") if live or not resets else None
        left = (resets - now) if live else None
        pace = None
        if util and left is not None:
            frac = (secs - left) / secs
            if frac >= 0.1:
                pace = round(util / frac)
        rows.append(
            {
                "key": key, "name": name, "pct": util, "status": w.get("status", ""), "level": _level(w, now),
                "resetsAt": datetime.fromtimestamp(resets, market.KST).isoformat(timespec="minutes") if live else "",
                "leftSec": int(left) if left is not None else None, "pace": pace,
                "calls": calls_since(resets - secs) if live else None,
            }
        )
    return {"at": _lim["at"], "windows": rows, "pausePct": config.AI_PAUSE_PCT, "paused": pressure(now) >= 2}


def _calls_text(rows: list[dict]) -> str:
    out = []
    for r in rows:
        c = r.get("calls")
        if c is None:
            continue
        by = " · ".join(f"{k} {v}" for k, v in list(c["by"].items())[:4])
        out.append(f"이번 {r['name']} 창에 이 앱이 {c['n']}번" + (f" ({by})" if by else ""))
    return " / ".join(out)


def limit_line(now: float | None = None) -> str:
    """한 줄 요약 (봇 하루 요약 끝에 붙인다). 읽은 값이 없으면 빈 글"""
    rows = [r for r in limits_view(now)["windows"] if r["pct"] is not None]
    if not rows:
        return ""
    return "AI 한도 " + " · ".join(f"{r['name']} {r['pct']:g}%" + (" ⚠" if r["level"] >= 1 else "") for r in rows)


def limit_text(now: float | None = None) -> str:
    """여러 줄 분석: 사용률과 초기화, 지금 속도 예상, 이 앱의 호출 내역"""
    v = limits_view(now)
    rows = [r for r in v["windows"] if r["pct"] is not None or r["status"] == "rejected"]
    if not rows:
        return ""
    lines = ["AI 한도 (이 구독을 쓰는 모든 작업의 합)"]
    for r in rows:
        left = f" · {_dur(r['leftSec'])} 뒤 초기화" if r["leftSec"] is not None else ""
        pct = f"{r['pct']:g}%" if r["pct"] is not None else "막힘"
        lines.append(f"{r['name']} {pct}{left}")
        if r["pace"] is not None and r["pace"] >= 100 and r["status"] != "rejected":
            lines.append(f"  지금 속도면 초기화 전에 약 {r['pace']}% 까지 갈 수 있음")
    ct = _calls_text(rows)
    if ct:
        lines.append(ct)
    if v["paused"]:
        lines.append(f"{v['pausePct']:g}% 를 넘어 실계좌 봇의 판단만 남기고 개미 회의·대화·루틴은 쉽니다")
    return "\n".join(lines)


def _alert_text(key: str, rec: dict, now: float) -> str:
    name = WINDOWS[key][0]
    lv = _level(rec, now)
    if lv >= 3:
        head = f"[AI 한도] {name} 한도가 막혔습니다"
    elif rec["util"] is not None:
        head = f"[AI 한도] {name} 한도 {rec['util']:g}% 를 넘었습니다"
    else:
        head = f"[AI 한도] {name} 한도 경고"
    body = limit_text(now)
    return head + ("\n" + body if body else "")


def limit_block_text() -> str:
    rows = [r for r in limits_view()["windows"] if r["level"] >= 2]
    r = rows[0] if rows else None
    why = f"{r['name']} 한도 {r['pct']:g}%" if r and r["pct"] is not None else "사용 한도"
    left = f" ({_dur(r['leftSec'])} 뒤 초기화)" if r and r["leftSec"] is not None else ""
    return f"Claude {why}{left} 라서 실계좌 봇 말고는 AI 를 쉽니다"


def _on_limit_event(info: dict) -> None:
    try:
        alerts = note_limit(info)
    except Exception:  # noqa: BLE001 - 한도를 읽다 실패해도 답은 그대로 간다
        return
    if on_limit is None:
        return
    for lv, text in alerts:
        try:
            t = asyncio.get_running_loop().create_task(on_limit(lv, text))
        except RuntimeError:
            continue
        _tasks.add(t)
        t.add_done_callback(_tasks.discard)


HARNESS_RESERVE = 30  # 하네스 판단 몫으로 남겨 두는 호출 수. 대화·루틴은 하루 한도가 이만큼 남으면 쉰다 (자산 보호가 먼저)


def usage() -> dict:
    """오늘 AI 호출 사용량 (하네스·알림·대화·루틴 모두 같은 한도)"""
    day = datetime.now(market.KST).strftime("%Y-%m-%d")
    if _count["day"] != day:
        _count.update(day=day, n=0)
    left = max(0, config.AI_DAILY_LIMIT - _count["n"])
    return {"day": day, "used": _count["n"], "limit": config.AI_DAILY_LIMIT, "left": left, "reserve": HARNESS_RESERVE, "optionalLeft": max(0, left - HARNESS_RESERVE)}


def budget_ok(reserve: int = HARNESS_RESERVE) -> bool:
    return usage()["left"] > reserve


async def ask_optional(system: str, prompt: str, max_tokens: int = 1500) -> str:
    """대화·루틴처럼 없어도 되는 AI 호출. 하루 한도에서 하네스 몫을 남기고 멈춘다 (하네스 호출은 ask_system 으로 한도 끝까지)"""
    if not budget_ok():
        u = usage()
        raise HTTPException(429, f"오늘 AI 호출이 {u['left']}번 남아, 하네스 판단을 위해 대화와 루틴은 쉽니다 (하루 {u['limit']}번 중 하네스 몫 {u['reserve']}번)")
    return await ask_system(system, prompt, max_tokens)


async def answer(b: ChatIn, ctx: str) -> AsyncIterator[str]:
    """글자가 생기는 대로 내보낸다 (화면에 바로 찍힘)"""
    msgs = _check(b)
    _count_one()
    system = [
        {"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"[사용자가 고른 관점] {INVESTORS[b.investor]}\n\n[사용자 포트폴리오]\n{ctx}"},
    ]

    if backend() == "claude-code":
        return _claude_code(system[0]["text"] + "\n\n" + system[1]["text"], msgs)

    async def gen() -> AsyncIterator[str]:
        try:
            async with client().beta.messages.stream(
                model=config.AI_MODEL,
                max_tokens=4000,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # 거절되면 서버가 다른 모델로 이어 받음
                system=system,
                messages=msgs,
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
                if final.stop_reason == "refusal":
                    yield "\n\n(이 질문에는 답할 수 없다고 했습니다. 다르게 물어봐 주세요.)"
                elif final.stop_reason == "max_tokens":
                    yield "\n\n(답이 길어 중간에 끊겼습니다.)"
        except anthropic.AuthenticationError:
            yield "\n[AI 키가 맞지 않습니다. backend/.env 의 ANTHROPIC_API_KEY 를 확인해 주세요]"
        except anthropic.RateLimitError:
            yield "\n[AI 사용량 한도에 걸렸습니다. 잠시 뒤 다시 해 주세요]"
        except anthropic.APIStatusError as e:
            yield f"\n[AI 서버 오류 {e.status_code}: {e.message}]"
        except anthropic.APIConnectionError:
            yield "\n[AI 서버에 연결하지 못했습니다]"

    return gen()


# ---------- Claude Code (claude -p) ----------
def _prompt(msgs: list[dict]) -> str:
    """대화를 한 덩어리 글로 (claude -p 는 질문 하나를 받는다)"""
    if len(msgs) == 1:
        return msgs[0]["content"]
    past = "\n".join(("사용자: " if m["role"] == "user" else "AI: ") + m["content"] for m in msgs[:-1])
    return f"[지금까지 대화]\n{past}\n\n[지금 질문]\n{msgs[-1]['content']}"


async def _claude_code(system: str, msgs: list[dict], session: str | None = None, resume: bool = False) -> AsyncIterator[str]:
    """session 이 있으면 그 Claude Code 세션을 만들거나(resume False) 이어 쓴다(True). 없으면 남기지 않는 한 번짜리 (비서만 세션을 쓴다)"""
    work = config.DATA / "ai-work"  # 빈 폴더에서 돌린다 (프로젝트 파일·설정을 읽지 않게)
    work.mkdir(exist_ok=True)
    env = {**os.environ, "DISABLE_AUTOUPDATER": "1", "DISABLE_TELEMETRY": "1"}
    if config.CLAUDE_CODE_OAUTH_TOKEN:
        # 서버: 구독 토큰으로 인증하고, 설정 파일은 앱이 쓸 수 있는 data/ 안에 둔다
        env["CLAUDE_CODE_OAUTH_TOKEN"] = config.CLAUDE_CODE_OAUTH_TOKEN
        env["CLAUDE_CONFIG_DIR"] = str(config.DATA / "claude")
    args = [
        claude_bin(), "-p",
        "--output-format", "stream-json", "--include-partial-messages", "--verbose",
        "--tools", "",  # 도구 없음: 파일·명령·주문 아무것도 못 한다
        "--strict-mcp-config", *(["--resume" if resume else "--session-id", session] if session else ["--no-session-persistence"]), "--setting-sources", "",
        "--model", config.AI_MODEL,
        "--system-prompt", system,
    ]
    proc = await asyncio.create_subprocess_exec(*args, cwd=str(work), env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=2**22)
    proc.stdin.write(_prompt(msgs).encode())
    await proc.stdin.drain()
    proc.stdin.close()
    got = False
    try:
        while True:
            try:
                line = await asyncio.wait_for(proc.stdout.readline(), timeout=180)
            except asyncio.TimeoutError:
                yield "\n[AI 답이 너무 오래 걸려 멈췄습니다]"
                break
            if not line:
                break
            try:
                d = json.loads(line)
            except ValueError:
                continue
            t = d.get("type")
            ev = d.get("event") or {}
            if t == "stream_event" and ev.get("type") == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                got = True
                yield ev["delta"]["text"]
            elif t == "rate_limit_event":
                _on_limit_event(d.get("rate_limit_info") or {})
            elif t == "result":
                if d.get("is_error") or d.get("subtype") != "success":
                    msg = str(d.get("result") or d.get("subtype") or "")
                    if "login" in msg.lower() or "auth" in msg.lower() or "token" in msg.lower():
                        yield "\n[Claude Code 로그인이 필요합니다. backend/.env 의 CLAUDE_CODE_OAUTH_TOKEN 을 확인해 주세요]"
                    else:
                        yield f"\n[AI 오류: {msg[:200]}]"
                elif not got and d.get("result"):
                    yield d["result"]  # 조각이 안 왔으면 최종 글로
        if proc.returncode is None:
            await asyncio.wait_for(proc.wait(), timeout=10)
        if proc.returncode and not got:
            err = (await proc.stderr.read()).decode(errors="replace")[-300:]
            yield f"\n[Claude Code 실행 실패: {err.strip() or proc.returncode}]"
    finally:
        if proc.returncode is None:
            proc.kill()


# ---------- 한 번 묻고 글 전체를 받기 (지킴이·텔레그램) ----------
async def ask_once(prompt: str, ctx: str) -> str:
    """하루 한도(AI_DAILY_LIMIT)에 같이 센다. ctx 는 포트폴리오 요약 (없으면 빈 글)"""
    _count_one()
    system = SYSTEM + ("\n\n[사용자 포트폴리오]\n" + ctx if ctx else "")
    msgs = [{"role": "user", "content": prompt}]
    if backend() == "claude-code":
        out = []
        async for t in _claude_code(system, msgs):
            out.append(t)
        return "".join(out)
    r = await client().messages.create(model=config.AI_MODEL, max_tokens=1200, system=system, messages=msgs)
    return "".join(b.text for b in r.content if b.type == "text")


async def ask_system(system: str, prompt: str, max_tokens: int = 1500) -> str:
    """지시문을 따로 주는 한 번짜리 질문 (가상 하네스의 매매 판단). 도구 없음, 하루 한도에 같이 센다"""
    _count_one()
    msgs = [{"role": "user", "content": prompt}]
    if backend() == "claude-code":
        out = []
        async for t in _claude_code(system, msgs):
            out.append(t)
        return "".join(out)
    r = await client().messages.create(model=config.AI_MODEL, max_tokens=max_tokens, system=system, messages=msgs)
    return "".join(b.text for b in r.content if b.type == "text")


# ---------- 알림 요약 (alerts 가 사건이 있을 때만 부른다) ----------
BRIEF = """방금 아래 알림이 생겼다. 위 포트폴리오 숫자를 근거로 꼭 세 줄로 답해라. 줄마다 '- '로 시작, 한 줄은 한 문장.
1) 무슨 일인지 (알림에 있는 사실만. 뉴스는 제목만 있으니 본문을 지어내지 말 것)
2) 내 포트폴리오에 주는 영향 (그 종목 비중, 오늘 손익 같은 숫자로)
3) 지금 확인해 볼 것 (사라·팔라는 말 없이)

[알림]
"""


async def brief(events: list[str], ctx: str) -> str:
    """알림 묶음을 세 줄로. 하루 한도(AI_DAILY_LIMIT)에 같이 센다"""
    _count_one()
    system = SYSTEM + "\n\n[사용자 포트폴리오]\n" + ctx
    msgs = [{"role": "user", "content": BRIEF + "\n".join(events)}]
    if backend() == "claude-code":
        out = []
        async for t in _claude_code(system, msgs):
            out.append(t)
        return "".join(out)
    r = await client().messages.create(model=config.AI_MODEL, max_tokens=800, system=system, messages=msgs)
    return "".join(b.text for b in r.content if b.type == "text")

"""텔레그램으로 무엇을 보낼지 정하는 곳 (2026-12-03 사용자: 뉴스는 이제 그만, 정말 중요한 일만 텔레그램으로).

- 텔레그램으로 알리는 모든 곳은 `notify.send(종류, 글, …)` 를 부른다. 종류가 꺼져 있으면 보내지 않고 기록만 남긴다.
  앱 알림함·활동 기록에는 그대로 남으므로 잃는 것은 없다. (사용자가 보낸 말에 대한 답과 연결 시험은 이 길을 안 거치고 바로 간다)
- 잠금(locked) 종류는 개별로 끌 수 없다: 돈이 걸린 일(규칙 발동, 봇 정지·손실 경고)과 보안. 전체 끄기만 비밀번호로 가능하다.
- 기본값은 "정말 중요한 것만": 돈·보안·큰 변동·검증 통과. 뉴스·공시·거래량·가상 계좌 소식은 앱에만 남긴다.
- 무엇을 보냈고 무엇을 앱에만 남겼는지 data/notify_log.jsonl 에 남겨 설정 화면에서 보여 준다 (믿을 수 있게).
"""

import json
import os
from collections import deque
from datetime import datetime

from fastapi import HTTPException

from . import activity, config, market, settings as app_settings, telegram

FILE = config.DATA / "notify_settings.json"
LOG = config.DATA / "notify_log.jsonl"

# 묶음 이름 → 이 묶음에 속하는 종류들 (화면 순서)
GROUPS = ["돈이 걸린 일", "보안", "시장 소식", "개미와 팀", "자산 지킴이"]
CATS: list[dict] = [
    {"key": "bot_halt", "group": "돈이 걸린 일", "label": "실계좌 봇 정지·손실 경고", "default": True, "locked": True, "desc": "하루·누적 손실 한도, 연속 손실, 주문·시세 오류로 봇이 멈추거나 쉴 때", "sample": "[봇] 정지: 오늘 평가 손실 -10,000원이 하루 한도에 닿음"},
    {"key": "bot_order", "group": "돈이 걸린 일", "label": "실계좌 봇이 낸 주문", "default": True, "locked": False, "desc": "봇이 진짜 주문을 내거나 청산했을 때 ([봇 정지] 단추가 붙음)", "sample": "[봇] 매수 접수 · KODEX 200 2주 · 손절 -2.0% · 목표 +3.0%"},
    {"key": "bot_report", "group": "돈이 걸린 일", "label": "실계좌 봇 하루 요약·모드 바꿈", "default": True, "locked": False, "desc": "장 마감 뒤 하루 결과와, 꺼짐·주문 멈춤·자동을 바꿨을 때 (소리 없이)", "sample": "[봇] 오늘 요약 · 평가 손익 +1,200원 · 주문 4번"},
    {"key": "rule_fired", "group": "돈이 걸린 일", "label": "내 매매 규칙 발동", "default": True, "locked": True, "desc": "손절·익절 규칙이 걸렸을 때. 확인형은 5분 안에 눌러야 해서 꼭 와야 합니다", "sample": "규칙 발동 (확인 후 주문): 삼성전자 -5% 이면 전량 매도"},
    {"key": "security", "group": "보안", "label": "로그인 잠금·복구 코드 사용·승인 요청", "default": True, "locked": True, "desc": "비밀번호 실패로 잠겼거나, 복구 코드로 들어왔거나, 로그인 승인을 물을 때", "sample": "[개미레인저] 로그인 실패 5번 → 10분 잠금"},
    {"key": "move_big", "group": "시장 소식", "label": "보유 종목 큰 급락·급등", "default": True, "locked": False, "desc": "정한 분 사이에 아래 기준 % 이상 움직였을 때만", "sample": "삼성전자 5분 사이 -9.2% (88,100원)", "threshold": "moveTgPct"},
    {"key": "day_big", "group": "시장 소식", "label": "내 자산 오늘 손익이 크게 움직임", "default": True, "locked": False, "desc": "오늘 손익이 아래 기준 % 이상일 때만", "sample": "내 자산 오늘 -6.40% (-1,230,000원)", "threshold": "dayTgPct"},
    {"key": "move", "group": "시장 소식", "label": "보유 종목 급등락 (앱 기준 이상 전부)", "default": False, "locked": False, "desc": "앱 알림함 기준(기본 5분 3%)을 넘은 모든 움직임", "sample": "삼성전자 5분 사이 -3.6% (96,500원)"},
    {"key": "day", "group": "시장 소식", "label": "오늘 손익 단계 알림 전부", "default": False, "locked": False, "desc": "오늘 손익이 3%, 6%, 9% … 단계를 넘을 때마다", "sample": "내 자산 오늘 +3.10%"},
    {"key": "volume", "group": "시장 소식", "label": "거래량 급증", "default": False, "locked": False, "desc": "최근 5분 거래량이 평소의 몇 배일 때", "sample": "SK하이닉스 거래량 급증: 최근 5분 31만주"},
    {"key": "news", "group": "시장 소식", "label": "보유 종목 뉴스", "default": False, "locked": False, "desc": "보유 종목의 새 뉴스 제목. 앱 알림함에는 계속 쌓입니다", "sample": "삼성전자: ○○ 발표"},
    {"key": "disclosure", "group": "시장 소식", "label": "보유 종목 공시", "default": False, "locked": False, "desc": "보유 국내 종목의 새 공시 (DART)", "sample": "삼성전자 공시: 주요사항보고서"},
    {"key": "team_ready", "group": "개미와 팀", "label": "모의 팀이 검증 기준을 다 채움", "default": True, "locked": False, "desc": "실전 투입을 생각해 볼 만한 팀이 생겼을 때 한 번", "sample": "[팀] 균형 5인이 검증 기준을 모두 채웠습니다"},
    {"key": "ai_limit", "group": "개미와 팀", "label": "Claude 사용 한도 경고", "default": True, "locked": False, "desc": "5시간·주간 한도가 80%, 95% 를 넘거나 막혔을 때 (한도 창마다 단계마다 한 번)", "sample": "[AI 한도] 5시간 한도 82% 를 넘었습니다 · 2시간 10분 뒤 초기화"},
    {"key": "ant_routine", "group": "개미와 팀", "label": "개미 루틴 결과", "default": True, "locked": False, "desc": "루틴마다 '텔레그램으로도'를 켠 것만 옵니다 (이 스위치는 그 전체 허용)", "sample": "[버핏 개미 · 아침 점검] ..."},
    {"key": "paper", "group": "개미와 팀", "label": "가상 계좌 마감 보고·손절·정지", "default": False, "locked": False, "desc": "진짜 돈이 아닌 가상 계좌의 하루 보고와 손절", "sample": "[가상 하네스] 국내 장 마감 보고"},
    {"key": "hq", "group": "개미와 팀", "label": "운용 본부 보고", "default": False, "locked": False, "desc": "매주 토요일 본부가 가상 계좌를 조정한 결과", "sample": "[운용 본부] 성적이 좋은 팀에 200만원을 더 맡겼습니다"},
    {"key": "bot_watch", "group": "개미와 팀", "label": "주문 멈춤(가상 장부) 중인 봇 소식", "default": False, "locked": False, "desc": "진짜 주문 없이 가상 장부로 돌 때의 주문·정지·요약", "sample": "[주문 멈춤] 매수 접수 · TIGER 200 3주"},
    {"key": "guard", "group": "자산 지킴이", "label": "자산 지킴이 질문·위험 알림", "default": True, "locked": False, "desc": "내 기준을 묻거나, 쏠림·손절선 같은 위험을 알릴 때", "sample": "[지킴이] 한 종목이 전체의 53% 입니다"},
]
BY_KEY = {c["key"]: c for c in CATS}
DEFAULTS = {"on": True, "quietNight": True, "moveTgPct": 8.0, "dayTgPct": 5.0, "cats": {}}
RANGES = {"moveTgPct": (1.0, 50.0), "dayTgPct": (1.0, 50.0)}
# 알림 종류(alerts.py 의 kind) → 이 순서로 켜진 종류를 찾는다. 큰 변동은 별도 종류를 먼저 본다
EVENT_BIG = {"move": ("move_big", "moveTgPct"), "day": ("day_big", "dayTgPct")}

recent: deque[dict] = deque(maxlen=300)
_loaded = {"log": False}


# ---------- 설정 ----------
def settings() -> dict:
    try:
        d = json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError):
        d = {}
    cats = {c["key"]: bool((d.get("cats") or {}).get(c["key"], c["default"])) for c in CATS}
    for c in CATS:
        if c["locked"]:
            cats[c["key"]] = True
    out = {**DEFAULTS, **{k: d[k] for k in ("on", "quietNight", "moveTgPct", "dayTgPct") if k in d}}
    out["cats"] = cats
    return out


def _write(d: dict) -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, FILE)


def save(new: dict, password: str = "") -> dict:
    """바꾼 것 {이름: (전, 후)} 을 돌려준다. 전체 끄기만 비밀번호가 필요하다 (켜 두는 쪽으로는 비밀번호 없이)"""
    old = settings()
    cur = dict(old)
    for k in ("on", "quietNight"):
        if k in new:
            cur[k] = bool(new[k])
    for k, (lo, hi) in RANGES.items():
        if k in new:
            try:
                v = float(new[k])
            except (TypeError, ValueError):
                raise HTTPException(400, f"{k} 는 숫자여야 합니다") from None
            if not lo <= v <= hi:
                raise HTTPException(400, f"기준 %는 {lo:g}~{hi:g} 사이여야 합니다")
            cur[k] = round(v, 2)
    cats = dict(old["cats"])
    for k, v in (new.get("cats") or {}).items():
        meta = BY_KEY.get(k)
        if meta is None:
            raise HTTPException(400, f"없는 알림 종류입니다: {k}")
        if meta["locked"] and not v:
            raise HTTPException(400, f"'{meta['label']}' 은 끌 수 없습니다 (돈과 보안이 걸린 알림). 전체를 끄려면 '텔레그램 알림 전체'를 끄세요")
        cats[k] = bool(v)
    cur["cats"] = cats
    if old["on"] and not cur["on"]:
        app_settings.check_password(password)  # 돈·보안 알림까지 모두 끄는 것이라 비밀번호
    changed = {}
    for k in ("on", "quietNight", "moveTgPct", "dayTgPct"):
        if old[k] != cur[k]:
            changed[k] = (old[k], cur[k])
    for k in cats:
        if old["cats"][k] != cats[k]:
            changed[k] = (old["cats"][k], cats[k])
    _write({k: cur[k] for k in ("on", "quietNight", "moveTgPct", "dayTgPct")} | {"cats": {k: v for k, v in cats.items() if not BY_KEY[k]["locked"]}})
    if changed:
        names = {"on": "텔레그램 전체", "quietNight": "밤 무음", "moveTgPct": "큰 급락·급등 기준", "dayTgPct": "오늘 손익 기준"} | {c["key"]: c["label"] for c in CATS}
        activity.log("setting", "텔레그램 알림 바꿈: " + ", ".join(f"{names[k]} {a} → {b}" for k, (a, b) in changed.items()), by="화면")
    return changed


# ---------- 기록 ----------
def _now() -> datetime:
    return datetime.now(market.KST)


def _load_log() -> None:
    if _loaded["log"]:
        return
    _loaded["log"] = True
    try:
        lines = LOG.read_text("utf-8").splitlines()
    except OSError:
        return
    for line in lines[-300:]:
        try:
            recent.append(json.loads(line))
        except ValueError:
            continue
    if len(lines) > 2000:  # 파일이 너무 길어지지 않게 앞쪽을 버린다
        try:
            LOG.write_text("\n".join(lines[-500:]) + "\n", "utf-8")
        except OSError:
            pass


def record(cat: str, text: str, sent: bool, why: str = "") -> None:
    _load_log()
    rec = {"at": _now().isoformat(timespec="seconds"), "cat": cat, "text": " ".join(str(text).split())[:160], "sent": bool(sent), "why": why}
    recent.append(rec)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---------- 보낼지 정하기 ----------
def quiet_now() -> bool:
    h = _now().hour
    return settings()["quietNight"] and (h >= 23 or h < 7)


def allowed(cat: str) -> tuple[bool, str]:
    """이 종류를 지금 텔레그램으로 보내도 되나. (보내도 됨, 안 보내는 이유)"""
    meta = BY_KEY.get(cat)
    s = settings()
    if not s["on"]:
        return False, "텔레그램 알림 전체가 꺼져 있음"
    if not telegram.configured():
        return False, "텔레그램 봇이 연결돼 있지 않음"
    if meta is None:
        return True, ""  # 모르는 종류(오타)는 막지 않는다. 시험이 이런 호출이 없는지 확인한다
    if meta["locked"]:
        return True, ""
    if not s["cats"].get(cat, meta["default"]):
        return False, "앱에만 남김 (텔레그램 알림 설정에서 꺼져 있음)"
    return True, ""


def for_event(e: dict) -> tuple[str, bool, str]:
    """알림 사건 하나(alerts.py 의 kind) → (종류, 보낼까, 안 보내는 이유). 큰 변동은 큰 변동 종류가 켜져 있으면 기준 이상일 때 보낸다"""
    kind = e.get("kind", "")
    if kind == "test":
        ok, why = (False, "텔레그램 알림 전체가 꺼져 있음") if not settings()["on"] else (telegram.configured(), "" if telegram.configured() else "텔레그램 봇이 연결돼 있지 않음")
        return "test", ok, why
    cands: list[str] = []
    big = EVENT_BIG.get(kind)
    val = e.get("val")
    if big and val is not None and abs(val) >= settings()[big[1]]:
        cands.append(big[0])
    cands.append({"rule": "rule_fired"}.get(kind, kind))
    why = ""
    for c in cands:
        ok, w = allowed(c)
        if ok:
            return c, True, ""
        why = why or w
    return cands[0], False, why


async def send(cat: str, text: str, buttons: list | None = None, silent: bool = False) -> int:
    """종류가 켜져 있으면 텔레그램으로 보내고 message_id 를, 꺼져 있으면 0 을 돌려준다. 보내지 못하면 RuntimeError (telegram.send 와 같게)"""
    ok, why = allowed(cat)
    if not ok:
        record(cat, text, False, why)
        return 0
    meta = BY_KEY.get(cat) or {}
    if not meta.get("locked") and quiet_now():
        silent = True
    try:
        mid = await telegram.send(text, buttons, silent)
    except RuntimeError as e:
        record(cat, text, False, f"보내지 못함: {e}")
        raise
    record(cat, text, True)
    return mid


async def tell(cat: str, text: str, buttons: list | None = None, silent: bool = False) -> None:
    """send 와 같지만 실패해도 부른 쪽을 막지 않는다 (telegram.notify 와 같은 쓰임)"""
    try:
        await send(cat, text, buttons, silent)
    except Exception as e:  # noqa: BLE001 - 알림이 안 가도 본 일은 계속된다
        telegram.last_error = f"{telegram.now_text()} {e.__class__.__name__}: {e}"


# ---------- 화면 ----------
def view(limit: int = 40) -> dict:
    _load_log()
    s = settings()
    today = _now().strftime("%Y-%m-%d")
    count: dict[str, dict] = {}
    for r in recent:
        if r["at"].startswith(today):
            c = count.setdefault(r["cat"], {"sent": 0, "held": 0})
            c["sent" if r["sent"] else "held"] += 1
    groups = []
    for g in GROUPS:
        items = []
        for c in CATS:
            if c["group"] != g:
                continue
            items.append({"key": c["key"], "label": c["label"], "desc": c["desc"], "sample": c["sample"], "locked": c["locked"], "on": s["cats"][c["key"]], "default": c["default"], "threshold": c.get("threshold"), "today": count.get(c["key"], {"sent": 0, "held": 0})})
        groups.append({"name": g, "cats": items})
    names = {c["key"]: c["label"] for c in CATS} | {"test": "시험"}
    log = [{**r, "label": names.get(r["cat"], r["cat"])} for r in list(recent)[-limit:][::-1]]
    return {
        "on": s["on"], "quietNight": s["quietNight"], "moveTgPct": s["moveTgPct"], "dayTgPct": s["dayTgPct"],
        "configured": telegram.configured(), "groups": groups, "log": log,
        "todaySent": sum(v["sent"] for v in count.values()), "todayHeld": sum(v["held"] for v in count.values()),
    }

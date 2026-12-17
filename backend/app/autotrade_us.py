"""실계좌 미국 봇 (2026-12-03 사용자: 해외주식 거래도 해야지, 야간에도).

autotrade.py(국내 봇)와 같은 생각을 미국 정규장에 맞춘 작은 버전이다: 개미 팀이 판단하고, 사용자가 정한 한도 안에서,
하루 안에 사고팔고, 마감 전에 전량 정리한다.
- 꺼짐이 기본이다. 주문 멈춤(가상 장부)로 먼저 보고, 자동으로 올리는 것만 비밀번호 + 시작 전 점검을 거친다.
  켜고 끄는 것은 사용자가 직접 한다 (코드·AI 가 켜지 않는다)
- 국내 봇과 상태·한도·장부가 완전히 따로다 (data/autotrade_us.json). 이 파일은 autotrade.py 를 가져오지 않는다 (국내 봇은 그대로)
- 단위는 달러, 시계는 뉴욕 정규장 09:30~16:00 (조기 폐장일 13:00). 한국 시간으로는 겨울 23:30~06:00, 서머타임 22:30~05:00
- 안전장치는 국내 봇과 같은 모양: 하루 손실 한도(전량 청산 + 그날 정지) · 누적 손실 한도(정지 + 비밀번호로만 재개) · 주문 연속 실패 정지 ·
  잔고·시세를 못 받으면 정지 · 손절·목표 · 마감 전 전량 청산 · 시세를 못 받는 종목 정리
- 개미는 글(주문안)만 쓴다. 주문은 broker_us.py → usorders.place 를 지나 기존 주문 검사와 전역 한도를 그대로 받는다
- 한투 미국 주문·잔고·호가 응답으로는 아직 시험하지 못했다 (가짜 장부와 가짜 창구로만 시험). 처음에는 반드시 주문 멈춤로 며칠 본 뒤 올린다
"""

import asyncio
import json
import math
import os
import re
import time
from datetime import datetime

from fastapi import HTTPException

from . import activity, ai, ants, broker_us as brk, config, harness, holidays, market, members, notify as pol, prices, settings, telegram, views
from .kis import URGENT

FILE = config.DATA / "autotrade_us.json"
KST = market.KST
MODES = {"off": "꺼짐", "watch": "주문 멈춤", "live": "자동"}
DATA_FAIL_STOP = 4  # 잔고·시세를 이만큼 연속으로 못 받으면 정지 (약 2분)
BLIND_MISS = 4  # 보유 종목 시세를 이만큼 연속으로 못 받으면 그 종목은 정리
KILL_CONFIRM = 2  # 손실 한도(하루·누적)는 연속 두 바퀴(약 1분) 확인돼야 발동한다 (잔고가 한 순간 어긋나 보이는 것에 속지 않으려고)
OPEN_MIN = 570  # 뉴욕 09:30

# ---------- 한도표 (달러) ----------
# (키, 이름, 단위, 묶음, 최소, 최대, 칸, 종류)
FIELDS: list[tuple] = [
    ("capital", "운용금", "달러", "자본·크기", 20, 10_000, 10, "float"),
    ("maxPosUsd", "종목당·한 번 매수 최대", "달러", "자본·크기", 5, 5_000, 5, "float"),
    ("maxOpenPos", "동시에 갖는 종목", "개", "자본·크기", 1, 5, 1, "int"),
    ("minCashUsd", "항상 남길 현금", "달러", "자본·크기", 0, 2_000, 5, "float"),
    ("riskPerTradePct", "거래 하나가 잃어도 되는 최대 (운용금 대비)", "%", "거래 하나", 0.1, 2.0, 0.1, "float"),
    ("stopPct", "손절 (진입가 대비, 개미는 이보다 좁게만)", "%", "거래 하나", 0.5, 5.0, 0.1, "float"),
    ("targetPct", "기본 목표 (개미가 따로 정하면 그 값)", "%", "거래 하나", 0.5, 10.0, 0.1, "float"),
    ("maxHoldMin", "최대 보유 시간", "분", "거래 하나", 15, 390, 5, "int"),
    ("maxBuysDay", "하루 매수", "번", "하루", 1, 10, 1, "int"),
    ("maxOrdersDay", "하루 주문 (손절·청산 포함)", "번", "하루", 2, 40, 1, "int"),
    ("dailyLossUsd", "하루 손실 한도 (평가 기준)", "달러", "하루", 1, 1_000, 1, "float"),
    ("softPct", "경고선 (하루 한도의 몇 %)", "%", "하루", 10, 90, 5, "int"),
    ("ddUsd", "고점 대비 누적 손실 한도", "달러", "누적", 2, 5_000, 1, "float"),
    ("noBuyAfterOpenMin", "개장 뒤 몇 분은 새 매수 없음", "분", "시간", 0, 60, 5, "int"),
    ("noBuyBeforeCloseMin", "마감 몇 분 전부터 새 매수 없음", "분", "시간", 15, 180, 5, "int"),
    ("flatBeforeCloseMin", "마감 몇 분 전부터 전량 청산", "분", "시간", 5, 90, 5, "int"),
    ("decideEveryMin", "판단 간격", "분", "시간", 5, 60, 5, "int"),
    ("priceBandPct", "주문 가격이 현재가에서 벗어나도 되는 폭", "%", "안전장치", 0.2, 3.0, 0.1, "float"),
    ("maxSpreadPct", "호가 차이가 이보다 크면 안 삼", "%", "안전장치", 0.05, 2.0, 0.05, "float"),
    ("slipPct", "지정가를 호가보다 양보하는 폭 (바로 체결되게)", "%", "안전장치", 0.0, 1.0, 0.05, "float"),
    ("failStop", "주문 연속 실패 몇 번이면 정지", "번", "안전장치", 2, 10, 1, "int"),
    ("buyTimeoutMin", "안 체결된 주문 취소까지", "분", "안전장치", 1, 30, 1, "int"),
]
DEFAULT_LIMITS: dict = {
    "capital": 200.0, "maxPosUsd": 80.0, "maxOpenPos": 2, "minCashUsd": 10.0, "riskPerTradePct": 0.8, "stopPct": 2.0, "targetPct": 3.0, "maxHoldMin": 180,
    "maxBuysDay": 3, "maxOrdersDay": 10, "dailyLossUsd": 6.0, "softPct": 50, "ddUsd": 30.0,
    "noBuyAfterOpenMin": 10, "noBuyBeforeCloseMin": 45, "flatBeforeCloseMin": 20, "decideEveryMin": 15,
    "priceBandPct": 1.0, "maxSpreadPct": 0.4, "slipPct": 0.15, "failStop": 3, "buyTimeoutMin": 3,
}
assert set(DEFAULT_LIMITS) == {f[0] for f in FIELDS}


def clean_limits(new: dict, base: dict | None = None) -> dict:
    """한도표를 검사해 완성본을 돌려준다. 범위 밖·앞뒤가 안 맞는 값은 ValueError (한국어 이유)"""
    out = dict(base or DEFAULT_LIMITS)
    for key, label, unit, _grp, lo, hi, _step, kind in FIELDS:
        if key not in (new or {}):
            continue
        try:
            x = float(new[key])
        except (TypeError, ValueError):
            raise ValueError(f"{label}: 숫자여야 합니다") from None
        if not (lo <= x <= hi):
            raise ValueError(f"{label}: {lo:,}~{hi:,}{unit} 사이여야 합니다")
        out[key] = int(round(x)) if kind == "int" else round(x, 2)
    if out["maxPosUsd"] > out["capital"]:
        raise ValueError("종목당 한도가 운용금보다 클 수 없습니다")
    if out["minCashUsd"] >= out["capital"]:
        raise ValueError("남길 현금이 운용금보다 작아야 합니다")
    if out["dailyLossUsd"] > out["ddUsd"]:
        raise ValueError("하루 손실 한도는 누적 손실 한도보다 클 수 없습니다")
    if out["flatBeforeCloseMin"] >= out["noBuyBeforeCloseMin"]:
        raise ValueError("전량 청산 시작(마감 전 분)은 신규 매수 마감(마감 전 분)보다 늦어야 합니다")
    if out["maxOrdersDay"] < out["maxBuysDay"] * 2:
        raise ValueError("하루 주문은 하루 매수의 2배 이상이어야 합니다 (사고 나면 팔 주문이 필요합니다)")
    return out


# ---------- 상태 ----------
data: dict = {}
_order_lock = asyncio.Lock()  # 주문을 내고 상태를 고치는 동안만 잡는다 (AI 를 기다리는 동안은 안 잡음: 손절이 막히면 안 된다)
_deciding = {"on": False}


def _fresh() -> dict:
    return {
        "mode": "off", "limits": dict(DEFAULT_LIMITS), "team": [], "teamFrom": "", "teamAt": "",
        "halt": None,  # {"kind": "day"|"bot", "at", "why", "flat"}
        "day": {"day": "", "start": None, "orders": 0, "buys": 0, "soft": False, "realized": 0.0, "closed": 0},
        "peak": 0.0, "fails": 0, "dataFails": 0, "hits": 0, "liveDays": [],
        "pos": {}, "intent": {}, "closing": {}, "miss": {}, "orders": [], "decisions": [], "debate": {}, "lastDecide": 0.0,
        "history": [], "intraday": {"day": "", "pts": []}, "shadow": None, "last": {}, "stats": {"n": 0, "win": 0, "pnl": 0.0}, "report": {}, "lastError": "", "changed": [],
    }


def load() -> dict:
    if data:
        return data
    try:
        d = json.loads(FILE.read_text("utf-8"))
    except (OSError, ValueError):
        d = {}
    base = _fresh()
    base.update({k: v for k, v in d.items() if k in base})
    base["limits"] = {**DEFAULT_LIMITS, **(base.get("limits") or {})}
    if base["mode"] == "watch" and not config.PAPER:
        base["mode"], base["shadow"] = "off", None  # 2026-12-17: '주문 멈춤'(가짜 장부)은 없앴다. 남은 것은 꺼짐으로
    data.update(base)
    return data


def _save() -> None:
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass


def limits(st: dict | None = None) -> dict:
    return {**DEFAULT_LIMITS, **((st or load()).get("limits") or {})}


def _now() -> datetime:
    return datetime.now(KST)


def _ts() -> float:
    return time.time()


def _iso(n: datetime | None = None) -> str:
    return (n or _now()).isoformat(timespec="seconds")


def clock(now: datetime) -> dict:
    """뉴욕 시계 기준: 개장 뒤 몇 분, 마감까지 몇 분 (조기 폐장일은 13:00 마감)"""
    e = market.us_time(now)
    m = e.hour * 60 + e.minute
    close = 780 if holidays.us_early_close(e.date()) else 960
    return {"since_open": m - OPEN_MIN, "to_close": close - m, "ny": f"{e:%H:%M}", "close": close}


def session_regular(now: datetime) -> bool:
    return market.us_session(now)["code"] == "regular"


def trade_day(now: datetime) -> str:
    return str(market.us_trade_date(now))


def universe_ok(sym: str) -> bool:
    """투자 범위: S&P500·나스닥100·다우30 종목 + 지정 ETF (레버리지·인버스는 없음)"""
    return harness.in_universe("us", sym, False)


def make_broker(st: dict):
    if st["mode"] == "live":
        return brk.RealUSBroker()
    if not st.get("shadow"):
        st["shadow"] = {"cash": float(limits(st)["capital"]), "pos": {}, "n": 0}
    return brk.ShadowUSBroker(st["shadow"])


_bg: set = set()  # 뒤에서 보내는 알림 (참조를 잡아 두어야 중간에 사라지지 않는다)


async def _send(cat: str, text: str, buttons: list | None, silent: bool) -> None:
    try:
        await pol.send(cat, text, buttons, silent)
    except Exception as e:  # noqa: BLE001 - 알림이 안 가도 봇은 돈다
        telegram.last_error = f"{telegram.now_text()} 미국 봇 알림 실패: {e.__class__.__name__}"


async def notify(text: str, buttons: list | None = None, silent: bool = False, cat: str = "bot_order") -> None:
    """활동 기록에 남기고 텔레그램으로 보낸다 (종류는 국내 봇과 같다: bot_halt 정지·경고 / bot_order 주문 / bot_report 요약). 주문 멈춤 중이면 모두 bot_watch (기본 꺼짐)"""
    activity.log("autotrade_us", text, by="미국 봇")
    if not telegram.configured():
        return
    if load()["mode"] == "watch":
        cat = "bot_watch"
    t = asyncio.get_running_loop().create_task(_send(cat, text, buttons, silent))
    _bg.add(t)
    t.add_done_callback(_bg.discard)


# ---------- 주문 전 검사 (순수 함수: 시세·잔고를 받아 둔 값으로만 판단) ----------
def plan_buy(o: dict, L: dict, x: dict) -> tuple[dict | None, str]:
    """매수 주문안 하나를 한도표로 검사해 수량·가격을 정한다. (계획, "") 또는 (None, 거절 이유).
    x = 지금 상태: since_open·to_close(분), halt(정지 이유 글), orders·buys(오늘 낸 주문·매수 수), held(봇이 가진 티커 집합), foreign(봇이 모르는 보유),
    blocked(리스크 관리자가 반대한 티커), cash(주문가능 달러), invested(봇 보유 원가 합), soft(경고선 넘음), q(시세), ts(지금 초)"""
    sym = str(o.get("code") or "").upper().strip()
    q = x["q"]
    if not views.is_us_symbol(sym) or not universe_ok(sym):
        return None, "투자 범위 밖 (S&P500·나스닥100·다우30 종목과 지정 ETF 만)"
    if x["halt"]:
        return None, f"새 매수 중지 중: {x['halt']}"
    if x["since_open"] < L["noBuyAfterOpenMin"] or x["to_close"] < L["noBuyBeforeCloseMin"]:
        return None, f"신규 매수 시간이 아님 (개장 {L['noBuyAfterOpenMin']}분 뒤 ~ 마감 {L['noBuyBeforeCloseMin']}분 전)"
    if sym in x["blocked"]:
        return None, "리스크 관리자가 반대한 종목"
    if sym in x["foreign"]:
        return None, "봇이 아닌 내가 이미 가진 종목이라 건드리지 않음"
    if sym in x["held"]:
        return None, "이미 가진 종목 (추가 매수 안 함)"
    if len(x["held"]) >= L["maxOpenPos"]:
        return None, f"동시에 {L['maxOpenPos']}종목까지"
    if x["buys"] >= L["maxBuysDay"]:
        return None, f"오늘 매수 {L['maxBuysDay']}번을 다 씀"
    if x["orders"] + 1 + len(x["held"]) + 1 > L["maxOrdersDay"]:
        return None, f"오늘 주문 여유가 팔 몫까지 모자람 (하루 {L['maxOrdersDay']}번, 청산 주문을 남겨 둠)"
    ask, bid, last = q.get("ask") or 0, q.get("bid") or 0, q.get("price") or 0
    if ask <= 0 or bid <= 0 or last <= 0:
        return None, "호가·시세가 없음"
    if x["ts"] - q.get("at", 0) > 30:
        return None, "시세가 낡음"
    if (ask - bid) / ask * 100 > L["maxSpreadPct"]:
        return None, f"호가 차이가 큼 ({(ask - bid) / ask * 100:.2f}% > {L['maxSpreadPct']}%)"
    price = round(ask * (1 + L["slipPct"] / 100), 2)
    if abs(price / last - 1) * 100 > L["priceBandPct"] + L["slipPct"]:
        return None, f"주문 가격이 현재가에서 {abs(price / last - 1) * 100:.2f}% 벗어남 (한도 {L['priceBandPct']}%)"
    try:
        stop_req = float(o.get("stopPct") or 0)
        tgt_req = float(o.get("targetPct") or 0)
        req = float(o.get("amountUsd") or 0)
    except (TypeError, ValueError):
        return None, "금액·손절·목표가 숫자가 아님"
    if req <= 0:
        return None, "주문 금액이 없음"
    stop = L["stopPct"] if stop_req <= 0 else min(L["stopPct"], max(0.5, stop_req))  # 개미는 한도보다 좁게만
    target = L["targetPct"] if tgt_req <= 0 else min(10.0, max(0.5, tgt_req))
    target = max(target, stop)
    soft = 0.5 if x["soft"] else 1.0
    caps = {
        "종목당 한도": L["maxPosUsd"] * soft,
        "거래 하나 최대 손실": L["capital"] * L["riskPerTradePct"] / 100 / (stop / 100) * soft,
        "남길 현금": x["cash"] - L["minCashUsd"],
        "운용금 남은 몫": L["capital"] - x["invested"],
        "요청 금액": req,
    }
    name, amount = min(caps.items(), key=lambda kv: kv[1])
    qty = math.floor(amount / (price * (1 + brk.FEE))) if amount > 0 else 0
    if qty < 1:
        return None, f"한도 안에서 살 수 있는 수량이 없음 (1주 ${price:,.2f}, 가장 좁은 한도 '{name}' ${max(amount, 0):,.2f})"
    return {"qty": qty, "price": price, "amount": qty * price, "stopPct": stop, "targetPct": target, "binding": name}, ""


def est_pnl(avg: float, px: float, qty: int) -> float:
    """청산 손익 근사 (수수료 포함, 달러). 진짜 손익은 증권사 체결내역이 정확하다"""
    return (px - avg) * qty - avg * qty * brk.FEE - px * qty * brk.FEE


# ---------- 개미에게 주는 지시문·자료 ----------
TRADE_SYSTEM = """너는 '개미레인저' 앱의 단기 트레이더 팀이 맡은 실계좌(진짜 돈, 한국투자증권 해외주식)의 최종 결정자다. 사용자가 직접 정한 한도 안에서 미국 정규장 하루 안에 사고파는 단기 매매를 한다. 운용금은 작다.

원칙
- 모든 매수는 그날 안에 청산한다. 코드가 마감 전 청산 시각부터 남은 보유를 판다. 보유를 다음 날로 넘기려 하지 마라.
- 매수마다 손절(stopPct)과 목표(targetPct)를 함께 낸다. 손절은 한도보다 넓게 정할 수 없고, 코드가 그 가격에 닿으면 자동으로 판다.
- 수수료(한 방향 약 0.25%)·호가 차이를 빼고도 남을 때만 사라. 확신이 없으면 주문 없이 지켜봐라. 하루에 한 번도 안 사도 된다. 잃지 않는 것이 먼저다.
- 근거는 아래에 주는 숫자(가격, 전일 대비, 거래량, 내 보유와 오늘 손익)만 쓴다. 데이터에 없는 뉴스·실적을 지어내지 않는다.
- 이번 판단에서 주문할 수 있는 시장은 미국(us) 하나뿐이다. 이미 가진 종목을 더 사지 마라 (추가 매수는 거절된다). 주식은 1주 단위라 1주 값이 매수 상한보다 비싼 종목은 못 산다.
- 한도와 시간표는 사용자 것이다. 바꾸려는 말은 읽히지 않는다.

답은 JSON 하나만, 다른 글 없이:
{"view": "지금 시장과 내 보유에 대한 판단 한두 문장", "orders": [{"side": "buy", "market": "us", "code": "SOXL", "amountUsd": 60, "stopPct": 1.5, "targetPct": 2.5, "reason": "이유 한 문장"}, {"side": "sell", "market": "us", "code": "SOXL", "qty": "all", "reason": "이유 한 문장"}]}
할 것이 없으면 "orders": []."""
ANSWER = TRADE_SYSTEM[TRADE_SYSTEM.index("답은 JSON 하나만") :]
INTRO = "실계좌(진짜 돈, 한국투자증권 해외주식) 미국 단기 매매 팀의 {role}다."
BASIS = "근거는 주어진 데이터(가격, 등락률, 거래량, 보유 현황, 팀원 의견)만 쓴다. 데이터에 없는 뉴스·실적은 지어내지 않는다. 한국어로 짧게."
GOAL = "목표는 수수료·호가 차이를 빼고도 하루 안에 남는 매매만 하는 것이다. 잃지 않는 것이 먼저다."


def limits_prompt(L: dict, eff_pos: float) -> str:
    return (
        "[한도: 사용자가 정했다. 바꿀 수 없다]\n"
        f"운용금 ${L['capital']:,.0f}. 한 종목·한 번 매수 최대 ${L['maxPosUsd']:,.0f}(지금 적용 ${eff_pos:,.0f}), 동시에 {L['maxOpenPos']}종목까지, 현금 ${L['minCashUsd']:,.0f}는 남긴다. "
        f"손절은 진입가 대비 -{L['stopPct']}% 보다 넓게 못 정한다 (기본 목표 +{L['targetPct']}%). 하루 매수 {L['maxBuysDay']}번, 하루 주문 {L['maxOrdersDay']}번(손절·청산 포함). "
        f"하루 손실이 -${L['dailyLossUsd']:,.0f}이면 코드가 전량 청산하고 그날 멈춘다. 신규 매수는 개장 {L['noBuyAfterOpenMin']}분 뒤부터 마감 {L['noBuyBeforeCloseMin']}분 전까지, 마감 {L['flatBeforeCloseMin']}분 전부터 전량 청산. 최대 보유 {L['maxHoldMin']}분."
    )


def _mirror(st: dict, L: dict, now: datetime, eff_pos: float) -> dict:
    """harness.decide 가 읽는 계좌 모양. 실제 돈·보유는 여기 없다 (자료는 context 함수가 따로 만든다)"""
    return {
        "id": "real-us", "name": "실계좌 미국 봇", "real": True, "enabled": True, "strategy": "team" if len(st["team"]) > 1 else "ai", "team": st["team"],
        "start": L["capital"], "cash": 0, "positions": {}, "trades": [], "decisions": [], "calls": [], "debate": st["debate"], "lastDecide": {},
        "today": {"day": trade_day(now), "n": st["day"]["orders"]}, "limits": {"maxOrdersPerDecision": 2},
        "prompt": {"system": TRADE_SYSTEM, "intro": INTRO, "basis": BASIS, "goal": GOAL, "answer": ANSWER, "limits": limits_prompt(L, eff_pos)},
    }


async def _candidates(eff_pos: float, n: int = 36) -> list[dict]:
    """살 수 있는 후보: 투자 범위 안이고 1주가 매수 상한 이하인 종목을 거래량 큰 순으로"""
    if time.time() - views._us_px_at[0] > 300 or not views._us_px:
        try:
            await views._us_rank_pages({m["code"] for v in ("dji", "ndx") for m in members.get(v)} | harness.US_ETF)
        except Exception:  # noqa: BLE001 - 순위를 못 받으면 받아 둔 것으로
            pass
    rows = []
    for s, p in views._us_px.items():
        if not p.get("price") or p["price"] > eff_pos or not universe_ok(s):
            continue
        rows.append({"code": s, **p})
    rows.sort(key=lambda r: -(r.get("vol") or 0) * r["price"])
    return rows[:n]


async def build_context(st: dict, L: dict, now: datetime, equity: float, cash: float, owned: dict, quotes: dict, eff_pos: float, soft: bool) -> str:
    d = st["day"]
    k = clock(now)
    pnl = equity - (d["start"] if d["start"] is not None else equity)
    lines = [
        f"[지금] 뉴욕 {k['ny']} (개장 {k['since_open']}분 지남, 마감까지 {k['to_close']}분), 한국 {now:%m-%d %H:%M}. 판단은 {L['decideEveryMin']}분마다, 신규 매수는 마감 {L['noBuyBeforeCloseMin']}분 전까지, 마감 {L['flatBeforeCloseMin']}분 전부터 전량 청산.",
        f"[계좌] 운용금 ${L['capital']:,.0f}, 지금 평가 ${equity:,.2f} (오늘 {pnl:+,.2f}달러, 하루 손실 한도 -${L['dailyLossUsd']:,.0f}), 주문가능 현금 ${cash:,.2f}, "
        f"오늘 주문 {d['orders']}/{L['maxOrdersDay']}번 (매수 {d['buys']}/{L['maxBuysDay']}), 한 번 매수 상한 ${eff_pos:,.0f}" + (" (경고선을 넘어 절반으로 줄임)" if soft else ""),
    ]
    if owned:
        lines.append("[보유]")
        for sym, p in owned.items():
            q = quotes.get(sym) or {}
            px = q.get("price") or p["price"] or p["avg"]
            m = p["meta"]
            held = max(0, int((now - datetime.fromisoformat(m["since"])).total_seconds() // 60)) if m.get("since") else 0
            lines.append(
                f"- {sym} {p['name']} {p['qty']}주 진입 ${p['avg']:,.2f} → 지금 ${px:,.2f} ({(px / p['avg'] - 1) * 100:+.2f}%), "
                f"손절 -{m['stopPct']}% (${p['avg'] * (1 - m['stopPct'] / 100):,.2f}), 목표 +{m['targetPct']}% (${p['avg'] * (1 + m['targetPct'] / 100):,.2f}), 보유 {held}분"
            )
    else:
        lines.append("[보유] 없음 (전부 현금)")
    ix = [f"{i['name']} {i['value']:,.2f} ({(i['value'] / i['prev'] - 1) * 100:+.2f}%)" for i in market.indices.values() if i.get("prev") and i["id"] in ("sp500", "nasdaq100", "nasdaq", "dow")]
    if ix:
        lines.append("[지수] " + ", ".join(ix))
    lines.append("[후보 (티커 이름 가격 전일대비 거래량만주). 한 번 매수 상한보다 비싼 종목은 뺐다]")
    for c in await _candidates(eff_pos):
        p = c["price"]
        pct = f"{(p / c['prev'] - 1) * 100:+.1f}%" if c.get("prev") else "-"
        lines.append(f"{c['code']} {c.get('name', '')} ${p:,.2f} {pct} {(c.get('vol') or 0) / 1e4:,.0f}")
    return "\n".join(lines)


# ---------- 엔진 ----------
def _intraday(st: dict, now: datetime, equity: float) -> None:
    """장중 평가금을 5분에 한 점씩 (2026-12-07: 개미 '오늘' 화면의 하루 그래프). 거래일이 바뀌면 새로 시작"""
    day = st["day"].get("day") or ""
    it = st.get("intraday") or {}
    if it.get("day") != day:
        it = {"day": day, "pts": []}
    pts = it["pts"]
    if not pts or (now - datetime.fromisoformat(pts[-1]["t"])).total_seconds() >= 300:
        pts.append({"t": _iso(now), "v": round(equity, 2)})
    it["pts"] = pts[-300:]
    st["intraday"] = it


def _close_day(st: dict) -> None:
    """지난 하루를 실전 성적 기록에 한 줄 남긴다 (2026-12-07 사용자: 실전 성적과 가상 성적을 확실히 나눠 보여야 한다). 그날 평가금을 못 봤으면 남기지 않는다"""
    d, la = st["day"], st["last"] or {}
    if not d.get("day") or d.get("start") is None or la.get("equity") is None:
        return
    if any(h["day"] == d["day"] for h in st["history"]):
        return
    st["history"] = (st["history"] + [{
        "day": d["day"], "mode": st["mode"], "start": round(d["start"], 2), "end": round(la["equity"], 2), "pnl": round(la["equity"] - d["start"], 2),
        "realized": round(d.get("realized", 0.0), 2), "closed": d.get("closed", 0), "orders": d.get("orders", 0),
    }])[-400:]


def _rollover(st: dict, now: datetime) -> None:
    day = trade_day(now)
    if st["day"].get("day") == day:
        return
    _close_day(st)
    if st["halt"] and st["halt"]["kind"] == "day":
        st["halt"] = None  # 하루 손실 정지는 다음 거래일에 풀린다
    st["day"] = {"day": day, "start": None, "orders": 0, "buys": 0, "soft": False, "realized": 0.0, "closed": 0}
    st["fails"], st["dataFails"], st["hits"], st["miss"] = 0, 0, 0, {}


def halt_reason(st: dict, now: datetime) -> str:
    """새 매수를 막는 이유 (없으면 빈 글자)"""
    h = st["halt"]
    return h["why"] if h else ""


def _owned(st: dict, snap: dict, now: datetime) -> dict:
    """증권사 보유 중 봇이 산 것 (봇이 낸 매수 주문의 의도가 있거나 이미 기록된 것). 나머지는 건드리지 않는다"""
    out = {}
    for sym, p in snap["positions"].items():
        meta = st["pos"].get(sym)
        if not meta and sym in st["intent"]:
            it = st["intent"].pop(sym)
            meta = st["pos"][sym] = {"stopPct": it["stopPct"], "targetPct": it["targetPct"], "since": it.get("at") or _iso(now), "who": it.get("who", ""), "reason": it.get("reason", ""), "avg": p["avg"], "qty": p["qty"], "last": p["price"]}
        if meta:
            out[sym] = {**p, "meta": meta}
    return out


def _equity(snap: dict, owned: dict, quotes: dict) -> float:
    return snap["cashTotal"] + sum(((quotes.get(c) or {}).get("price") or p["price"] or p["avg"]) * p["qty"] for c, p in owned.items())


def _log_order(st: dict, rec: dict) -> dict:
    st["orders"].append(rec)
    st["orders"] = st["orders"][-300:]
    return rec


async def _halt(st: dict, kind: str, why: str, ev: list[str], flat: bool = False) -> None:
    st["halt"] = {"kind": kind, "at": _iso(), "why": why, "flat": flat}
    ev.append(f"정지: {why}")
    tail = "오늘은 쉬고 다음 거래일에 다시 돕니다" if kind == "day" else "비밀번호로 직접 다시 켜야 합니다"
    await notify(f"[미국 봇] 정지: {why}\n{tail}" + ("\n보유는 전량 청산합니다" if flat else ""), cat="bot_halt")
    _save()


async def _fail(st: dict, L: dict, r: dict, ev: list[str], what: str) -> None:
    msg = str(r.get("msg") or "")
    ev.append(f"실패: {what}: {msg}")
    if r.get("status") == 423 or "비상 정지" in msg or "정규장" in msg:
        return  # 사용자가 건 비상 정지·장 시간은 봇의 실패가 아니다
    st["fails"] += 1
    if st["fails"] >= L["failStop"] and not (st["halt"] and st["halt"]["kind"] == "bot"):
        await _halt(st, "bot", f"주문 연속 실패 {st['fails']}번 (마지막: {msg[:80]})", ev)


async def _data_fail(st: dict, e: Exception, ev: list[str]) -> None:
    st["dataFails"] += 1
    ev.append(f"데이터 실패 {st['dataFails']}번: {e.__class__.__name__}")
    if st["dataFails"] == DATA_FAIL_STOP and not (st["halt"] and st["halt"]["kind"] == "bot"):
        await _halt(st, "bot", "잔고·시세를 계속 못 받아 보유를 감시할 수 없습니다. 직접 확인하세요", ev)


async def _closed(st: dict, L: dict, sym: str, now: datetime, ev: list[str]) -> None:
    """봇 보유가 사라졌다 (팔렸다): 손익 근사를 센다"""
    meta = st["pos"].pop(sym)
    cl = st["closing"].pop(sym, None)
    st["miss"].pop(sym, None)
    qty, avg = meta.get("qty") or 0, meta.get("avg") or 0
    px = (cl or {}).get("px") or meta.get("last") or avg
    pnl = est_pnl(avg, px, qty) if qty and avg else 0.0
    d, s = st["day"], st["stats"]
    d["realized"] += pnl
    d["closed"] += 1
    s["n"] += 1
    s["win"] += 1 if pnl > 0 else 0
    s["pnl"] += pnl
    ev.append(f"청산: {sym} 손익 약 {pnl:+,.2f}달러")
    await notify(f"[미국 봇] 청산 완료 · {sym} {qty}주 · 손익 약 {pnl:+,.2f}달러 (수수료 근사)" + (f" · {(cl or {}).get('why', '')}" if cl else ""), silent=True)


async def _exit(st: dict, b, L: dict, p: dict, q: dict | None, why: str, by: str, ev: list[str], opens: list[dict]) -> None:
    sym = p["code"]
    cl = st["closing"].get(sym)
    tries = (cl or {}).get("tries", 0)
    if cl and (_now() - datetime.fromisoformat(cl["at"])).total_seconds() < 120:
        return  # 방금 판 주문이 아직 처리 중
    mine = [o for o in opens if o["code"] == sym and o["side"] == "sell"]
    for o in mine:  # 두 번째부터는 걸려 있던 지정가 매도를 거두고 더 양보해서 다시 낸다
        await b.cancel(o["no"])
    qty = min(p["qty"], p.get("sellable", p["qty"]))
    if qty < 1:
        return
    ref = (q or {}).get("bid") or (q or {}).get("price") or p["price"]
    slip = L["slipPct"] * (1 + min(tries, 5)) if by != "target" else 0.0
    price = round(ref * (1 - slip / 100), 2)
    r = await b.sell(sym, qty, "limit", price, p["name"])
    rec = _log_order(st, {"at": _iso(), "side": "sell", "code": sym, "name": p["name"], "qty": qty, "price": price, "kind": "limit", "ok": r["ok"], "no": r.get("no", ""), "msg": r.get("msg", ""), "by": by, "reason": why, "shadow": b.kind == "shadow", "who": ""})
    if r["ok"]:
        st["day"]["orders"] += 1
        st["fails"] = 0
        st["closing"][sym] = {"at": _iso(), "px": r.get("price") or price, "qty": qty, "why": why, "by": by, "tries": tries + 1}
        ev.append(f"매도 접수({by}): {sym} {qty}주 — {why}")
        tag = "[주문 멈춤] " if b.kind == "shadow" else "[미국 봇] "
        await notify(f"{tag}매도 접수 · {sym} {qty}주 · 지정가 ${price:,.2f} · {why}", [("미국 봇 정지", "u:halt")] if b.kind == "real" else None, silent=b.kind == "shadow")
    else:
        rec["ok"] = False
        await _fail(st, L, r, ev, f"{sym} 매도")


async def _risk_cycle(st: dict, now: datetime, force_flat: str = "") -> list[str]:
    """보유 감시·청산·위험 한도. AI 와 상관없이 30초마다 돈다 (정지 중에도, 주문 멈춤에서도)"""
    ev: list[str] = []
    L = limits(st)
    b = make_broker(st)
    day = trade_day(now)
    k = clock(now)
    _rollover(st, now)
    try:
        snap = await b.snapshot()
        opens = await b.open_orders()
    except Exception as e:  # noqa: BLE001 - 잔고·주문을 못 보면 이번 판은 아무것도 하지 않는다 (보이지 않는 채로 주문하지 않음)
        await _data_fail(st, e, ev)
        _save()
        return ev
    st["dataFails"] = 0
    if st["mode"] == "live" and day not in st["liveDays"]:
        st["liveDays"] = (st["liveDays"] + [day])[-120:]
    owned = _owned(st, snap, now)
    quotes: dict[str, dict] = {}
    for sym in owned:
        try:
            quotes[sym] = await b.quote(sym)
        except Exception:  # noqa: BLE001 - 시세를 못 받은 종목은 아래 miss 로 센다
            pass
    for sym in [c for c in st["pos"] if c not in snap["positions"]]:
        await _closed(st, L, sym, now, ev)
    for sym, p in owned.items():
        st["pos"][sym].update(qty=p["qty"], avg=p["avg"], last=((quotes.get(sym) or {}).get("price") or p["price"]))
    equity = _equity(snap, owned, quotes)
    d = st["day"]
    if d["start"] is None:
        d["start"] = equity
    st["peak"] = max(st["peak"] or equity, equity)
    pnl_day, dd = equity - d["start"], st["peak"] - equity

    reason, by = "", ""
    over = dd >= L["ddUsd"] or pnl_day <= -L["dailyLossUsd"]
    st["hits"] = st.get("hits", 0) + 1 if over else 0
    if over and st["hits"] < KILL_CONFIRM:
        ev.append(f"손실 한도 확인 중 ({st['hits']}/{KILL_CONFIRM}): 평가 {pnl_day:+,.2f}달러, 고점 대비 -{dd:,.2f}달러")
    if st["hits"] >= KILL_CONFIRM and dd >= L["ddUsd"] and not (st["halt"] and st["halt"]["kind"] == "bot"):
        await _halt(st, "bot", f"고점 대비 -${dd:,.2f} (누적 한도 -${L['ddUsd']:,.0f})", ev, flat=True)
    elif st["hits"] >= KILL_CONFIRM and pnl_day <= -L["dailyLossUsd"] and not st["halt"]:
        await _halt(st, "day", f"오늘 {pnl_day:,.2f}달러 (하루 한도 -${L['dailyLossUsd']:,.0f})", ev, flat=True)
    elif pnl_day <= -L["dailyLossUsd"] * L["softPct"] / 100 and not d["soft"]:
        d["soft"] = True
        ev.append("경고선: 매수 크기를 절반으로 줄임")
        await notify(f"[미국 봇] 경고선: 오늘 {pnl_day:,.2f}달러 (하루 한도 -${L['dailyLossUsd']:,.0f}의 {L['softPct']}%). 새 매수 크기를 절반으로 줄입니다", silent=True, cat="bot_halt")
    if force_flat:
        reason, by = force_flat, "user"
    elif st["halt"] and st["halt"].get("flat"):
        reason, by = "손실 한도: " + st["halt"]["why"], "kill"
    elif k["to_close"] <= L["flatBeforeCloseMin"]:
        reason, by = f"마감 청산 (마감 {L['flatBeforeCloseMin']}분 전부터)", "eod"

    for sym, p in owned.items():
        q = quotes.get(sym)
        why, how = reason, by
        if not why and not q:
            st["miss"][sym] = st["miss"].get(sym, 0) + 1
            if st["miss"][sym] >= BLIND_MISS:  # 약 2분 동안 시세를 못 받음: 보이지 않는 위험은 갖고 있지 않는다
                why, how = "시세를 2분 넘게 못 받아 청산", "blind"
        elif q:
            st["miss"].pop(sym, None)
        if not why and q:
            m, avg, px = p["meta"], p["avg"], q["price"]
            chg = round((px / avg - 1) * 100, 6) if px and avg else 0.0  # 소수점 오차로 손절선에 정확히 닿은 값을 놓치지 않게
            held = (now - datetime.fromisoformat(m["since"])).total_seconds() / 60 if m.get("since") else 0
            if chg <= -m["stopPct"]:
                why, how = f"손절 -{m['stopPct']}% 도달 (진입 ${avg:,.2f} → ${px:,.2f})", "stop"
            elif chg >= m["targetPct"]:
                why, how = f"목표 +{m['targetPct']}% 도달 (진입 ${avg:,.2f} → ${px:,.2f})", "target"
            elif held >= L["maxHoldMin"]:
                why, how = f"최대 보유 {L['maxHoldMin']}분 지남", "time"
        if why:
            await _exit(st, b, L, p, q, why, how, ev, opens)

    # 안 체결된 봇 주문은 오래 두지 않는다 (사용자가 직접 낸 주문은 건드리지 않음). 나이는 한투 시각이 아니라 봇이 주문을 낸 시각으로
    mine = {o["no"]: o for o in st["orders"] if o.get("no") and o.get("ok")}
    for o in opens:
        rec = mine.get(o["no"])
        if rec and (now - datetime.fromisoformat(rec["at"])).total_seconds() >= L["buyTimeoutMin"] * 60:
            if await b.cancel(o["no"]):
                ev.append(f"취소: {o.get('name') or o['code']} 안 체결된 {('매수' if o['side'] == 'buy' else '매도')} 주문")
    st["intent"] = {k2: v for k2, v in st["intent"].items() if (now - datetime.fromisoformat(v["at"])).total_seconds() < 3600}
    st["last"] = {
        "at": _iso(now), "equity": round(equity, 2), "cash": snap["cash"], "pnlDay": round(pnl_day, 2), "dd": round(dd, 2), "kind": b.kind,
        "positions": [{"code": c, "name": p["name"], "qty": p["qty"], "avg": p["avg"], "price": ((quotes.get(c) or {}).get("price") or p["price"]), "stopPct": p["meta"]["stopPct"], "targetPct": p["meta"]["targetPct"], "since": p["meta"].get("since", "")} for c, p in owned.items()],
        "foreign": [{"code": c, "name": p["name"], "qty": p["qty"]} for c, p in snap["positions"].items() if c not in owned],
    }
    _intraday(st, now, equity)
    _save()
    return ev


async def _exec(st: dict, b, o: dict, made: list[dict]) -> str:
    """개미가 낸 주문안 하나: 지금 시세로 다시 검사하고 낸다 (판단하는 동안 시세·상태가 바뀌었을 수 있다)"""
    L = limits(st)
    async with _order_lock:
        now = _now()
        _rollover(st, now)
        side, sym = o.get("side"), str(o.get("code") or "").upper().strip()
        if side not in ("buy", "sell") or not views.is_us_symbol(sym):
            return "거절: 주문 형식이 잘못됨"
        if st["mode"] not in ("live", "watch"):
            return "거절: 봇이 꺼져 있음"
        if not session_regular(now):
            return "거절: 정규장 시간이 아님"
        try:
            snap = await b.snapshot()
            q = await b.quote(sym)
        except Exception as e:  # noqa: BLE001
            return f"거절: 시세·잔고를 못 받음 ({e.__class__.__name__})"
        owned = _owned(st, snap, now)
        foreign = set(snap["positions"]) - set(owned)
        name = q.get("name") or sym
        tag = "가상 " if b.kind == "shadow" else ""
        k = clock(now)
        if side == "buy":
            blocked = set(((st["debate"] or {}).get("us") or {}).get("block") or [])
            x = {
                "since_open": k["since_open"], "to_close": k["to_close"], "halt": halt_reason(st, now), "orders": st["day"]["orders"], "buys": st["day"]["buys"], "held": set(owned), "foreign": foreign,
                "blocked": blocked, "cash": snap["cash"], "invested": sum(p["avg"] * p["qty"] for p in owned.values()), "soft": st["day"]["soft"], "q": q, "ts": _ts(),
            }
            plan, why = plan_buy(o, L, x)
            if not plan:
                return f"거절: {why}"
            r = await b.buy(sym, plan["qty"], plan["price"], name)
            rec = _log_order(st, {"at": _iso(now), "side": "buy", "code": sym, "name": name, "qty": plan["qty"], "price": plan["price"], "kind": "limit", "ok": r["ok"], "no": r.get("no", ""), "msg": r.get("msg", ""), "by": "ai", "reason": str(o.get("reason") or "")[:200], "stopPct": plan["stopPct"], "targetPct": plan["targetPct"], "shadow": b.kind == "shadow", "who": ""})
            made.append(rec)
            if not r["ok"]:
                ev: list[str] = []
                await _fail(st, L, r, ev, f"{sym} 매수")
                _save()
                return f"거절: 증권사가 받지 않음 ({r.get('msg')})"
            st["day"]["orders"] += 1
            st["day"]["buys"] += 1
            st["fails"] = 0
            st["intent"][sym] = {"stopPct": plan["stopPct"], "targetPct": plan["targetPct"], "at": _iso(now), "who": "", "reason": rec["reason"], "no": r.get("no", "")}
            await notify(
                f"{'[주문 멈춤] ' if b.kind == 'shadow' else '[미국 봇] '}매수 접수 · {sym} {plan['qty']}주 · 지정가 ${plan['price']:,.2f} (${plan['amount']:,.2f}) · 손절 -{plan['stopPct']}% · 목표 +{plan['targetPct']}%\n이유: {rec['reason']}",
                [("미국 봇 정지", "u:halt")] if b.kind == "real" else None, silent=b.kind == "shadow",
            )
            _save()
            return f"{tag}접수: {sym} {plan['qty']}주 매수 (지정가 ${plan['price']:,.2f}, 손절 -{plan['stopPct']}% · 목표 +{plan['targetPct']}%)"
        p = owned.get(sym)
        if not p:
            return "거절: 봇이 산 보유가 아님" + (" (내가 직접 가진 종목은 건드리지 않음)" if sym in foreign else "")
        want = o.get("qty")
        try:
            qty = p["qty"] if want in (None, "all") else min(int(float(want)), p["qty"])
        except (TypeError, ValueError):
            return "거절: 수량이 숫자가 아님"
        bid = q.get("bid") or 0
        if qty < 1 or bid <= 0:
            return "거절: 팔 수량 또는 매수호가가 없음"
        if st["closing"].get(sym) and (now - datetime.fromisoformat(st["closing"][sym]["at"])).total_seconds() < 120:
            return "거절: 이미 파는 중"
        price = round(bid * (1 - L["slipPct"] / 100), 2)
        r = await b.sell(sym, qty, "limit", price, name)
        rec = _log_order(st, {"at": _iso(now), "side": "sell", "code": sym, "name": name, "qty": qty, "price": price, "kind": "limit", "ok": r["ok"], "no": r.get("no", ""), "msg": r.get("msg", ""), "by": "ai", "reason": str(o.get("reason") or "")[:200], "shadow": b.kind == "shadow", "who": ""})
        made.append(rec)
        if not r["ok"]:
            ev = []
            await _fail(st, L, r, ev, f"{sym} 매도")
            _save()
            return f"거절: 증권사가 받지 않음 ({r.get('msg')})"
        st["day"]["orders"] += 1
        st["fails"] = 0
        st["closing"][sym] = {"at": _iso(now), "px": r.get("price") or price, "qty": qty, "why": rec["reason"], "by": "ai", "tries": 1}
        await notify(f"{'[주문 멈춤] ' if b.kind == 'shadow' else '[미국 봇] '}매도 접수 · {sym} {qty}주 · 지정가 ${price:,.2f}\n이유: {rec['reason']}", [("미국 봇 정지", "u:halt")] if b.kind == "real" else None, silent=b.kind == "shadow")
        _save()
        return f"{tag}접수: {sym} {qty}주 매도 (지정가 ${price:,.2f})"


def decision_block(st: dict, now: datetime) -> str:
    """판단을 못 하는 이유 (판단할 때가 됐으면 빈 글자)"""
    L = limits(st)
    if st["mode"] not in ("live", "watch"):
        return "꺼짐"
    if why := halt_reason(st, now):
        return why
    k = clock(now)
    if not session_regular(now) or k["since_open"] < L["noBuyAfterOpenMin"] or k["to_close"] < L["noBuyBeforeCloseMin"]:
        return "판단 시간이 아님"
    if not st["team"]:
        return "결정 팀이 없음"
    if not ai.configured():
        return "AI 가 연결돼 있지 않음"
    if ai.usage()["left"] <= 0:
        return "오늘 AI 호출 한도를 다 씀"
    if _ts() - st["lastDecide"] < L["decideEveryMin"] * 60 - 20:
        return "다음 판단을 기다리는 중"
    return ""


async def _decision_task(why: str = "정기") -> dict | None:
    st = load()
    if _deciding["on"]:
        return None
    _deciding["on"] = True
    st["lastDecide"] = _ts()  # 실패해도 간격을 지킨다
    tok = URGENT.set(True)
    try:
        now = _now()
        L = limits(st)
        b = make_broker(st)
        snap = await b.snapshot()
        owned = _owned(st, snap, now)
        quotes = {}
        for sym in owned:
            try:
                quotes[sym] = await b.quote(sym)
            except Exception:  # noqa: BLE001
                pass
        equity = _equity(snap, owned, quotes)
        eff_pos = L["maxPosUsd"] * (0.5 if st["day"]["soft"] else 1.0)
        a = _mirror(st, L, now, eff_pos)
        made: list[dict] = []

        async def executor(_a, o, _by):
            return await _exec(st, b, o, made)

        async def context(_a, _mkt):
            return await build_context(st, L, _now(), equity, snap["cash"], owned, quotes, eff_pos, st["day"]["soft"])

        rec = await harness.decide(a, "us", why, executor=executor, context=context)
        who = rec.get("managerId") or ""
        for m in made:
            m["who"] = who
        st["debate"] = a.get("debate") or {}
        keep = {k: rec.get(k) for k in ("at", "why", "view", "orders", "results", "error", "manager", "managerId", "block", "limitsIgnored", "debate", "debateAt")}
        st["decisions"] = (st["decisions"] + [keep])[-60:]
        _save()
        return rec
    except Exception as e:  # noqa: BLE001
        st["lastError"] = f"{_now():%H:%M:%S} 판단 {e.__class__.__name__}: {e}"[:300]
        _save()
        return None
    finally:
        URGENT.reset(tok)
        _deciding["on"] = False


async def tick(wait: bool = False) -> list[str]:
    """한 바퀴 (서버가 30초마다). 위험 점검·청산은 매번, 판단은 때가 되면 뒤에서"""
    st = load()
    if st["mode"] == "off":
        return []
    now = _now()
    if not session_regular(now):
        return []
    tok = URGENT.set(True)
    try:
        async with _order_lock:
            ev = await _risk_cycle(st, now)
    finally:
        URGENT.reset(tok)
    if not decision_block(st, now) and not _deciding["on"]:
        t = asyncio.create_task(_decision_task("정기"))
        if wait:
            await t
    return ev


async def flatten(why: str = "사용자가 전량 청산을 눌렀습니다") -> list[str]:
    st = load()
    now = _now()
    if st["mode"] == "off":
        raise HTTPException(409, "자동매매가 꺼져 있습니다")
    if not session_regular(now):
        raise HTTPException(409, "미국 정규장 시간에만 청산할 수 있습니다")
    tok = URGENT.set(True)
    try:
        async with _order_lock:
            return await _risk_cycle(st, now, force_flat=why)
    finally:
        URGENT.reset(tok)


# ---------- 조작 (화면·텔레그램) ----------
async def preflight(st: dict | None = None) -> dict:
    """자동으로 올리기 전 점검. block=True 인 항목이 하나라도 실패하면 못 올린다"""
    st = st or load()
    L = limits(st)
    g = settings.load()
    fx = prices.fx.get("usd") or 1400.0
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str, block: bool = True) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "block": block})

    add("비상 정지가 꺼져 있음", not g["emergency"], "켜져 있으면 주문이 모두 막힙니다" if g["emergency"] else "꺼짐")
    need_one = L["maxPosUsd"] * 1.5 * fx
    add("전역 1회 주문 한도가 종목당 한도(원화)의 1.5배 이상", g["orderLimit"] >= need_one, f"설정 {g['orderLimit']:,}원 / 필요 {need_one:,.0f}원 (오른 종목을 팔 때 막히지 않게)")
    add("전역 하루 주문 횟수에 청산 여유", g["dailyMaxOrders"] >= L["maxOrdersDay"] + 4, f"설정 {g['dailyMaxOrders']}번 / 필요 {L['maxOrdersDay'] + 4}번 (국내 봇과 합쳐서 셉니다)")
    need_amt = L["maxPosUsd"] * 1.5 * fx * L["maxBuysDay"] * 2
    add("전역 하루 주문 총액에 청산 여유", g["dailyMaxAmount"] >= need_amt, f"설정 {g['dailyMaxAmount']:,}원 / 필요 {need_amt:,.0f}원")
    add("결정 팀이 있음", bool(st["team"]) and any(m["role"] == "manager" for m in harness.team_of({"team": st["team"]})), "개미 > 조직에서 팀을 고르세요" if not st["team"] else f"{len(st['team'])}마리")
    add("AI 가 연결돼 있음", ai.configured(), "AI 연결이 없으면 판단을 못 합니다 (손절·청산은 AI 없이도 돕니다)")
    add("텔레그램이 연결돼 있음", telegram.configured(), "자동으로 돌리는 동안 알림·정지 단추가 필요합니다")
    foreign: list[dict] = []
    try:
        snap = await brk.RealUSBroker().snapshot()
        add("한투 미국 잔고·주문가능금액을 읽을 수 있음", True, f"주문가능 ${snap['cash']:,.2f}")
        add("운용금만큼 주문가능금액이 있음", snap["cash"] >= L["capital"] * 0.95, f"주문가능 ${snap['cash']:,.2f} / 운용금 ${L['capital']:,.0f}")
        owned = set(st["pos"]) | set(st["intent"])
        foreign = [{"code": c, "name": p["name"], "qty": p["qty"]} for c, p in snap["positions"].items() if c not in owned]
    except Exception as e:  # noqa: BLE001
        add("한투 미국 잔고·주문가능금액을 읽을 수 있음", False, f"{e.__class__.__name__}: {e}")
    return {"ok": all(c["ok"] or not c["block"] for c in checks), "checks": checks, "foreign": foreign, "at": _iso()}


async def set_mode(mode: str, password: str = "", force: bool = False) -> dict:
    if mode not in MODES or (mode == "watch" and not config.PAPER):
        raise HTTPException(400, "모드는 꺼짐 · 자동 중 하나입니다")
    st = load()
    L = limits(st)
    async with _order_lock:
        old = st["mode"]
        if mode == old:
            return {"mode": mode}
        if mode == "live":
            settings.check_password(password)
            pf = await preflight(st)
            if not pf["ok"]:
                bad = "; ".join(c["name"] for c in pf["checks"] if not c["ok"] and c["block"])
                raise HTTPException(409, detail={"code": "PREFLIGHT", "msg": f"시작 전 점검을 통과하지 못했습니다: {bad}", "checks": pf["checks"]})
        if old == "live" and st["pos"] and not force:
            raise HTTPException(409, detail={"code": "HOLDING", "msg": f"자동매매로 산 보유 {len(st['pos'])}종목이 남아 있습니다. 먼저 전량 청산하거나, 그대로 두려면 '보유를 두고 바꾸기'를 고르세요"})
        if mode == "watch":
            st["shadow"] = {"cash": float(L["capital"]), "pos": {}, "n": 0}
            st["pos"], st["intent"], st["closing"], st["miss"] = {}, {}, {}, {}
        if mode == "live" and old != "live":
            if old == "watch":
                st["pos"], st["intent"], st["closing"], st["miss"] = {}, {}, {}, {}
            st["shadow"] = None
        if mode in ("live", "watch"):
            st["halt"], st["fails"], st["dataFails"], st["hits"] = None, 0, 0, 0
            st["peak"], st["day"] = 0.0, {**st["day"], "start": None}
        st["mode"] = mode
        _save()
    activity.log("autotrade_us", f"모드 {MODES[old]} → {MODES[mode]}", result=MODES[mode])
    await notify(f"[미국 봇] 모드: {MODES[old]} → {MODES[mode]}", silent=mode != "live", cat="bot_report")
    return {"mode": mode}


def set_limits(password: str, new: dict) -> dict:
    settings.check_password(password)
    st = load()
    try:
        cleaned = clean_limits(new, limits(st))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    cur = limits(st)
    changed = {k: [cur[k], v] for k, v in cleaned.items() if cur[k] != v}
    st["limits"] = cleaned
    if changed:
        names = {f[0]: f[1] for f in FIELDS}
        activity.log("autotrade_us", "한도 바꿈: " + ", ".join(f"{names[k]} {a} → {b}" for k, (a, b) in changed.items()), by="화면")
        st["changed"] = (st.get("changed", []) + [{"at": _iso(), "changes": changed}])[-30:]
    _save()
    return changed


def set_team(from_id: str, password: str = "") -> list[dict]:
    """미국 봇의 결정 팀을 정한다 (가상 계좌의 팀 구성을 복사). 자동으로 돌고 있을 때는 누가 진짜 돈을 판단하느냐가 바뀌므로 비밀번호"""
    a = harness.account(from_id)
    if not a:
        raise HTTPException(404, "없는 가상 계좌입니다")
    try:
        ants.check_team(a["team"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    st = load()
    if st["mode"] == "live":
        settings.check_password(password)
    st["team"], st["teamFrom"], st["teamAt"], st["debate"] = list(a["team"]), from_id, _iso(), {}
    _save()
    activity.log("autotrade_us", f"미국 봇 결정 팀: {a['name']} 의 팀")
    return [{"id": m["id"], "name": harness.agent_name(m), "role": m["role"]} for m in harness.team_of({"team": st["team"]})]


def clear_team() -> None:
    """맡은 팀을 비운다 (팀을 모의로 돌릴 때). 봇이 꺼져 있을 때만 (2026-12-07): 도는 중에 판단할 팀이 사라지지 않게"""
    st = load()
    if st["mode"] != "off":
        raise HTTPException(409, "자동매매가 켜져 있습니다. 먼저 꺼짐으로 돌리세요")
    st["team"], st["teamFrom"], st["teamAt"], st["debate"] = [], "", _iso(), {}
    _save()
    activity.log("autotrade", "결정 팀을 비움 (모의로 돌림)")


def halt_now(why: str = "사용자가 정지를 눌렀습니다") -> str:
    """새 매수·판단을 멈춘다 (비밀번호 없이). 보유 손절·목표·마감 청산은 계속 돈다"""
    st = load()
    if st["mode"] == "off":
        return "미국 자동매매가 꺼져 있습니다"
    if st["halt"] and st["halt"]["kind"] == "bot":
        return "이미 정지 중입니다"
    st["halt"] = {"kind": "bot", "at": _iso(), "why": why, "flat": False}
    _save()
    activity.log("autotrade_us", f"정지: {why}", by="미국 봇", result="정지")
    return "미국 봇을 멈췄습니다. 새 매수·판단을 하지 않고, 보유 종목의 손절·마감 청산은 계속합니다. 다시 켜려면 사이트에서 비밀번호가 필요합니다"


async def resume(password: str) -> dict:
    settings.check_password(password)
    st = load()
    async with _order_lock:
        if not st["halt"]:
            return {"ok": True}
        st["halt"], st["fails"], st["dataFails"], st["hits"] = None, 0, 0, 0
        st["peak"], st["day"]["start"] = 0.0, None  # 지금 평가를 새 기준으로 (안 그러면 바로 다시 멈춘다)
        _save()
    await notify("[미국 봇] 정지를 풀었습니다 (지금 평가가 새 기준)", silent=True, cat="bot_report")
    return {"ok": True}


async def decide_now() -> dict:
    st = load()
    now = _now()
    if st["mode"] not in ("live", "watch"):
        raise HTTPException(409, "미국 자동매매가 꺼져 있습니다")
    if not session_regular(now):
        raise HTTPException(409, "미국 정규장 시간에만 판단합니다")
    if why := halt_reason(st, now):
        raise HTTPException(409, f"지금은 판단하지 않습니다: {why}")
    if not st["team"]:
        raise HTTPException(409, "결정 팀을 먼저 고르세요")
    if not ai.configured():
        raise HTTPException(409, "AI 가 연결돼 있지 않습니다")
    if _deciding["on"]:
        raise HTTPException(409, "이미 판단하는 중입니다")
    rec = await _decision_task("지금 판단")
    return {"view": (rec or {}).get("view", ""), "results": (rec or {}).get("results", []), "error": (rec or {}).get("error", "") or st["lastError"]}


def brief() -> dict:
    st = load()
    h = st["halt"]
    return {"mode": st["mode"], "halted": bool(h), "why": h["why"] if h else "", "kind": h["kind"] if h else ""}


def _real_numbers(st: dict) -> dict:
    """화면에 보일 오늘·누적 숫자. 옛 '주문 멈춤' 가짜 장부의 숫자는 빼고 보인다 (파일은 그대로).
    2026-12-17 사용자: 달러 거래를 한 적이 없는데 계좌에 -달러가 보인다 → 가짜 장부 평가(kind shadow)·가짜 청산 통계를 숨김"""
    last, day, stats, peak = st["last"], st["day"], st["stats"], st["peak"]
    if not config.PAPER:
        if (last or {}).get("kind") == "shadow":
            last, peak = {}, None
            day = {**day, "start": None, "orders": 0, "buys": 0, "realized": 0.0, "closed": 0}
        if not _real(st["orders"]):
            stats = {"n": 0, "win": 0, "pnl": 0.0}
    return {"day": day, "peak": peak, "last": last, "stats": stats}


def _real(orders: list) -> list:
    """실전 주문만 (2026-12-17 사용자: 가짜 거래는 안 한다. 옛 '주문 멈춤' 기록은 파일에만 남기고 화면에는 안 보인다)"""
    return orders if config.PAPER else [o for o in orders if not o.get("shadow")]


async def view() -> dict:
    st = load()
    L = limits(st)
    now = _now()
    g = settings.load()
    eff = L["maxPosUsd"] * (0.5 if st["day"]["soft"] else 1.0)
    return {
        "mode": st["mode"], "modeName": MODES[st["mode"]], "limits": L, "defaults": DEFAULT_LIMITS,
        "fields": [{"key": k, "label": lb, "unit": u, "group": gp, "min": lo, "max": hi, "step": sp, "kind": kd} for k, lb, u, gp, lo, hi, sp, kd in FIELDS],
        "halt": st["halt"], **_real_numbers(st), "history": [h for h in st["history"][-120:] if config.PAPER or h.get("mode") != "watch"], "intraday": st["intraday"]["pts"], "effPos": round(eff, 2),
        "orders": _real(st["orders"])[-30:], "trades": _real(st["orders"]), "decisions": st["decisions"][-12:], "changed": st["changed"][-10:],
        "team": [{"id": m["id"], "name": harness.agent_name(m), "role": m["role"]} for m in harness.team_of({"team": st["team"]})], "teamFrom": st["teamFrom"], "teamAt": st.get("teamAt", ""),
        "teams": [{"id": a["id"], "name": a["name"], "n": len(a["team"])} for a in harness.load()["accounts"]],
        "ai": ai.configured(), "telegram": telegram.configured(), "deciding": _deciding["on"], "blockWhy": decision_block(st, now), "session": market.us_session(now), "clock": clock(now),
        "global": {k: g[k] for k in ("orderLimit", "dailyMaxOrders", "dailyMaxAmount", "emergency")},
        "shadow": ({"cash": round(st["shadow"]["cash"], 2), "pos": len(st["shadow"]["pos"])} if st["mode"] == "watch" and st.get("shadow") else None),
        "lastError": st["lastError"], "now": _iso(now),
    }


# ---------- 텔레그램 (telegram.py 가 이 모듈을 직접 부르지 않도록 등록해 둔다) ----------
def _is_cmd(text: str) -> bool:
    t = text.strip().split()
    return bool(t) and t[0] in ("/미정지", "/미상태", "/미청산")


async def _on_text(cmd: str) -> None:
    try:
        if cmd == "/미정지":
            await telegram.send(halt_now("텔레그램 /미정지"))
        elif cmd == "/미청산":
            st = load()
            halt_now("텔레그램 /미청산")
            ev = await flatten("텔레그램 /미청산")
            await telegram.send("미국 봇 전량 청산을 요청했습니다" + (f" ({len(ev)}건)" if ev else "") + (f"\n{st['lastError']}" if st["lastError"] else ""))
        else:
            st = load()
            la = st["last"] or {}
            await telegram.send(f"[미국 봇] {MODES[st['mode']]}" + (f" · 정지: {st['halt']['why']}" if st["halt"] else "") + f"\n평가 ${la.get('equity', 0):,.2f} · 오늘 {la.get('pnlDay', 0):+,.2f}달러 · 보유 {len(la.get('positions') or [])}종목 · 오늘 주문 {st['day']['orders']}번")
    except Exception as e:  # noqa: BLE001
        telegram.last_error = f"{telegram.now_text()} 미국 봇 명령 실패: {e.__class__.__name__}"


def _text_hook(text: str) -> bool:
    if not _is_cmd(text):
        return False
    asyncio.get_running_loop().create_task(_on_text(text.strip().split()[0]))
    return True


def _button_hook(data: str) -> str:
    return halt_now("텔레그램 [미국 봇 정지] 단추") if data == "u:halt" else "처리할 수 없는 단추입니다"


telegram.text_hooks.append(_text_hook)
telegram.button_hooks["u:"] = _button_hook


# ---------- 반복 ----------
async def _daily_report(now: datetime) -> None:
    st = load()
    if st["mode"] == "off":
        return
    k = clock(now)
    day = trade_day(now)
    mins = k["close"] - k["to_close"]  # 뉴욕 지금 시각(분)
    if mins < k["close"] + 10 or mins >= k["close"] + 130 or not holidays.us_trading_day(market.us_trade_date(now)):
        return
    d = st["day"]
    if st["report"].get("day") == day or d.get("day") != day or d.get("start") is None:
        return
    st["report"] = {"day": day}
    la = st["last"] or {}
    _save()
    await notify(
        f"[미국 봇] 오늘 요약 ({MODES[st['mode']]}) · 평가 손익 {la.get('pnlDay', 0):+,.2f}달러 · 주문 {d['orders']}번 (매수 {d['buys']}) · 청산 {d['closed']}건, 근사 실현 {d['realized']:+,.2f}달러"
        + (f"\n남은 보유 {len(la.get('positions') or [])}종목 — 직접 확인하세요" if la.get("positions") else "") + (f"\n정지: {st['halt']['why']}" if st["halt"] else "")
        + (f"\n{ai.limit_line()}" if ai.limit_line() else ""),
        silent=True,
        cat="bot_report",
    )


async def run_forever() -> None:
    while True:
        try:
            if config.kis_configured():
                await tick()
                await _daily_report(_now())
        except Exception as e:  # noqa: BLE001 - 봇 반복이 죽지 않게
            load()["lastError"] = f"{_now():%H:%M:%S} {e.__class__.__name__}: {e}"[:300]
        await asyncio.sleep(30)

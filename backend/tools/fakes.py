"""시험(backend/tests)과 시험 서버(backend/tools/dev_server.py)가 같이 쓰는 가짜들 (2026-12-01)

진짜 시세·AI·텔레그램은 쓰지 않는다. 가짜 AI 는 지시문과 질문에 들어 있는 말(키워드)을 보고 정해진 JSON 으로 답한다.
새 기능(대화, 루틴 …)을 만들 때 그 기능의 가짜 답도 여기에 같이 넣는다.
"""

import asyncio
import json

PX = {"MSFT": 400.0, "QQQ": 500.0, "AAPL": 200.0, "KO": 60.0, "AMD": 150.0, "BND": 72.0, "005930": 70000.0}
# 시험 서버에서 "지금 가격 = 기준가 × 이 값". 2일 전 판단을 채점할 때 맞고 틀림이 섞여 보이게 한다
MOVE = {"MSFT": 1.04, "QQQ": 0.95, "AAPL": 0.98, "KO": 1.02, "AMD": 0.90}


# 칸 하나를 다시 만들 때 가짜 AI 가 주는 값
FIELD_SAMPLES = {
    "name": "새 개미", "motto": "다시 만든 말버릇", "tagline": "다시 만든 한 줄 소개", "job": "다시 만든 맡은 일", "personality": "다시 만든 성격",
    "voice": "반말, 짧게", "backstory": "다시 만든 배경 이야기", "likes": ["커피", "산책"], "dislikes": ["야근"], "risk": 70, "philosophy": "다시 만든 투자 철학",
}


def dumps(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


async def price_of(asset: str, code: str) -> tuple[float, str]:
    return PX.get(code, 100.0) * MOVE.get(code, 1.0), code


async def context(a: dict, mkt: str) -> str:
    return f"[시험 데이터] {a['name']} {mkt}"


def make_ai(systems: list | None = None, hq: dict | None = None, extra: list | None = None):
    """가짜 ai.ask_system. systems 를 주면 받은 지시문을 거기에 모은다. extra 는 (system, prompt) → 답 또는 None 인 함수 목록(먼저 본다)"""

    async def ask(system: str, prompt: str, max_tokens: int = 1500) -> str:
        if systems is not None:
            systems.append(system)
        for f in extra or []:
            r = f(system, prompt)
            if r is not None:
                return r
        if "[개미 대화]" in system:
            said = prompt.split("[사용자 말]", 1)[-1].strip()
            if "매일 아침" in said:
                return dumps({"reply": "알겠어요. 아침 브리핑 루틴 초안을 만들었어요. 아래 카드를 눌러 등록해 주세요.", "routine": {"name": "아침 브리핑", "when": {"type": "weekdays", "time": "07:30"}, "task": "간밤 미국장과 내 보유 종목을 세 줄로 알려 줘", "sources": ["asset", "market"], "deliver": {"app": True, "telegram": False}}})
            if "주문" in said or "사 줘" in said:
                return dumps({"reply": "나는 글만 써서 직접 주문은 못 해요. 주문 화면에서 직접 하셔야 해요.", "routine": None})
            return dumps({"reply": f"(가짜 개미) '{said[:30]}' 에 대한 생각이에요.", "routine": None})
        if "[개미 루틴]" in system:
            task = prompt.split("[시킬 일]", 1)[-1].strip().splitlines()[0]
            return f"(가짜 개미) 루틴 글이에요. '{task[:30]}' 에 대해 간밤 시장은 조용했고, 내 보유 종목도 크게 흔들리지 않았어요."
        if "개미 캐릭터를 만든다" in system:
            return dumps(
                {
                    "name": "배당 개미", "role": "analyst", "persona": "buffett", "risk": 25,
                    "tagline": "배당을 먼저 보는 느긋한 개미", "job": "배당을 10년 넘게 늘린 회사를 찾아 오래 들고 간다.",
                    "personality": "느긋하고 말수가 적다. 급등주 이야기가 나오면 한숨부터 쉰다.", "voice": "존댓말, 짧게, 숫자부터",
                    "backstory": "작은 배당주 하나로 시작해 20년째 같은 집 앞 벤치에서 주식 책을 읽는다.", "likes": ["배당", "낮잠", "벤치"], "dislikes": ["급등주", "빚"],
                    "motto": "배당은 거짓말을 안 해", "philosophy": "배당을 10년 넘게 늘린 회사만 본다.", "color": 4,
                }
            )
        if "칸 하나를 다시 만든다" in system:
            field = prompt.split("[다시 만들 칸]", 1)[1].splitlines()[0].strip()
            return dumps({field: FIELD_SAMPLES.get(field, "다시 만든 값")})
        if '"lessons"' in system:
            return dumps({"lessons": ["시험 교훈: 이익이 꾸준한 대형주 사자는 맞았다", "시험 교훈: 반도체가 급락한 날은 반대가 맞았다"], "note": "시험"})
        if '"moves"' in system:
            return dumps(hq or {"view": "시험 본부: 큰 변화 없음", "moves": []})
        if '"stance"' in prompt:
            return dumps({"opinion": "시험 전략: 미국은 방어주 위주로 유지", "stance": "유지"})
        if '"picks"' in prompt:
            return dumps({"opinion": "시험 분석: 큰 회사 중심으로 본다", "picks": [{"side": "buy", "code": "MSFT", "reason": "시험 근거"}]})
        if '"block"' in prompt:
            return dumps({"opinion": "시험 리스크: QQQ 는 반도체 비중이 커서 반대", "block": ["QQQ"]})
        return dumps({"view": "시험 결정: 토론대로 MSFT 를 담는다", "orders": [{"side": "buy", "market": "us", "code": "MSFT", "amountKrw": 900000, "reason": "시험"}]})

    return ask


async def ask_once(prompt: str, ctx: str) -> str:
    return "- (가짜 AI) 시험 답변입니다.\n- 진짜 AI 는 부르지 않았습니다."


async def brief(events: list[str], ctx: str) -> str:
    return "- (가짜 AI) 알림 요약 시험"


async def answer(b, ctx: str):
    """가짜 ai.answer: 글자가 생기는 것처럼 조금씩 내보낸다"""
    from app import ai

    ai._check(b)

    async def gen():
        parts = ["- 반도체 비중이 높아 ", "한 업종에 많이 몰려 있습니다.\n", "- 현금 비중을 정해 두면 좋습니다."] if getattr(b, "review", False) else ["그 관점에서 보면 ", "먼저 확인할 것은 ", "업종 비중입니다."]
        for x in parts:
            await asyncio.sleep(0.2)
            yield x

    return gen()


class FakeBroker:
    """가짜 증권사 창구 (2026-12-02, 실계좌 봇 시험·시험 서버용). broker.RealBroker 와 같은 모양.
    주문은 바로 체결된 것으로 치고, 한도 검사는 하지 않는다 (그건 엔진 몫). 엔진에는 진짜 창구로 보인다 (kind='real')."""

    kind = "real"
    FEE = 0.00015

    def __init__(self, cash: float = 500_000, ts=None):
        import time

        self.cash = float(cash)
        self.pos: dict[str, dict] = {}  # 코드 → {qty, avg, name}
        self.px: dict[str, dict] = {}  # 코드 → 시세 (set_price 로 넣는다)
        self.calls: list[tuple] = []  # (종류, 코드, 수량, 가격)
        self.open: list[dict] = []  # open_orders 가 돌려줄 미체결 주문
        self.canceled: list[str] = []
        self.fail: dict[str, str] = {}  # {"buy": "거절 글", "sell": "거절 글"} 를 넣으면 그 주문을 거절한다
        self.fail_status = 400
        self.snap_error: Exception | None = None
        self.quote_missing: set[str] = set()
        self.instant = True  # False 면 주문이 체결되지 않고 open 에 남는다
        self.ts = ts or time.time
        self.seq = 0

    def set_price(self, code: str, price: int, ask: int | None = None, bid: int | None = None, **kw) -> None:
        self.px[code] = {"code": code, "name": kw.pop("name", code), "price": price, "prev": kw.pop("prev", price), "open": kw.pop("open", price), "high": kw.pop("high", price), "low": kw.pop("low", price),
                         "upper": kw.pop("upper", int(price * 1.3)), "lower": kw.pop("lower", int(price * 0.7)), "ask": ask if ask is not None else price, "bid": bid if bid is not None else price, "askQty": 1000, "bidQty": 1000, **kw}

    def give(self, code: str, qty: int, avg: float, name: str = "") -> None:
        """내가 직접 가진 보유 (봇이 산 것이 아님)"""
        self.pos[code] = {"qty": qty, "avg": avg, "name": name or code}

    async def snapshot(self) -> dict:
        if self.snap_error:
            raise self.snap_error
        pos = {}
        for c, p in self.pos.items():
            px = (self.px.get(c) or {}).get("price") or p["avg"]
            pos[c] = {"code": c, "name": p["name"], "qty": p["qty"], "sellable": p["qty"], "avg": p["avg"], "price": px}
        return {"cash": int(self.cash), "cashTotal": int(self.cash), "positions": pos, "at": self.ts()}

    async def quote(self, code: str) -> dict:
        if code in self.quote_missing or code not in self.px:
            raise RuntimeError("시세 없음")
        return {**self.px[code], "at": self.ts()}

    def _no(self) -> str:
        self.seq += 1
        return f"F{self.seq}"

    def _stamp(self) -> dict:
        """미체결 주문에 붙는 날짜·시각 (한국 시간, 시험 시계 기준)"""
        from datetime import datetime, timedelta, timezone

        n = datetime.fromtimestamp(self.ts(), timezone(timedelta(hours=9)))
        return {"date": n.strftime("%Y-%m-%d"), "time": n.strftime("%H:%M:%S")}

    async def buy(self, code: str, qty: int, price: float, name: str = "") -> dict:
        self.calls.append(("buy", code, qty, price))
        if self.fail.get("buy"):
            return {"ok": False, "msg": self.fail["buy"], "status": self.fail_status}
        no = self._no()
        if self.instant:
            self.cash -= price * qty * (1 + self.FEE)
            p = self.pos.get(code)
            if p:
                n = p["qty"] + qty
                p["avg"] = (p["avg"] * p["qty"] + price * qty) / n
                p["qty"] = n
            else:
                self.pos[code] = {"qty": qty, "avg": float(price), "name": name or code}
        else:
            self.open.append({"no": no, "code": code, "name": name or code, "side": "buy", "qty": qty, "left": qty, "price": int(price), "status": "미체결", **self._stamp()})
        return {"ok": True, "no": no, "msg": "접수", "status": 200}

    async def sell(self, code: str, qty: int, kind: str, price: float = 0, name: str = "") -> dict:
        self.calls.append(("sell", code, qty, price, kind))
        if self.fail.get("sell"):
            return {"ok": False, "msg": self.fail["sell"], "status": self.fail_status}
        p = self.pos.get(code)
        if not p or qty > p["qty"]:
            return {"ok": False, "msg": "매도가능수량이 모자랍니다", "status": 400}
        no = self._no()
        if self.instant:
            self.cash += price * qty * (1 - self.FEE - 0.002)
            p["qty"] -= qty
            if p["qty"] <= 0:
                self.pos.pop(code)
        else:
            self.open.append({"no": no, "code": code, "name": name or code, "side": "sell", "qty": qty, "left": qty, "price": int(price), "status": "미체결", **self._stamp()})
        return {"ok": True, "no": no, "msg": "접수", "status": 200}

    async def open_orders(self) -> list[dict]:
        return list(self.open)

    async def cancel(self, no: str) -> bool:
        self.canceled.append(no)
        self.open = [o for o in self.open if o["no"] != no]
        return True


class FakeUSBroker:
    """가짜 미국 증권사 창구 (2026-12-03, 실계좌 미국 봇 시험용). broker_us.RealUSBroker 와 같은 모양, 단위는 달러.
    주문은 바로 체결된 것으로 치고, 한도 검사는 하지 않는다 (그건 엔진 몫). 엔진에는 진짜 창구로 보인다 (kind='real')."""

    kind = "real"
    FEE = 0.0025

    def __init__(self, cash: float = 300.0, ts=None):
        import time

        self.cash = float(cash)
        self.pos: dict[str, dict] = {}  # 티커 → {qty, avg, name}
        self.px: dict[str, dict] = {}  # 티커 → 시세 (set_price 로 넣는다)
        self.calls: list[tuple] = []  # (종류, 티커, 수량, 가격)
        self.open: list[dict] = []
        self.canceled: list[str] = []
        self.fail: dict[str, str] = {}
        self.fail_status = 400
        self.snap_error: Exception | None = None
        self.quote_missing: set[str] = set()
        self.instant = True
        self.ts = ts or time.time
        self.seq = 0

    def set_price(self, sym: str, price: float, ask: float | None = None, bid: float | None = None, **kw) -> None:
        self.px[sym] = {"code": sym, "name": kw.pop("name", sym), "price": price, "prev": kw.pop("prev", price), "open": kw.pop("open", price), "high": kw.pop("high", price), "low": kw.pop("low", price),
                        "ask": ask if ask is not None else price, "bid": bid if bid is not None else price, "askQty": 1000, "bidQty": 1000, **kw}

    def give(self, sym: str, qty: int, avg: float, name: str = "") -> None:
        """내가 직접 가진 보유 (봇이 산 것이 아님)"""
        self.pos[sym] = {"qty": qty, "avg": avg, "name": name or sym}

    async def snapshot(self) -> dict:
        if self.snap_error:
            raise self.snap_error
        pos = {}
        for c, p in self.pos.items():
            px = (self.px.get(c) or {}).get("price") or p["avg"]
            pos[c] = {"code": c, "name": p["name"], "qty": p["qty"], "sellable": p["qty"], "avg": p["avg"], "price": px, "excd": "NAS"}
        return {"cash": round(self.cash, 2), "cashTotal": round(self.cash, 2), "positions": pos, "at": self.ts()}

    async def quote(self, sym: str) -> dict:
        if sym in self.quote_missing or sym not in self.px:
            raise RuntimeError("시세 없음")
        return {**self.px[sym], "at": self.ts()}

    def _no(self) -> str:
        self.seq += 1
        return f"U{self.seq}"

    async def buy(self, sym: str, qty: int, price: float, name: str = "") -> dict:
        self.calls.append(("buy", sym, qty, price))
        if self.fail.get("buy"):
            return {"ok": False, "msg": self.fail["buy"], "status": self.fail_status}
        no = self._no()
        if self.instant:
            self.cash -= price * qty * (1 + self.FEE)
            p = self.pos.get(sym)
            if p:
                n = p["qty"] + qty
                p["avg"] = (p["avg"] * p["qty"] + price * qty) / n
                p["qty"] = n
            else:
                self.pos[sym] = {"qty": qty, "avg": float(price), "name": name or sym}
        else:
            self.open.append({"no": no, "code": sym, "name": name or sym, "side": "buy", "left": qty, "price": price, "date": "", "time": ""})
        return {"ok": True, "no": no, "msg": "접수", "status": 200}

    async def sell(self, sym: str, qty: int, kind: str, price: float = 0, name: str = "") -> dict:
        self.calls.append(("sell", sym, qty, price))
        if self.fail.get("sell"):
            return {"ok": False, "msg": self.fail["sell"], "status": self.fail_status}
        p = self.pos.get(sym)
        if not p or qty > p["qty"]:
            return {"ok": False, "msg": "매도가능수량이 모자랍니다", "status": 400}
        no = self._no()
        if self.instant:
            self.cash += price * qty * (1 - self.FEE)
            p["qty"] -= qty
            if p["qty"] <= 0:
                self.pos.pop(sym)
        else:
            self.open.append({"no": no, "code": sym, "name": name or sym, "side": "sell", "left": qty, "price": price, "date": "", "time": ""})
        return {"ok": True, "no": no, "msg": "접수", "status": 200}

    async def open_orders(self) -> list[dict]:
        return list(self.open)

    async def cancel(self, no: str) -> bool:
        self.canceled.append(no)
        self.open = [o for o in self.open if o["no"] != no]
        return True


async def claude_code(system: str, msgs: list, session=None, resume=False):
    """가짜 ai._claude_code (비서 세션): 진짜 Claude 를 띄우지 않고 이어 쓰는지만 답에 보인다"""
    q = msgs[-1]["content"].rsplit("[사용자]", 1)[-1].strip()
    for x in [f"({'세션 이어 감' if resume else '새 세션'}) ", "가짜 비서 답입니다. ", f"받은 말: {q[:40]}"]:
        await asyncio.sleep(0.2)
        yield x
    # 말에 따라 할 일 블록을 낸다 (화면에서 실행·비밀번호 칸을 눌러 보게)
    acts = [v for k, v in ASSISTANT_ACTS if k in q]
    if acts:
        await asyncio.sleep(0.2)
        yield "\n```action\n" + json.dumps([a for x in acts for a in x], ensure_ascii=False) + "\n```"


# 시험 서버 비서: 말 속 낱말 → 할 일 (assistant_actions.py 형식)
ASSISTANT_ACTS = [
    ("업비트", [{"type": "ledger_account_add", "name": "업비트"}, {"type": "ledger_record_add", "account": "업비트", "kind": "buy", "asset": "coin", "symbol": "BTC", "qty": 0.01407048, "price": 106553026}]),
    ("한도", [{"type": "limits", "orderLimit": 2_000_000}]),
    ("자동매매 켜", [{"type": "bot_mode", "market": "kr", "mode": "live"}]),
    ("자동매매 꺼", [{"type": "bot_mode", "market": "kr", "mode": "off"}]),
    ("비상 정지 켜", [{"type": "emergency", "on": True}]),
    ("비상 정지 풀", [{"type": "emergency", "on": False}]),
    ("손절", [{"type": "rule_add", "code": "005930", "kind": "stop", "pct": 5, "mode": "notify"}]),
    ("삼성전자 열", [{"type": "open", "stock": "005930"}]),
    ("스킬", [{"type": "skill_add", "name": "비서개미", "role": "analyst", "persona": "lynch", "temper": "mid"}]),
    ("팀 지워", [{"type": "team_delete", "team": "추세 2인"}]),
    ("잘못", [{"type": "ledger_record_add", "account": "없는계좌", "asset": "coin", "symbol": "BTC", "qty": 1, "price": 1}]),
]

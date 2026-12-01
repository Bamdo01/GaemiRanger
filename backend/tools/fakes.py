"""시험(backend/tests)과 시험 서버(backend/tools/dev_server.py)가 같이 쓰는 가짜들 (2026-12-01)

진짜 시세·AI·텔레그램은 쓰지 않는다. 가짜 AI 는 지시문과 질문에 들어 있는 말(키워드)을 보고 정해진 JSON 으로 답한다.
새 기능(대화, 루틴 …)을 만들 때 그 기능의 가짜 답도 여기에 같이 넣는다.
"""

import asyncio
import json

PX = {"MSFT": 400.0, "QQQ": 500.0, "AAPL": 200.0, "KO": 60.0, "AMD": 150.0, "BND": 72.0, "005930": 70000.0}
# 시험 서버에서 "지금 가격 = 기준가 × 이 값". 2일 전 판단을 채점할 때 맞고 틀림이 섞여 보이게 한다
MOVE = {"MSFT": 1.04, "QQQ": 0.95, "AAPL": 0.98, "KO": 1.02, "AMD": 0.90}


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
        if "개미 캐릭터를 만든다" in system:
            return dumps({"name": "배당 개미", "role": "analyst", "persona": "buffett", "temper": "cons", "motto": "배당은 거짓말을 안 해", "philosophy": "배당을 10년 넘게 늘린 회사만 본다.", "color": 4})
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

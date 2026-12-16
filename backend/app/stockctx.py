"""질문에 나온 종목의 시세를 코드가 찾아 AI 자료로 만든다 (2026-12-16 사용자: 봇을 정말 쓸 만하게).

봇(AI)에게는 도구를 주지 않는다 (ai.py 의 --tools ""). 그래서 "삼성전자 어때?" 같은 질문에는 코드가 먼저
종목을 알아보고, 읽기 전용 시세(현재가·전일비·52주·PER)를 글로 적어 자료에 넣어 준다.

- 종목은 이름·코드·티커·줄임말이 **정확히** 맞을 때만 인정한다 ("오늘"이 어떤 회사 이름에 들어 있어도 안 잡힘)
- 한 번에 2종목까지, 시세를 못 받으면 그 종목은 건너뛴다 (대화가 멈추지 않게)
- 주문·계좌에는 손대지 않는다 (시세 읽기만)
"""

import asyncio
import re

from . import market, searchdata, views

JOSA1 = "은는이가을를의도로에와과만"
JOSA2 = ("이랑", "에서", "에게", "한테", "이나", "처럼", "보다", "이면", "이라", "으로", "부터", "까지", "이야", "인데", "이고", "이도")
MAX_STOCKS = 2


def _clean(tok: str) -> list[str]:
    """한 낱말의 후보: 그대로, 끝의 조사를 뗀 것 ('삼성전자는' → '삼성전자')"""
    out = [tok]
    if re.search(r"[가-힣]$", tok):
        if len(tok) > 3 and tok[-2:] in JOSA2:
            out.append(tok[:-2])
        if len(tok) > 2 and tok[-1] in JOSA1:
            out.append(tok[:-1])
    return out


def find(text: str) -> list[dict]:
    """글에서 종목 찾기: [{code, name, market}] 최대 MAX_STOCKS 개, 나온 순서"""
    found: list[dict] = []
    seen: set[str] = set()
    for tok in re.findall(r"[0-9A-Za-z가-힣&.]+", text or ""):
        for cand in _clean(tok):
            n = searchdata.norm(cand)
            if len(n) < 2:
                continue
            try:
                hits = views.search(cand)
            except Exception:  # noqa: BLE001 - 검색이 실패해도 대화는 계속
                hits = []
            top = hits[0] if hits else None
            if not top:
                continue
            same = (
                searchdata.norm(top["name"]) == n
                or top["code"].upper() == cand.upper()
                or searchdata.ALIASES.get(n) == top["code"]
            )
            # 영어 낱말(the, is …)이 티커로 잡히지 않게: 티커는 대문자로 쓴 것만
            if top["market"] == "미국" and re.fullmatch(r"[A-Za-z.]+", cand) and not cand.isupper() and searchdata.norm(top["name"]) != n:
                same = False
            if same and top["code"] not in seen:
                seen.add(top["code"])
                found.append(top)
                break
        if len(found) >= MAX_STOCKS:
            break
    return found


def _line(q: dict, name: str, code: str, cur: str) -> str:
    price, prev = q.get("price") or 0, q.get("prev") or 0
    unit = "$" if cur == "USD" else ""
    suf = "" if cur == "USD" else "원"
    ch = f"{(price - prev) / prev * 100:+.2f}%" if prev else "-"
    parts = [f"{name}({code}) 현재 {unit}{price:,.2f}{suf}" if cur == "USD" else f"{name}({code}) 현재 {int(price):,}{suf}", f"전일비 {ch}"]
    if q.get("high") or q.get("low"):
        parts.append(f"오늘 고 {q.get('high') or 0:,.2f} 저 {q.get('low') or 0:,.2f}" if cur == "USD" else f"오늘 고 {int(q.get('high') or 0):,} 저 {int(q.get('low') or 0):,}")
    if q.get("w52h") and q.get("w52l"):
        parts.append(f"52주 고 {q['w52h']:,.2f} 저 {q['w52l']:,.2f}" if cur == "USD" else f"52주 고 {int(q['w52h']):,} 저 {int(q['w52l']):,}")
        if price and q["w52h"]:
            parts.append(f"52주 고점 대비 {(price / q['w52h'] - 1) * 100:+.1f}%")
    if q.get("per"):
        parts.append(f"PER {q['per']:.1f}")
    if q.get("pbr"):
        parts.append(f"PBR {q['pbr']:.2f}")
    return "- " + ", ".join(parts)


async def _quote(s: dict) -> str | None:
    try:
        if s["market"] == "미국":
            return _line(await asyncio.wait_for(views.us_detail(s["code"]), 6), s["name"], s["code"], "USD")
        return _line(await asyncio.wait_for(market.quote_fast(s["code"]), 6), s["name"], s["code"], "KRW")
    except Exception:  # noqa: BLE001 - 시세를 못 받으면 그 종목만 건너뛴다
        return None


async def context(text: str) -> str:
    """질문에 나온 종목들의 시세 글. 없으면 빈 글"""
    stocks = find(text)
    if not stocks:
        return ""
    lines = [x for x in await asyncio.gather(*[_quote(s) for s in stocks]) if x]
    if not lines:
        return ""
    return "\n[질문에 나온 종목 — 코드가 방금 받은 읽기 전용 시세. 이 숫자만 근거로 말하고, 없는 숫자는 지어내지 않는다]\n" + "\n".join(lines)

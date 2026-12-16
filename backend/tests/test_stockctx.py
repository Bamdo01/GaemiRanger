"""봇이 질문에 나온 종목의 시세를 근거로 답하게 하는 자료 (stockctx): 종목 알아보기와 시세 글"""

import asyncio

from app import market, stockctx, views


def run(c):
    return asyncio.run(c)


def test_find_exact_names_codes_and_aliases():
    assert [s["code"] for s in stockctx.find("오늘 삼성전자 어떻게 봐?")] == ["005930"]
    assert [s["code"] for s in stockctx.find("삼성전자는 얼마야")] == ["005930"]  # 조사 떼기
    assert [s["code"] for s in stockctx.find("삼전 vs 하닉")] == ["005930", "000660"]
    assert [s["code"] for s in stockctx.find("005930 어때")] == ["005930"]


def test_find_ignores_ordinary_words():
    assert stockctx.find("오늘 시장 어때?") == []
    assert stockctx.find("내 자산에서 위험한 곳 알려줘") == []
    assert stockctx.find("what is the plan") == []


def test_find_caps_at_two():
    assert len(stockctx.find("삼성전자 SK하이닉스 현대차 기아")) == 2


def test_context_has_real_numbers_and_skips_failures(monkeypatch):
    async def fake(code):
        if code == "000660":
            raise RuntimeError("시세 실패")
        return {"price": 208000, "prev": 212910, "high": 210080, "low": 205920, "w52h": 250000, "w52l": 150000, "per": 12.3, "pbr": 1.2}

    monkeypatch.setattr(market, "quote_fast", fake)
    t = run(stockctx.context("삼전이랑 하닉 비교해 줘"))
    assert "삼성전자(005930) 현재 208,000원" in t and "-2.31%" in t and "PER 12.3" in t
    assert "SK하이닉스" not in t  # 못 받은 종목은 건너뜀
    assert "지어내지 않는다" in t


def test_context_empty_when_no_stock():
    assert run(stockctx.context("안녕")) == ""

"""자산 지킴이 (2026-12-02, LOOP '지킴이 시험 옮기기'): 위험 찾기·리밸런싱 계산·질문 간격(4시간/하루)·"나중에" 버튼·텔레그램 명령·남의 대화방 무시.

텔레그램·AI·시세는 모두 가짜. 지킴이는 주문을 내지 않는다 (판다/안 판다는 언제나 사용자가).
"""

import ast
import asyncio
import copy
import inspect
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import ai, alerts, config, guard, market, telegram

KST = market.KST
NOON = datetime(2026, 11, 24, 12, 0, tzinfo=KST)

# 삼성전자 하나가 자산의 절반 넘게, 반도체 업종 70%, 현금 3% 인 쏠린 포트폴리오 (총자산 18,225,000원)
PORT = {
    "cash": 500000,
    "holdings": [
        {"code": "005930", "name": "삼성전자", "asset": "kr", "sector": "반도체", "qty": 100, "avg": 110000, "price": 96000, "prev": 100000},
        {"code": "000660", "name": "SK하이닉스", "asset": "kr", "sector": "반도체", "qty": 5, "avg": 500000, "price": 635000, "prev": 614000},
        {"code": "069500", "name": "KODEX 200", "asset": "kr", "sector": "기타", "qty": 50, "avg": 35000, "price": 36000, "prev": 36500},
        {"code": "us:AAPL", "name": "애플", "asset": "us", "sector": "해외주식", "qty": 5, "avg": 300000, "price": 330000, "prev": 328000},
        {"code": "gold", "name": "금 99.99", "asset": "gold", "sector": "금", "qty": 10, "avg": 120000, "price": 150000, "prev": 150000},
    ],
}
# 목표(주식70 금10 현금20)에 딱 맞고 개별 종목·업종 쏠림이 없는 포트폴리오 (총자산 1,000만원)
SAFE = {
    "cash": 2_000_000,
    "holdings": [
        {"code": "069500", "name": "KODEX 200", "asset": "kr", "sector": "기타", "qty": 100, "avg": 65000, "price": 70000, "prev": 70000},
        {"code": "gold", "name": "금 99.99", "asset": "gold", "sector": "금", "qty": 10, "avg": 90000, "price": 100000, "prev": 100000},
    ],
}


@pytest.fixture
def gd(monkeypatch):
    """가짜 텔레그램(보낸 글·고친 글을 out 에), 가짜 AI(받은 질문을 prompts 에), 가짜 시세, 한낮 12시. 포트폴리오는 s.port 로 바꾼다"""
    out: list[tuple] = []
    calls: list[tuple] = []
    prompts: list[str] = []
    s = SimpleNamespace(out=out, calls=calls, prompts=prompts, port=copy.deepcopy(PORT), now=NOON)

    async def send(text, buttons=None, silent=False):
        out.append(("send", text, buttons))
        return len(out)

    async def edit(mid, text, buttons=None):
        out.append(("edit", text, buttons))

    async def call(method, **params):
        calls.append((method, params))
        return {}

    async def ask_once(prompt, ctx):
        prompts.append(prompt)
        return "- (가짜 AI) 근거를 보면 지금 정하는 게 좋습니다."

    async def ctx():
        return ""

    async def candles(code, period):
        return [{"h": 100000 - i * 100, "l": 80000 + i * 50, "c": 0} for i in range(65)]

    monkeypatch.setattr(telegram, "send", send)
    monkeypatch.setattr(telegram, "edit", edit)
    monkeypatch.setattr(telegram, "call", call)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(ai, "ask_once", ask_once)
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(alerts, "_ctx", ctx)
    monkeypatch.setattr(alerts, "_portfolio", lambda: s.port)
    monkeypatch.setattr(market, "fetch_candles", candles)
    monkeypatch.setitem(market.quotes, "005930", {"w52h": 120000, "cap": 500})
    monkeypatch.setitem(market.quotes, "069500", {"w52h": 40000, "cap": 0})
    monkeypatch.setattr(guard, "_now", lambda: s.now)
    monkeypatch.setattr(guard, "NEXT_DELAY", 0)
    guard._hist.clear()
    alerts.recent.clear()
    yield s
    alerts.recent.clear()
    guard._hist.clear()


def run(coro):
    return asyncio.run(coro)


async def settle():
    await asyncio.sleep(0.05)  # create_task 로 뒤에서 도는 AI 한마디·다음 질문이 끝나기를


def sends(s):
    return [t for kind, t, _ in s.out if kind == "send"]


def earlier(key: str, hours: float) -> None:
    """마지막으로 물은 때를 hours 시간 전으로 당긴다 (시계를 돌리는 대신)"""
    d = guard.load()
    d["asked"][key]["at"] -= hours * 3600
    guard._save(d)


# ---------- 숫자: 위험, 리밸런싱 ----------
def test_facts_risks_and_rebalance_for_a_concentrated_portfolio(gd):
    f, c = guard.facts(gd.port), guard.criteria()
    assert round(f["total"]) == 18_225_000
    assert {k: round(v) for k, v in f["pct"].items()} == {"주식": 89, "금": 8, "현금": 3}
    assert f["topSector"][0] == "반도체" and round(f["topSector"][1]) == 70 and f["top"]["name"] == "삼성전자"
    assert guard.risks(f, c) == [
        "삼성전자 한 종목이 자산의 53% (기준 15%)",
        "SK하이닉스 한 종목이 자산의 17% (기준 15%)",
        "반도체 업종이 70% (기준 30%)",
        "주식 89% (목표 70%, +19%p)",
        "현금 3% (목표 20%, -17%p)",
        "삼성전자 손절선 닿음 (52주 최고가 대비 -20%)",
    ]
    assert guard.rebalance(f, c) == ["주식 3,467,500원 줄이기 (지금 89% → 목표 70%)", "현금 3,145,000원 늘리기 (지금 3% → 목표 20%)"]


def test_a_balanced_portfolio_has_no_risk_and_nothing_to_rebalance(gd):
    gd.port = copy.deepcopy(SAFE)
    f, c = guard.facts(gd.port), guard.criteria()
    assert guard.risks(f, c) == [] and guard.rebalance(f, c) == []
    assert [r["single"] for r in f["rows"]] == [False, False], "ETF·금은 손절 대상이 아니다"


def test_etf_and_gold_are_never_stop_loss_targets(gd):
    gd.port = {"cash": 5_000_000, "holdings": [
        {"code": "114800", "name": "KODEX 인버스", "asset": "kr", "sector": "기타", "qty": 100, "avg": 10000, "price": 7000, "prev": 7000},
        {"code": "gold", "name": "금 99.99", "asset": "gold", "sector": "금", "qty": 10, "avg": 150000, "price": 100000, "prev": 100000},
        {"code": "us:SPY", "name": "SPDR S&P 500 ETF", "asset": "us", "sector": "해외주식", "qty": 1, "avg": 500, "price": 300, "prev": 300},
    ]}
    f = guard.facts(gd.port)
    assert guard.stop_hits(f, {**guard.criteria(), "stop": {"value": "both"}}) == []


def test_stop_rules(gd):
    f = guard.facts(gd.port)
    crit = lambda rule: {**guard.criteria(), "stop": {"value": rule}}  # noqa: E731
    assert guard.stop_hits(f, crit("trail15")) == ["삼성전자 손절선 닿음 (52주 최고가 대비 -20%)"]
    assert guard.stop_hits(f, crit("avg10")) == ["삼성전자 손절선 닿음 (산 값 대비 -13%)"]
    assert guard.stop_hits(f, crit("both")) == ["삼성전자 손절선 닿음 (52주 최고가 대비 -20%, 산 값 대비 -13%)"]


def test_max_drawdown_from_the_peak(gd):
    gd.port = copy.deepcopy(SAFE)
    d = guard.load()
    d["peak"] = {"value": 12_000_000, "at": ""}
    guard._save(d)
    f = guard.facts(gd.port)
    assert guard.risks(f, guard.criteria()) == ["전체 자산이 최고점보다 -16.7% (한도 -10%)"]
    guard.set_answer(guard.AnswerIn(key="maxdd", value="20"))
    assert guard.risks(f, guard.criteria()) == [], "한도를 -20% 로 정하면 -16.7% 는 괜찮다"


def test_peak_only_goes_up(gd):
    guard._track_peak()
    assert guard.load()["peak"]["value"] == 18_225_000
    gd.port = copy.deepcopy(SAFE)
    guard._track_peak()
    assert guard.load()["peak"]["value"] == 18_225_000, "자산이 줄어도 최고점은 그대로"


# ---------- 묻기 ----------
def test_first_question_has_a_recommendation_evidence_buttons_and_an_ai_line(gd):
    async def go():
        assert await guard.ask_next() is True
        await settle()

    run(go())
    kind, text, buttons = gd.out[0]
    assert kind == "send" and text.splitlines()[0] == "[개미레인저 지킴이] 목표 자산 배분"
    for line in ("- 지금 배분: 주식 89% · 금 8% · 현금 3%", "- 가장 큰 종목: 삼성전자 53%", "- 가장 큰 업종: 반도체 70%", "현금이 10%도 안 됩니다", "지금 걸리는 위험:", "정하기 전에는 추천안(주식70 금10 현금20)을 임시 기준으로 씁니다."):
        assert line in text, line
    assert "최대 -20%까지 떨어진 적이 있습니다" in text, "보유 1위 종목의 최근 3달 낙폭을 근거로"
    assert buttons == [
        [("추천 · 주식70 금10 현금20", "g:target:70-10-20")],
        [("주식80 금10 현금10", "g:target:80-10-10")],
        [("주식60 금15 현금25", "g:target:60-15-25")],
        [("내일 다시 물어봐", "g:later:target")],
    ]
    assert gd.out[1][0] == "edit" and "AI 한마디 (참고용)" in gd.out[1][1] and "(가짜 AI)" in gd.out[1][1] and gd.out[1][2] == buttons
    assert "사라·팔라는 말은 하지 마라" in gd.prompts[0] and "새 숫자를 지어내지 마라" in gd.prompts[0], "AI 는 근거 숫자만 보고 설득하고 사고팔라고 하지 않는다"


def test_question_interval_is_four_hours_with_risk_and_a_day_without(gd):
    async def risky():
        assert await guard.ask_next() is True
        await settle()
        assert await guard.ask_next() is False, "바로 또 묻지 않는다"
        earlier("target", 3.9)
        assert await guard.ask_next() is False
        earlier("target", 1.2)  # 모두 5.1시간 전
        assert await guard.ask_next() is True, "위험이 걸려 있으면 4시간 뒤 다시"
        await settle()

    run(risky())
    assert len(sends(gd)) == 2

    d = guard.load()
    d["asked"] = {}
    guard._save(d)
    gd.port = copy.deepcopy(SAFE)

    async def safe():
        assert await guard.ask_next() is True
        await settle()
        earlier("target", 5)
        assert await guard.ask_next() is False, "위험이 없으면 하루 뒤"
        earlier("target", 20)  # 모두 25시간 전
        assert await guard.ask_next() is True
        await settle()

    run(safe())


def test_questions_get_stronger_each_time(gd):
    async def go():
        await guard.ask_next()
        earlier("target", 5)
        await guard.ask_next()
        earlier("target", 5)
        await guard.ask_next()
        await settle()

    run(go())
    firsts = [t.splitlines()[1] for t in sends(gd)]
    assert firsts[0] == ""  # 첫 질문은 머리글 한 줄 뒤 빈 줄
    assert firsts[1].startswith("[중요] 아직 기준이 없습니다") and firsts[2].startswith("[중요]"), "위험이 걸린 채 두 번째부터 [중요]"
    gd.port = copy.deepcopy(SAFE)
    d = guard.load()
    d["asked"] = {}
    guard._save(d)

    async def calm():
        await guard.ask_next()
        earlier("target", 25)
        await guard.ask_next()
        await settle()

    run(calm())
    assert sends(gd)[-1].splitlines()[1] == "어제 물었던 것을 다시 묻습니다. 버튼 하나면 끝납니다.", "위험 없이 두 번째는 부드럽게"


def test_not_asked_at_night_unless_forced_and_not_without_telegram_or_portfolio(gd, monkeypatch):
    async def go():
        for hour, want in ((8, False), (9, True), (21, True), (22, False), (23, False)):
            d = guard.load()
            d["asked"] = {}
            guard._save(d)
            gd.now = datetime(2026, 11, 24, hour, 59 if hour in (8, 21) else 0, tzinfo=KST)
            assert await guard.ask_next() is want, hour
        gd.now = datetime(2026, 11, 24, 23, 0, tzinfo=KST)
        assert await guard.ask_next(force=True) is True, "사용자가 먼저 부르면 밤이어도"
        await settle()

    run(go())

    async def nothing():
        monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
        before = len(gd.out)
        assert await guard.ask_next(force=True) is False
        monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
        gd.port = None
        assert await guard.ask_next(force=True) is False, "자산을 아직 못 불러왔으면 묻지 않는다"
        assert len(gd.out) == before

    run(nothing())


def test_later_button_snoozes_until_tomorrow(gd):
    async def go():
        await guard.ask_next()
        await settle()
        earlier("target", 5)
        assert guard.on_button("g:later:target") == "내일 다시 묻겠습니다. 그때까지는 추천안으로 지킵니다"
        assert await guard.ask_next() is False, "나중에 뒤에는 바로 묻지 않는다"
        d = guard.load()
        d["asked"]["target"]["snooze"] -= 21 * 3600  # 20시간 미루기가 끝남
        guard._save(d)
        assert await guard.ask_next() is True
        await settle()
        assert guard.load()["asked"]["target"]["snooze"] == 0, "다시 물으면 미루기는 풀린다"

    run(go())


# ---------- 답하기 ----------
def test_answering_by_button_moves_on_to_the_next_question_until_all_are_set(gd):
    async def go():
        await guard.ask_next()
        await settle()
        assert guard.on_button("g:target:70-10-20") == "목표 자산 배분: 주식70 금10 현금20 로 정했습니다"
        await settle()
        assert guard.on_button("g:maxdd:15") == "손실 한도: -15% 로 정했습니다"
        await settle()
        assert guard.on_button("g:stop:both") == "종목 손절 기준: 둘 중 먼저 닿는 쪽 로 정했습니다"
        await settle()

    run(go())
    titles = [t.splitlines()[0] for t in sends(gd)]
    assert titles == ["[개미레인저 지킴이] 목표 자산 배분", "[개미레인저 지킴이] 손실 한도", "[개미레인저 지킴이] 종목 손절 기준", "기준을 모두 정했습니다. 앞으로 이 기준으로 지킵니다. /기준 으로 언제든 바꿀 수 있습니다."]
    c = guard.criteria()
    assert [(k, v["value"], v["temp"]) for k, v in c.items()] == [("target", "70-10-20", False), ("maxdd", "15", False), ("stop", "both", False)]


def test_unknown_or_invalid_buttons_are_refused(gd):
    for data in ("g:target:1-1-1", "g:nope:x", "g:maxdd:99", "x", "g:"):
        assert guard.on_button(data) == "처리할 수 없는 버튼입니다", data
    assert guard.load()["answers"] == {}
    assert guard.on_button("g:later:없는질문") == "처리할 수 없는 버튼입니다"
    assert guard.on_button("g:reset:없는질문") == "없는 기준입니다"


def test_answering_in_the_app(gd):
    v = guard.set_answer(guard.AnswerIn(key="maxdd", value="15"))
    assert v["criteria"]["maxdd"]["value"] == "15" and v["criteria"]["maxdd"]["temp"] is False
    assert v["criteria"]["target"]["temp"] is True and v["target"] == {"주식": 70, "금": 10, "현금": 20}
    assert [r for r in v["rebalance"]] == guard.rebalance(guard.facts(gd.port), guard.criteria())
    for bad in (guard.AnswerIn(key="maxdd", value="99"), guard.AnswerIn(key="zzz", value="1")):
        with pytest.raises(HTTPException) as ei:
            guard.set_answer(bad)
        assert ei.value.status_code == 400


def test_reset_asks_again(gd):
    answer_all()

    async def go():
        assert guard.on_button("g:reset:stop") == "종목 손절 기준 을(를) 다시 묻겠습니다"
        await settle()

    run(go())
    assert guard.criteria()["stop"]["temp"] is True
    assert any("종목 손절 기준" in t.splitlines()[0] for t in sends(gd)), "다시 정하기를 누르면 바로 그 질문을 보낸다"


# ---------- 텔레그램 명령·말 ----------
def answer_all():
    guard.set_answer(guard.AnswerIn(key="target", value="70-10-20"))
    guard.set_answer(guard.AnswerIn(key="maxdd", value="15"))
    guard.set_answer(guard.AnswerIn(key="stop", value="both"))


def test_check_command_with_default_criteria_says_which_are_not_set(gd):
    async def go():
        await guard.on_text("/점검")
        await settle()

    run(go())
    text = sends(gd)[0]
    assert text.startswith("[점검] 11-24 12:00") and "총자산 18,225,000원 · 오늘" in text
    assert "배분 (지금 → 목표, 임시)" in text and "- 주식 89% → 70%" in text and "- 금 8% → 10%" in text and "- 현금 3% → 20%" in text
    assert "- 삼성전자 53% · 수익 -13% · 오늘 -4.0%" in text and "지금 걸리는 위험" in text
    assert "리밸런싱 (목표 기준 계산)" in text and "- 주식 3,467,500원 줄이기 (지금 89% → 목표 70%)" in text
    assert "아직 안 정한 기준: 목표 자산 배분, 손실 한도, 종목 손절 기준 (지금은 추천안으로 지킴)" in text
    assert any(k == "edit" and "AI 한마디 (참고용)" in t for k, t, _ in gd.out), "AI 한마디가 뒤에 덧붙는다"


def test_check_command_after_answering_has_no_temp_marker(gd):
    answer_all()

    async def go():
        await guard.on_text("점검")
        await settle()

    run(go())
    text = sends(gd)[0]
    assert "배분 (지금 → 목표)" in text and "임시" not in text and "아직 안 정한 기준" not in text


def test_stock_command(gd):
    answer_all()

    async def go():
        await guard.on_text("/종목 삼성")
        await guard.on_text("/종목 kodex")
        await guard.on_text("/종목 AAPL")
        await guard.on_text("/종목 없는종목")
        await guard.on_text("/종목")
        await settle()

    run(go())
    s = sends(gd)
    assert s[0].startswith("[종목] 삼성전자") and "평가 9,600,000원 (자산의 52.7%) · 수익 -12.7% · 오늘 -4.00%" in s[0]
    assert "손절선(52주 최고가 120,000 대비 -15%): 102,000원 · 지금 96,000원" in s[0] and "손절선(산 값 110,000 대비 -10%): 99,000원" in s[0]
    assert "한 종목 비중이 기준 15%를 넘습니다" in s[0]
    assert s[1].startswith("[종목] KODEX 200") and "ETF·금·코인은 손절 대신 비중으로 관리합니다" in s[1] and "손절선" not in s[1]
    assert s[2].startswith("[종목] 애플"), "코드(AAPL)로도 찾는다"
    assert s[3] == "'없는종목' 은(는) 보유 종목에 없습니다."
    assert s[4] == "사용법: /종목 삼성전자"


def test_criteria_command_and_help(gd):
    answer_all()

    async def go():
        await guard.on_text("/기준")
        await guard.on_text("/도움")
        await settle()

    run(go())
    kind, text, buttons = gd.out[0]
    assert text.startswith("[지금 기준]") and "- 목표 자산 배분: 주식70 금10 현금20" in text and "- 손실 한도: -15%" in text and "(임시" not in text
    assert buttons == [[("목표 자산 배분 다시 정하기", "g:reset:target")], [("손실 한도 다시 정하기", "g:reset:maxdd")], [("종목 손절 기준 다시 정하기", "g:reset:stop")]]
    assert sends(gd)[1] == guard.HELP and len(sends(gd)) == 2, "다 정해져 있으면 질문을 더 보내지 않는다"


def test_criteria_command_asks_the_pending_question_even_at_night(gd):
    gd.now = datetime(2026, 11, 24, 23, 30, tzinfo=KST)

    async def go():
        await guard.on_text("/기준")
        await settle()

    run(go())
    s = sends(gd)
    assert s[0].startswith("[지금 기준]") and "(임시, 아직 안 정함)" in s[0]
    assert s[1].splitlines()[0] == "[개미레인저 지킴이] 목표 자산 배분", "사용자가 먼저 불렀으니 밤이어도 바로 묻는다"


def test_free_text_goes_to_the_ai_with_the_criteria_and_without_tools(gd, monkeypatch):
    async def go():
        await guard.on_text("반도체 너무 많아?")
        await settle()

    run(go())
    assert gd.out[0][:2] == ("send", "생각 중…") and gd.out[1][0] == "edit" and "(가짜 AI)" in gd.out[1][1]
    p = gd.prompts[-1]
    assert "[질문] 반도체 너무 많아?" in p and "[지킴이 기준]" in p and "목표 자산 배분 주식70 금10 현금20(임시)" in p
    assert "사라·팔라는 지시는 하지 말고" in p
    # AI 가 연결되어 있지 않으면 안내만
    monkeypatch.setattr(ai, "configured", lambda: False)
    n = len(gd.out)

    async def no_ai():
        await guard.on_text("안녕")

    run(no_ai())
    assert gd.out[n][1].startswith("AI 가 연결되어 있지 않습니다.")
    run(guard.on_text("   "))
    assert len(gd.out) == n + 1, "빈 말에는 답하지 않는다"


def test_guard_never_places_orders():
    """지킴이는 주문 모듈·한투 호출 도구를 아예 가져오지 않는다 (판다/안 판다는 언제나 사용자가)"""
    tree = ast.parse(inspect.getsource(guard))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not names & {"orders", "kis", "place", "cancel", "cancel_all", "modify"}, names & {"orders", "kis", "place", "cancel", "cancel_all", "modify"}
    assert not hasattr(guard, "orders") and not hasattr(guard, "kis")


# ---------- 남의 대화방 ----------
def update_message(chat, sender, text):
    return {"message": {"chat": {"id": chat}, "from": {"id": sender}, "text": text}}


def update_button(sender, chat, data):
    return {"callback_query": {"id": "cb1", "from": {"id": sender}, "message": {"chat": {"id": chat}, "message_id": 7, "text": "질문 글"}, "data": data}}


def test_messages_from_other_chats_and_users_are_ignored(gd):
    async def go():
        await telegram.handle_update(update_message(999, 999, "/점검"))  # 남의 대화방
        await telegram.handle_update(update_message(1, 999, "/점검"))  # 내 대화방이지만 보낸 사람이 다름
        await telegram.handle_update(update_message(1, 1, ""))  # 글이 없음
        await settle()
        assert gd.out == [], "남이 보낸 말에는 아무 답도 하지 않는다"
        await telegram.handle_update(update_message(1, 1, "/점검"))  # 진짜 나
        await settle()

    run(go())
    assert sends(gd) and sends(gd)[0].startswith("[점검]")


def test_buttons_from_other_users_do_nothing_and_mine_work(gd):
    async def go():
        await telegram.handle_update(update_button(999, 999, "g:later:target"))
        await telegram.handle_update(update_button(999, 1, "g:target:70-10-20"))  # 내 대화방의 글이지만 누른 사람이 다름
        await settle()

    run(go())
    assert guard.load()["answers"] == {} and guard.load()["asked"] == {}, "남이 누른 버튼은 상태를 바꾸지 않는다"
    assert [(m, p["text"]) for m, p in gd.calls if m == "answerCallbackQuery"] == [("answerCallbackQuery", "처리할 수 없는 버튼입니다")] * 2
    assert not any(k == "edit" for k, _, _ in gd.out)

    async def mine():
        await telegram.handle_update(update_button(1, 1, "g:later:target"))
        await settle()

    run(mine())
    assert guard.load()["asked"]["target"]["snooze"] > 0
    assert any(k == "edit" and "→ 내일 다시 묻겠습니다" in t for k, t, _ in gd.out), "내가 누르면 그 글 밑에 결과가 붙는다"
    assert [p["text"] for m, p in gd.calls if m == "answerCallbackQuery"][-1].startswith("내일 다시 묻겠습니다")

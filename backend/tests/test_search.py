"""종목 검색 (2026-12-01, LOOP '종목 검색 전수조사'). 점검에서 나온 원인마다 시험 하나.

점검 도구(backend/tools/search_audit.py)는 실제 전 종목으로 돌리고, 여기서는 작은 가짜 명단으로 같은 원인을 하나씩 확인한다.
원인: 명단에 없음 · 띄어쓰기/대소문자/기호 · 줄임말 · 같은 글자의 국내 이름과 미국 티커 · 초성 · 한글 ETF 이름표 · 미국 한글 이름 · 띄어 쓴 말
"""

import asyncio
import io
import zipfile
from datetime import date

import httpx
import pytest

from app import market, members, searchdata, views


def kr_line(code: str, name: str, tail: int) -> str:
    """한투 국내 마스터의 한 줄: 단축코드(9) 표준코드(12) 이름 + 끝의 고정폭 칸 (tail+1 글자)"""
    return code.ljust(9) + ("KR7" + code).ljust(12) + name + "0" * (tail + 1)


def ovs_row(sym: str, ko: str, en: str, kind: str, ex: str = "NAS") -> str:
    cols = ["US", "22", ex, "나스닥", sym, ex + sym, ko, en, kind, "USD", "4", "", "25.2200", "1", "1", "930", "1600", "N", "", "000", "0", "0", "001", "   "]
    assert len(cols) == 24
    return "\t".join(cols)


KOSPI_ALL = [
    ("005930", "삼성전자"), ("005935", "삼성전자우"), ("000660", "SK하이닉스"), ("035420", "NAVER"), ("030200", "KT"), ("012330", "현대모비스"),
    ("069500", "KODEX 200"), ("418660", "TIGER 미국나스닥100레버리지(합성)"), ("114260", "KODEX 국고채3년"), ("0000D0", "TIGER 엔비디아미국채커버드콜"),
    ("123456", "희귀한이름주식"), ("003800", "에이스침대"), ("383220", "F&F"),
]
KOSDAQ_ALL = [("250060", "모비스"), ("028300", "HLB")]
US_ALL = [
    ["NVDA", "엔비디아", "NVIDIA CORP", "2"], ["KT", "KT", "KT CORP", "2"], ["ABNB", "에어비앤비", "AIRBNB INC", "2"],
    ["QQQ", "INVESCO QQQ TRUST", "INVESCO QQQ TRUST UNIT SER 1", "3"], ["BRK/B", "버크셔 해서웨이 B", "BERKSHIRE HATHAWAY INC", "2"],
    ["LOW", "로스 컴퍼니스", "LOWES COMPANIES INC", "2"], ["L", "로우스", "LOEWS CORP", "2"], ["FF", "퓨처퓨얼", "FUTUREFUEL CORP", "2"],
]


@pytest.fixture
def snap(monkeypatch, tmp_path):
    """작은 가짜 명단. 검색 명단 캐시도 시험마다 비운다"""
    data = {
        "day": date.today().isoformat(),
        "allv": members.ALLV,
        "kospi200": [],
        "kosdaq150": [],
        "kospi_all": [{"code": c, "name": n} for c, n in KOSPI_ALL],
        "kosdaq_all": [{"code": c, "name": n} for c, n in KOSDAQ_ALL],
        "sp500": [{"code": "NVDA", "name": "Nvidia", "sector": "정보기술"}, {"code": "BRK/B", "name": "Berkshire Hathaway", "sector": "금융"}],
        "ndx": [],
        "dji": [],
        "us_all": [list(r) for r in US_ALL],
    }
    monkeypatch.setattr(members, "data", data)
    monkeypatch.setattr(members, "FILE", tmp_path / "members.json")
    monkeypatch.setattr(views, "_us_names", {})
    monkeypatch.setattr(views, "lists", {})
    monkeypatch.setitem(market.balance, "holdings", [])
    monkeypatch.setitem(market.balance, "overseas", [])
    asked = []
    monkeypatch.setattr(market, "_later", lambda key, coro: (asked.append(key), coro.close()))
    data["_asked"] = asked  # 시험에서 보려고 (검색에는 영향 없음)
    views.reset_search_cache()
    yield data
    views.reset_search_cache()


def codes(q: str) -> list[str]:
    return [h["code"] for h in views.search(q)]


def first(q: str) -> str:
    res = views.search(q)
    assert res, f"{q!r} 결과 없음"
    return res[0]["code"]


# ---------- 원인: 명단에 없음 ----------
def test_names_only_in_the_master_list_are_found(snap):
    """코스피200·코스닥150 이 아닌 종목(ETF·작은 종목)도 이름으로 찾는다. 예전에는 약 2,400개가 이름으로 안 찾아졌다"""
    assert first("희귀한이름주식") == "123456"
    assert first("TIGER 엔비디아미국채커버드콜") == "0000D0"
    assert views.search("희귀한이름주식")[0]["market"] == "코스피"
    assert views.search("TIGER 엔비디아미국채커버드콜")[0]["market"] == "ETF"
    assert first("HLB") == "028300" and views.search("HLB")[0]["market"] == "코스닥"


def test_code_search_shows_the_name_and_unknown_codes_still_open(snap):
    assert views.search("123456")[0] == {"code": "123456", "name": "희귀한이름주식", "market": "코스피"}  # 예전에는 이름 자리에 코드만 보였다
    unknown = views.search("999999")
    assert unknown[0] == {"code": "999999", "name": "999999", "market": "국내"}  # 새로 상장한 종목은 코드로 연다


def test_unknown_us_ticker_opens_only_when_nothing_else_matches(snap):
    assert views.search("ZZNEWCO")[-1] == {"code": "ZZNEWCO", "name": "ZZNEWCO (티커로 열기)", "market": "미국"}
    assert not any("티커로 열기" in h["name"] for h in views.search("NVIDIA")), "이름으로 찾은 것이 있으면 '티커로 열기' 를 덧붙이지 않는다"


# ---------- 원인: 띄어쓰기·대소문자·기호 ----------
def test_spacing_case_and_symbols_are_ignored(snap):
    for q in ("SK하이닉스", "sk하이닉스", "SK 하이닉스", "sk 하이닉스", "  Sk하이닉스 "):
        assert first(q) == "000660", q
    for q in ("KODEX 200", "kodex200", "Kodex 200", "KODEX-200"):
        assert first(q) == "069500", q
    assert first("f&f") == "383220" and first("F & F") == "383220"


def test_berkshire_spellings(snap):
    for q in ("BRK/B", "brk.b", "BRK.B", "brkb", "brk b"):
        assert first(q) == "BRK/B", q  # 한투 표기는 BRK/B


# ---------- 원인: 줄임말 ----------
def test_nicknames(snap):
    assert first("삼전") == "005930"
    assert first("하닉") == "000660"
    assert first("엔비") == "NVDA"
    assert first("버크셔") == "BRK/B"
    assert first("삼전우") == "005935", "마스터에만 있는 종목(우선주)에도 줄임말이 붙는다"


def test_a_real_name_beats_a_nickname_of_another_stock(snap):
    """'모비스' 는 코스닥의 모비스가 현대모비스의 줄임말보다 앞 (진짜 이름이 먼저)"""
    res = codes("모비스")
    assert res[0] == "250060" and "012330" in res[:3]


def test_a_nickname_that_matches_exactly_beats_a_bigger_stock_that_only_starts_with_it(snap):
    views.lists["value30"] = {"stocks": [{"code": "888888", "name": "삼전우리기술"}]}  # 순서는 앞서지만 '삼전우' 로 시작할 뿐
    views.reset_search_cache()
    assert codes("삼전우")[:2] == ["005935", "888888"]


# ---------- 원인: 국내 이름이 미국 티커와 같은 글자 ----------
def test_domestic_name_comes_before_a_us_ticker_with_the_same_letters(snap):
    res = codes("KT")
    assert res[0] == "030200" and res[1] == "KT", "KT 는 국내 KT 가 먼저, 같은 글자의 미국 티커가 그다음"
    res = codes("ff")
    assert res[0] == "383220" and "FF" in res[:3]


# ---------- 원인: 초성 ----------
def test_hangul_initials(snap):
    assert first("ㅅㅅㅈㅈ") == "005930"
    assert first("삼성ㅈㅈ") == "005930", "초성을 섞어 써도"
    assert first("ㅎㅇㄴㅅ") == "000660", "앞의 영문(SK)을 뗀 이름의 초성"
    assert first("ㅇㅂㄷㅇ") == "NVDA"
    assert first("ㄴㅇㅂ") == "035420", "NAVER 는 줄임말(네이버)의 초성으로"
    assert views.search("ㅋㅋㅋㅋㅋ") == [], "맞는 것이 없으면 빈 목록 (티커로 열기도 안 붙는다)"


def test_initials_at_the_start_beat_initials_inside_a_name(snap):
    snap["kospi_all"].append({"code": "234567", "name": "가나다라마"})
    views.lists["value30"] = {"stocks": [{"code": "888888", "name": "한국가나다라"}]}  # 순서는 앞서지만 초성이 이름 중간에
    views.reset_search_cache()
    assert codes("ㄱㄴㄷㄹ")[:2] == ["234567", "888888"]


# ---------- 원인: 한글로 쓴 ETF 이름표 ----------
def test_korean_etf_brand_words(snap):
    assert first("코덱스200") == "069500"
    assert first("코덱스 200") == "069500"
    assert first("코덱스 국고채") == "114260"
    assert first("에이스침대") == "003800", "'에이스' 를 ACE 로 바꾸는 것이 진짜 이름 '에이스침대' 를 막지 않는다"


# ---------- 원인: 미국 한글 이름 ----------
def test_us_korean_names_come_from_the_master(snap):
    assert first("에어비앤비") == "ABNB"
    assert first("엔비디아") == "NVDA"
    assert first("airbnb") == "ABNB"
    assert first("로우스") == "L", "한투 마스터의 한글 이름이 기준 (직접 적은 이름표보다)"
    assert first("로스") == "LOW"


def test_us_names_still_work_before_the_master_arrives(snap):
    snap["us_all"] = []
    snap["sp500"] = []
    views.reset_search_cache()
    assert first("엔비디아") == "NVDA" and first("애플") == "AAPL", "명단을 아직 못 받았어도 큰 미국 종목은 한글 이름으로"
    assert first("엔비") == "NVDA"


# ---------- 원인: 띄어 쓴 말 ----------
def test_words_may_be_anywhere_in_the_name(snap):
    assert first("나스닥 레버리지") == "418660"
    assert first("레버리지 나스닥") == "418660"
    assert "418660" not in codes("나스닥 인버스")


# ---------- 순서 ----------
def test_order_exact_then_prefix_then_contains(snap):
    res = codes("삼성전자")
    assert res[:2] == ["005930", "005935"]  # 같은 이름 → 이름으로 시작
    assert first("005930") == "005930"
    assert codes("0059")[:2] == ["005930", "005935"], "코드 앞부분"


def test_holdings_come_first(snap, monkeypatch):
    monkeypatch.setitem(market.balance, "holdings", [{"code": "005935", "name": "삼성전자우"}])
    monkeypatch.setitem(market.balance, "overseas", [{"symbol": "ZZHELD", "name": "보유 중인 새 종목"}])
    assert first("삼성") == "005935", "가진 종목이 같은 단계에서는 맨 앞"
    assert first("보유 중") == "ZZHELD", "명단에 없는 보유 종목도 이름으로 찾힌다"


def test_at_most_ten(snap):
    res = views.search("t")
    assert 0 < len(res) <= 10


def test_empty_queries(snap):
    for q in ("", "   ", "&&", "- -", None):
        assert views.search(q) == []


# ---------- 명단 캐시 ----------
def test_search_list_is_rebuilt_when_the_lists_change(snap):
    assert views.search("새로상장한종목") == []
    snap["kospi_all"].append({"code": "777777", "name": "새로상장한종목"})
    assert first("새로상장한종목") == "777777"


def test_missing_lists_are_requested_in_the_background(snap):
    snap["us_all"] = []
    views.search("삼성")
    assert "members" in snap["_asked"]
    snap["_asked"].clear()
    snap["us_all"] = [list(r) for r in US_ALL]
    views.search("삼성")
    assert snap["_asked"] == [], "명단이 다 있으면 다시 받으라고 하지 않는다"


# ---------- 화면이 부르는 API ----------
def test_search_api(client, snap):
    r = client.get("/api/search", params={"q": "삼전"})
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert hits[0] == {"code": "005930", "name": "삼성전자", "market": "코스피"}
    assert client.get("/api/search", params={"q": ""}).json() == {"hits": []}


# ---------- 명단 받기 (members) ----------
def test_kr_master_keeps_every_row():
    lines = [kr_line("005930", "삼성전자", 227), kr_line("0000D0", "TIGER 엔비디아미국채커버드콜", 227), "짧은 줄", kr_line("", "코드없음", 227)]
    assert members._kr_all(lines, 227) == [{"code": "005930", "name": "삼성전자"}, {"code": "0000D0", "name": "TIGER 엔비디아미국채커버드콜"}]
    assert members._kr_all([kr_line("123456", "코스닥종목", 221)], 221) == [{"code": "123456", "name": "코스닥종목"}]


def _zip(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("X.COD", text.encode("cp949"))
    return buf.getvalue()


def _ovs_client(rows_by_ex: dict[str, list[str]]) -> httpx.AsyncClient:
    files = {f"{ex}mst.cod.zip": _zip("\r\n".join(rows)) for ex, rows in rows_by_ex.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, content=files[name]) if name in files else httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_overseas_master_is_read_with_korean_names_and_without_indexes():
    filler = [ovs_row(f"F{i:04d}", f"가짜{i}", f"FAKE {i}", "2") for i in range(5000)]
    rows = {
        "nas": [ovs_row("NVDA", "엔비디아", "NVIDIA CORP", "2"), ovs_row("QQQ", "INVESCO QQQ TRUST", "INVESCO QQQ TRUST UNIT SER 1", "3"), ovs_row("COMP", "나스닥 종합", "NASDAQ COMPOSITE", "1"), *filler],
        "nys": [ovs_row("BRK/B", "버크셔 해서웨이 B", "BERKSHIRE HATHAWAY INC", "2", "NYS"), ovs_row("WARR", "워런트", "SOME WARRANT", "4", "NYS"), "", "짧은 줄"],
        "ams": [ovs_row("SCHD", "SCHWAB US DIVIDEND EQUITY", "SCHWAB STRATEGIC TR US DIVIDEND EQUITY ETF", "3", "AMS")],
    }

    async def go():
        async with _ovs_client(rows) as h:
            return await members._overseas(h)

    out = asyncio.run(go())
    by = {r[0]: r for r in out}
    assert by["NVDA"] == ["NVDA", "엔비디아", "NVIDIA CORP", "2"]
    assert by["QQQ"][3] == "3" and by["SCHD"][3] == "3" and by["BRK/B"][1] == "버크셔 해서웨이 B"
    assert "COMP" not in by and "WARR" not in by, "지수(1)·워런트(4)는 뺀다"
    assert len(out) == 5000 + 4


def test_overseas_master_that_is_far_too_short_is_an_error():
    async def go():
        async with _ovs_client({"nas": [ovs_row("NVDA", "엔비디아", "NVIDIA CORP", "2")], "nys": [], "ams": []}) as h:
            return await members._overseas(h)

    with pytest.raises(ValueError):
        asyncio.run(go())


def test_old_member_files_are_refreshed_once(monkeypatch, tmp_path):
    """전 종목 명단(allv)이 없는 옛 파일은 오늘 받았어도 한 번 더 받고, 그다음부터는 하루 한 번"""
    monkeypatch.setattr(members, "data", {"day": date.today().isoformat(), "kospi200": [{"code": "005930", "name": "삼성전자"}]})
    monkeypatch.setattr(members, "FILE", tmp_path / "members.json")
    calls = {"n": 0}

    async def fake_korea(h):
        calls["n"] += 1
        return {"kospi200": [], "kosdaq150": [], "kospi_all": [{"code": "005930", "name": "삼성전자"}], "kosdaq_all": []}

    async def fake_sp(h):
        return [{"code": "NVDA", "name": "Nvidia", "sector": "정보기술"}], {}

    async def fake_list(h, *a):
        return []

    async def fake_ovs(h):
        return [["NVDA", "엔비디아", "NVIDIA CORP", "2"]]

    for name, fn in (("_korea", fake_korea), ("_sp500", fake_sp), ("_ndx", fake_list), ("_dji", fake_list), ("_overseas", fake_ovs)):
        monkeypatch.setattr(members, name, fn)
    asyncio.run(members.refresh())
    assert calls["n"] == 1 and members.data["allv"] == members.ALLV and members.data["us_all"] == [["NVDA", "엔비디아", "NVIDIA CORP", "2"]]
    asyncio.run(members.refresh())
    assert calls["n"] == 1, "같은 날 새 판이면 다시 받지 않는다"
    members.data["allv"] = members.ALLV - 1
    asyncio.run(members.refresh())
    assert calls["n"] == 2, "판 번호가 낮으면(옛 파일) 다시 받는다"


def test_overseas_failure_keeps_the_rest(monkeypatch, tmp_path):
    monkeypatch.setattr(members, "data", {})
    monkeypatch.setattr(members, "FILE", tmp_path / "members.json")

    async def fake_korea(h):
        return {"kospi200": [], "kosdaq150": [], "kospi_all": [{"code": "005930", "name": "삼성전자"}], "kosdaq_all": []}

    async def boom(h):
        raise ValueError("해외 파일 없음")

    async def fake_sp(h):
        return [{"code": "NVDA", "name": "Nvidia", "sector": "정보기술"}], {}

    async def fake_list(h, *a):
        return []

    for name, fn in (("_korea", fake_korea), ("_sp500", fake_sp), ("_ndx", fake_list), ("_dji", fake_list), ("_overseas", boom)):
        monkeypatch.setattr(members, name, fn)
    asyncio.run(members.refresh())
    assert members.data["kospi_all"] and members.data["sp500"], "해외 명단이 실패해도 나머지는 새로"
    assert any("해외" in e for e in members.data["errors"])


def test_normalizing_helpers():
    assert searchdata.norm("S&P 500") == "sp500" == searchdata.norm("s&p500")
    assert searchdata.norm("버크셔-해서웨이") == "버크셔해서웨이"
    assert searchdata.fix_query("코덱스200") == "kodex200" and searchdata.fix_query("삼성전자") == "삼성전자"
    assert searchdata.jamo_pattern("삼성") is None
    rx = searchdata.jamo_pattern("ㅅㅅㅈㅈ")
    assert rx.match("삼성전자") and not rx.match("삼성바이오")
    for a, code in searchdata.ALIASES.items():
        assert a == searchdata.norm(a), f"줄임말 키는 정리된 모양이어야 한다: {a}"

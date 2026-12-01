"""휴장일 (2026-12-02, LOOP '미국 휴장일'·'한국 휴장일'): 장 상태, 조기 폐장, 루틴의 '장 여는 날', 마감 보고 날.

미국 날짜는 NYSE 의 2025-12 발표(2026·2027·2028 휴장·조기 폐장)와 같다. 한국 날짜는 한국거래소 공지·월력요항 기준으로 손으로 적은 표다.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from app import harness, holidays, market, routines

KST = market.KST
UTC = timezone.utc


def kst(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=KST)


def et(y, mo, d, h=0, mi=0):
    """뉴욕 시각 → 시각 값 (그날의 서머타임 여부는 market.us_time 규칙대로 따진다)"""
    for off in (4, 5):  # 서머타임이면 UTC-4, 아니면 UTC-5
        u = datetime(y, mo, d, h, mi, tzinfo=UTC) + timedelta(hours=off)
        e = market.us_time(u)
        if (e.year, e.month, e.day, e.hour, e.minute) == (y, mo, d, h, mi):
            return u
    raise AssertionError("뉴욕 시각을 못 만듦")


# ---------- 미국 ----------
US_2026 = {
    date(2026, 1, 1): "새해", date(2026, 1, 19): "마틴 루서 킹 데이", date(2026, 2, 16): "대통령의 날", date(2026, 4, 3): "성금요일", date(2026, 5, 25): "메모리얼 데이",
    date(2026, 6, 19): "준틴스", date(2026, 7, 3): "독립기념일", date(2026, 9, 7): "노동절", date(2026, 11, 26): "추수감사절", date(2026, 12, 25): "성탄절",
}
US_2027 = {
    date(2027, 1, 1): "새해", date(2027, 1, 18): "마틴 루서 킹 데이", date(2027, 2, 15): "대통령의 날", date(2027, 3, 26): "성금요일", date(2027, 5, 31): "메모리얼 데이",
    date(2027, 6, 18): "준틴스", date(2027, 7, 5): "독립기념일", date(2027, 9, 6): "노동절", date(2027, 11, 25): "추수감사절", date(2027, 12, 24): "성탄절",
}


def test_us_holidays_match_the_nyse_calendar_for_2026_and_2027():
    for y, want in ((2026, US_2026), (2027, US_2027)):
        got = {d: holidays.us_holiday(d) for d in (date(y, 1, 1) + timedelta(days=i) for i in range(366)) if d.year == y and holidays.us_holiday(d)}
        assert got == want, y
    assert len(US_2026) == len(US_2027) == 10


def test_us_observance_rules():
    assert holidays.us_holiday(date(2027, 12, 31)) is None, "새해가 토요일이면 앞 금요일에도 쉬지 않는다 (2028-01-01 은 토요일)"
    assert holidays.us_holiday(date(2028, 1, 1)) is None
    assert holidays.us_holiday(date(2023, 1, 2)) == "새해", "새해가 일요일이면 월요일"
    assert holidays.us_holiday(date(2021, 12, 24)) == "성탄절", "성탄절이 토요일이면 앞 금요일"
    assert holidays.us_holiday(date(2022, 12, 26)) == "성탄절", "성탄절이 일요일이면 월요일"
    assert holidays.us_holiday(date(2021, 6, 18)) is None, "준틴스는 2022년부터"
    assert holidays.us_holiday(date(2022, 6, 20)) == "준틴스"
    assert holidays.us_holiday(date(2025, 4, 18)) == "성금요일" and holidays.us_holiday(date(2028, 4, 14)) == "성금요일"
    assert holidays.us_holiday(date(2024, 5, 27)) == "메모리얼 데이" and holidays.us_holiday(date(2025, 5, 26)) == "메모리얼 데이", "5월 마지막 월요일"


def test_us_early_closes():
    early = lambda y: [d for d in (date(y, 1, 1) + timedelta(days=i) for i in range(366)) if d.year == y and holidays.us_early_close(d)]  # noqa: E731
    assert early(2026) == [date(2026, 11, 27), date(2026, 12, 24)], "7월 4일이 토요일이면 7월 3일은 쉬는 날이고 7월 2일은 조기 폐장이 아니다"
    assert early(2027) == [date(2027, 11, 26)], "성탄 전날 24일이 쉬는 날(성탄절 대체)이면 조기 폐장 없음"
    assert early(2025) == [date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24)]
    assert early(2024) == [date(2024, 7, 3), date(2024, 11, 29), date(2024, 12, 24)]
    assert not holidays.us_early_close(date(2026, 11, 26)), "쉬는 날은 조기 폐장이 아니다"


def test_us_session_is_closed_on_every_2026_2027_holiday_and_regular_on_the_other_weekdays():
    """끝 조건: 휴장일은 정규장이 아니고(휴장), 평일 장중은 정규장"""
    for y in (2026, 2027):
        for i in range(366):
            d = date(y, 1, 1) + timedelta(days=i)
            if d.year != y:
                continue
            s = market.us_session(et(y, d.month, d.day, 11, 0))
            if holidays.us_holiday(d):
                assert s["code"] == "closed" and s["label"] == "휴장" and s["why"] == holidays.us_holiday(d), d
            elif d.weekday() < 5:
                assert s["code"] == "regular", d
            else:
                assert s["code"] == "closed", d


def test_us_session_hours_on_a_normal_day():
    day = lambda h, m=0: market.us_session(et(2026, 12, 2, h, m))["code"]  # noqa: E731  (수요일)
    assert [day(3, 59), day(4, 0), day(9, 29), day(9, 30), day(15, 59), day(16, 0), day(19, 59)] == ["day", "pre", "pre", "regular", "regular", "after", "after"]
    assert day(20, 0) == "day" and day(23, 0) == "day", "저녁 8시부터는 다음 거래일(목요일)의 주간거래"


def test_us_session_on_an_early_close_day():
    day = lambda h, m=0: market.us_session(et(2026, 11, 27, h, m))  # noqa: E731  (추수감사절 다음 날 금요일)
    assert day(12, 59)["code"] == "regular" and day(13, 0)["code"] == "after" and day(16, 30)["code"] == "after"
    assert day(17, 0)["code"] == "closed" and day(17, 0)["label"] == "장 마감", "조기 폐장일은 17시에 애프터마켓도 끝"
    assert day(20, 30)["code"] == "closed", "금요일 저녁은 다음 거래일이 토요일이라 쉼"


def test_us_session_around_a_holiday():
    # 추수감사절(2026-11-26 목)
    assert market.us_session(et(2026, 11, 25, 12, 0))["code"] == "regular"
    assert market.us_session(et(2026, 11, 25, 21, 0))["code"] == "closed" and market.us_session(et(2026, 11, 25, 21, 0))["label"] == "장 마감", "다음 거래일이 휴장이면 수요일 저녁도 쉼"
    assert market.us_session(et(2026, 11, 26, 2, 0))["label"] == "휴장"
    assert market.us_session(et(2026, 11, 26, 12, 0))["why"] == "추수감사절"
    assert market.us_session(et(2026, 11, 26, 21, 0))["code"] == "day", "목요일 저녁은 금요일(조기 폐장) 거래일의 주간거래"
    # 주말과 일요일 저녁
    assert market.us_session(et(2026, 12, 5, 12, 0))["label"] == "휴장"
    assert market.us_session(et(2026, 12, 6, 12, 0))["label"] == "휴장"
    assert market.us_session(et(2026, 12, 6, 21, 0))["code"] == "day", "일요일 저녁 8시부터는 월요일 거래일의 주간거래"
    # 마틴 루서 킹 데이(2027-01-18 월): 일요일 저녁도 쉼
    assert market.us_session(et(2027, 1, 17, 21, 0))["code"] == "closed"


def test_us_trade_date():
    assert market.us_trade_date(et(2026, 12, 2, 19, 59)) == date(2026, 12, 2)
    assert market.us_trade_date(et(2026, 12, 2, 20, 0)) == date(2026, 12, 3)
    assert market.us_trade_date(kst(2026, 12, 3, 7, 30)) == date(2026, 12, 2), "한국 아침 7시 반은 뉴욕 전날 저녁 (방금 끝난 장)"


# ---------- 한국 ----------
KR_2026 = [(1, 1), (2, 16), (2, 17), (2, 18), (3, 2), (5, 1), (5, 5), (5, 25), (6, 3), (7, 17), (8, 17), (9, 24), (9, 25), (10, 5), (10, 9), (12, 25), (12, 31)]
KR_2027 = [(1, 1), (2, 8), (2, 9), (3, 1), (5, 3), (5, 5), (5, 13), (7, 19), (8, 16), (9, 14), (9, 15), (9, 16), (10, 4), (10, 11), (12, 27), (12, 31)]


@pytest.mark.parametrize("year,days", [(2026, KR_2026), (2027, KR_2027)])
def test_kr_closed_days(year, days):
    assert sorted(holidays.KR_CLOSED[year]) == days
    for mo, d in days:
        day = date(year, mo, d)
        assert day.weekday() < 5, f"표에는 쉬는 평일만 적는다: {day}"
        assert not holidays.kr_trading_day(day)
        assert market.kr_session(kst(year, mo, d, 10, 0))["code"] == "closed" and market.kr_session(kst(year, mo, d, 10, 0))["label"] == "휴장"
        assert market.kr_session(kst(year, mo, d, 10, 0))["why"] == holidays.kr_holiday(day)
        assert market.kr_active(kst(year, mo, d, 10, 0)) is False
        assert market.market_open(kst(year, mo, d, 10, 0)) is False, "규칙 발동·주문 정정은 휴장일에 안 한다"


@pytest.mark.parametrize("year", [2026, 2027])
def test_kr_every_other_weekday_is_open(year):
    closed = {date(year, mo, d) for mo, d in holidays.KR_CLOSED[year]}
    n = 0
    for i in range(366):
        day = date(year, 1, 1) + timedelta(days=i)
        if day.year != year or day.weekday() >= 5 or day in closed:
            continue
        n += 1
        assert market.kr_session(kst(year, day.month, day.day, 10, 0))["code"] == "regular", day
        assert market.market_open(kst(year, day.month, day.day, 10, 0)) is True, day
    assert n > 230


def test_kr_known_calendar_facts():
    """달력으로 따져 본 것: 설날·추석 연휴, 일요일·토요일에 걸린 휴일의 대체"""
    h = holidays.KR_CLOSED
    assert h[2026][(2, 17)] == "설날" and h[2026][(9, 25)] == "추석"
    assert (3, 2) in h[2026], "삼일절(일요일) 대체"
    assert (8, 17) in h[2026] and (10, 5) in h[2026] and (5, 25) in h[2026], "광복절·개천절(토요일), 부처님오신날(일요일) 대체"
    assert (6, 3) in h[2026] and (7, 17) in h[2026], "지방선거일·제헌절 (한국거래소 공지)"
    assert (6, 6) not in h[2026], "현충일(토요일)은 대체공휴일이 없다"
    assert h[2027][(2, 9)] == "설날 대체공휴일", "2027년 설날은 2/7 일요일 (중국과 하루 다름)"
    assert (9, 14) in h[2027] and (9, 16) in h[2027] and h[2027][(9, 15)] == "추석"
    assert (5, 3) in h[2027] and (7, 19) in h[2027] and (10, 11) in h[2027] and (12, 27) in h[2027], "토요일에 걸린 노동절·제헌절·한글날·성탄절의 대체"
    assert (6, 7) not in h[2027] and (6, 6) not in h[2027], "현충일(일요일)은 대체공휴일이 없다"
    assert len(h[2026]) == 17, "2026년 한국 증시 휴장 평일 17일"
    assert len(h[2027]) - 1 + 104 == 119, "2027년 쉬는 날 119일 (월력요항 보도) = 주말 104 + 공휴일 평일 15 (연말 휴장일은 따로 빼고)"


def test_kr_table_must_cover_this_year_and_from_november_the_next_year():
    """해마다 표를 더해야 한다는 알림. 11월이 되면 다음 해 표가 있어야 통과한다 (한국거래소 휴장일 공지·월력요항으로 채운다)"""
    today = date.today()
    assert holidays.kr_table_covers(today.year), f"{today.year}년 한국 휴장일 표가 없다: holidays.KR_CLOSED 에 더하세요"
    if today.month >= 11:
        assert holidays.kr_table_covers(today.year + 1), f"{today.year + 1}년 한국 휴장일 표를 holidays.KR_CLOSED 에 더하세요"


def test_years_outside_the_table_only_skip_weekends():
    assert holidays.kr_trading_day(date(2030, 2, 11)) is True and holidays.kr_trading_day(date(2030, 2, 9)) is False
    assert not holidays.kr_table_covers(2030)


# ---------- 루틴: 장 여는 날 ----------
def rt(when):
    return {"name": "시험", "when": when, "task": "시킬 일", "sources": ["asset"], "deliver": {"app": True, "telegram": False}, "enabled": True}


def test_kr_routine_skips_holidays():
    r = rt({"type": "mktdays_kr", "time": "08:50"})
    assert routines.next_run(r, kst(2026, 2, 13, 9, 0)) == kst(2026, 2, 19, 8, 50), "금요일 뒤 주말과 설날 연휴(2/16~18)를 건너뛴다"
    assert routines.next_run(r, kst(2026, 12, 30, 9, 0)) == kst(2027, 1, 4, 8, 50), "12/31 연말 휴장, 1/1 신정, 주말"
    assert routines.next_run(r, kst(2026, 12, 2, 9, 0)) == kst(2026, 12, 3, 8, 50)
    assert routines.trading_day("kr", kst(2026, 9, 25, 8, 50)) is False and routines.trading_day("kr", kst(2026, 9, 28, 8, 50)) is True


def test_us_routine_runs_on_the_korean_day_that_belongs_to_a_us_trading_day():
    morning = rt({"type": "mktdays_us", "time": "07:30"})  # 미국장이 방금 끝난 뒤
    assert routines.next_run(morning, kst(2026, 12, 4, 8, 0)) == kst(2026, 12, 5, 7, 30), "금요일 한국 아침 → 토요일 아침(뉴욕 금요일 장이 끝난 뒤)에도 돈다"
    assert routines.next_run(morning, kst(2026, 12, 5, 8, 0)) == kst(2026, 12, 8, 7, 30), "토·일·월 아침(뉴욕 토·일 장 없음)은 건너뛰고 화요일 아침"
    assert routines.next_run(morning, kst(2026, 11, 26, 8, 0)) == kst(2026, 11, 28, 7, 30), "금요일 한국 아침(뉴욕 추수감사절 장 없음)은 건너뛰고 토요일 아침(조기 폐장한 금요일 장 뒤)"
    evening = rt({"type": "mktdays_us", "time": "23:30"})  # 미국장 시작 시각
    assert routines.next_run(evening, kst(2026, 11, 25, 23, 40)) == kst(2026, 11, 27, 23, 30), "추수감사절 밤(11/26)은 건너뛴다"
    assert routines.next_run(evening, kst(2026, 12, 4, 23, 40)) == kst(2026, 12, 7, 23, 30), "금요일 밤 뒤 주말 건너뛰고 월요일 밤"
    assert routines.next_run(evening, kst(2027, 1, 15, 23, 40)) == kst(2027, 1, 19, 23, 30), "마틴 루서 킹 데이(2027-01-18 월) 건너뛰고 화요일 밤"
    assert routines.trading_day("us", kst(2026, 7, 3, 23, 30)) is False, "독립기념일 대체휴일(2026-07-03 금)"


# ---------- 하네스 마감 보고 날 ----------
def test_harness_report_days_skip_holidays():
    assert harness._report_day("kr", kst(2026, 12, 2, 15, 45)) is True
    assert harness._report_day("kr", kst(2026, 2, 17, 15, 45)) is False, "설날"
    assert harness._report_day("kr", kst(2026, 12, 5, 15, 45)) is False, "토요일"
    assert harness._report_day("us", kst(2026, 12, 3, 6, 15)) is True, "수요일 미국 장 마감 보고"
    assert harness._report_day("us", kst(2026, 12, 5, 6, 15)) is True, "금요일 미국 장 마감 보고는 토요일 아침"
    assert harness._report_day("us", kst(2026, 12, 6, 6, 15)) is False and harness._report_day("us", kst(2026, 12, 7, 6, 15)) is False
    assert harness._report_day("us", kst(2026, 11, 27, 6, 15)) is False, "추수감사절(뉴욕 목요일)에는 보고할 장이 없었다"
    assert harness._report_day("us", kst(2026, 11, 28, 6, 15)) is True, "조기 폐장한 금요일 장은 보고한다"

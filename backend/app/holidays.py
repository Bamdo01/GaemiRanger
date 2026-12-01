"""휴장일 (2026-12-02): 한국·미국 증시가 쉬는 날과 미국 조기 폐장.

- 미국(NYSE): 규칙으로 계산한다.
  새해(1/1)·마틴 루서 킹 데이(1월 셋째 월요일)·대통령의 날(2월 셋째 월요일)·성금요일(부활절 이틀 전)·메모리얼 데이(5월 마지막 월요일)·
  준틴스(6/19, 2022년부터)·독립기념일(7/4)·노동절(9월 첫 월요일)·추수감사절(11월 넷째 목요일)·성탄절(12/25).
  토요일에 걸리면 앞 금요일, 일요일에 걸리면 다음 월요일에 쉰다 (새해만 토요일이면 앞 금요일에도 쉬지 않는다).
  조기 폐장(현지 13:00): 추수감사절 다음 날, 성탄 전날(평일이고 쉬는 날이 아닐 때), 7월 3일(7월 4일이 화~금일 때).
  2026·2027년은 NYSE 의 2025-12 발표(2026·2027·2028 휴장·조기 폐장 일정)와 맞춰 봤다. 국가 애도일 같은 갑작스러운 휴장은 모른다.
- 한국(KRX): 음력 명절·대체공휴일·선거일·임시공휴일은 규칙으로 구할 수 없어서 해마다 표(KR_CLOSED)를 적는다.
  2026년은 한국거래소 공지(지방선거일·제헌절)와 월력요항, 2027년은 우주항공청 월력요항(2026-06-29 발표) 기준이다.
  한국거래소의 2027년 휴장일 공지(보통 12월)가 나오면 대조할 것. 한국 설날은 중국과 하루 어긋날 수 있어(2027년은 2/7) 음력 날짜를 직접 계산하지 않는다.
  표에 없는 해는 주말만 쉬는 것으로 본다. `kr_table_covers(해)` 로 확인하고, 시험이 11월부터는 다음 해 표가 없으면 실패해서 알려 준다.
  개장·마감 시각이 바뀌는 날(첫 거래일 10시 개장, 수능일 등)과 임시공휴일은 반영하지 않는다.
"""

from datetime import date, timedelta
from functools import lru_cache


def _nth_weekday(y: int, mo: int, wd: int, n: int) -> date:
    """mo 월의 n 번째 wd 요일 (0=월). n=-1 이면 마지막"""
    if n > 0:
        d = date(y, mo, 1)
        return d + timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))
    last = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - wd) % 7)


def _easter(y: int) -> date:
    """부활절 (그레고리력, 익명 알고리즘)"""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month, day = divmod(h + el - 7 * m + 114, 31)
    return date(y, month, day + 1)


# ---------- 미국 ----------
@lru_cache(maxsize=32)
def _us_holidays(y: int) -> dict[date, str]:
    out: dict[date, str] = {}

    def add(d: date, name: str, observe: bool = True) -> None:
        if observe and d.weekday() == 5:
            d -= timedelta(days=1)
        elif observe and d.weekday() == 6:
            d += timedelta(days=1)
        out[d] = name

    if date(y, 1, 1).weekday() != 5:  # 새해가 토요일이면 앞 해 12월 31일에도 쉬지 않는다
        add(date(y, 1, 1), "새해")
    add(_nth_weekday(y, 1, 0, 3), "마틴 루서 킹 데이", False)
    add(_nth_weekday(y, 2, 0, 3), "대통령의 날", False)
    add(_easter(y) - timedelta(days=2), "성금요일", False)
    add(_nth_weekday(y, 5, 0, -1), "메모리얼 데이", False)
    if y >= 2022:
        add(date(y, 6, 19), "준틴스")
    add(date(y, 7, 4), "독립기념일")
    add(_nth_weekday(y, 9, 0, 1), "노동절", False)
    add(_nth_weekday(y, 11, 3, 4), "추수감사절", False)
    add(date(y, 12, 25), "성탄절")
    return out


def us_holiday(d: date) -> str | None:
    """미국 증시가 쉬는 공휴일 이름 (주말은 None)"""
    return _us_holidays(d.year).get(d)


def us_trading_day(d: date) -> bool:
    return d.weekday() < 5 and us_holiday(d) is None


def us_early_close(d: date) -> bool:
    """현지 13:00 에 닫는 날 (추수감사절 다음 날, 성탄 전날, 7월 3일)"""
    if not us_trading_day(d):
        return False
    if d == _nth_weekday(d.year, 11, 3, 4) + timedelta(days=1):
        return True
    if d.month == 12 and d.day == 24:  # 24일이 쉬는 날(성탄절 대체)이면 위에서 이미 걸러졌다
        return True
    return d.month == 7 and d.day == 3 and date(d.year, 7, 4).weekday() in (1, 2, 3, 4)


# ---------- 한국 ----------
# {해: {(월, 일): 이름}}. 한국거래소가 쉬는 평일만 적는다 (공휴일·대체공휴일·근로자의 날·선거일·연말 휴장일)
KR_CLOSED: dict[int, dict[tuple[int, int], str]] = {
    2026: {
        (1, 1): "신정", (2, 16): "설날 연휴", (2, 17): "설날", (2, 18): "설날 연휴", (3, 2): "삼일절 대체공휴일", (5, 1): "노동절", (5, 5): "어린이날",
        (5, 25): "부처님오신날 대체공휴일", (6, 3): "지방선거일", (7, 17): "제헌절", (8, 17): "광복절 대체공휴일", (9, 24): "추석 연휴", (9, 25): "추석",
        (10, 5): "개천절 대체공휴일", (10, 9): "한글날", (12, 25): "성탄절", (12, 31): "연말 휴장일",
    },
    2027: {
        (1, 1): "신정", (2, 8): "설날 연휴", (2, 9): "설날 대체공휴일", (3, 1): "삼일절", (5, 3): "노동절 대체공휴일", (5, 5): "어린이날", (5, 13): "부처님오신날",
        (7, 19): "제헌절 대체공휴일", (8, 16): "광복절 대체공휴일", (9, 14): "추석 연휴", (9, 15): "추석", (9, 16): "추석 연휴", (10, 4): "개천절 대체공휴일",
        (10, 11): "한글날 대체공휴일", (12, 27): "성탄절 대체공휴일", (12, 31): "연말 휴장일",
    },
}


def kr_holiday(d: date) -> str | None:
    """한국 증시가 쉬는 날 이름 (표에 있는 평일만. 주말은 None)"""
    return KR_CLOSED.get(d.year, {}).get((d.month, d.day))


def kr_table_covers(year: int) -> bool:
    return year in KR_CLOSED


def kr_trading_day(d: date) -> bool:
    return d.weekday() < 5 and kr_holiday(d) is None

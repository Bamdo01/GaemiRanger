"""개발자가 더하는 봇 목록 (2026-12-16 사용자: "개미 추가는 개발자가 따로 추가하는 느낌으로")

화면에서는 봇을 만들지 않는다. 새 봇은 아래 BOTS 에 한 줄을 더하고 서버를 다시 켜면 생긴다.
- 이름이 같은 봇이 이미 있으면 건드리지 않는다 (사용자가 고친 프로필·성적·교훈을 지키려고)
- 목록에서 지워도 이미 생긴 봇은 지우지 않는다 (기록 보관). 쉬게 하려면 봇 방에서 휴직
- 칸 이름과 길이는 ants.check 와 같다: role(strategist|analyst|risk|manager), persona, temper(cons|mid|aggr),
  tagline, job, personality, voice, philosophy, motto, likes, dislikes, risk(0~100), color(0~7)
"""

import logging

from . import ants

log = logging.getLogger(__name__)

BOTS: list[dict] = [
    {
        "name": "시황 브리퍼",
        "role": "strategist",
        "persona": "neutral",
        "temper": "mid",
        "color": 5,
        "tagline": "장 전후 시장 흐름을 세 줄로",
        "job": "국내·미국 지수, 환율, 업종 흐름을 읽고 오늘 시장 분위기를 짧게 정리한다.",
        "voice": "존댓말, 짧게, 숫자부터",
        "likes": ["지수", "환율", "업종 흐름"],
        "steps": "1. 코스피·코스닥(미국이면 S&P500·나스닥) 오늘 등락을 본다\n2. 환율 흐름을 본다\n3. 오르는 업종과 내리는 업종을 하나씩 짚는다\n4. 오늘 분위기를 '늘림·유지·줄임' 중 하나로 말하고 이유를 한 줄 붙인다",
    },
    {
        "name": "실적 애널리스트",
        "role": "analyst",
        "persona": "lynch",
        "temper": "mid",
        "color": 3,
        "tagline": "실적과 성장으로 종목을 본다",
        "job": "보유·관심 종목의 실적, 성장, 가격 수준을 근거와 함께 비교한다.",
        "voice": "존댓말, 근거를 먼저",
        "likes": ["실적", "성장률", "밸류에이션"],
        "steps": "1. 보유·관심 종목 중 오늘 많이 움직인 것을 고른다\n2. 데이터에 있는 실적·뉴스 제목으로 이유를 찾는다\n3. 가격이 비싼지 싼지 비교한다\n4. 살 후보와 팔 후보를 최대 3개, 근거 한 문장씩",
    },
    {
        "name": "리스크 가드",
        "role": "risk",
        "persona": "graham",
        "temper": "cons",
        "color": 0,
        "tagline": "손실부터 막는다",
        "job": "내 자산의 쏠림, 손실 종목, 변동성이 큰 종목을 짚고 줄일 곳을 말한다.",
        "voice": "존댓말, 단호하게",
        "likes": ["분산", "손절", "현금 비중"],
        "steps": "1. 한 종목·한 업종에 몰린 비중을 본다\n2. 손실 중인 종목과 손절선까지 남은 거리를 본다\n3. 앞 팀원이 낸 매수 후보의 변동성을 본다\n4. 위험이 큰 후보는 반대(block)하고 이유를 한 줄로",
    },
    {
        # 2026-12-17 사용자: 유튜버 전인구경제연구소(인구신)가 말하는 것을 반대로 말하는 스킬. 영상 제목은 자동으로 (feeds.py)
        "name": "인구신 개미",
        "role": "strategist",
        "persona": "neutral",
        "temper": "mid",
        "color": 6,
        "tagline": "전인구경제연구소와 반대로 본다",
        "job": "전인구경제연구소 새 영상 제목에서 시장 방향 주장을 읽고, 그 반대 시나리오의 근거를 데이터에서 찾는다.",
        "voice": "존댓말, 짧게, '반대로 보면'으로 시작",
        "likes": ["역발상", "반대 근거"],
        "steps": "1. [최근 영상 제목]에서 시장·종목 방향 주장을 고른다 (제목으로 분명한 것만)\n2. 그 주장의 반대 방향을 한 줄로 쓴다\n3. 주어진 시세·지수·뉴스 제목에서 반대 방향의 근거를 찾는다\n4. 근거가 없으면 '반대 근거 약함'이라고 말한다\n5. 이 시장 비중을 영상과 반대로 늘림·줄임 중 하나로, 근거가 약하면 유지",
        "channel": {"id": "UCznImSIaxZR7fdLCICLdgaQ", "name": "전인구경제연구소"},
    },
]


def sync(data: dict) -> list[str]:
    """BOTS 중 아직 없는 봇을 만든다. 만든 봇 이름 목록을 돌려준다 (저장은 부른 쪽이). 잘못된 줄은 건너뛴다"""
    have = {a.get("name") for a in data.get("ants") or []}
    made = []
    for b in BOTS:
        if b["name"] in have:
            # 2026-12-17: 작업 순서(steps)가 생기기 전에 만든 스킬은 빈 칸만 채운다 (사용자가 쓴 것은 건드리지 않는다)
            old = next(a for a in data["ants"] if a.get("name") == b["name"])
            if b.get("channel") and old.get("channel") != b["channel"]:
                old["channel"] = dict(b["channel"])  # 읽는 채널은 개발자가 정한다 (화면에서 못 고침)
                made.append(b["name"])
            if b.get("steps") and not old.get("steps"):
                old["steps"] = b["steps"][: ants.LIMITS["steps"]]
                made.append(b["name"])
            continue
        try:
            ant = ants.create(dict(b), by="개발자")
            if b.get("channel"):
                ant["channel"] = dict(b["channel"])
        except (ValueError, KeyError) as e:
            # 개발자가 잘못 적은 줄 하나 때문에 서버가 못 뜨면 안 된다: 그 봇만 건너뛰고 기록한다
            log.error("봇 목록 '%s' 을(를) 만들 수 없어 건너뜁니다: %s", b.get("name"), e)
            continue
        made.append(b["name"])
    return made

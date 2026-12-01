"""종목 검색 전수 점검 (2026-12-01)

    python backend/tools/search_audit.py                       # 명단을 새로 받아 (공개 파일·위키·나스닥 읽기만) 점검
    python backend/tools/search_audit.py --members m.json      # 받아 둔 명단으로 (고치기 전·후를 같은 명단으로 비교할 때)
    python backend/tools/search_audit.py --save-members m.json # 받은 명단을 파일로 남기기
    python backend/tools/search_audit.py --views-file old.py   # 옛 views.py 로 점검 (git show HEAD:backend/app/views.py > old.py)

- 국내 전 종목(코스피·코스닥·ETF)과 미국 구성종목(S&P 500·나스닥 100·다우 30)·지정 ETF 를 모두 검색창에 넣어 본다
- 한투 키·계좌는 쓰지 않는다 (시험 환경 변수, 임시 데이터 폴더). 주문·텔레그램·AI 는 부르지 않는다
- 미국 종목의 한글 이름은 실제 서버에서 "한투 순위를 연 종목"만 따로 받는다. 이 점검에는 그 값이 없어서,
  옛 코드의 미국 한글 이름 항목은 실제보다 나쁘게 나온다 (새 코드는 해외 마스터의 한글 이름을 쓴다)
"""

import argparse
import asyncio
import importlib.util
import json
import pathlib
import re
import sys
import time
import tracemalloc

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dev_server  # noqa: E402

dev_server.prepare_env(live=False)  # 임시 데이터 폴더, 가짜 환경 값. app 을 불러오기 전에

from app import config, harness, members, searchdata  # noqa: E402
from app import views as views_new  # noqa: E402
from app.universe import UNIVERSE  # noqa: E402

HANGUL = [chr(c) for c in range(0xAC00, 0xD7A4)]
CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def initials(name: str) -> str:
    """사람이 치는 초성: 앞의 영문 이름표(SK, KODEX)는 빼고, 한글은 초성으로, 숫자·영문은 그대로 (국고채3년 → ㄱㄱㅊ3ㄴ)"""
    name = re.sub(r"^[A-Za-z0-9&]+\s*(?=[가-힣])", "", name)
    return "".join(CHO[(ord(c) - 0xAC00) // 588] if "가" <= c <= "힣" else c.lower() for c in name if not c.isspace())


def has_hangul(s: str) -> bool:
    return any("가" <= c <= "힣" for c in s)


def load_old(path: str):
    """옛 views.py 를 app 패키지 안의 모듈처럼 불러온다 (상대 import 가 되게)"""
    spec = importlib.util.spec_from_file_location("app.views_old", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["app.views_old"] = mod
    spec.loader.exec_module(mod)
    return mod


# 사람이 실제로 칠 만한 말 (자주 찾는 종목). 기대 코드는 첫 3개 안에 있어야 한다
EVERYDAY = [
    ("삼성전자", "005930"), ("삼전", "005930"), ("삼성", "005930"), ("samsung", "005930"), ("삼성전자우", "005935"),
    ("하이닉스", "000660"), ("sk하이닉스", "000660"), ("SK 하이닉스", "000660"), ("하닉", "000660"), ("hynix", "000660"),
    ("네이버", "035420"), ("naver", "035420"), ("카카오", "035720"), ("kakao", "035720"), ("현대차", "005380"), ("현대자동차", "005380"),
    ("기아", "000270"), ("lg에너지솔루션", "373220"), ("엘지엔솔", "373220"), ("셀트리온", "068270"), ("삼성바이오로직스", "207940"), ("삼바", "207940"),
    ("포스코홀딩스", "005490"), ("포스코", "005490"), ("한국전력", "015760"), ("한전", "015760"), ("카카오뱅크", "323410"), ("에코프로비엠", "247540"),
    ("에코프로", "086520"), ("두산에너빌리티", "034020"), ("한화에어로스페이스", "012450"), ("현대모비스", "012330"), ("삼성sdi", "006400"), ("삼성 SDI", "006400"),
    ("ㅅㅅㅈㅈ", "005930"), ("ㅎㅇㄴㅅ", "000660"), ("ㄴㅇㅂ", "035420"), ("ㅋㅋㅇ", "035720"),
    ("kodex200", "069500"), ("KODEX 200", "069500"), ("코덱스200", "069500"), ("코덱스 200", "069500"), ("tiger200", "102110"), ("타이거 200", "102110"),
    ("코덱스 레버리지", "122630"), ("kodex 인버스", "114800"), ("tiger 미국s&p500", "360750"), ("타이거 미국S&P500", "360750"),
    ("엔비디아", "NVDA"), ("nvidia", "NVDA"), ("엔비", "NVDA"), ("nvda", "NVDA"), ("Nvidia", "NVDA"),
    ("애플", "AAPL"), ("apple", "AAPL"), ("aapl", "AAPL"), ("마이크로소프트", "MSFT"), ("마소", "MSFT"), ("microsoft", "MSFT"), ("msft", "MSFT"),
    ("테슬라", "TSLA"), ("tesla", "TSLA"), ("tsla", "TSLA"), ("아마존", "AMZN"), ("amazon", "AMZN"), ("구글", "GOOGL"), ("알파벳", "GOOGL"), ("googl", "GOOGL"),
    ("메타", "META"), ("meta", "META"), ("페북", "META"), ("넷플릭스", "NFLX"), ("netflix", "NFLX"), ("브로드컴", "AVGO"), ("avgo", "AVGO"),
    ("팔란티어", "PLTR"), ("pltr", "PLTR"), ("amd", "AMD"), ("에이엠디", "AMD"), ("인텔", "INTC"), ("intel", "INTC"), ("마이크론", "MU"),
    ("코카콜라", "KO"), ("스타벅스", "SBUX"), ("스벅", "SBUX"), ("디즈니", "DIS"), ("나이키", "NKE"), ("맥도날드", "MCD"), ("월마트", "WMT"), ("코스트코", "COST"),
    ("버크셔", "BRK/B"), ("버크셔해서웨이", "BRK/B"), ("brk.b", "BRK/B"), ("BRK/B", "BRK/B"), ("brkb", "BRK/B"), ("tsm", "TSM"), ("tsmc", "TSM"),
    ("spy", "SPY"), ("qqq", "QQQ"), ("voo", "VOO"), ("schd", "SCHD"), ("tlt", "TLT"), ("s&p500", "SPY", 10), ("s&p 500", "SPY", 10), ("나스닥100", "QQQ", 10),
    ("tqqq", "TQQQ"), ("soxl", "SOXL"), ("sqqq", "SQQQ"),
]


def build_cases(snap: dict) -> dict[str, list[dict]]:
    """검색 점검 목록. 항목마다 [{q, code, name?, mode}]. mode: first(첫 결과) / shown(첫 결과가 맞고 이름도 보임) / top10"""
    sets: dict[str, list[dict]] = {}

    def add(key, q, code, mode="first", name=None):
        sets.setdefault(key, []).append({"q": q, "code": code, "mode": mode, "name": name})

    kr = {}
    for k in ("kospi_all", "kosdaq_all"):
        for r in snap.get(k) or []:
            if config.is_kr_code(r["code"]):
                kr.setdefault(r["code"], r["name"])
    # 이름이 같은 다른 종목이 있으면 첫 결과가 서로 바뀔 수 있다 (같은 이름이면 맞는 것으로 친다)
    for code, name in kr.items():
        add("국내 이름 (전 종목)", name, code, "first", name)
        add("국내 코드 (전 종목, 이름이 보이는지)", code, code, "shown")
        if (" " in name or any(c.isascii() and c.isalpha() for c in name)) and len(name) >= 3:
            add("국내 소문자·붙여쓰기", "".join(name.split()).lower(), code, "first", name)
    big_kr = {c for k in ("kospi200", "kosdaq150") for c in (r["code"] for r in snap.get(k) or [])} | {c for c, _, _ in UNIVERSE} | set(harness.KR_ETF)
    for code in big_kr:
        name = kr.get(code)
        if name and len(name) >= 4:
            add("국내 큰 종목 이름 앞부분(마지막 글자 빼고)", name[:-1], code, "top10", name)
        ini = initials(name or "")
        if sum(c in CHO for c in ini) >= 3:
            add("국내 큰 종목 초성", ini, code, "top10", name)
    for a, code in searchdata.ALIASES_KR.items():
        add("국내 줄임말", a, code, "first")
    for code, name in harness.KR_ETF.items():
        add("국내 지정 ETF 이름", name, code, "first", name)

    us = {}
    for v in ("sp500", "ndx", "dji"):
        for r in snap.get(v) or []:
            us.setdefault(r["code"], r["name"])
    ovs = {r[0]: r for r in snap.get("us_all") or []}
    for sym, en in us.items():
        add("미국 티커 (S&P·나스닥100·다우)", sym, sym, "first")
        add("미국 티커 소문자", sym.lower(), sym, "first")
        add("미국 영어 이름", en, sym, "first", en)
        w = en.split()[0].strip(",.") if en.split() else ""
        if len(w) >= 4:
            add("미국 영어 이름 첫 단어", w, sym, "top10", en)
        r = ovs.get(sym)
        if r and has_hangul(r[1]):
            add("미국 한글 이름 (한투 마스터에 있는 것)", r[1], sym, "first", r[1])
    for a, code in searchdata.ALIASES_US.items():
        add("미국 줄임말·한글 별명", a, code, "first")
    for sym in sorted(harness.US_ETF):
        add("미국 지정 ETF 티커", sym, sym, "first")
        if sym in searchdata.US_ETF_NAMES:
            add("미국 지정 ETF 이름", searchdata.US_ETF_NAMES[sym], sym, "first", searchdata.US_ETF_NAMES[sym])
    for q, code, *k in EVERYDAY:
        add("자주 칠 만한 말 (첫 3개 안, 일부는 열 개 안)", q, code, "top10" if k else "top3")
    return sets


def judge(res: list[dict], c: dict) -> bool:
    """항목의 기준대로 맞았는지. first 첫 결과, shown 첫 결과가 맞고 이름도 보임, top3 세 개 안, top10 열 개 안.
    이름이 같은 다른 종목이 앞에 오는 것은 맞는 것으로 친다"""
    norm = searchdata.norm
    same = lambda h: bool(h["code"] == c["code"] or (c["name"] and norm(h["name"]) == norm(c["name"])))  # noqa: E731
    if c["mode"] == "shown":
        return bool(res) and res[0]["code"] == c["code"] and res[0]["name"] != c["code"]
    if c["mode"] == "first":
        if res and same(res[0]):
            return True
        # 같은 글자가 다른 종목의 코드·이름과도 똑같은 경우(KT 와 미국 티커 KT 등)는 둘 다 맞는 말이다. 기대한 종목이 3개 안이면 맞는 것으로 치고 따로 센다
        nq = norm(c["q"])
        if res and (norm(res[0]["code"]) == nq or norm(res[0]["name"]) == nq) and any(same(h) for h in res[:3]):
            c["ambiguous"] = True
            return True
        return False
    return any(same(h) for h in res[: 3 if c["mode"] == "top3" else 10])


def run(sets: dict, search, with_time: bool = True) -> tuple[list[dict], dict]:
    rows, fails, times, collisions = [], {}, [], []
    for key, cases in sets.items():
        ok = amb = 0
        bad = []
        for c in cases:
            t0 = time.perf_counter()
            try:
                res = search(c["q"])
            except Exception as e:  # noqa: BLE001
                res = []
                c = {**c, "err": f"{type(e).__name__}: {e}"}
            times.append(time.perf_counter() - t0)
            good = judge(res, c)
            if good and c.get("ambiguous"):
                amb += 1
                collisions.append({"q": c["q"], "want": c["code"], "got": [f"{h['code']} {h['name']}" for h in res[:2]]})
            ok += good
            if not good:
                bad.append({"q": c["q"], "want": c["code"], "got": [f"{h['code']} {h['name']}" for h in res[:3]], **({"err": c["err"]} if "err" in c else {})})
        mode = cases[0]["mode"]
        rows.append({"set": key, "mode": mode, "n": len(cases), "ok": ok, "amb": amb})
        fails[key] = bad
    times.sort()
    stat = {"queries": len(times), "avg_ms": 1000 * sum(times) / max(1, len(times)), "p95_ms": 1000 * times[int(len(times) * 0.95)] if times else 0, "max_ms": 1000 * times[-1] if times else 0}
    return rows, {"fails": fails, "time": stat, "collisions": collisions}


def table(rows: list[dict]) -> str:
    out = ["| 항목 | 기준 | 건수 | 맞음 | 틀림 | 실패율 | 같은 글자 충돌 |", "|---|---|---:|---:|---:|---:|---:|"]
    tn = tf = ta = 0
    for r in rows:
        bad = r["n"] - r["ok"]
        how = {"first": "첫 결과", "shown": "첫 결과+이름", "top3": "3개 안", "top10": "10개 안"}[r["mode"]]
        out.append(f"| {r['set']} | {how} | {r['n']:,} | {r['ok']:,} | {bad:,} | {100 * bad / r['n']:.1f}% | {r.get('amb', 0) or ''} |")
        tn += r["n"]
        tf += bad
        ta += r.get("amb", 0)
    out.append(f"| **전체** | | **{tn:,}** | **{tn - tf:,}** | **{tf:,}** | **{100 * tf / max(1, tn):.1f}%** | **{ta}** |")
    return "\n".join(out)


async def fetch_members(save: str | None) -> dict:
    await members.refresh(force=True)
    snap = dict(members.load())
    if save:
        pathlib.Path(save).write_text(json.dumps(snap, ensure_ascii=False), "utf-8")
    return snap


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--members", help="받아 둔 명단(JSON)으로 점검. 없으면 새로 받는다 (읽기만)")
    ap.add_argument("--save-members", help="받은 명단을 이 파일로 남긴다")
    ap.add_argument("--views-file", help="옛 views.py 로 점검 (고치기 전 수치)")
    ap.add_argument("--json", help="실패 목록을 이 파일로")
    ap.add_argument("--limit", type=int, default=0, help="항목마다 앞에서 이만큼만 (0 이면 전부)")
    a = ap.parse_args()

    if a.members:
        snap = json.loads(pathlib.Path(a.members).read_text("utf-8"))
        members.data.clear()
        members.data.update(snap)
    else:
        snap = asyncio.run(fetch_members(a.save_members))
        if snap.get("errors"):
            print("명단 받기 문제:", snap["errors"])
    mod = load_old(a.views_file) if a.views_file else views_new
    if hasattr(mod, "reset_search_cache"):
        mod.reset_search_cache()
    sets = build_cases(snap)
    if a.limit:
        sets = {k: v[: a.limit] for k, v in sets.items()}
    print(f"명단: 코스피 {len(snap.get('kospi_all') or []):,} · 코스닥 {len(snap.get('kosdaq_all') or []):,} · 해외 {len(snap.get('us_all') or []):,} · S&P {len(snap.get('sp500') or [])} · 나스닥100 {len(snap.get('ndx') or [])} · 다우 {len(snap.get('dji') or [])}")
    if hasattr(mod, "_pool"):
        t0 = time.perf_counter()
        mod._pool()
        ms = 1000 * (time.perf_counter() - t0)
        mod.reset_search_cache()
        tracemalloc.start()
        mod._pool()
        cur, _peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(f"검색 명단 만들기(하루 한 번): {ms:.0f} ms, 메모리 약 {cur / 1e6:.1f} MB")
    rows, info = run(sets, mod.search)
    print(table(rows))
    t = info["time"]
    print(f"\n검색 {t['queries']:,}번: 평균 {t['avg_ms']:.2f} ms, 95% {t['p95_ms']:.2f} ms, 최대 {t['max_ms']:.1f} ms")
    if info["collisions"]:
        print("\n같은 글자 충돌(둘 다 맞는 말이라 맞는 것으로 침):")
        for c in info["collisions"]:
            print("  ", json.dumps(c, ensure_ascii=False))
    for key, bad in info["fails"].items():
        if bad:
            print(f"\n[{key}] 실패 {len(bad):,}건, 앞의 6건")
            for b in bad[:6]:
                print("  ", json.dumps(b, ensure_ascii=False))
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"rows": rows, "fails": info["fails"], "time": t, "collisions": info["collisions"]}, ensure_ascii=False, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""개미 캐릭터 (2026-11-26 사용자: 개미 한 명 한 명에게 역할을 주고 캐릭터를 만들어 팀에 넣기)

- 개미: 이름, 역할, 투자관, 성향, 말버릇, 직접 쓰는 투자 철학, 얼굴 색. harness.json 의 data["ants"]
- 프로필 칸 (2026-12-01): 한 줄 소개, 맡은 일(자유 글), 성격, 말투, 배경 이야기, 좋아하는 것·싫어하는 것(태그), 위험 성향(0~100), 얼굴 꾸미기.
  옛 개미는 이 칸이 없어도 그대로 동작한다 (읽을 때 빈 값으로)
- 계좌의 팀은 개미 id 목록 ({"ant": "ant3"}). 한 개미가 여러 계좌 팀에 들어갈 수 있다
- 성적·교훈·발언 기록은 개미를 따라다닌다 (팀을 옮겨도 그대로)
- 지우지 않고 휴직(rest)시킨다. 휴직한 개미는 팀에 넣을 수 없다
"""

import re
from datetime import datetime

from . import ai, harness, market

COLORS = ["#c0392b", "#d35400", "#b7950b", "#27ae60", "#16a085", "#2980b9", "#8e44ad", "#5d4037"]
NICK = {"buffett": "버핏", "graham": "그레이엄", "lynch": "린치", "bogle": "보글", "dalio": "달리오", "momentum": "모멘텀", "neutral": ""}
ROLE_NICK = {"strategist": "전략", "analyst": "분석", "risk": "지킴", "manager": "결정"}
# 칸 길이 (글자 수). 화면은 harness.view() 의 catalog.fields 로 받아 같은 값을 쓴다
LIMITS = {"name": 12, "motto": 60, "tagline": 40, "job": 200, "personality": 500, "voice": 100, "backstory": 500, "philosophy": 500}
TEXT_FIELDS = ("motto", "tagline", "job", "personality", "voice", "backstory", "philosophy")
TAG_MAX, TAG_LEN = 8, 20
FACE_ACC = ["auto", "none", "crown", "beret", "glasses", "hardhat", "cap", "headband"]
FACE_MOOD = ["auto", "calm", "smile", "grin", "sleepy"]
RISK_OF_TEMPER = {"cons": 20, "mid": 50, "aggr": 80}  # 숫자 위험 성향이 없는 옛 개미를 화면에 보일 때


def temper_of(risk: int) -> str:
    """위험 성향 숫자 → 성향 (33 이하 보수, 66 이하 중립, 그 위 공격)"""
    return "cons" if risk <= 33 else "mid" if risk <= 66 else "aggr"


def risk_of(ant: dict) -> int:
    r = ant.get("risk")
    return r if isinstance(r, int) else RISK_OF_TEMPER.get(ant.get("temper"), 50)


def _risk(v) -> int:
    try:
        return max(0, min(100, int(round(float(v)))))
    except (TypeError, ValueError):
        raise ValueError("위험 성향은 0~100 숫자입니다") from None


def _tags(v) -> list[str]:
    if isinstance(v, str):
        v = re.split(r"[,\n]", v)
    if not isinstance(v, (list, tuple)):
        raise ValueError("좋아하는 것·싫어하는 것은 낱말 목록이어야 합니다")
    out: list[str] = []
    for x in v:
        s = str(x).strip()[:TAG_LEN]
        if s and s not in out:
            out.append(s)
    return out[:TAG_MAX]


def _face(v) -> dict:
    v = v if isinstance(v, dict) else {}
    acc, mood = v.get("acc", "auto"), v.get("mood", "auto")
    if acc not in FACE_ACC or mood not in FACE_MOOD:
        raise ValueError("얼굴 꾸미기 값이 잘못됨")
    return {"acc": acc, "mood": mood}


def _iso() -> str:
    return datetime.now(market.KST).isoformat(timespec="seconds")


def all_() -> list[dict]:
    return harness.load().setdefault("ants", [])


def get(aid: str) -> dict | None:
    return next((x for x in all_() if x["id"] == aid), None)


def _next_id() -> str:
    n = 1
    ids = {x["id"] for x in all_()}
    while f"ant{n}" in ids:
        n += 1
    return f"ant{n}"


def _name_for(role: str, persona: str) -> str:
    base = f"{NICK.get(persona) or ROLE_NICK[role]} 개미"
    names = {x["name"] for x in all_()}
    if base not in names:
        return base
    n = 2
    while f"{base} {n}" in names:
        n += 1
    return f"{base} {n}"


def check(f: dict, partial: bool = False) -> dict:
    """입력 검사. 잘못되면 ValueError. 글은 칸마다 정한 길이로 자른다"""
    out = {}
    if f.get("risk") not in (None, ""):
        # 위험 성향 숫자가 있으면 성향(보수·중립·공격)은 거기서 정한다
        f = {**f, "risk": _risk(f["risk"])}
        f["temper"] = temper_of(f["risk"])
        out["risk"] = f["risk"]
    if not partial or "name" in f:
        name = str(f.get("name") or "").strip()[: LIMITS["name"]]
        if not name:
            raise ValueError("이름을 적어 주세요 (12자 이내)")
        out["name"] = name
    for k, cat in (("role", harness.ROLES), ("persona", harness.PERSONAS), ("temper", harness.TEMPERS)):
        if not partial or k in f:
            if f.get(k) not in cat:
                raise ValueError(f"{k} 가 잘못됨")
            out[k] = f[k]
    for k in TEXT_FIELDS:
        if not partial or k in f:
            out[k] = str(f.get(k) or "").strip()[: LIMITS[k]]
    for k in ("likes", "dislikes"):
        if not partial or k in f:
            out[k] = _tags(f.get(k) or [])
    if not partial or "face" in f:
        out["face"] = _face(f.get("face"))
    if not partial or "color" in f:
        try:
            out["color"] = max(0, min(len(COLORS) - 1, int(f.get("color") or 0)))
        except (TypeError, ValueError):
            out["color"] = 0
    return out


def create(f: dict, by: str = "사용자") -> dict:
    c = check({**f, "name": f.get("name") or _name_for(f.get("role", "analyst"), f.get("persona", "neutral"))})
    if any(x["name"] == c["name"] for x in all_()):
        raise ValueError("같은 이름의 개미가 이미 있습니다")
    ant = {"id": _next_id(), **c, "status": "active", "by": by, "createdAt": _iso(), "lessons": [], "log": [], "stats": {}, "reviewedN": 0}
    all_().append(ant)
    return ant


def update(ant: dict, f: dict) -> None:
    c = check(f, partial=True)
    if "name" in c and any(x["name"] == c["name"] and x is not ant for x in all_()):
        raise ValueError("같은 이름의 개미가 이미 있습니다")
    if "role" in c and c["role"] != ant["role"]:
        # 팀에 들어 있는 개미의 역할을 바꾸면 그 팀에 최종 결정자가 꼭 한 마리여야 한다
        for acc in teams_of(ant["id"]):
            roles = [c["role"] if m.get("ant") == ant["id"] else (get(m.get("ant", "")) or {}).get("role") for m in acc.get("team") or []]
            if roles.count("manager") != 1:
                raise ValueError(f"'{acc['name']}' 팀에는 최종 결정자 역할의 개미가 꼭 한 마리여야 해서 역할을 바꿀 수 없습니다. 먼저 팀을 고치세요")
    if "temper" in c and "risk" not in c and c["temper"] != ant.get("temper"):
        ant.pop("risk", None)  # 성향만 바꿨으면 예전 숫자는 맞지 않으니 지운다 (성향이 기준)
    ant.update(c)


def teams_of(aid: str) -> list[dict]:
    return [a for a in harness.load()["accounts"] if any(m.get("ant") == aid for m in a.get("team") or [])]


def set_status(ant: dict, status: str) -> None:
    if status not in ("active", "rest"):
        raise ValueError("상태가 잘못됨")
    if status == "rest" and teams_of(ant["id"]):
        raise ValueError("팀에 들어가 있는 개미는 먼저 팀에서 빼야 휴직할 수 있습니다: " + ", ".join(a["name"] for a in teams_of(ant["id"])))
    ant["status"] = status


def resolve(m: dict) -> dict | None:
    """팀 칸 {"ant": id} → 판단에 쓰는 팀원 (개미 정보 포함)"""
    ant = get(m.get("ant", ""))
    if not ant:
        return None
    return {
        "id": ant["id"], "ant": ant["id"], "role": ant["role"], "persona": ant["persona"], "temper": ant["temper"], "name": ant["name"],
        "motto": ant.get("motto", ""), "philosophy": ant.get("philosophy", ""), "color": ant.get("color", 0),
        "tagline": ant.get("tagline", ""), "job": ant.get("job", ""), "personality": ant.get("personality", ""), "voice": ant.get("voice", ""),
        "backstory": ant.get("backstory", ""), "likes": ant.get("likes") or [], "dislikes": ant.get("dislikes") or [],
        "risk": ant.get("risk") if isinstance(ant.get("risk"), int) else None,  # 직접 정한 숫자만 (없으면 성향만 쓴다)
        "face": ant.get("face") or {"acc": "auto", "mood": "auto"},
    }


def profile_text(m: dict, full: bool = False) -> str:
    """지시문에 넣는 캐릭터 글 (m 은 resolve() 결과).
    full=False(토론·판단): 맡은 일, 성격 앞 200자, 말투, 말버릇, 투자 철학, 위험 성향만.
    full=True(대화·루틴): 한 줄 소개, 성격 전체, 배경 이야기, 좋아하는 것·싫어하는 것까지 모든 칸"""
    lines: list[str] = []
    if full and m.get("tagline"):
        lines.append(f"한 줄 소개: {m['tagline']}")
    if m.get("job"):
        lines.append(f"맡은 일: {m['job']}")
    if m.get("personality"):
        lines.append(f"성격: {m['personality'] if full else m['personality'][:200]}")
    if m.get("voice"):
        lines.append(f"말투: {m['voice']} (의견과 답을 이 말투로 쓴다)")
    if m.get("motto"):
        lines.append(f"말버릇: {m['motto']} (의견에 자연스럽게 묻어나게)")
    if m.get("philosophy"):
        lines.append(f"[네 투자 철학 (사용자가 정함, 따른다)] {m['philosophy']}")
    if m.get("risk") is not None:
        lines.append(f"위험 성향: {m['risk']}/100 (0 은 아주 보수, 100 은 아주 공격)")
    if full:
        if m.get("backstory"):
            lines.append(f"배경 이야기: {m['backstory']}")
        if m.get("likes"):
            lines.append("좋아하는 것: " + ", ".join(m["likes"]))
        if m.get("dislikes"):
            lines.append("싫어하는 것: " + ", ".join(m["dislikes"]))
    return "\n".join(lines)


def members(a: dict) -> list[dict]:
    return [r for m in a.get("team") or [] if (r := resolve(m))]


def check_team(team: list) -> list[dict]:
    """팀 검사: 있는 개미, 일하는 중, 겹치지 않음, 최종 결정자 꼭 한 명, 1~6명"""
    out, seen = [], set()
    for x in team[:6]:
        aid = x.get("ant") if isinstance(x, dict) else str(x)
        ant = get(aid or "")
        if not ant:
            raise ValueError(f"없는 개미: {aid}")
        if ant["status"] != "active":
            raise ValueError(f"{ant['name']} 은 휴직 중입니다")
        if aid in seen:
            raise ValueError(f"{ant['name']} 이 두 번 들어감")
        seen.add(aid)
        out.append({"ant": aid})
    if sum(1 for m in out if get(m["ant"])["role"] == "manager") != 1:
        raise ValueError("최종 결정자 역할의 개미가 꼭 한 명 있어야 합니다")
    return out


# ---------- 옛 팀(자리 m1..)을 개미로 옮기기 (한 번) ----------
def migrate(data: dict) -> None:
    if data.get("antsMigrated"):
        return
    data.setdefault("ants", [])
    for a in data.get("accounts", []):
        mapping: dict[str, str] = {}
        old = a.get("team") or []
        if a.get("strategy") != "team" or not old:
            old = [{"id": "solo", "role": "manager", "persona": "neutral", "temper": "mid"}]
        new_team = []
        mgr_old = next((m["id"] for m in old if m.get("role") == "manager"), "")
        for i, m in enumerate(old):
            if "ant" in m:
                new_team.append(m)
                continue
            ant = create({"role": m["role"], "persona": m["persona"], "temper": m["temper"], "color": (len(data["ants"])) % len(COLORS), "name": "혼자 개미" if m["id"] == "solo" and not get_by_name("혼자 개미") else ""}, by="기본")
            ag = (a.get("agents") or {}).get(m["id"]) or {}
            for k in ("lessons", "log", "stats", "reviewedN", "reviewedAt"):
                if k in ag:
                    ant[k] = ag[k]
            mapping[m["id"]] = ant["id"]
            new_team.append({"ant": ant["id"]})
        a["team"] = new_team
        a.pop("agents", None)
        for c in a.get("calls") or []:
            c["who"] = mapping.get(c["who"], c["who"])
        for d in a.get("decisions") or []:
            for s in d.get("debate") or []:
                s["id"] = mapping.get(s["id"], s["id"])
            if d.get("managerId"):
                d["managerId"] = mapping.get(d["managerId"], d["managerId"])
            elif d.get("view") and mgr_old in mapping:
                d["managerId"] = mapping[mgr_old]  # 결정자 표시가 생기기 전 판단도 결정자 개미 기록으로
        for deb in (a.get("debate") or {}).values():
            for s in deb.get("talk") or []:
                s["id"] = mapping.get(s["id"], s["id"])
    data["antsMigrated"] = True


def get_by_name(name: str) -> dict | None:
    return next((x for x in all_() if x["name"] == name), None)


# ---------- AI 로 칸 채우기 ----------
GEN = """너는 가상 투자 팀에 들어갈 개미 캐릭터를 만든다. 사용자가 준 설명에 맞춰 JSON 하나만 답한다. 한 사람처럼 개성이 뚜렷하게.
역할(role): strategist 시장 전략가, analyst 종목 분석가, risk 리스크 관리자, manager 최종 결정자
투자관(persona): buffett, graham, lynch, bogle, dalio, momentum, neutral
{"name": "개미 이름 (12자 이내, 끝에 '개미'를 붙이면 좋다)", "role": "...", "persona": "...", "risk": 0~100 (0 아주 보수, 100 아주 공격),
 "tagline": "한 줄 소개 (40자 이내)", "job": "맡은 일 (200자 이내, 무엇을 어떻게 보는지)", "personality": "성격 (500자 이내)", "voice": "말투 (100자 이내, 예: 반말 짧게 숫자부터)",
 "backstory": "배경 이야기 (500자 이내)", "likes": ["좋아하는 것 (각 20자, 8개까지)"], "dislikes": ["싫어하는 것"],
 "motto": "말버릇 한 문장 (40자 이내)", "philosophy": "이 개미의 투자 철학 (500자 이내. 판단 지시문에 들어간다. 구체적으로: 무엇을 사고 언제 팔지)", "color": 0~7}"""

FIELD_GEN = """너는 개미 캐릭터의 칸 하나를 다시 만든다. 사용자가 준 지금 초안과 설명을 보고, 요청한 칸만 새로 써서 JSON 하나로 답한다: {"<칸 이름>": 값}
다른 칸과 어울리게 쓴다. 글 칸은 정해진 글자 수 안에서, likes·dislikes 는 낱말 목록, risk 는 0~100 숫자."""

FIELD_NAMES = ("name", "motto", "tagline", "job", "personality", "voice", "backstory", "likes", "dislikes", "risk", "philosophy")


async def generate(hint: str, field: str | None = None, draft: dict | None = None) -> dict:
    """설명을 받아 개미 초안을 만든다 (저장하지 않음). field 를 주면 그 칸 하나만 다시 만든다 (draft = 지금 화면의 초안)"""
    taken = ", ".join(x["name"] for x in all_())
    hint = hint.strip()[:300]
    if field is not None:
        if field not in FIELD_NAMES:
            raise ValueError("다시 만들 수 없는 칸입니다")
        cur = {k: v for k, v in (draft or {}).items() if k in FIELD_NAMES + ("role", "persona", "temper")}
        text = await ai.ask_system(FIELD_GEN, f"[다시 만들 칸] {field}\n[사용자 설명] {hint or '지금 초안과 어울리게'}\n[지금 초안] {str(cur)[:1800]}\n[이미 있는 이름] {taken or '없음'}", 500)
        d = harness._parse(text, need_orders=False)
        if field not in d:
            raise ValueError(f"AI 가 {field} 칸을 주지 않았습니다")
        c = check({field: d[field]}, partial=True)
        return {k: v for k, v in c.items() if k == field or (field == "risk" and k in ("risk", "temper"))}
    text = await ai.ask_system(GEN, f"[사용자 설명] {hint or '아무거나 재미있게'}\n[이미 있는 이름] {taken or '없음'}", 1500)
    d = harness._parse(text, need_orders=False)
    d.setdefault("role", "analyst")
    d.setdefault("persona", "neutral")
    d.setdefault("temper", "mid")
    d.pop("face", None)  # 얼굴 꾸미기는 사람이 고른다 (안 고르면 역할·성향대로)
    return check(d)


# ---------- 소식 (2026-12-01) ----------
FEED_MAX = 300
FEED_KINDS = ("chat_user", "chat_ant", "routine", "system")  # 직접 저장하는 소식. 토론 발언·판단·복기는 기존 기록에서 읽을 때 합친다


def add_feed(ant: dict, kind: str, text: str, **meta) -> dict:
    """개미 소식 하나를 저장한다 (대화, 루틴 결과, 시스템). 최근 300개만 둔다"""
    if kind not in FEED_KINDS:
        raise ValueError(f"소식 종류가 잘못됨: {kind}")
    ant["feedSeq"] = int(ant.get("feedSeq") or 0) + 1
    item = {"id": f"f{ant['feedSeq']:06d}", "at": _iso(), "kind": kind, "text": str(text)[:4000], **meta}
    feed = ant.setdefault("feed", [])
    feed.append(item)
    del feed[:-FEED_MAX]
    return item


def _derived(ant: dict) -> list[dict]:
    """토론 발언·결정자 판단·복기를 소식으로 (저장한 것이 아니라 기존 기록에서 읽는다)"""
    out: list[dict] = []
    for acc in harness.load()["accounts"]:
        for d in acc.get("decisions") or []:
            for s in d.get("debate") or []:
                if s.get("id") == ant["id"]:
                    out.append({"id": f"say:{acc['id']}:{d['market']}:{d['at']}", "at": d["at"], "kind": "say", "text": s.get("text") or "", "account": acc["name"], "market": d["market"], "stance": s.get("stance"), "picks": s.get("picks") or [], "block": s.get("block") or []})
            if d.get("managerId") == ant["id"] and d.get("view"):
                orders = [f"{'매수' if o.get('side') == 'buy' else '매도'} {o.get('code')}" for o in d.get("orders") or []]
                out.append({"id": f"dec:{acc['id']}:{d['market']}:{d['at']}", "at": d["at"], "kind": "decision", "text": d["view"], "account": acc["name"], "market": d["market"], "orders": orders, "results": d.get("results") or []})
    for i, lg in enumerate(ant.get("log") or []):
        out.append({"id": f"rev:{lg['at']}:{i}", "at": lg["at"], "kind": "review", "text": lg.get("note") or "복기", "added": lg.get("added") or [], "removed": lg.get("removed") or [], "hit": lg.get("hit"), "n": lg.get("n")})
    return out


def feed_page(ant: dict, before: str = "", limit: int = 30) -> dict:
    """소식을 새것부터 한 쪽. before 는 앞 쪽의 next 값 ("시각|id"). 더 없으면 next 는 빈 글"""
    items = list(ant.get("feed") or []) + _derived(ant)
    items.sort(key=lambda x: (x["at"], x["id"]), reverse=True)
    if before:
        at, _, iid = before.partition("|")
        items = [x for x in items if (x["at"], x["id"]) < (at, iid)]
    limit = max(1, min(100, int(limit)))
    page = items[:limit]
    nxt = f"{page[-1]['at']}|{page[-1]['id']}" if len(items) > limit else ""
    return {"items": page, "next": nxt}


def last_feed(ant: dict) -> dict | None:
    """개미 목록에 보일 마지막 소식 한 줄"""
    items = feed_page(ant, limit=1)["items"]
    if not items:
        return None
    x = items[0]
    return {"at": x["at"], "kind": x["kind"], "text": x["text"][:80]}


def view(ant: dict) -> dict:
    keys = ("id", "name", "role", "persona", "temper", "motto", "philosophy", "color", "status", "by", "createdAt", "reviewedAt")
    return {
        **{k: ant.get(k) for k in keys},
        "tagline": ant.get("tagline", ""), "job": ant.get("job", ""), "personality": ant.get("personality", ""), "voice": ant.get("voice", ""),
        "backstory": ant.get("backstory", ""), "likes": ant.get("likes") or [], "dislikes": ant.get("dislikes") or [],
        "risk": risk_of(ant), "riskSet": isinstance(ant.get("risk"), int),
        "face": ant.get("face") or {"acc": "auto", "mood": "auto"},
        "lessons": ant.get("lessons") or [], "log": (ant.get("log") or [])[-30:][::-1], "stats": ant.get("stats") or {},
        "teams": [{"id": a["id"], "name": a["name"]} for a in teams_of(ant["id"])], "title": harness.agent_title(ant),
    }

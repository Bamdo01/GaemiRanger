"""스킬이 읽는 유튜브 채널의 새 영상 제목 (2026-12-17 사용자: 인구신 개미 = 전인구경제연구소 말을 반대로 보는 스킬, 영상 제목은 자동으로).

- 유튜브 공개 RSS (키 필요 없음) 에서 제목과 올린 시각만 가져온다. 영상 내용은 보지 않는다
- 3시간에 한 번만 가져온다. 실패하면 지난 목록을 그대로 쓰고, 실패한 시각도 적어 바로 다시 두드리지 않는다
- 저장: data/feeds.json {채널 id: {"at": 가져온 시각(초), "items": [{"title", "at"}], "error": ""}}
"""

import json
import logging
import os
import time
import xml.etree.ElementTree as ET

import httpx

from . import config

log = logging.getLogger(__name__)

FILE = config.DATA / "feeds.json"
URL = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
EVERY = 3 * 3600
MAX_BYTES = 2_000_000
KEEP = 15
NS = {"a": "http://www.w3.org/2005/Atom"}
_state: dict = {"loaded": False, "data": {}}


def _load() -> dict:
    if not _state["loaded"]:
        try:
            _state["data"] = json.loads(FILE.read_text("utf-8"))
        except (OSError, ValueError):
            _state["data"] = {}
        _state["loaded"] = True
    return _state["data"]


def _save() -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(_state["data"], ensure_ascii=False), "utf-8")
    os.replace(tmp, FILE)


def parse(xml_text: str) -> list[dict]:
    """RSS 글 → [{"title", "at"}] 새것부터. 채널 제목(맨 위 title)은 빼고 영상 항목만"""
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("a:entry", NS):
        title = (e.findtext("a:title", "", NS) or "").strip()
        if title:
            out.append({"title": title[:150], "at": (e.findtext("a:published", "", NS) or "")[:16]})
    out.sort(key=lambda x: x["at"], reverse=True)
    return out[:KEEP]


def cached(cid: str) -> dict:
    return _load().get(cid) or {"at": 0, "items": [], "error": ""}


async def recent(cid: str) -> list[dict]:
    """채널의 최근 영상 제목. 3시간 안에 가져온 것이 있으면 그대로"""
    d = cached(cid)
    if time.time() - d.get("at", 0) < EVERY:
        return d["items"]
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
            r = await c.get(URL.format(cid=cid))
            r.raise_for_status()
            if len(r.content) > MAX_BYTES:
                raise ValueError("너무 큼")
            d = {"at": time.time(), "items": parse(r.text) or d["items"], "error": ""}
    except Exception as e:  # noqa: BLE001 - 영상 제목이 없어도 회의는 계속
        log.warning("영상 제목을 못 가져옴 (%s): %s", cid, e.__class__.__name__)
        d = {**d, "at": time.time(), "error": e.__class__.__name__}
    _load()[cid] = d
    _save()
    return d["items"]


def block(name: str, items: list[dict], n: int = 10) -> str:
    """지시문에 붙이는 글. 제목이 없으면 없다고 적는다 (지어내지 않게)"""
    if not items:
        return f"\n\n[{name} 최근 영상 제목] 가져오지 못함. 주장을 모르면 지어내지 말고 '읽을 영상 없음'이라고 말한다."
    lines = "\n".join(f"- {x['at'][:10]} {x['title']}" for x in items[:n])
    return f"\n\n[{name} 최근 영상 제목 (새것부터, 제목만이다. 내용은 모른다)]\n{lines}"

"""모든 GET API 를 한 번씩 불러 500(서버 오류)이 없는지 본다. 가짜 시세·AI(시험 서버와 같은 것)에서."""

import pytest

SKIP = ("/api/stream",)  # 끝나지 않는 스트림


def _crash(resp) -> bool:
    """서버 오류만 센다. 한투 키가 없을 때의 503 NOT_CONFIGURED 는 의도된 답"""
    return resp.status_code >= 500 and "NOT_CONFIGURED" not in resp.text


def _get_paths():
    from app import main

    out = []
    for r in main.app.routes:
        if "GET" in (getattr(r, "methods", None) or ()) and r.path.startswith("/api/") and "{" not in r.path and r.path not in SKIP:
            out.append(r.path)
    return sorted(set(out))


def test_every_plain_get_route_never_returns_500(client, fake_harness):
    bad = []
    paths = _get_paths()
    assert len(paths) > 20
    for p in paths:
        r = client.get(p)
        if _crash(r):
            bad.append((p, r.status_code, r.text[:120]))
    assert not bad, bad


def test_id_routes_with_real_and_missing_ids_never_500(client, fake_harness):
    """{id} 가 들어간 GET 도: 실제 있는 id 로는 200, 없는 id 로는 404 (500 은 안 됨)"""
    from app import ants, harness, main

    d = harness.load()
    real = {"ant_id": ants.all_()[0]["id"], "aid": ants.all_()[0]["id"], "tid": d["accounts"][0]["id"], "acc_id": d["accounts"][0]["id"], "account_id": d["accounts"][0]["id"]}
    bad = []
    n = 0
    for r in main.app.routes:
        path = getattr(r, "path", "")
        if "GET" not in (getattr(r, "methods", None) or ()) or not path.startswith("/api/") or "{" not in path or path in SKIP:
            continue
        names = [seg[1:-1].split(":")[0] for seg in path.split("/") if seg.startswith("{")]
        for label, ids in (("real", real), ("missing", {k: "없는-id" for k in names})):
            url = path
            for k in names:
                url = url.replace("{" + k + "}", ids.get(k, "005930"), 1) if f"{{{k}}}" in url else url
                url = url.replace("{" + k + ":path}", ids.get(k, "005930"))
            if "{" in url:
                continue
            n += 1
            resp = client.get(url)
            if _crash(resp):
                bad.append((label, url, resp.status_code, resp.text[:100]))
    assert n > 10
    assert not bad, bad

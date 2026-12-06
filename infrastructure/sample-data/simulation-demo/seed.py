#!/usr/bin/env python3
"""시연 세계관(world.json)을 로컬 스택의 공개 진입점으로 적재한다(표준 라이브러리만).

흐름: Core 로그인 → (새 작품이면) 작품 생성·회차 원고 저장·발행, (Fork면) 원작의 기준 회차에서 Fork 생성·자기 원고 발행
→ 세계관 생성(고정 id, 멱등) → 회차 오름차순으로 초안 저장(카드는 첫 저장, 관계는 회차별 `episode`) → 확정 버전 한 번 → 작품에 연결
→ (`plans.json`이 있으면) 플롯 1개와 장면 계획 생성(시뮬레이션 흐름 모드의 비트).
같은 id·key·제목으로 다시 실행해도 중복이 생기지 않는다(이미 같은 값이면 건너뛴다).
이미 다른 세계관이 연결된 작품은 덮어쓰지 않고 이유를 알린 뒤 실패한다.

    STORYFORK_SEED_PASSWORD='<개발 작가 비밀번호>' python3 infrastructure/sample-data/simulation-demo/seed.py [데이터셋 디렉터리] [--base-url http://localhost]

데이터셋 디렉터리를 생략하면 이 디렉터리의 별빛 서약의 탑(이미 있는 starlight 작품)이고, `guunmong`·`honggildong`은 새 작품,
`heukgildong-fork`는 먼저 `honggildong`을 적재한 뒤에 적재하는 Fork다.
"""
import argparse
import hashlib
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMESPACE = uuid.UUID("03fd5631-9e70-4ff6-ab51-4f4e34c36413")  # 카드·관계 id를 key에서 결정적으로 만든다
EMAIL = "writer@example.test"  # starlight 소유자(개발 작가). 공개 개발 비밀번호는 core-service auth/V4__sample_member.sql 주석에 있다
# 화면(frontend studioRelations.ts relationDefinitions)이 읽는 술어와 (category, direction). 서버는 두 값을 그대로 저장하고,
# 화면은 술어에서 되읽은 값과 다르면 응답을 거부한다.
# ponytail: 이 세계관이 쓰는 술어만 둔다. 다른 술어가 필요하면 화면의 표와 같은 값으로 여기와 테스트에 더한다.
PREDICATES = {
    "custom_relation_directed": ("structural", "directed"),
    "custom_emotion": ("emotional", "directed"),
    "wary_of": ("emotional", "directed"),
    "trusts": ("emotional", "directed"),
    "likes": ("emotional", "directed"),
    "hostile_to": ("emotional", "directed"),
}
# 화면이 카드 유형을 되읽는 규칙(studioCards.ts cardTypeOf): cardType → (item.kind, item.entityType)
KINDS = {"character": ("entity", "character"), "location": ("entity", "location"), "object": ("entity", "object"),
         "rule": ("rule", None), "event": ("event", None)}
CARD_FIELDS = ("title", "body", "cardType", "areaCode", "classification", "aliases", "tags", "semanticMetadata", "visibility", "lifecycle")
RELATION_FIELDS = ("sourceCardId", "targetCardId", "category", "body", "label", "direction", "polarity", "semanticMetadata", "lifecycle")
# 장면 계획(Content `story-plans`)의 인물·장소는 서버가 설정집(레거시 `GET /works/{id}/world`의 settings) id만 받는다(StoryPlanService.validate).
# WorldStudio 카드 id는 422라 지금은 보내지 않는다. 등장 인물은 장면 본문에 이름으로 적고, plans.json의 characters·places에는 카드 key를 둔다.
# ponytail: 서버가 카드 id를 받게 되면 True로 바꾼다(그 밖에 바꿀 곳이 없다).
SEND_PLAN_REFS = False
CARD_LINK = re.compile(r"\[([^\]]+)\]\(card:([^)]+)\)")


class SeedError(Exception):
    """사용자에게 이유를 보여 줄 실패. 메시지에 요청 본문·비밀번호·토큰을 넣지 않는다."""


def scope_of(world):
    """id에 섞는 세계관 범위. 서버의 카드·관계 id는 세계관과 무관한 전역 기본키라 세계관마다 달라야 한다(같은 key여도).
    별빛 서약의 탑(`work.id`로 샘플 작품에 연결)은 처음부터 key만으로 id를 만들어 왔으니 이미 적재된 id를 지키려고 그대로 둔다."""
    return "" if "id" in world["work"] else world["world"]["id"] + ":"


def card_id(key, scope=""):
    return str(uuid.uuid5(NAMESPACE, "card:" + scope + key))


def resolve_card_links(body, scope, card_keys):
    return CARD_LINK.sub(lambda match: f"[{match.group(1)}](card:{card_id(match.group(2), scope)})"
                         if match.group(2) in card_keys else match.group(0), body)


def relation_id(key, scope=""):
    return str(uuid.uuid5(NAMESPACE, "relation:" + scope + key))


def _item(**fields):
    """화면이 `semanticMetadata.studio.item`에서 되읽는 전체 필드(StudioSetting.item)."""
    item = {"topics": [], "entityType": None, "subjectId": None, "targetId": None, "predicate": None, "polarity": "asserted",
            "relatedIds": [], "condition": "", "timeText": "", "afterId": None, "orderEvidence": [], "evidence": [],
            "origin": "author_addition", "decision": "approved", **fields}
    item["authorText"] = item["text"]
    return item


def card_payload(card, scope="", card_keys=()):
    """world.json 카드 → `PUT /draft`의 CardPayload. 인물 문서(DEC-47: soul·goal·episodes)·독자 공개 회차는 semanticMetadata 최상위 키다."""
    kind, entity_type = KINDS[card["cardType"]]
    cid, body = card_id(card["key"], scope), resolve_card_links(card["body"], scope, card_keys)
    item = _item(id=cid, kind=kind, entityType=entity_type, title=card["title"], text=body, category=card["areaCode"],
                 timeText=card.get("timeText", ""))
    meta = {"studio": {"userCategory": card["classification"], "tags": card["tags"], "aliases": card["aliases"], "item": item}}
    for key in ("revealFromEpisode", "characterDocs"):
        if key in card:
            meta[key] = card[key]
    return {"id": cid, "title": card["title"], "body": body, "cardType": card["cardType"], "areaCode": card["areaCode"],
            "classification": card["classification"], "aliases": card["aliases"], "tags": card["tags"],
            "semanticMetadata": meta, "visibility": card["visibility"], "lifecycle": "active"}


def relation_payload(rel, scope=""):
    """world.json 관계 기록(한 회차의 값) → RelationshipPayload."""
    category, direction = PREDICATES[rel["predicate"]]
    rid, polarity = relation_id(rel["key"], scope), rel.get("polarity", "asserted")
    source, target = card_id(rel["source"], scope), card_id(rel["target"], scope)
    item = _item(id=rid, kind="relation", title=rel["label"], text=rel["body"], category="basic", subjectId=source,
                 targetId=target, predicate=rel["predicate"], polarity=polarity)
    return {"id": rid, "sourceCardId": source, "targetCardId": target, "category": category, "body": rel["body"],
            "label": rel["label"], "direction": direction, "polarity": polarity, "lifecycle": "active",
            "semanticMetadata": {"studio": {"userCategory": "", "tags": [], "item": item}}}


def relations_at(world, episode):
    """episode 시점의 관계 전체: 관계(key)마다 episode 이하에서 가장 최근 값(DEC-51)."""
    latest = {}
    for rel in world["relationships"]:
        if rel["from"] <= episode and rel["from"] >= latest.get(rel["key"], rel)["from"]:
            latest[rel["key"]] = rel
    scope = scope_of(world)
    return [relation_payload(rel, scope) for rel in latest.values()]


def episodes(world):
    """초안을 저장할 회차(오름차순): 관계가 시작·바뀌는 회차와 1화."""
    return sorted({1, *(rel["from"] for rel in world["relationships"])})


def _ok(response, what):
    status, data = response
    if not 200 <= status < 300:
        detail = data.get("detail") if isinstance(data, dict) and isinstance(data.get("detail"), str) else ""
        raise SeedError(f"{what} 실패(HTTP {status}){': ' + detail[:300] if detail else ''}")
    return data


def _differs(wanted, found, fields):
    return found is None or any(wanted[field] != found.get(field) for field in fields)


def _check_existing(draft, world, cards, relations, episode):
    if (draft["name"], draft["description"]) != (world["world"]["name"], world["world"]["description"]):
        raise SeedError("기존 세계관 이름이나 설명이 달라 덮어쓰지 않아요.")
    have_cards = {c["id"]: c for c in draft["cards"]}
    have_relations = {r["id"]: r for r in draft["relationships"]}
    for card in cards:
        found = have_cards.get(card["id"])
        if (found is not None and _differs(card, found, CARD_FIELDS)) or (found is None and draft.get("currentRevisionId")):
            raise SeedError("기존 세계관 카드가 달라 덮어쓰지 않아요.")
    for relation in relations:
        found = have_relations.get(relation["id"])
        if found is None and draft.get("currentRevisionId"):
            raise SeedError(f"{episode}화의 기존 관계가 달라 덮어쓰지 않아요.")
        if found is not None and _differs(relation, found, RELATION_FIELDS):
            start = draft.get("relationshipEpisodes", {}).get(relation["id"])
            previous = next((r for r in relations_at(world, start) if r["id"] == relation["id"]), None) if isinstance(start, int) else None
            if draft.get("currentRevisionId") or not isinstance(start, int) or start >= episode or previous is None or _differs(previous, found, RELATION_FIELDS):
                raise SeedError(f"{episode}화의 기존 관계가 달라 덮어쓰지 않아요.")


def _publish_episodes(call, work, base, log, fresh):
    """같은 발행 원고는 건너뛰고 기존 원고와 다르면 덮어쓰지 않는다."""
    have = {e["number"]: e for e in _ok(call("GET", f"/api/v1/works/{work}/episodes"), "회차 목록")}
    planned = []
    for path in sorted((base / "episodes").glob("*.md")):
        number = int(path.stem)
        title, _, body = path.read_text(encoding="utf-8").partition("\n")
        title, body = title.strip(), body.strip()
        planned.append((number, title, body))
        episode = have.get(number)
        if episode:
            published = next((v for v in episode["versions"] if v["id"] == episode["publishedVersionId"]), None)
            if published and (published["title"], published["body"]) != (title, body):
                raise SeedError(f"{number}화의 기존 발행 원고가 달라 덮어쓰지 않아요.")
            if not published and (not fresh or episode["draft"]["revision"] != 0 or episode["draft"]["body"]):
                raise SeedError(f"{number}화에 기존 미발행 원고가 있어 덮어쓰지 않아요. 소유자가 원고와 발행 여부를 직접 확인해 주세요.")
    for number, title, body in planned:
        episode = have.get(number) or _ok(call("POST", f"/api/v1/works/{work}/episodes", {"title": title}), f"{number}화 만들기")
        if episode.get("number") != number:
            raise SeedError(f"{number}화 생성 중 회차 목록이 바뀌었어요. 소유자가 회차를 확인해 주세요.")
        published = next((v for v in episode["versions"] if v["id"] == episode["publishedVersionId"]), None)
        if published and (published["title"], published["body"]) == (title, body):
            continue
        saved = _ok(call("POST", f"/api/v1/works/{work}/episodes/{number}/versions",
                         {"title": title, "body": body, "revision": episode["draft"]["revision"]}), f"{number}화 저장")
        _ok(call("POST", f"/api/v1/works/{work}/episodes/{number}/publish",
                 {"revision": saved["draft"]["revision"], "rightsConfirmed": True, "versionId": saved["versions"][-1]["id"]}), f"{number}화 발행")
        log(f"{number}화 발행")


def _check_link(row, wid):
    """작품에 이미 다른 세계관이 연결돼 있으면 덮어쓰지 않고 멈춘다."""
    linked = row.get("worldStudioId")
    if linked and linked != wid:
        raise SeedError(f"작품에 이미 다른 세계관({linked})이 연결돼 있어 덮어쓰지 않아요. "
                        "그 연결을 직접 해제하거나 그 세계관을 그대로 쓰세요.")


def _ensure_work(call, spec, base, log, wid):
    """제목으로 내 작품을 찾고 없으면 만든다(Fork는 원작의 기준 회차에서 갈라진다). 연결을 확인한 뒤 원고를 발행하고 작품 id를 돌려준다."""
    works = _ok(call("GET", "/api/v1/works"), "작품 목록")
    fork = spec.get("fork")
    if fork:
        source_title = json.loads((base / fork["sourceDir"] / "world.json").read_text(encoding="utf-8"))["work"]["title"]
        source = next((w for w in works if w["title"] == source_title and not w.get("source")), None)
        if source is None:
            raise SeedError(f"원작 「{source_title}」이(가) 아직 없어요. 먼저 {fork['sourceDir']}의 원작 데이터셋을 적재하세요.")
        mine = next((w for w in works if (w.get("source") or {}).get("workId") == source["id"] and w["title"] == spec["title"]
                     and w["source"].get("episode") == fork["episode"]), None)
        fresh = mine is None
        if fresh:
            mine = _ok(call("POST", f"/api/v1/works/{source['id']}/forks", {"episode": fork["episode"], "title": spec["title"],
                       "summary": spec.get("summary", ""), "direction": fork.get("direction", "")}), "Fork 생성")
    else:
        mine = next((w for w in works if w["title"] == spec["title"] and not w.get("source")), None)
        fresh = mine is None
        if fresh:
            mine = _ok(call("POST", "/api/v1/works", {"title": spec["title"], "summary": spec.get("summary", ""), "creationType": spec["creationType"],
                       "genres": spec["genres"], "hashtags": spec.get("hashtags", []), "rightsConfirmed": True}), "작품 생성")
    _check_link(mine, wid)  # 어긋나면 실패해도 공개 원고가 바뀌지 않게 발행보다 먼저 본다
    if not fresh and spec.get("allowFork") and not (mine["allowFork"] and mine["allowForkPublication"]):
        raise SeedError("기존 작품의 분기 허용 설정을 바꾸지 않아요. 소유자가 작품과 세계관 연결을 직접 확인해 주세요.")
    _publish_episodes(call, mine["id"], base, log, fresh)
    return mine["id"], fresh


def _allow_fork(call, work, log):
    """Fork를 만들려면 원작이 분기를 허용해야 한다. 분기를 허용한 원작은 세계관이 연결돼 있어야 하므로(2026-11-27) 연결 뒤에 부른다."""
    row = _ok(call("GET", f"/api/v1/works/{work}"), "작품 조회")
    if not (row["allowFork"] and row["allowForkPublication"]):
        _ok(call("PUT", f"/api/v1/works/{work}/policy",
                 {"revision": row["revision"], "allowFork": True, "allowForkPublication": True}), "분기 허용")
        log("분기를 허용했어요")


def _confirm(call, wid, cards, expected_revision, log):
    """모든 회차를 저장한 초안을 확정 버전으로 남긴다. 독자 설정 위키(`revealFromEpisode` 기준)와 공개 세계관은 확정 버전의 카드만 읽으므로(DEC-46) 이 단계가 없으면 연결해도 위키가 빈다.
    현재 확정 버전이 시연 카드와 같은 값이면 건너뛰고, 다르거나 검증한 초안이 바뀌었으면 멈춘다. 검사로 거절되면 `_ok`가 서버의 이유를 담아 멈춘다."""
    draft = _ok(call("GET", f"/api/v1/world-studios/{wid}"), "초안 조회")
    if draft["draftRevision"] != expected_revision:
        raise SeedError("검증한 뒤 세계관 초안이 변경돼 확정을 중단해요.")
    if draft.get("currentRevisionId"):
        current = _ok(call("GET", f"/api/v1/world-studios/{wid}/revisions/{draft['currentRevisionId']}"), "확정 버전 조회")
        sealed = {c["card"]["id"]: c["card"] for c in current["cards"]}
        if not any(_differs(card, sealed.get(card["id"]), CARD_FIELDS) for card in cards):
            log("확정 버전: 이미 같은 카드로 남아 있어요")
            return
        raise SeedError("기존 확정 버전의 카드가 달라 덮어쓰지 않아요.")
    revision = draft["draftRevision"]  # 같은 초안 revision이면 같은 key라, 결과를 못 받고 다시 보내도 서버가 같은 요청으로 알아본다.
    _ok(call("POST", f"/api/v1/world-studios/{wid}/revisions", {"expectedDraftRevision": revision, "key": f"simulation-demo-confirm-{revision}"}), "확정 버전 남기기")
    log("확정 버전을 남겼어요")


def _ensure_world_genre(call, wid, genre, log):
    """현재 공개 범위는 그대로 두고, 공개 세계관 목록용 장르만 한 번 설정한다."""
    draft = _ok(call("GET", f"/api/v1/world-studios/{wid}"), "세계관 공개 설정 조회")
    if draft.get("genre") == genre:
        return
    if draft.get("genre") is not None:
        raise SeedError("기존 세계관의 장르가 달라 덮어쓰지 않아요.")
    _ok(call("PUT", f"/api/v1/world-studios/{wid}/publication",
             {"visibility": draft["visibility"], "genre": genre, "onlyIfUnset": True}), "세계관 장르 설정")
    log(f"세계관 장르: {genre}")


def plan_payload(scene, parent, scope):
    """plans.json 장면 → `POST /story-plans` 본문(새 계획이라 revision 0). 인물·장소는 카드 key를 id로 바꿔 SEND_PLAN_REFS일 때만 보낸다."""
    ids = lambda keys: [card_id(key, scope) for key in keys] if SEND_PLAN_REFS else []  # noqa: E731
    return {"kind": "scene", "parentId": parent, "title": scene["title"], "content": scene["content"], "episodeNumber": scene["episode"],
            "characterIds": ids(scene["characters"]), "placeIds": ids(scene.get("places", [])), "revision": 0}


def _seed_plans(call, work, plans, scope, log):
    """plans.json의 플롯 1개와 장면 계획을 만든다. 같은 제목이 이미 있으면 건너뛰고, 장면은 파일 순서대로 만든다(서버 목록 순서가 비트 순서다).
    장면은 있는 회차에 붙는다. 마지막 회차 바로 다음 번호는 없으면 빈 초안을 만든다(앱이 발행 뒤 만드는 것과 같다). 그보다 먼 회차는 서버가 422로 거절한다."""
    path = f"/api/v1/works/{work}"
    have = {e["number"] for e in _ok(call("GET", path + "/episodes"), "회차 목록")}
    existing = _ok(call("GET", path + "/story-plans"), "장면 계획 목록")
    plot = next((p for p in existing if p["kind"] == "plot" and p["title"] == plans["plot"]["title"]), None)
    if plot is None:
        plot = _ok(call("POST", path + "/story-plans", {"kind": "plot", **plans["plot"], "revision": 0}), "플롯 만들기")
        log(f"플롯 「{plot['title']}」을 만들었어요")
    done = {p["title"] for p in existing if p["kind"] == "scene" and p["parentId"] == plot["id"]}
    made = 0
    for scene in plans["scenes"]:
        if scene["title"] in done:
            continue
        if scene["episode"] == max(have, default=0) + 1:
            _ok(call("POST", path + "/episodes", {"title": "새 회차"}), f"{scene['episode']}화 만들기")
            have.add(scene["episode"])
        _ok(call("POST", path + "/story-plans", plan_payload(scene, plot["id"], scope)), f"장면 계획 「{scene['title']}」")
        made += 1
    log(f"장면 계획: 새로 {made}개(전체 {len(plans['scenes'])}개)")


def seed(call, world, owner=None, log=lambda *_: None, base=HERE):
    """call(method, path, body) → (status, json)로 적재하고 회차별 관계 수 {회차: 수}를 돌려준다. base는 world.json이 있는 디렉터리다."""
    wid, spec = world["world"]["id"], world["work"]
    name, description, genre = world["world"]["name"], world["world"]["description"], world["world"]["genre"]
    if "id" in spec:  # 이미 있는 샘플 작품에 연결한다
        work = spec["id"]
        fresh = False
        row = _ok(call("GET", f"/api/v1/works/{work}"), "작품 조회")
        if owner and row.get("ownerId") != owner:
            raise SeedError(f"이 계정은 {spec['slug']} 작품의 소유자가 아니에요. 개발 작가({EMAIL})로 실행하세요.")
    else:
        work, fresh = _ensure_work(call, spec, base, log, wid)
        row = _ok(call("GET", f"/api/v1/works/{work}"), "작품 조회")
    _check_link(row, wid)
    linked = row.get("worldStudioId")
    existing = call("GET", f"/api/v1/world-studios/{wid}")
    if existing[0] == 404:
        _ok(call("POST", "/api/v1/world-studios", {"id": wid, "name": name, "description": description}), "세계관 생성")
    else:
        _ok(existing, "세계관 조회")
    scope = scope_of(world)
    card_keys = {card["key"] for card in world["cards"]}
    cards = [card_payload(card, scope, card_keys) for card in world["cards"]]
    # 모든 회차를 먼저 확인해 뒤 회차의 기존 편집을 발견하기 전에 앞 회차를 바꾸지 않는다.
    for episode in episodes(world):
        draft = _ok(call("GET", f"/api/v1/world-studios/{wid}?episode={episode}"), f"{episode}화 시점 조회")
        _check_existing(draft, world, cards, relations_at(world, episode), episode)
    _ensure_world_genre(call, wid, genre, log)
    for episode in episodes(world):
        draft = _ok(call("GET", f"/api/v1/world-studios/{wid}?episode={episode}"), f"{episode}화 시점 조회")
        _check_existing(draft, world, cards, relations_at(world, episode), episode)
        checked_revision = draft["draftRevision"]
        have_cards = {c["id"]: c for c in draft["cards"]}
        have_relations = {r["id"]: r for r in draft["relationships"]}
        new_cards = [c for c in cards if _differs(c, have_cards.get(c["id"]), CARD_FIELDS)]
        new_relations = [r for r in relations_at(world, episode) if _differs(r, have_relations.get(r["id"]), RELATION_FIELDS)]
        if not new_cards and not new_relations:
            log(f"{episode}화: 이미 적재돼 있어요")
            continue
        body = {"expectedDraftRevision": draft["draftRevision"], "name": name, "description": description,
                "cards": new_cards, "relationships": new_relations, "replace": False, "episode": episode}
        # 결과를 못 받았을 때 같은 입력으로 다시 보내면 서버가 같은 요청으로 알아보도록, 키는 입력에서 정한다.
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        saved = _ok(call("PUT", f"/api/v1/world-studios/{wid}/draft", {**body, "key": f"simulation-demo-{episode}-{digest}"}), f"{episode}화 저장")
        checked_revision = saved["draftRevision"]
        log(f"{episode}화: 카드 {len(new_cards)}개·관계 {len(new_relations)}개 저장")
    _confirm(call, wid, cards, checked_revision, log)
    if linked != wid:
        _ok(call("PUT", f"/api/v1/works/{work}/world-studio", {"worldId": wid, "onlyIfUnlinked": True}), "작품 연결")
        log("작품에 연결했어요")
    if spec.get("allowFork") and fresh:
        _allow_fork(call, work, log)
    if (base / "plans.json").exists():
        _seed_plans(call, work, json.loads((base / "plans.json").read_text(encoding="utf-8")), scope, log)
    counts = {ep: len(_ok(call("GET", f"/api/v1/world-studios/{wid}?episode={ep}"), f"{ep}화 시점 확인")["relationships"])
              for ep in range(1, max(episodes(world)) + 1)}
    log("회차별 관계 수: " + " · ".join(f"{ep}화 {n}" for ep, n in counts.items()))
    if len(counts) > 1 and len(set(counts.values())) == 1:
        raise SeedError("회차별 관계 수가 모두 같아요. 회차별 관계가 저장되지 않은 것 같아요(DEC-51).")
    return counts


class Client:
    """공개 진입점(nginx) HTTP 호출: 쿠키 보관, 변경 요청마다 CSRF 토큰, 로그인 뒤 Bearer."""

    def __init__(self, base_url):
        self.base, self.token = base_url.rstrip("/"), None
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def _open(self, request):
        try:
            with self.opener.open(request, timeout=30) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw = error.code, error.read()
        except urllib.error.URLError as error:
            raise SeedError(f"서버에 연결하지 못했어요: {error.reason}") from None
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, None

    def call(self, method, path, body=None):
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if method != "GET":
            csrf = _ok(self._open(urllib.request.Request(self.base + "/api/v1/auth/csrf", headers={"Accept": "application/json"})), "CSRF 토큰")
            headers["X-CSRF-TOKEN"] = csrf["csrfToken"]
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body, ensure_ascii=False).encode("utf-8"), "application/json"
        return self._open(urllib.request.Request(self.base + path, data, headers, method=method))

    def login(self, email, password):
        status, data = self.call("POST", "/api/v1/auth/login", {"email": email, "password": password})
        if status != 200:
            raise SeedError(f"로그인하지 못했어요(HTTP {status}). 이메일·비밀번호를 확인하세요.")
        self.token = data["accessToken"]
        return data["user"]["id"]


def main(argv=None):
    parser = argparse.ArgumentParser(description="시연 세계관을 로컬 스택에 적재하고 작품에 연결한다(새 작품·Fork는 원고도 발행한다).")
    parser.add_argument("directory", nargs="?", default=".", help="데이터셋 디렉터리(기본: 이 디렉터리의 별빛 서약의 탑)")
    parser.add_argument("--base-url", default="http://localhost", help="공개 진입점 주소(기본 http://localhost)")
    parser.add_argument("--password", default=os.environ.get("STORYFORK_SEED_PASSWORD"),
                        help="비밀번호(생략하면 환경변수 STORYFORK_SEED_PASSWORD)")
    args = parser.parse_args(argv)
    if not args.password:
        sys.exit("비밀번호가 필요해요: 환경변수 STORYFORK_SEED_PASSWORD 또는 --password")
    base = (HERE / args.directory).resolve()
    world = json.loads((base / "world.json").read_text(encoding="utf-8"))
    client = Client(args.base_url)
    try:
        member = client.login(EMAIL, args.password)
        seed(client.call, world, owner=member, log=print, base=base)
    except SeedError as error:
        sys.exit(f"실패: {error}")


if __name__ == "__main__":
    main()

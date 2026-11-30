"""11개 샘플 작품의 WorldStudio 세계관 입력(sample-worlds.json)을 실제 CSV·시연 세계관과 대조하는 순수 단위 테스트다.

DB·네트워크·서버를 쓰지 않는다. CSV는 sample_worlds.py와 별개로 직접 읽어(옛 독자 화면 규칙도 여기서 다시 구현) 변환의 전후를 맞춰 본다.
실행(저장소 루트에서): python3 -I -m unittest discover -s infrastructure/sample-data -p 'test_sample_worlds.py' -v
"""
import collections
import csv
import importlib.util
import json
import re
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONTENT = HERE / "content"
NULL = "\\N"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sample_worlds = load("sample_worlds", HERE / "sample_worlds.py")
demo_seed = load("simulation_demo_seed", HERE / "simulation-demo" / "seed.py")


def table(name):
    with open(CONTENT / (name + ".csv"), encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value):
    return None if value == NULL else int(value)


WORKS = {row["id"]: row for row in table("work")}
SLUG = {row["slug"]: row["id"] for row in WORKS.values()}
SEQUENCE = {row["id"]: int(row["sequence"]) for row in table("episode")}
EPISODES = collections.Counter(row["work_id"] for row in table("episode"))
FORK_WORK_IDS = {row["work_id"] for row in table("fork")}
VERSIONS = {row["setting_document_id"]: row for row in table("setting_version")}
RANGES = collections.defaultdict(list)
for _row in table("setting_visibility_range"):
    RANGES[_row["visibility_history_id"]].append(_row)
DETAIL = {row["setting_version_id"]: row for row in table("setting_reading_detail")}
BY_VERSION = collections.defaultdict(lambda: collections.defaultdict(list))
for _name in ("setting_reading_property", "setting_reading_participant", "setting_reading_link", "setting_version_tag"):
    for _row in sorted(table(_name), key=lambda r: int(r["position"])):
        BY_VERSION[_name][_row["setting_version_id"]].append(_row)
TAGS = {row["id"]: row["name"] for row in table("setting_tag")}
ARTIFACT = json.loads(sample_worlds.OUTPUT.read_text(encoding="utf-8"))
WORLD_OF = {world["workId"]: world for world in ARTIFACT}


def fork_allowed_original_slugs():
    latest = {}
    for row in table("fork_policy_history"):
        if row["work_id"] not in latest or int(row["revision_no"]) > int(latest[row["work_id"]]["revision_no"]):
            latest[row["work_id"]] = row
    return [w["slug"] for w in WORKS.values()
            if w["id"] not in FORK_WORK_IDS and latest.get(w["id"], {}).get("allow_creation") == "true"]


def legacy_docs(work_id):
    """옛 설정집 문서(설정 하나)와 독자 wiki 상세. 문서마다 공개 구간 하나라는 샘플의 형태를 그대로 확인한다."""
    world = max((r for r in table("work_world_history") if r["work_id"] == work_id), key=lambda r: int(r["revision_no"]))["world_id"]
    docs = []
    for document in table("setting_document"):
        if document["world_id"] != world:
            continue
        version = VERSIONS[document["id"]]
        (span,) = RANGES[version["visibility_history_id"]]
        assert span["visibility"] == "public" and span["end_episode_id"] == NULL
        key = version["id"]
        docs.append(dict(
            id=document["id"], logical=document["logical_id"], name=version["name"], content=version["content"], evidence=version["evidence"],
            category=version["category_id"], start=SEQUENCE[span["start_episode_id"]],
            props=[dict(name=p["name"], value=p["value"], epoch=int(p["episode"]), public=number(p["public_from_episode"]))
                   for p in BY_VERSION["setting_reading_property"][key]],
            participants=[p["name"] for p in BY_VERSION["setting_reading_participant"][key]], event=number(DETAIL[key]["event_episode"]),
            links=[(l["target_logical_id"], l["kind"]) for l in BY_VERSION["setting_reading_link"][key]],
            tags=[TAGS[t["setting_tag_id"]] for t in BY_VERSION["setting_version_tag"][key]]))
    return docs


def reader_props(doc, epoch):
    """옛 독자 화면(ReadingWorldMapping.toReadingResponse)이 epoch에 보이는 속성: 공개 회차가 있고 epoch 이하인 것 가운데 이름마다 가장 최근 값."""
    visible = [p for p in doc["props"] if p["epoch"] <= epoch and p["public"] is not None and p["public"] <= epoch]
    latest = {}
    for p in sorted(visible, key=lambda p: p["epoch"]):
        latest[p["name"]] = p
    return [(p["name"], p["value"]) for p in latest.values()]


def card_lines(card, doc):
    """카드 본문에서 내용 뒤에 덧붙인 줄들이다(내용, 빈 줄, 줄들. 내용이 비면 줄들만)."""
    assert card["body"].startswith(doc["content"]), doc["name"]
    rest = card["body"][len(doc["content"]):].strip("\n")
    return rest.split("\n") if rest else []


def derived_worlds():
    return [WORLD_OF[SLUG[slug]] for slug in ("guunmong", "postman")]


class SampleWorldTargetsTest(unittest.TestCase):
    def test_all_sample_works_have_a_world_without_changing_the_original_csv(self):
        self.assertEqual(set(WORKS), set(WORLD_OF))
        self.assertEqual(120, len(table("setting_document")))

    def test_resource_is_exactly_what_the_renderer_makes_from_the_committed_sources(self):
        self.assertEqual(sample_worlds.render(), sample_worlds.OUTPUT.read_text(encoding="utf-8"))

    def test_the_three_fork_allowed_originals_are_included_without_changing_the_policy(self):
        self.assertEqual(["guunmong", "starlight", "postman"], fork_allowed_original_slugs())
        self.assertTrue({SLUG[slug] for slug in fork_allowed_original_slugs()} <= set(WORLD_OF))

    def test_owner_is_the_work_owner_and_ids_are_new_unique_and_distinct_from_the_legacy_world(self):
        legacy_worlds = {row["id"] for row in table("world")}
        for world in ARTIFACT:
            self.assertEqual(WORKS[world["workId"]]["owner_id"], world["ownerId"])
            self.assertNotIn(world["worldId"], legacy_worlds | set(WORKS))  # 옛 설정집(world)·작품 id와 섞이지 않는다
        cards = [card["id"] for world in ARTIFACT for step in world["steps"] for card in step["cards"]]
        self.assertEqual(len(cards), len(set(cards)))
        # 관계는 회차마다 값이 바뀌면 같은 id의 기록이 더해지므로(DEC-51) 한 세계관 안에서는 겹쳐도 되고 세계관끼리만 겹치지 않으면 된다.
        relations = [{r["id"] for step in world["steps"] for r in step["relationships"]} for world in ARTIFACT]
        self.assertEqual(sum(map(len, relations)), len(set().union(*relations)))
        self.assertEqual(len({world["worldId"] for world in ARTIFACT}), len(ARTIFACT))

    def test_ids_do_not_collide_with_the_other_simulation_demo_worlds(self):
        simulation = HERE / "simulation-demo"
        taken = set()
        for path in sorted(simulation.glob("*/world.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            scope = demo_seed.scope_of(data)
            taken |= {demo_seed.card_id(card["key"], scope) for card in data["cards"]}
            taken |= {demo_seed.relation_id(rel["key"], scope) for rel in data["relationships"]}
            taken.add(data["world"]["id"])
        for world in (world for world in ARTIFACT if world["slug"] != "starlight"):
            ids = {world["worldId"]} | {c["id"] for s in world["steps"] for c in s["cards"]} | {r["id"] for s in world["steps"] for r in s["relationships"]}
            self.assertTrue(ids.isdisjoint(taken), world["name"])

    def test_ids_do_not_collide_with_genre_template_worlds_cards_or_relations(self):
        resources = ROOT / "backend/content-service/src/main/resources"
        template_ids = set()
        for name in ("genre-templates-v1.json", "genre-templates-v2.json", "genre-templates.json"):
            for template in json.loads((resources / name).read_text(encoding="utf-8")):
                template_ids.add(template["worldId"])
                template_ids.update(card["id"] for card in template["cards"])
        expanded = resources / "sample-worlds-expanded"
        for template in json.loads((expanded / "manifest.json").read_text(encoding="utf-8"))["worlds"]:
            template_ids.add(template["worldId"])
            for name in template["chunks"]:
                chunk = json.loads((expanded / name).read_text(encoding="utf-8"))
                template_ids.update(item["id"] for kind in ("cards", "relationships") for item in chunk[kind])
        for world in ARTIFACT:
            ids = {world["worldId"]} | {c["id"] for s in world["steps"] for c in s["cards"]} | {r["id"] for s in world["steps"] for r in s["relationships"]}
            self.assertTrue(ids.isdisjoint(template_ids), world["slug"])

    def test_every_target_stays_forkable_and_the_existing_forks_and_legacy_links_are_untouched(self):
        policy = {}
        for row in table("fork_policy_history"):
            if row["work_id"] not in policy or int(row["revision_no"]) > int(policy[row["work_id"]]["revision_no"]):
                policy[row["work_id"]] = row
        version_episode = {row["id"]: row["episode_id"] for row in table("episode_version")}
        latest_event = {}
        for event in (row for row in table("publication_event") if row["outcome"] == "applied"):
            episode = version_episode[event["episode_version_id"]]
            if episode not in latest_event or (event["occurred_at"], event["id"]) > (latest_event[episode]["occurred_at"], latest_event[episode]["id"]):
                latest_event[episode] = event
        published_episodes = {episode for episode, event in latest_event.items() if event["action"] in {"publish", "republish", "replace"}}
        for world in (WORLD_OF[SLUG[slug]] for slug in fork_allowed_original_slugs()):
            row = policy[world["workId"]]
            self.assertEqual("true", row["allow_creation"])
            self.assertIn(row["episode_scope"], {"all", "from"})
            first = SEQUENCE[row["start_episode_id"]] if row["episode_scope"] == "from" else 1
            self.assertTrue(any(e["id"] in published_episodes and e["work_id"] == world["workId"] and int(e["sequence"]) >= first
                                for e in table("episode")), "허용 회차가 발행된 회차 안에 하나도 없다")
        self.assertEqual(7, len(table("fork")))
        self.assertTrue(all(row["reference_status"] == "independent" for row in table("fork_world_reference")))
        self.assertEqual(11, len(table("work_world_history")))  # 옛 설정집 연결(작품 읽기가 이 연결을 요구한다)은 그대로
        self.assertNotIn("world_studio_id", (ROOT / "backend/content-service/src/main/resources/db/migration/sample/V16__sample_content.sql").read_text(encoding="utf-8"))

    def test_worlds_are_created_private_without_publication_or_genre_fields(self):
        self.assertEqual({"slug", "workId", "ownerId", "worldId", "name", "description", "steps"}, {key for world in ARTIFACT for key in world})
        for world in ARTIFACT:
            for step in world["steps"]:
                self.assertEqual({"episode", "cards", "relationships", "relationshipEpisodes"}, set(step))

    def test_requests_fit_the_server_limits(self):
        areas = {"basic", "space", "history", "society", "culture", "special", "conflict"}
        kinds = {"character", "location", "organization", "ability", "object", "rule", "event", "other"}
        for world in ARTIFACT:
            self.assertTrue(world["name"].strip() and len(world["name"]) <= 100 and len(world["description"]) <= 20000)
            for step in world["steps"]:
                self.assertLessEqual(len(step["cards"]), 1000)
                self.assertLessEqual(len(json.dumps(step, ensure_ascii=False).encode("utf-8")), 1_900_000)
                for card in step["cards"]:
                    self.assertTrue(card["title"].strip() and len(card["title"]) <= 200)
                    self.assertTrue(card["body"].strip() and len(card["body"]) <= 3000, card["title"])
                    self.assertLessEqual(len(card["classification"]), 50)
                    self.assertTrue(card["areaCode"] in areas and card["cardType"] in kinds and card["lifecycle"] == "active")
                    self.assertTrue(len(card["tags"]) <= 100 and all(len(t) <= 200 for t in card["tags"] + card["aliases"]))


class StarlightWorldTest(unittest.TestCase):
    """별빛 서약의 탑은 이미 있는 시연 세계관을 그대로 쓴다: 같은 세계관 id라 seed.py와 서로 막지 않는다."""

    def setUp(self):
        self.world = WORLD_OF[SLUG["starlight"]]
        self.source = json.loads((HERE / "simulation-demo" / "world.json").read_text(encoding="utf-8"))

    def test_same_world_as_the_seed_script_and_the_sample_owner(self):
        self.assertEqual((self.source["world"]["id"], self.source["world"]["name"], self.source["world"]["description"]),
                         (self.world["worldId"], self.world["name"], self.world["description"]))
        self.assertEqual("b832d965-0352-4eb1-b896-7a307ba09a68", self.world["ownerId"])  # 로그인 가능한 개발 작가

    def test_all_cards_come_first_and_every_relationship_record_is_kept_in_its_episode(self):
        steps = self.world["steps"][:4]
        self.assertEqual(15, len(steps[0]["cards"]))
        self.assertTrue(all(not step["cards"] for step in steps[1:]))
        self.assertEqual([1, 2, 3, 5], [step["episode"] for step in steps])
        self.assertTrue(all(step["relationshipEpisodes"] == {} for step in steps))
        # 기록 35개: 1화 16개를 만들고, 뒤 회차는 새로 생기거나 값이 바뀐 것만 보낸다.
        self.assertEqual(35, len(self.source["relationships"]))
        self.assertEqual(35, sum(len(step["relationships"]) for step in steps))

    def test_replaying_the_steps_gives_the_seed_scripts_relationships_at_every_episode(self):
        state = {}
        for step in self.world["steps"][:4]:
            state.update({r["id"]: r for r in step["relationships"]})
            expected = {r["id"]: r for r in demo_seed.relations_at(self.source, step["episode"])}
            self.assertEqual(expected, state, step["episode"])
        scope = demo_seed.scope_of(self.source)
        keys = {c["key"] for c in self.source["cards"]}
        self.assertEqual([demo_seed.card_payload(c, scope, keys) for c in self.source["cards"]], self.world["steps"][0]["cards"])


class LegacyPropertyPreservationTest(unittest.TestCase):
    """실제 원본의 모든 속성을 작가 전용 또는 해당 회차부터 공개하는 카드에 보존한다."""

    def test_every_legacy_document_and_property_survives_at_its_disclosure_episode(self):
        totals = collections.Counter()
        for slug in ("guunmong", "starlight", "postman"):
            world = WORLD_OF[SLUG[slug]]
            cards = {card["id"]: card for step in world["steps"] for card in step["cards"]}
            docs = legacy_docs(world["workId"])
            for doc in docs:
                main_id = str(uuid.uuid5(sample_worlds.NAMESPACE, "card:" + doc["id"]))
                main = cards[main_id]
                self.assertTrue(main["title"].endswith(doc["name"]))
                self.assertTrue(main["body"].startswith(doc["content"]))
                self.assertEqual(doc["start"], main["semanticMetadata"]["revealFromEpisode"])
                for prop in doc["props"]:
                    if prop["public"] is None:
                        card_id = str(uuid.uuid5(sample_worlds.NAMESPACE, "private:" + doc["id"]))
                        card = cards[card_id]
                        self.assertEqual("private", card["visibility"])
                        self.assertNotIn("revealFromEpisode", card["semanticMetadata"])
                        totals["private"] += 1
                    else:
                        reveal = max(doc["start"], prop["epoch"], prop["public"])
                        card_id = main_id if reveal == doc["start"] else str(uuid.uuid5(
                            sample_worlds.NAMESPACE, f"public:{doc['id']}:{reveal}"))
                        card = cards[card_id]
                        self.assertEqual("public", card["visibility"])
                        self.assertEqual(reveal, card["semanticMetadata"]["revealFromEpisode"])
                        totals["public"] += 1
                    self.assertIn(f"{prop['name']}: {prop['value']}", card["body"], (slug, doc["name"]))
        self.assertEqual({"public": 37, "private": 46}, totals)

    def test_changed_values_are_labelled_as_episode_history(self):
        docs = legacy_docs(SLUG["guunmong"])
        doc = next(doc for doc in docs if doc["name"] == "성진")
        cards = {card["id"]: card for step in WORLD_OF[SLUG["guunmong"]]["steps"] for card in step["cards"]}
        for epoch, reveal in ((1, 1), (2, 3), (3, 4)):
            card_id = str(uuid.uuid5(sample_worlds.NAMESPACE, "card:" + doc["id"])) if reveal == 1 else str(uuid.uuid5(
                sample_worlds.NAMESPACE, f"public:{doc['id']}:{reveal}"))
            self.assertIn(f"{epoch}화 기준", cards[card_id]["body"])


class LegacyWorldTest(unittest.TestCase):
    """구운몽·회색 도시의 우편배달부는 시연 세계관이 없어 옛 설정집을 카드로 옮긴다(옛 설정 필드 매핑, 카드 공개 회차에서 독자가 보던 것만)."""

    def test_one_card_per_legacy_document_in_document_order_with_its_first_visible_episode(self):
        for world in derived_worlds():
            docs = legacy_docs(world["workId"])
            cards = world["steps"][0]["cards"][:len(docs)]
            self.assertEqual(1, len(world["steps"]))
            self.assertEqual([d["name"] for d in docs], [c["title"] for c in cards])
            self.assertEqual([uuid.uuid5(sample_worlds.NAMESPACE, "card:" + d["id"]) for d in docs], [uuid.UUID(c["id"]) for c in cards])
            self.assertEqual([d["start"] for d in docs], [c["semanticMetadata"]["revealFromEpisode"] for c in cards])
            self.assertEqual([{"revealFromEpisode": d["start"]} for d in docs], [c["semanticMetadata"] for c in cards])
            self.assertTrue(all(c["visibility"] == "public" and c["areaCode"] == "basic" for c in cards))
        self.assertEqual((17, 8), tuple(len(legacy_docs(w["workId"])) for w in derived_worlds()))

    def test_title_type_classification_tags_and_content_survive(self):
        types = {"char": "character", "place": "location", "event": "event", "org": "organization", "item": "object", "world": "rule"}
        for world in derived_worlds():
            for doc, card in zip(legacy_docs(world["workId"]), world["steps"][0]["cards"]):
                wiki_category = DETAIL[VERSIONS[doc["id"]]["id"]]["wiki_category"]
                self.assertEqual((types[wiki_category], doc["category"], doc["tags"], []),
                                 (card["cardType"], card["classification"], card["tags"], card["aliases"]), doc["name"])
                self.assertTrue(card["body"].startswith(doc["content"]), doc["name"])
                self.assertNotIn(doc["evidence"], card["body"])  # 근거는 옛 독자 API에 없었다

    def test_a_card_only_says_what_the_old_reader_view_showed_on_its_reveal_episode_and_every_such_fact_is_kept(self):
        for world in derived_worlds():
            for doc, card in zip(legacy_docs(world["workId"]), world["steps"][0]["cards"]):
                reveal = doc["start"]
                shown = {f"{name}: {value}" for name, value in reader_props(doc, reveal)}
                detail = DETAIL[VERSIONS[doc["id"]]["id"]]
                allowed = shown | ({"사건 구분: " + detail["event_line"]} if detail["event_line"] != NULL else set()) | ({"참여: " + ", ".join(doc["participants"])} if doc["participants"] else set()) \
                    | ({f"사건: {doc['event']}화"} if doc["event"] is not None else set())
                self.assertEqual(allowed, {re.sub(r" \(\d+화 기준\)$", "", line) for line in card_lines(card, doc)}, doc["name"])

    def test_no_card_says_anything_the_old_reader_view_would_not_say_at_that_episode(self):
        """어느 회차에서도 카드가 보이는 속성·참여·사건은 그 회차의 옛 독자 화면에 있는 것의 부분집합이고, 문서 이름 집합은 같다."""
        for world in derived_worlds():
            docs = legacy_docs(world["workId"])
            cards = dict(zip((d["id"] for d in docs), world["steps"][0]["cards"]))
            for episode in range(1, EPISODES[world["workId"]] + 1):
                visible = [d for d in docs if d["start"] <= episode]
                self.assertEqual({d["name"] for d in visible}, {c["title"] for c in cards.values() if c["semanticMetadata"]["revealFromEpisode"] <= episode})
                for doc in visible:
                    # 값이 바뀐 속성은 이전 값을 기준 회차와 함께 남기므로 과거 공개값 전체를 허용한다.
                    facts = {f"{p['name']}: {p['value']}" for p in doc["props"]
                             if p["epoch"] <= episode and p["public"] is not None and p["public"] <= episode}
                    detail = DETAIL[VERSIONS[doc["id"]]["id"]]
                    facts |= {"사건 구분: " + detail["event_line"]} if detail["event_line"] != NULL else set()
                    facts |= {"참여: " + ", ".join(doc["participants"])} if doc["participants"] else set()
                    facts |= {f"사건: {doc['event']}화"} if doc["event"] is not None else set()
                    lines = {re.sub(r" \(\d+화 기준\)$", "", line) for line in card_lines(cards[doc["id"]], doc)}
                    self.assertLessEqual(lines, facts, (doc["name"], episode))

    def test_every_legacy_property_is_accounted_for(self):
        """공개·작가 전용 속성의 원본 수가 유지된다."""
        expected = {"guunmong": (40, 18, 22), "postman": (15, 6, 9)}
        for slug, (total, public, private) in expected.items():
            world = WORLD_OF[SLUG[slug]]
            docs = legacy_docs(world["workId"])
            counts = collections.Counter()
            for doc in docs:
                for p in doc["props"]:
                    counts["private" if p["public"] is None else "public"] += 1
            self.assertEqual((total, public, private), (sum(counts.values()), counts["public"], counts["private"]), slug)

    def test_legacy_links_become_relationships_revealed_when_both_ends_are_visible(self):
        expected = {"guunmong": [("계기", 3), ("복선", 3)], "postman": []}
        for slug, links in expected.items():
            world = WORLD_OF[SLUG[slug]]
            docs = legacy_docs(world["workId"])
            card_of = {d["logical"]: c["id"] for d, c in zip(docs, world["steps"][0]["cards"])}
            start = {d["logical"]: d["start"] for d in docs}
            legacy = [(d["logical"], target, kind) for d in docs for target, kind in d["links"]]
            step = world["steps"][0]
            self.assertEqual(len(legacy), len(step["relationships"]))
            self.assertEqual(links, [(r["label"], step["relationshipEpisodes"][r["id"]]) for r in step["relationships"]])
            for (source, target, kind), rel in zip(legacy, step["relationships"]):
                self.assertEqual((card_of[source], card_of[target], kind, "structural", "directed"),
                                 (rel["sourceCardId"], rel["targetCardId"], rel["label"], rel["category"], rel["direction"]))
                self.assertEqual(max(start[source], start[target]), step["relationshipEpisodes"][rel["id"]])
                self.assertEqual("", rel["body"])
            self.assertEqual(set(r["id"] for r in step["relationships"]), set(step["relationshipEpisodes"]))

    def test_every_card_is_revealed_inside_the_published_episodes(self):
        for world in derived_worlds():
            for card in world["steps"][0]["cards"]:
                if card["visibility"] == "public":
                    self.assertTrue(1 <= card["semanticMetadata"]["revealFromEpisode"] <= EPISODES[world["workId"]], card["title"])

    def test_bodies_fit_without_truncation(self):
        self.assertTrue(all(not c["body"].endswith("…") for w in derived_worlds() for c in w["steps"][0]["cards"]))


class AllSamplePreservationTest(unittest.TestCase):
    def test_original_world_names_and_descriptions_are_kept(self):
        histories = {r["work_id"]: r["world_id"] for r in table("work_world_history")}
        originals = {r["id"]: r for r in table("world")}
        for world in ARTIFACT:
            original = originals[histories[world["workId"]]]
            if world["slug"] == "starlight":
                cards = {c["id"]: c for step in world["steps"] for c in step["cards"]}
                card = cards[str(uuid.uuid5(sample_worlds.NAMESPACE, "legacy-world:" + world["workId"]))]
                self.assertEqual("private", card["visibility"])
                self.assertIn(original["name"], card["body"])
                self.assertIn(original["description"], card["body"])
            else:
                self.assertEqual((original["name"], original["description"]), (world["name"], world["description"]))

    def test_all_documents_metadata_and_properties_are_preserved_without_earlier_publication(self):
        histories = {r["work_id"]: r["world_id"] for r in table("work_world_history")}
        documents = table("setting_document")
        properties = BY_VERSION["setting_reading_property"]
        totals = collections.Counter()
        for work in WORKS.values():
            cards = {c["id"]: c for step in WORLD_OF[work["id"]]["steps"] for c in step["cards"]}
            work_docs = [d for d in documents if d["world_id"] == histories[work["id"]]]
            public_facts = {}
            for doc in work_docs:
                version = VERSIONS[doc["id"]]
                spans = RANGES[version["visibility_history_id"]]
                start = SEQUENCE[spans[0]["start_episode_id"]] if spans else None
                basis = number(DETAIL[version["id"]]["source_basis_episode"])
                for prop in properties[version["id"]]:
                    epoch, public = int(prop["episode"]), number(prop["public_from_episode"])
                    if start is not None and public is not None and (basis is None or max(epoch, public) <= basis):
                        fact = f"{prop['name']}: {prop['value']}"
                        when = max(start, epoch, public)
                        public_facts[fact] = min(public_facts.get(fact, when), when)
            public_cards = [(card, card["semanticMetadata"].get("revealFromEpisode", 1 if card["visibility"] == "public" else None)) for card in cards.values()]
            for doc in work_docs:
                version = VERSIONS[doc["id"]]
                detail = DETAIL[version["id"]]
                spans = RANGES[version["visibility_history_id"]]
                start = SEQUENCE[spans[0]["start_episode_id"]] if spans else None
                basis = number(detail["source_basis_episode"])
                main = cards[str(uuid.uuid5(sample_worlds.NAMESPACE, "card:" + doc["id"]))]
                private = cards[str(uuid.uuid5(sample_worlds.NAMESPACE, "private:" + doc["id"]))]
                self.assertEqual("private", private["visibility"])
                card_types = {"char": "character", "place": "location", "event": "event", "org": "organization", "item": "object", "world": "rule"}
                self.assertEqual(card_types[detail["wiki_category"]], main["cardType"])
                self.assertIn("근거: " + version["evidence"], private["body"])
                if main["visibility"] == "public":
                    self.assertNotIn(version["evidence"], main["body"])
                self.assertIn("표시 색상: " + detail["color"], private["body"])
                self.assertIn("원본 키: " + detail["source_key"], private["body"])
                if detail["event_line"] != NULL:
                    self.assertIn("사건 구분: " + detail["event_line"], main["body"])
                self.assertEqual("public" if start is not None else "private", main["visibility"])
                private_facts = set()
                for prop in properties[version["id"]]:
                    epoch, public = int(prop["episode"]), number(prop["public_from_episode"])
                    disclose = None if start is None or public is None or (basis is not None and (epoch > basis or public > basis)) else max(start, epoch, public)
                    key = "private:" + doc["id"] if disclose is None else ("card:" + doc["id"] if disclose == start else f"public:{doc['id']}:{disclose}")
                    card = cards[str(uuid.uuid5(sample_worlds.NAMESPACE, key))]
                    self.assertIn(f"{prop['name']}: {prop['value']}", card["body"])
                    self.assertEqual("private" if disclose is None else "public", card["visibility"])
                    if disclose is None:
                        private_facts.add(f"{prop['name']}: {prop['value']}")
                    if disclose is not None:
                        self.assertEqual(disclose, card["semanticMetadata"]["revealFromEpisode"])
                    totals["properties"] += 1
                for fact in private_facts:
                    for card, reveal in public_cards:
                        if reveal is not None and fact in card["body"]:
                            self.assertTrue(fact in public_facts and reveal >= public_facts[fact], (work["slug"], doc["id"], fact))
                totals["documents"] += 1
        self.assertEqual({"documents": 120, "properties": 269}, totals)

    def test_all_nine_legacy_links_keep_their_endpoints_labels_and_publication_order(self):
        histories = {r["work_id"]: r["world_id"] for r in table("work_world_history")}
        count = 0
        for work in WORKS.values():
            docs = [d for d in table("setting_document") if d["world_id"] == histories[work["id"]]]
            logical = {d["logical_id"]: d for d in docs}
            step = WORLD_OF[work["id"]]["steps"][-1]
            relationships = {r["id"]: r for r in step["relationships"]}
            for doc in docs:
                version = VERSIONS[doc["id"]]
                for position, link in enumerate(BY_VERSION["setting_reading_link"][version["id"]]):
                    target = logical[link["target_logical_id"]]
                    relation_id = str(uuid.uuid5(sample_worlds.NAMESPACE, f"relation:{doc['id']}:{position}"))
                    relation = relationships[relation_id]
                    self.assertEqual((str(uuid.uuid5(sample_worlds.NAMESPACE, "card:" + doc["id"])),
                                      str(uuid.uuid5(sample_worlds.NAMESPACE, "card:" + target["id"])), link["kind"]),
                                     (relation["sourceCardId"], relation["targetCardId"], relation["label"]))
                    starts = [SEQUENCE[RANGES[VERSIONS[d["id"]]["visibility_history_id"]][0]["start_episode_id"]] for d in (doc, target)]
                    self.assertEqual(max(starts), step["relationshipEpisodes"][relation_id])
                    count += 1
        self.assertEqual(9, count)


if __name__ == "__main__":
    unittest.main()

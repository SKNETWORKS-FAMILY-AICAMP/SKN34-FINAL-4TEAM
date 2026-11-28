"""전처리 시제품 V2 세계관을 통합 평가의 세 번째 세계관으로 넣는 변환(pipe_v2): kt_world2 세계관 → pipe_world가 읽는 LoadPayload, 못 옮긴 것 세기, 인용 통과율, SOUL 뒤 회차 노출. 합성 입력만 쓴다(소설 원문 없음, 모델 호출 없음)."""

import json
from types import SimpleNamespace

import pipe_v2 as v2  # noqa: I001  경로 설정(eval/novelbrain·ko_timechara)이 아래 import보다 먼저여야 한다
import kt_exec
import kt_world2 as kw2
import pipe_world as pw
from app.manuscript_extraction.models import LoadPayload
from batch import SyncExecutor
from llm import Ledger, Llm

CELL1 = chr(10).join(['[정체] 검객이다.', '[성격] 과묵하다.', '[말투] 짧게 말한다. (예: "받아라.")', '[목표] 영희를 지킨다.', '[행적] 칼을 건넸다.', '[겪은 일] 칼의 전달: 철수는 영희에게 칼을 건넸다.'])
CELL3 = chr(10).join(['[성격] 과묵하다.', '[말투] 반말을 쓴다.', '[목표] 복수를 한다.', '[행적] 마을을 떠났다.'])


def card(id, type, title, text, first, episodes=None):
    return {'id': id, 'cardType': type, 'title': title, 'text': text, 'soul': '', 'goal': '', 'episodes': episodes or {}, 'revealFromEpisode': first}


def relation(id, source, target, label, category=None):
    return {'id': id, 'source': source, 'target': target, 'label': label, 'category': category, 'direction': 'directed', 'polarity': 'asserted', 'body': ''}


def world():
    """kt_world2가 save_world로 쓰는 JSON 모양(회차 키는 글자)."""
    return {'series': 'a',
            'cards': [card('c001', 'character', '철수', '검객이다.', 1, {'1': CELL1, '3': CELL3}),
                      card('c002', 'character', '영희', '', 2, {'2': '[행적] 칼을 받았다.'}),
                      card('x001', 'location', '장터', '사람이 모이는 곳이다.', 1, {'2': '작가용 설명.'}),
                      card('x002', 'ability', '검기', '검에서 나오는 기운이다.', 1),
                      card('e01-1', 'event', '칼의 전달', '철수는 영희에게 칼을 건넸다.', 1)],
            'relations': [relation('e-e01-1-c001', 'c001', 'e01-1', '겪음'), relation('r01-1', 'c001', 'c002', '신뢰'), relation('a-e01-1-x001', 'x001', 'e01-1', '관련'),
                          relation('i01', 'c002', 'c001', '동일 인물', 'identity')],
            'when': {'e-e01-1-c001': 1, 'r01-1': 2, 'a-e01-1-x001': 1, 'i01': 3},
            'aliases': {'c001': ['철수야']}, 'identity': [{'source': 'c002', 'target': 'c001', 'episode': 3, 'quote': 'x'}]}


def test_cards_keep_type_title_aliases_body_and_the_first_episode_and_an_ability_becomes_a_rule():
    payload, lost = v2.v2_payload(world())
    assert isinstance(payload, LoadPayload)
    cards = {c.key: c for c in payload.cards}
    assert [(c.key, c.cardType, c.title, c.aliases, c.body, c.firstEpisode) for c in payload.cards] == [
        ('c001', 'character', '철수', ['철수야'], '검객이다.', 1), ('c002', 'character', '영희', [], '', 2), ('x001', 'location', '장터', [], '사람이 모이는 곳이다.', 1),
        ('x002', 'rule', '검기', [], '검에서 나오는 기운이다.', 1), ('e01-1', 'event', '칼의 전달', [], '철수는 영희에게 칼을 건넸다.', 1)]   # 서비스 적재 유형에 없는 능력은 규칙으로(필터는 둘을 같게 본다)
    assert cards['x001'].characterDocs is None


def test_a_characters_episode_cells_become_the_episode_documents_with_two_digit_keys():
    cards = {c.key: c for c in v2.v2_payload(world())[0].cards}
    assert cards['c001'].characterDocs.episodes == {'01': CELL1, '03': CELL3} and cards['c002'].characterDocs.episodes == {'02': '[행적] 칼을 받았다.'}   # 칸은 글자 그대로(잃는 것 없이)


def test_soul_gathers_personality_and_speech_lines_of_every_episode_once_and_goal_is_the_first_episodes_goal():
    c1, c2 = (c.characterDocs for c in v2.v2_payload(world())[0].cards[:2])
    assert c1.soul.split(chr(10)) == ['[성격] 과묵하다.', '[말투] 짧게 말한다. (예: "받아라.")', '[말투] 반말을 쓴다.']   # 앞 회차부터 쌓고 같은 줄은 한 번(파이프라인 #839의 SOUL과 같은 누적 규칙)
    assert c1.goal == '[목표] 영희를 지킨다.'   # 뒤 회차의 목표는 그 회차 칸에만 있다(IDENTITY·GOAL은 첫 등장 회차의 글)
    assert (c2.soul, c2.goal) == ('', '')   # 성격·말투·목표 줄이 없으면 비어 있다: 운영이 시작을 거절한다


def test_soul_stops_before_the_document_limit_and_never_cuts_a_line():
    lines = [f'[성격] {i:03d} ' + '가' * 90 for i in range(80)]
    long = world()
    long['cards'][0]['episodes'] = {str(n + 1): chr(10).join(lines[n * 20:(n + 1) * 20]) for n in range(4)}   # 칸 하나는 한도 안(약 2,000자), 네 칸을 쌓으면 한도를 넘는다
    soul = v2.v2_payload(long)[0].cards[0].characterDocs.soul
    kept = soul.split(chr(10))
    assert len(soul) <= 3000 and kept == lines[:len(kept)] and 0 < len(kept) < 80   # 앞 회차 줄부터 쌓다가 넘치는 줄부터 뺀다


def test_relations_keep_their_start_episode_and_the_identity_links_are_counted_not_carried():
    payload, lost = v2.v2_payload(world())
    assert [(r.fromKey, r.toKey, r.label, r.fromEpisode, r.ended) for r in payload.relations] == [
        ('c001', 'e01-1', '겪음', 1, None), ('c001', 'c002', '신뢰', 2, None), ('x001', 'e01-1', '관련', 1, None)]   # 사건 카드와 인물의 연결(겪음·들음·관련)은 일반 관계로 옮긴다


def test_what_the_service_cannot_read_is_counted_the_cells_of_cards_that_are_not_characters():
    assert v2.v2_payload(world())[1] == {'abilityAsRule': 1, 'identityLinks': 1, 'cellsOfOtherCards': 1}


def test_the_converted_world_goes_through_read_at_and_world_from_like_a_pipeline_world():
    payload, _ = v2.v2_payload(world())
    world3 = pw.PipelineWorld('a-v2', payload, {}).world(2)
    me = world3.characters[pw.card_id('a-v2', 'c001')]
    assert (me.text, me.goal) == ('검객이다.', '[목표] 영희를 지킨다.') and me.episodes == {1: CELL1, 3: CELL3} and me.soul.startswith('[성격] 과묵하다.')
    assert {r.label for r in world3.snapshot.relations} == {'겪음', '신뢰', '관련'} and {r.label for r in pw.PipelineWorld('a-v2', payload, {}).world(1).snapshot.relations} == {'겪음', '관련'}
    assert pw.find_character(payload.cards, '철수야').key == 'c001'


def test_soul_future_counts_the_soul_lines_that_first_appear_in_a_cell_after_the_base_episode():
    me = v2.v2_payload(world())[0].cards[0]
    assert v2.soul_future(me, 1) == (3, 1) and v2.soul_future(me, 3) == (3, 0)   # 말투 '반말'은 3화 칸에서 처음 나온다. 같은 줄이 앞 칸에 있으면 앞 회차 줄이다
    assert v2.soul_future(v2.v2_payload(world())[0].cards[1], 1) == (0, 0)


def test_quote_pass_is_the_share_of_checked_quotes_that_were_found_in_the_text():
    counts = {'event_quote_checked': 10, 'event_quote_ok': 9, 'relation_quote_checked': 4, 'relation_quote_ok': 4, 'learn_quote_checked': 2, 'learn_quote_ok': 1,
              'speech_quote_checked': 4, 'speech_quote_ok': 4, 'events_proposed': 99}
    got = v2.quote_stats(counts)
    assert (got['checked'], got['ok'], got['quotePass']) == (20, 18, 0.9) and got['kinds']['learn'] == {'checked': 2, 'ok': 1}
    assert v2.quote_stats({})['quotePass'] is None


def stats(**over):
    base = {'episodes': 3, 'cards': {'character': 2}, 'counts': {'event_quote_checked': 2, 'event_quote_ok': 1}, 'failed': {'chars': 0, 'doc': 1}, 'merge': {'failed': 1}, 'learn': {'failed': 0},
            'refine': {'failed': {'card': 2}}}
    return {**base, **over}


def test_world_report_counts_cards_documents_coverage_and_failed_calls_like_the_pipeline_section():
    payload, lost = v2.v2_payload(world())
    got = v2.world_report(payload, stats(), {'철수야', '없는이', '영희'}, lost)
    assert (got['cards'], got['characters'], got['relations'], got['soulEmpty'], got['identityEmpty'], got['episodes']) == (5, 2, 3, 1, 1, 3)   # 영희: IDENTITY·SOUL 모두 빔
    assert got['coverage'] == {'names': 3, 'found': 2, 'rate': 2 / 3} and got['people'] == {'characters': 2, 'ready': 1}   # 철수만 IDENTITY·SOUL이 모두 있다
    assert got['failedCalls'] == 4 and got['extraction']['quotePass'] == 0.5 and got['lost'] == lost


def test_world_section_pools_the_works_and_recomputes_the_ratios_from_the_summed_counts():
    payload, lost = v2.v2_payload(world())
    one = ({'id': 'a'}, payload, stats(), {'철수', '영희'}, lost)
    two = ({'id': 'b'}, payload, stats(counts={'event_quote_checked': 2, 'event_quote_ok': 2}), {'철수'}, lost)
    got = v2.world_section([one, two])
    total = got['total']
    assert set(got['perWork']) == {'a', 'b'} and total['works'] == 2 and total['cards'] == 10 and total['characters'] == 4 and total['soulEmpty'] == 2
    assert total['coverage'] == {'names': 3, 'found': 3, 'rate': 1.0} and total['extraction']['quotePass'] == 0.75 and total['failedCalls'] == 8
    assert total['lost'] == {'abilityAsRule': 2, 'identityLinks': 2, 'cellsOfOtherCards': 2}


def test_load_world_reads_the_world_and_its_stats_from_the_v2_folder(tmp_path):
    folder = tmp_path / 'works' / 'a'
    folder.mkdir(parents=True)
    (folder / f'{v2.NAME}.json').write_text(json.dumps(world()), encoding='utf-8')
    (folder / f'{v2.NAME}_stats.json').write_text(json.dumps(stats()), encoding='utf-8')
    payload, lost, loaded = v2.load_world(tmp_path, 'a')
    assert len(payload.cards) == 5 and lost['identityLinks'] == 1 and loaded['episodes'] == 3


# ---- 빌드(kt_world2.run을 공개 세트 작품·새 폴더로) ----

BUILD_TEXT = '철수는 영희에게 칼을 건넸다. 영희는 철수를 믿었다.'


class FakeClient:
    """Responses.parse 대역: kt_world2 단계의 스키마 이름별 답(작품 하나·회차 하나가 끝까지 돌 만큼)."""

    def __init__(self):
        self.responses = SimpleNamespace(parse=self._parse)

    def _parse(self, **options):
        answers = {'Persons': kw2.Persons(characters=[kw2.Person(name='철수', intro='검객'), kw2.Person(name='영희', intro='처녀')]),
                   'CharDoc': kw2.CharDoc(identity='검객', personality='과묵하다', speech='', speech_quote='', goal='', activity='칼을 건넸다'),
                   'Events': kw2.Events(events=[kw2.Event(title='칼의 전달', detail='@철수는 @영희에게 칼을 건넸다.', quote='철수는 영희에게 칼을 건넸다.', mentions=[kw2.Mention(name='철수', kind='character', role='experienced')])]),
                   'Presences': kw2.Presences(events=[]), 'Rels': kw2.Rels(relations=[]), 'Links': kw2.Links(links=[])}
        usage = SimpleNamespace(input_tokens=10, output_tokens=5, input_tokens_details=None)
        return SimpleNamespace(status='completed', usage=usage, model='m', output_parsed=answers[options['text_format'].__name__])


def test_build_runs_kt_world2_on_public_works_inside_the_given_folder_with_the_given_concurrency(tmp_path, monkeypatch):
    made, workers = [], []
    llm = Llm(Ledger(tmp_path / 'calls.jsonl'), tmp_path / 'cache', model='m', client=FakeClient())
    llm.cost = SimpleNamespace(spent=lambda: 0.0, record=lambda *args, **kwargs: None)

    class Executor(SyncExecutor):
        def __init__(self, llm, workers_=12):
            workers.append(workers_)
            super().__init__(llm, workers_)

    monkeypatch.setattr(kw2, 'make_gen_llm', lambda model, name, limit, effort=None: made.append((model, name, limit, effort, kt_exec.KT)) or llm)
    monkeypatch.setattr(kw2, 'cost_report', lambda llm: None)
    monkeypatch.setattr(v2, 'SyncExecutor', Executor)
    before = (kw2.KT, kt_exec.KT)
    works = {wid: {'id': wid, 'episodes': [{'number': 1, 'title': '', 'text': BUILD_TEXT}]} for wid in ('a', 'b')}
    v2.build(works, tmp_path / 'v2', workers=5, limit_usd=3.0)
    for wid in works:
        assert (tmp_path / 'v2' / 'works' / wid / f'{v2.NAME}.json').exists() and (tmp_path / 'v2' / 'works' / wid / f'{v2.NAME}_stats.json').exists()
    payload, lost, stats = v2.load_world(tmp_path / 'v2', 'a')
    assert {c.title for c in payload.cards if c.cardType == 'character'} == {'철수', '영희'} and stats['episodes'] == 1 and lost['identityLinks'] == 0
    assert workers == [5] and (kw2.KT, kt_exec.KT) == before   # 동시 호출 수는 부른 쪽이 정하고, 모듈 경로는 끝나면 되돌린다
    assert {(m, n, limit, effort, root) for m, n, limit, effort, root in made} == {('gpt-6-luna', v2.NAME, 3.0, 'low', tmp_path / 'v2'), ('gpt-6-luna', v2.NAME, 3.0, 'high', tmp_path / 'v2')}   # 기존 V2 설정: low, 들음만 high. 캐시·장부는 새 폴더


def test_build_passes_the_existing_v2_settings_to_kt_world2_run(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(kw2, 'run', lambda ids, **kwargs: called.append((ids, kwargs)))
    v2.build({'b': {'id': 'b', 'episodes': []}, 'a': {'id': 'a', 'episodes': []}}, tmp_path, workers=8, limit_usd=2.0)
    assert called == [(['a', 'b'], {'name': v2.NAME, 'limit_usd': 2.0, 'refine': True, 'tighten': False, 'gen_model': 'gpt-6-luna', 'gen_effort': 'low', 'step_llms': ('learn=gpt-6-luna@high',)})]   # ⑦ 다듬기 포함·직전 판의 인물 경로(tighten) 없음


def test_soul_can_come_from_the_first_episode_cell_only_so_no_later_trait_leaks_in():
    payload, _ = v2.v2_payload(world(), soul='first')
    me = payload.cards[0]
    assert me.characterDocs.soul.split(chr(10)) == ['[성격] 과묵하다.', '[말투] 짧게 말한다. (예: "받아라.")']   # 3화 칸의 '반말'은 SOUL에 없다(그 칸의 기억에만 있다)
    assert me.characterDocs.episodes == {'01': CELL1, '03': CELL3} and me.characterDocs.goal == '[목표] 영희를 지킨다.' and v2.soul_future(me, 1) == (2, 0)
    assert payload.cards[1].characterDocs.soul == '' and v2.v2_payload(world(), soul='all')[0].cards[0].characterDocs.soul.count(chr(10)) == 2   # 기본(all)은 그대로


def test_load_world_passes_the_soul_choice_through(tmp_path):
    folder = tmp_path / 'works' / 'a'
    folder.mkdir(parents=True)
    (folder / f'{v2.NAME}.json').write_text(json.dumps(world()), encoding='utf-8')
    (folder / f'{v2.NAME}_stats.json').write_text(json.dumps(stats()), encoding='utf-8')
    assert v2.load_world(tmp_path, 'a', soul='first')[0].cards[0].characterDocs.soul.count(chr(10)) == 1 and v2.load_world(tmp_path, 'a')[0].cards[0].characterDocs.soul.count(chr(10)) == 2

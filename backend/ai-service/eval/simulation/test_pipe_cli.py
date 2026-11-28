"""파이프라인 평가 실행기(pipe_cli)의 순수 부분: 문항 고르기, 못 돌리는 문항 건너뛰기, 두 세계관 집계·짝 비교, 실행 설정 섞임 방지, 세계관 단 보고."""

from types import SimpleNamespace as NS

import pytest

import pipe_cli as pc
import pipe_v2 as v2
from app.manuscript_extraction.models import Card, CharacterDocs, LoadPayload, Relation


def item(id, work='a', base=1, kind='dialogue'):
    return {'id': id, 'work': work, 'base': base, 'kind': kind, 'source': {'kind': 'modern'}}


def test_select_items_filters_works_samples_evenly_and_orders_by_base():
    items = [item('a-1', 'a', 3), item('a-2', 'a', 1), item('b-1', 'b', 1), item('a-3', 'a', 2), item('a-4', 'a', 1)]
    assert [i['id'] for i in pc.select_items(items, {'a'}, None)] == ['a-2', 'a-4', 'a-3', 'a-1']
    assert [i['id'] for i in pc.select_items(items, {'a'}, 2)] == ['a-3', 'a-1']   # 작품을 거른 뒤 세트 순서에서 같은 간격으로 2개(a-1·a-3)를 뽑고 기준 회차 순으로 늘어놓는다


def test_evaluator_skips_unrunnable_pipeline_items_without_calling_the_model():
    calls = []
    corpus = NS(status=lambda it: 'late_card' if it['id'] == 'public-1-0002' else 'ok')
    evaluate = lambda it: calls.append(it['id']) or {'id': it['id'], 'grade': {'voice': 3}, 'skipped': None}  # noqa: E731
    run = pc.evaluator(corpus, evaluate, pipeline=True)
    assert run(item('a'))['grade'] == {'voice': 3}
    skipped = run(item('public-1-0002'))
    assert (skipped['id'], skipped['skipped'], skipped['grade'], skipped['usage'], skipped['kind']) == ('public-1-0002', 'late_card', None, [], 'dialogue') and calls == ['a']
    assert pc.evaluator(corpus, evaluate, pipeline=False)(item('public-1-0002'))['grade'] == {'voice': 3}   # 손라벨 세계관은 상태를 따지지 않는다(문항 거름은 호출하는 쪽이 이미 했다)
    assert pc.skipped_by([{'skipped': 'late_card'}, {'skipped': None}, {'skipped': 'late_card'}, {'skipped': 'leak'}]) == {'late_card': 2, 'leak': 1}


def graded(i, voice, intent, leaked=(), skipped=None):
    return {'id': f'x{i}', 'kind': 'dialogue', 'work': 'a', 'workKind': 'modern', 'error': None, 'skipped': skipped, 'usage': [],
            'grade': None if skipped else {'voice': voice, 'intent': intent, 'leaked': list(leaked)}}


def test_assemble_summarizes_each_world_and_pairs_them_on_shared_items():
    pipeline = [graded(0, 4, 3), graded(1, 3, 2, ['f']), graded(2, 0, 0, skipped='no_character')]
    hand = [graded(0, 3, 3), graded(1, 3, 2)]
    got = pc.assemble('1', pipeline, hand)
    assert got['pipeline']['skippedBy'] == {'no_character': 1} and got['pipeline']['summary']['n'] == 3 and got['pipeline']['summary']['skipped'] == 1
    assert got['hand']['summary']['voice']['mean'] == 3.0 and got['hand']['skippedBy'] == {}
    # 후보 = 파이프라인, 기준선 = 손라벨(방향이 바뀌면 up·down이 뒤집힌다), 건너뛴 문항은 짝에서 빠진다
    assert got['vsHand']['metrics']['voice'] == {'n': 2, 'up': 1, 'down': 0, 'tie': 1, 'p': 1.0, 'meanDiff': 0.5}
    assert got['vsHand']['metrics']['clean'] == {'n': 2, 'up': 0, 'down': 1, 'tie': 1, 'p': 1.0, 'meanDiff': -0.5}
    assert 'hand' not in pc.assemble('1', pipeline, []) and 'vsHand' not in pc.assemble('1', pipeline, [])


def test_assemble_pairs_with_another_tags_runs_for_the_reveal_comparison_and_the_noise_floor():
    pipeline, hand = [graded(0, 4, 3), graded(1, 3, 2, ['f'])], [graded(0, 3, 3), graded(1, 3, 2)]
    other = {'pipeline': [graded(0, 3, 3), graded(1, 3, 2)], 'hand': [graded(0, 3, 3), graded(1, 2, 2)]}   # 다른 태그의 기록(기준선): 이 태그가 후보
    got = pc.assemble('1', pipeline, hand, other)
    assert got['vsOther']['metrics']['voice'] == {'n': 2, 'up': 1, 'down': 0, 'tie': 1, 'p': 1.0, 'meanDiff': 0.5}   # 파이프라인끼리: 공개 회차 설정이 다른 두 실행
    assert got['vsOther']['metrics']['clean'] == {'n': 2, 'up': 0, 'down': 1, 'tie': 1, 'p': 1.0, 'meanDiff': -0.5}
    assert got['vsOtherHand']['metrics']['voice'] == {'n': 2, 'up': 1, 'down': 0, 'tie': 1, 'p': 1.0, 'meanDiff': 0.5}   # 손라벨끼리(이 태그 [3,3], 다른 태그 [3,2]): 같은 조건을 두 번 돌린 차이(재현 잡음)
    assert 'vsOther' not in pc.assemble('1', pipeline, hand) and 'vsOtherHand' not in pc.assemble('1', pipeline, hand, {'pipeline': other['pipeline'], 'hand': []})


def test_claim_run_refuses_to_mix_settings_in_one_record_folder(tmp_path):
    pc.claim_run(tmp_path, {'reveal': 'none', 'via': 'ocx'})
    pc.claim_run(tmp_path, {'reveal': 'none', 'via': 'ocx'})   # 같은 설정은 이어 받는다
    with pytest.raises(SystemExit, match='reveal'):
        pc.claim_run(tmp_path, {'reveal': 'first', 'via': 'ocx'})


def card(key, title, body, first, soul='', typ='character'):
    return Card(key=key, cardType=typ, title=title, aliases=[], body=body, firstEpisode=first, characterDocs=CharacterDocs(soul=soul, goal='', episodes={}) if typ == 'character' else None)


def entry(wid, title, quote_ok, lonely=False):
    """작품 하나의 세계관 단 입력(작품, Built 대역, 평가 인물 이름). lonely면 SOUL도 IDENTITY 줄도 없는 인물 카드 하나를 더한다."""
    work = {'id': wid, 'episodes': [{'number': 1, 'text': f'{title}은 사람이다. 그는 웃었다.'}]}
    cards = [card('k', title, f'[사실] {title}은 사람이다.', 1, soul='[묘사] 그는 웃었다.'), card('e', '1화 · 일', '[사건] x', 1, typ='event')]
    payload = LoadPayload(cards=cards + ([card('z', '병', '', 1)] if lonely else []), relations=[Relation(fromKey='k', toKey='k', label='자기', fromEpisode=1, ended=False)])
    rows = {1: NS(mentions=[0], statements=[0, 0], relationships=[], skipped={'INVALID_OR_AMBIGUOUS_QUOTE': 0 if quote_ok else 1})}
    return work, NS(payload=payload, extractions=rows, failures=[] if quote_ok else [(2, 'MODEL_TIMEOUT')], calls=2), {title, '없는이'}


def test_world_section_reports_each_work_and_pools_the_total():
    got = pc.world_section([entry('a', '갑', True), entry('b', '을', False, lonely=True)])
    a = got['perWork']['a']
    assert (a['cards'], a['characters'], a['relations']) == (2, 1, 1) and a['coverage'] == {'names': 2, 'found': 1, 'rate': 0.5} and a['failures'] == []
    assert a['extraction']['quotePass'] == 1.0 and got['perWork']['b']['extraction']['quotePass'] == 1 - 1 / 4 and got['perWork']['b']['failures'] == [[2, 'MODEL_TIMEOUT']]
    assert a['persona']['docs']['identity'] == {'lines': 1, 'grounded': 1, 'named': 1, 'empty': 0} and a['persona']['ready'] == 1
    # 평가 문항에 나오지 않은 인물까지 모든 인물 카드로 센 문서 공백(SOUL 없음·IDENTITY 빔: #839 뒤 정체 진술이 없는 인물의 IDENTITY는 빈 문자열이다)
    b = got['perWork']['b']
    assert (a['soulEmpty'], a['identityEmpty'], b['characters'], b['soulEmpty'], b['identityEmpty']) == (0, 0, 2, 1, 1)
    total = got['total']
    assert total['coverage'] == {'names': 4, 'found': 2, 'rate': 0.5} and total['persona']['characters'] == 2 and total['extraction']['episodes'] == 2   # 작품을 합쳐 다시 센다
    assert total['extraction']['quotePass'] == 1 - 1 / 7 and total['failures'] == 1 and total['cards'] == 5
    assert (total['characters'], total['soulEmpty'], total['identityEmpty']) == (3, 1, 1)


def test_availability_counts_statuses_per_set_and_per_work():
    total, by_work = pc.availability({'1': [('a', 'ok'), ('a', 'docs_missing'), ('b', 'docs_missing')], '3n': [('a', 'ok'), ('b', 'ok')]})
    assert total == {'1': {'ok': 1, 'docs_missing': 2}, '3n': {'ok': 2}}
    assert by_work == {'a': {'1': {'ok': 1, 'docs_missing': 1}, '3n': {'ok': 1}}, 'b': {'1': {'docs_missing': 1}, '3n': {'ok': 1}}}


def test_render_shows_the_stages_the_baseline_availability_and_pairs():
    pipeline, hand = [graded(0, 4, 3), graded(1, 3, 2)], [graded(0, 3, 3), graded(1, 3, 2)]
    other = {'pipeline': [graded(0, 3, 3), graded(1, 3, 2)], 'hand': [graded(0, 3, 3), graded(1, 3, 2)]}
    result = {'tag': 't', 'vsTag': 'u', 'world': pc.world_section([entry('a', '갑', True), entry('b', '을', True, lonely=True)]), 'items': {'1': {'ok': 1, 'docs_missing': 3}},
              'docGaps': {'1': {'IDENTITY': 2, 'SOUL': 1}}, 'soulFuture': {'items': 4, 'withFuture': 3, 'lines': 10, 'futureLines': 6}, 'simulation': {'1': pc.assemble('1', pipeline, hand, other)}}
    text = pc.render(result)
    assert '인물 카드 3장 중 SOUL 없음 1장(33.3%) · IDENTITY 빔 1장(33.3%)' in text   # 인물 카드 단위 문서 공백
    assert '문항 ① 대사: ok 1(25.0%) · IDENTITY·SOUL 없음(운영이 시작 거절) 3(75.0%)' in text   # 문항 단위 가용률(상태별 개수와 비율, ok가 먼저)
    assert '  SOUL 뒤 회차 노출: 돌 수 있는 인물 문항 4개 중 3개(75.0%)의 SOUL에 기준 회차보다 뒤에서만 나온 줄이 있다(SOUL 줄 10개 중 6개, 60.0%)' in text
    assert '  없는 문서(① 대사): IDENTITY만 2 · SOUL만 1' in text   # 어느 문서가 시작을 막는지(#839 뒤 IDENTITY는 이름으로 채우지 않아 따로 막는다)
    assert '짝 비교(파이프라인 − 손라벨): voice 1↑0↓1=' in text and '짝 비교(t − u): voice 1↑0↓1=' in text and '짝 비교(손라벨끼리 t − u): voice 0↑0↓2=' in text


def test_gap_counts_split_the_missing_documents_per_set_for_docs_missing_items_only():
    gaps = {'a': 'IDENTITY', 'b': 'SOUL', 'c': 'SOUL', 'd': 'IDENTITY+SOUL', 'e': ''}
    status = lambda it: 'ok' if it['id'] == 'e' else 'docs_missing'  # noqa: E731
    corpus = NS(status=status, gaps=lambda it: gaps[it['id']])
    rows = {'1': [item(i) for i in 'abce'], '3m': [item('d')], '3n': []}
    assert pc.gap_counts(corpus, rows) == {'1': {'IDENTITY': 1, 'SOUL': 2}, '3m': {'IDENTITY+SOUL': 1}, '3n': {}}   # 돌 수 있는 문항(e)은 세지 않는다


def test_soul_exposure_counts_runnable_person_items_whose_speaker_soul_has_later_episode_lines():
    work = {'id': 'a', 'episodes': [{'number': 1, 'text': '그는 성미가 급하다.'}, {'number': 2, 'text': '그는 말이 없다. 그는 눈이 매섭다.'}]}
    who = card('k', '갑', '[사실] 갑은 사람이다.', 1, soul='[묘사] 그는 성미가 급하다.' + chr(10) + '[묘사] 그는 말이 없다.' + chr(10) + '[묘사] 그는 눈이 매섭다.')
    corpus = NS(status=lambda it: 'docs_missing' if it['id'] == 'x' else 'ok', worlds={'a': NS(payload=NS(cards=[who]))})
    rows = {'1': [{**item('p', 'a', 1), 'speaker': '갑'}, {**item('q', 'a', 2), 'speaker': '갑'}, {**item('x', 'a', 1), 'speaker': '갑'}], '3n': [item('n', 'a', 1, 'narration')]}
    got = pc.soul_exposure(corpus, {'a': work}, rows)
    assert got == {'items': 2, 'withFuture': 1, 'lines': 6, 'futureLines': 2}   # 1화 기준 문항만 뒤 줄(2개)이 있다. 못 도는 문항(x)과 나레이션은 세지 않는다
    assert pc.soul_exposure(corpus, {'a': work}, {'3n': rows['3n']}) == {}


def test_parser_defaults_follow_the_cheap_safe_choices():
    args = pc.parser().parse_args(['run'])
    assert (args.sets, args.worlds, args.via, args.judge, args.reveal, args.tag, args.limit_usd) == ('1,3n,3m', 'pipeline,hand', 'openai', 'ocx', 'none', 'run', 5.0)
    assert pc.parser().parse_args(['estimate', '--works', 'm01', '--limit', '2']).limit == 2


# ---- 세 번째 세계관 v2(전처리 시제품) ----

def test_assemble_adds_the_v2_world_and_compares_it_with_the_others_on_the_items_all_three_graded():
    pipeline = [graded(0, 4, 3), graded(1, 3, 2), graded(2, 2, 2), graded(3, 0, 0, skipped='docs_missing')]
    hand = [graded(0, 3, 3), graded(1, 3, 2), graded(2, 3, 3), graded(3, 3, 3)]
    v2 = [graded(0, 4, 4), graded(1, 2, 2), graded(2, 0, 0, skipped='docs_missing'), graded(3, 4, 4)]
    got = pc.assemble('1', pipeline, hand, v2=v2)
    assert got['v2']['summary']['n'] == 4 and got['v2']['skippedBy'] == {'docs_missing': 1}
    common = got['common']
    assert common['n'] == 2 and set(common['means']) == {'pipeline', 'hand', 'v2'}   # 공통 문항 = 세 세계관이 모두 채점까지 끝낸 문항(0·1번)
    assert common['means']['v2']['voice']['mean'] == 3.0 and common['means']['pipeline']['voice']['mean'] == 3.5 and common['means']['hand']['voice']['mean'] == 3.0
    assert common['v2VsPipeline']['metrics']['voice'] == {'n': 2, 'up': 0, 'down': 1, 'tie': 1, 'p': 1.0, 'meanDiff': -0.5}   # 후보 = v2, 기준선 = 앞 세계관
    assert common['v2VsHand']['metrics']['voice'] == {'n': 2, 'up': 1, 'down': 1, 'tie': 0, 'p': 1.0, 'meanDiff': 0.0}
    assert common['pipelineVsHand']['metrics']['voice']['meanDiff'] == 0.5 and 'noise' not in common
    assert got['v2VsHand']['metrics']['voice']['n'] == 3 and got['v2VsPipeline']['metrics']['voice'] == {'n': 2, 'up': 0, 'down': 1, 'tie': 1, 'p': 1.0, 'meanDiff': -0.5}   # 공통 문항이 아니라 둘이 함께 돈 모든 문항(손라벨은 v2가 도는 문항 모두를 돈다), 후보 = v2
    assert 'v2' not in pc.assemble('1', pipeline, hand) and 'common' not in pc.assemble('1', pipeline, hand)


def test_assemble_measures_the_noise_floor_of_every_world_on_the_common_items_when_another_tag_is_given():
    pipeline, hand, v2 = ([graded(0, 4, 3), graded(1, 3, 2)], [graded(0, 3, 3), graded(1, 3, 2)], [graded(0, 4, 4), graded(1, 2, 2)])
    other = {'pipeline': [graded(0, 4, 3), graded(1, 3, 2)], 'hand': [graded(0, 3, 3), graded(1, 2, 2)], 'v2': [graded(0, 2, 4), graded(1, 2, 2)]}   # 같은 조건을 두 번 돌린 다른 태그(기준선)
    got = pc.assemble('1', pipeline, hand, other, v2)
    noise = got['common']['noise']
    assert noise['hand']['metrics']['voice'] == {'n': 2, 'up': 1, 'down': 0, 'tie': 1, 'p': 1.0, 'meanDiff': 0.5}   # 이 태그가 후보, 다른 태그가 기준선
    assert noise['v2']['metrics']['voice']['meanDiff'] == 1.0 and noise['pipeline']['metrics']['voice']['meanDiff'] == 0.0


def test_soul_exposure_counts_with_the_future_counter_of_the_world_it_is_given():
    work = {'id': 'a', 'episodes': [{'number': 1, 'text': 'x'}]}
    who = card('k', '갑', '본문', 1, soul='가' + chr(10) + '나')
    corpus = NS(status=lambda it: 'ok', worlds={'a': NS(payload=NS(cards=[who]))})
    rows = {'1': [{**item('p', 'a', 1), 'speaker': '갑'}]}
    assert pc.soul_exposure(corpus, {'a': work}, rows, future=lambda card, sources, base: (2, base)) == {'items': 1, 'withFuture': 1, 'lines': 2, 'futureLines': 1}


def test_ocx_keeps_the_act_model_only_when_the_run_asks_for_it_and_the_act_model_really_differs():
    terra = {'provider': 'openai', 'model': 'gpt-6.1-terra', 'thinking': 'default'}
    assert pc.ocx_keep(None, False) == () and pc.ocx_keep(terra, True) == ('gpt-6.1-terra',)
    with pytest.raises(SystemExit, match='act'):
        pc.ocx_keep(terra, False)   # 예전 규칙: ocx는 게이트웨이 모델 하나(act 모델이 OPENAI_MODEL과 같아야 한다)
    with pytest.raises(SystemExit, match='ocx-act'):
        pc.ocx_keep(None, True)   # 끌 모델이 없는데 지키라고 하면 설정 실수다


def test_parser_takes_v2_as_a_world_the_build_v2_command_and_the_ocx_act_flag():
    parser = pc.parser()
    assert parser.parse_args(['run', '--worlds', 'pipeline,hand,v2', '--ocx-act']).ocx_act is True and parser.parse_args(['run']).ocx_act is False
    assert parser.parse_args(['report', '--worlds', 'pipeline,hand,v2']).worlds == 'pipeline,hand,v2' and parser.parse_args(['report']).worlds == 'pipeline,hand'
    build = parser.parse_args(['build-v2', '--works', 'm01', '--workers', '8', '--limit-usd', '3'])
    assert (build.works, build.workers, build.limit_usd, build.handler) == ('m01', 8, 3.0, pc.cmd_build_v2)
    assert parser.parse_args(['build-v2']).workers == 8   # 게이트웨이 동시 호출 한도(합계 8)


def v2_world_result():
    payload, lost = v2.v2_payload(v2_fixture())
    stats = {'episodes': 3, 'cards': {}, 'counts': {'event_quote_checked': 4, 'event_quote_ok': 3}, 'failed': {'chars': 0}, 'merge': {'failed': 0}, 'learn': {'failed': 0}}
    return v2.world_section([({'id': 'a'}, payload, stats, {'철수', '없는이'}, lost)])


def v2_fixture():
    cell = chr(10).join(['[성격] 과묵하다.', '[말투] 짧게 말한다.'])
    cards = [{'id': 'c1', 'cardType': 'character', 'title': '철수', 'text': '검객이다.', 'soul': '', 'goal': '', 'episodes': {'1': cell}, 'revealFromEpisode': 1},
             {'id': 'c2', 'cardType': 'character', 'title': '영희', 'text': '', 'soul': '', 'goal': '', 'episodes': {}, 'revealFromEpisode': 1}]
    return {'series': 'a', 'cards': cards, 'relations': [], 'when': {}, 'aliases': {}, 'identity': []}


def test_render_shows_the_v2_world_availability_and_pairs_next_to_the_pipeline_ones():
    pipeline, hand, v2_runs = [graded(0, 4, 3), graded(1, 3, 2)], [graded(0, 3, 3), graded(1, 3, 2)], [graded(0, 4, 4), graded(1, 2, 2)]
    result = {'tag': 't', 'vsTag': None, 'world': pc.world_section([entry('a', '갑', True)]), 'items': {'1': {'ok': 1, 'docs_missing': 3}}, 'docGaps': {}, 'soulFuture': {},
              'worldV2': v2_world_result(), 'itemsV2': {'1': {'ok': 3, 'docs_missing': 1}}, 'docGapsV2': {'1': {'SOUL': 1}}, 'soulFutureV2': {'items': 3, 'withFuture': 1, 'lines': 6, 'futureLines': 2},
              'simulation': {'1': pc.assemble('1', pipeline, hand, v2=v2_runs)}}
    text = pc.render(result)
    assert '[v2] 작품 1편 · 카드 2(인물 2) · 관계 0 · 실패한 호출 0' in text
    assert '인물 카드 2장 중 SOUL 없음 1장(50.0%) · IDENTITY 빔 1장(50.0%)' in text and '세계관(v2): 인용 통과율 75.0%(확인 4)' in text and '평가 인물 포함률 50.0%(1/2)' in text
    assert '문항 ① 대사(v2): ok 3(75.0%) · IDENTITY·SOUL 없음(운영이 시작 거절) 1(25.0%)' in text and '  없는 문서(① 대사, v2): SOUL만 1' in text
    assert '  SOUL 뒤 회차 노출(v2): 돌 수 있는 인물 문항 3개 중 1개(33.3%)' in text
    assert '시뮬레이션 ① 대사 v2: 문항 2' in text and '짝 비교(v2 − 손라벨): voice 1↑1↓0=' in text
    assert '공통 문항 2개 voice: pipeline 3.50 · hand 3.00 · v2 3.00' in text and '공통 짝 비교(v2 − 파이프라인): voice 0↑1↓1=' in text


def test_parser_takes_the_v2_soul_choice_for_run_and_report_with_all_as_the_default():
    parser = pc.parser()
    assert parser.parse_args(['run']).v2_soul == 'all' and parser.parse_args(['run', '--v2-soul', 'first']).v2_soul == 'first'
    assert parser.parse_args(['report']).v2_soul == 'all' and parser.parse_args(['report', '--v2-soul', 'first']).v2_soul == 'first'
    with pytest.raises(SystemExit):
        parser.parse_args(['run', '--v2-soul', 'none'])


def test_report_refuses_a_v2_soul_different_from_the_one_the_run_folder_saved():
    pc.check_v2_soul({'v2Soul': 'first', 'via': 'ocx'}, 'first')   # 같은 설정은 그대로 허용한다
    pc.check_v2_soul({'v2Soul': 'all'}, 'all')
    pc.check_v2_soul({'via': 'ocx'}, 'first')   # v2를 안 돌린 기록(저장된 값 없음)과 설정 파일이 없는 폴더는 따지지 않는다
    pc.check_v2_soul(None, 'first')
    with pytest.raises(SystemExit, match='v2-soul'):
        pc.check_v2_soul({'v2Soul': 'first'}, 'all')   # 점수는 first인데 세계관 통계는 all인 보고서를 막는다


def test_assemble_refuses_v2_records_without_pipeline_records_instead_of_dropping_them():
    with pytest.raises(SystemExit, match='pipeline'):
        pc.assemble('1', [], [graded(0, 3, 3)], v2=[graded(0, 4, 4)])

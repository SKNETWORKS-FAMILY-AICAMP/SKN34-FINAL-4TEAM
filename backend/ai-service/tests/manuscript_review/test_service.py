import json

import pytest

from app.content_mcp.errors import ContentMcpFailure
from app.manuscript_review import service
from app.manuscript_review.errors import ReviewFailure
from app.manuscript_review.models import ReviewRequest, ReviewResult

from .stubs import NO_INHERITED, WORK, WORLD, fake_agent, fake_content, finding


def mechanical():
    return ReviewRequest(workId=WORK, episode=3, check='mechanical')


def semantic():
    return ReviewRequest(workId=WORK, episode=3, check='semantic')


def test_mechanical_reads_only_the_draft_and_locates_the_quote_in_utf16(monkeypatch):
    calls = fake_content(monkeypatch, body='😀 비가 왔다. 서윤은 웃엇다.')
    seen = fake_agent(monkeypatch, finding(), gaps=['날짜 비교 대상 없음'])

    result = service.review(mechanical())

    # Mechanical 검수는 세계관·시뮬레이션 없이 초안 하나로 끝난다.
    assert [tool for tool, _ in calls] == ['episode_read']
    assert seen == {'check': 'mechanical', 'draft': '😀 비가 왔다. 서윤은 웃엇다.', 'settings': []}
    # 이모지는 UTF-16 두 단위다.
    assert (result.findings[0].start, result.findings[0].end) == (10, 18)
    assert (result.workId, result.episode, result.revision, result.check) == (WORK, 3, 4, 'mechanical')
    assert result.gaps == ['날짜 비교 대상 없음']
    assert result.model == 'resolved-model'


def test_quote_found_twice_has_no_location_and_is_not_confirmed(monkeypatch):
    fake_content(monkeypatch, body='웃엇다. 그리고 또 웃엇다.')
    fake_agent(monkeypatch, finding(quote='웃엇다.'))

    found = service.review(mechanical()).findings[0]

    # 위치를 확인하지 못한 지적은 확정 오류가 아니다(설계: 원고 위치가 확인된 경우만 확정).
    assert (found.start, found.end, found.status) == (None, None, 'suspected')


def test_overlapping_quote_counts_as_twice(monkeypatch):
    # str.count는 겹치는 출현을 한 번으로 센다('하하하'에서 '하하'는 0·1 두 곳, #390).
    fake_content(monkeypatch, body='하하하')
    fake_agent(monkeypatch, finding(quote='하하'))
    found = service.review(mechanical()).findings[0]
    assert (found.start, found.end, found.status) == (None, None, 'suspected')


@pytest.mark.parametrize('bad', [
    finding(quote='원고에 없는 문장'),             # 원고에 없는 구절
    finding(category='setting'),                   # Mechanical에 Semantic 분류
    finding(refs=['card:seoyun']),                 # Mechanical은 설정 근거를 받지 않았다
])
def test_mechanical_findings_outside_the_input_are_errors(monkeypatch, bad):
    fake_content(monkeypatch)
    fake_agent(monkeypatch, bad)
    with pytest.raises(ReviewFailure) as error:
        service.review(mechanical())
    assert (error.value.status, error.value.retry) == (502, 'output')


def test_empty_draft_is_422_without_model_call(monkeypatch):
    fake_content(monkeypatch, body='   ')
    seen = fake_agent(monkeypatch)
    with pytest.raises(ReviewFailure) as error:
        service.review(mechanical())
    assert error.value.status == 422
    assert seen == {}


def test_review_passes_the_retrieval_scope_into_novelbrain(monkeypatch):
    from app.retrieval import service as retrieval
    from app.retrieval.models import RetrievalResult

    fake_content(monkeypatch)
    fake_agent(monkeypatch, finding(category='setting', refs=['card:seoyun']))
    monkeypatch.setattr(retrieval, 'retrieve', lambda scope, question: RetrievalResult(
        status='insufficient', excerpts=[], gaps=[], steps=[],
        coverage={'expected': [], 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []}))
    seen = []
    real = service.novelbrain_context

    def wrapped(*args, **kwargs):
        seen.append(kwargs.get('scope'))
        return real(*args, **kwargs)

    monkeypatch.setattr(service, 'novelbrain_context', wrapped)
    token = {'scopeToken': 'tok'}
    service.review(semantic(), scope=token)
    service.review_candidate(semantic(), {'body': '비가 왔다.', 'revision': 4}, {'text': '서윤은 웃엇다.'}, scope=token)
    assert seen == [token, token]


def test_semantic_sends_settings_visible_at_the_episode(monkeypatch):
    calls = fake_content(monkeypatch)
    seen = fake_agent(monkeypatch, finding(category='setting', refs=['card:seoyun']))

    result = service.review(semantic())

    assert ('world_studio_read', {'id': 'world-1', 'episode': '3'}) in calls
    refs = [s['ref'] for s in seen['settings']]
    # 7화 공개 카드와 그 카드에 걸린 관계는 3화 검수 근거가 아니다.
    assert refs == ['card:seoyun']
    seoyun = seen['settings'][0]
    assert '편지를 받았다' in seoyun['text'] and '비밀을 안다' not in seoyun['text']
    assert result.findings[0].evidenceRefs == ['card:seoyun']


def test_semantic_sends_relations_between_visible_cards(monkeypatch):
    world = {**WORLD, 'cards': WORLD['cards'] + [{'id': 'mother', 'cardType': 'character', 'title': '어머니', 'body': '고향에 산다.'}],
             'relationships': WORLD['relationships'] + [
                 {'id': 'rel-2', 'sourceCardId': 'seoyun', 'targetCardId': 'mother', 'label': '연락함', 'polarity': 'denied'}]}
    fake_content(monkeypatch, world=world)
    seen = fake_agent(monkeypatch, finding(category='setting', refs=['relation:rel-2']))

    service.review(semantic())

    relation = next(s for s in seen['settings'] if s['ref'] == 'relation:rel-2')
    assert relation == {'ref': 'relation:rel-2', 'type': 'relation', 'title': '서윤 → 어머니', 'text': '연락함(아님)'}
    assert 'relation:rel-1' not in [s['ref'] for s in seen['settings']]


@pytest.mark.parametrize('bad', [
    finding(category='setting', refs=['card:secret']),              # 보내지 않은 설정
    finding(category='setting', refs=[]),                            # 근거 없는 확정
    finding(category='repetition', refs=['card:seoyun']),            # Semantic에 Mechanical 분류
])
def test_semantic_findings_without_allowed_evidence_are_errors(monkeypatch, bad):
    fake_content(monkeypatch)
    fake_agent(monkeypatch, bad)
    with pytest.raises(ReviewFailure) as error:
        service.review(semantic())
    assert error.value.status == 502


def test_semantic_suspicion_may_have_no_evidence(monkeypatch):
    fake_content(monkeypatch)
    fake_agent(monkeypatch, finding(category='emotion', status='suspected'))
    assert service.review(semantic()).findings[0].status == 'suspected'


def _bulky_world():
    who = {'id': 'who', 'title': '흰할만', 'body': '북방의 기사.', 'cardType': 'character',
           'semanticMetadata': {'characterDocs': {'soul': '과묵하다.', 'goal': '북방을 지킨다.',
                                                  'episodes': {'1': '1화에 왔다.', '200': '200화의 배신.'}}}}
    ally = {'id': 'ally', 'title': '나루', 'body': '흰할만의 동료.', 'cardType': 'character'}
    later = {'id': 'later', 'title': '미래성', 'body': 'SPOILER_FUTURE_CARD', 'cardType': 'location',
             'semanticMetadata': {'revealFromEpisode': 200}}
    pads = [{'id': f'pad{i}', 'title': f'배경{i}', 'body': '무관한 설정. ' + ('가' * 2000), 'cardType': 'location'} for i in range(40)]
    rels = [{'id': 'rw', 'sourceCardId': 'who', 'targetCardId': 'ally', 'label': '동료'},
            {'id': 'rlater', 'sourceCardId': 'who', 'targetCardId': 'later', 'label': '비밀'}]
    return {**WORLD, 'cards': [who, ally, later, *pads], 'relationships': rels}


def test_a_large_world_review_sends_only_settings_named_in_the_draft_and_drops_other_evidence(monkeypatch):
    body = '흰할만은 웃었다.'
    fake_content(monkeypatch, body=body, world=_bulky_world())
    seen = fake_agent(monkeypatch,
                      finding(quote=body, category='setting', refs=['card:who']),
                      finding(quote=body, category='setting', refs=['card:pad0']))
    result = service.review(semantic())
    refs = [s['ref'] for s in seen['settings']]
    assert 'card:who' in refs and 'relation:rw' in refs
    assert 'card:later' not in refs and not any(ref.startswith('card:pad') for ref in refs)
    blob = json.dumps({'check': seen['check'], 'draft': seen['draft'], 'settings': seen['settings']}, ensure_ascii=False)
    assert len(blob) <= 60000 and '200화의 배신' not in blob and 'SPOILER_FUTURE_CARD' not in blob
    assert [f.evidenceRefs for f in result.findings] == [['card:who']]
    assert f'세계관이 커서 요청과 관련된 설정 {len(seen["settings"])}개만 참고했어요.' in result.gaps
    assert service.DROPPED_FINDINGS.format(count=1) in result.gaps


def test_semantic_accepts_a_published_manuscript_ref_and_not_a_later_episode(monkeypatch):
    body = '흰할만이 웃었다.'
    fake_content(monkeypatch, body=body, manuscripts=[
        {'number': 2, 'versionId': 'v2', 'title': '2화', 'body': '앞에서 흰할만이 웃었다. 그리고 떠났다.'},
        {'number': 9, 'versionId': 'v9', 'title': '9화', 'body': '9화의 배신만 있다. ' + ('가' * 700)},
    ])
    fake_agent(monkeypatch, finding(quote='흰할만이 웃었다.', category='setting', refs=['manuscript:2:0']),
               finding(quote='흰할만이 웃었다.', category='setting', refs=['manuscript:9:0']))
    result = service.review(semantic())
    assert result.findings[0].evidenceRefs == ['manuscript:2:0']
    assert service.DROPPED_FINDINGS.format(count=1) in result.gaps


def test_semantic_on_a_small_world_does_not_trim_settings(monkeypatch):
    fake_content(monkeypatch)
    seen = fake_agent(monkeypatch, finding(category='setting', refs=['card:seoyun']))
    result = service.review(semantic())
    assert [s['ref'] for s in seen['settings']] == ['card:seoyun']
    assert not any('세계관이 커서' in gap for gap in result.gaps)


@pytest.mark.parametrize('world', [{'worldId': 'world-1'}, {'worldId': 'world-1', 'cards': [{'id': 'c'}]}])
def test_semantic_with_malformed_world_read_is_502(monkeypatch, world):
    # 세계관 응답 형식 오류는 처리되지 않은 500이 아니라 정해진 502다(#392).
    fake_content(monkeypatch, world=world)
    fake_agent(monkeypatch)
    with pytest.raises(ReviewFailure) as error:
        service.review(semantic())
    assert (error.value.status, str(error.value)) == (502, service.BAD_CONTENT)


@pytest.mark.parametrize('world', [[], None])
def test_semantic_with_a_world_read_that_is_not_an_object_is_502_not_a_missing_world(monkeypatch, world):
    fake_content(monkeypatch, world=world)
    fake_agent(monkeypatch)
    with pytest.raises(ContentMcpFailure) as error:
        service.review(semantic())
    assert error.value.status == 502


def test_semantic_of_a_fork_without_a_world_of_its_own_uses_the_inherited_original_world(monkeypatch):
    inherited = {**NO_INHERITED, 'worldId': 'world-1', 'upto': 3, 'cards': [{**WORLD['cards'][0], 'semanticMetadata': {'revealFromEpisode': 1}}]}
    calls = fake_content(monkeypatch, linked='other-work', inherited=inherited)
    seen = fake_agent(monkeypatch, finding(category='setting', refs=['card:seoyun']))

    service.review(semantic())

    assert ('work_inherited_world', {'id': WORK, 'upto': '3'}) in calls
    assert 'world_studio_read' not in [tool for tool, _ in calls]
    assert [s['ref'] for s in seen['settings']] == ['card:seoyun']


def test_semantic_without_linked_world_is_409(monkeypatch):
    fake_content(monkeypatch, linked='other-work')
    seen = fake_agent(monkeypatch)
    with pytest.raises(ReviewFailure) as error:
        service.review(semantic())
    assert error.value.status == 409
    assert seen == {}


def test_both_reads_once_runs_semantic_and_mechanical_and_lists_semantic_first(monkeypatch):
    calls = fake_content(monkeypatch, body='비가 왔다. 서윤은 웃엇다.')
    seen = []

    def review(check, draft, settings):
        seen.append((check, len(settings)))
        found = finding(category='setting', refs=['card:seoyun']) if check == 'semantic' else finding()
        usage = {'inputTokens': 10, 'outputTokens': 2}
        return ReviewResult(findings=[found], gaps=[f'{check} 빈 곳']), {'model': 'm', 'providerResponseId': f'resp-{check}', 'usage': usage}

    monkeypatch.setattr(service.agent, 'review', review)
    result = service.review(ReviewRequest(workId=WORK, episode=3, check='both'))

    # 초안·세계관은 한 번만 읽고, 검수 두 개는 각자의 입력(Mechanical은 설정 없음)으로 부른다.
    assert [tool for tool, _ in calls] == ['episode_read', 'world_studio_list', 'world_studio_read', 'work_manuscript_read']
    assert sorted(seen) == [('mechanical', 0), ('semantic', 1)]
    assert result.check == 'both' and [f.category for f in result.findings] == ['setting', 'repetition']
    assert result.gaps == ['semantic 빈 곳', 'mechanical 빈 곳']
    assert result.providerResponseId == 'resp-semantic,resp-mechanical'
    assert (result.usage.inputTokens, result.usage.outputTokens) == (20, 4)


def test_both_still_checks_each_finding_against_its_own_check(monkeypatch):
    fake_content(monkeypatch)

    def review(check, draft, settings):  # Mechanical 결과가 설정 근거를 인용했다
        return ReviewResult(findings=[finding(refs=['card:seoyun'])], gaps=[]), {'model': 'm', 'providerResponseId': 'r', 'usage': None}

    monkeypatch.setattr(service.agent, 'review', review)
    with pytest.raises(ReviewFailure) as error:
        service.review(ReviewRequest(workId=WORK, episode=3, check='both'))
    assert error.value.status == 502


def test_a_finding_whose_quote_is_not_in_the_draft_is_dropped_and_counted_in_gaps(monkeypatch):
    fake_content(monkeypatch)
    fake_agent(monkeypatch, finding(), finding(quote='원고에 없는 문장'), gaps=['날짜 비교 대상 없음'])

    result = service.review(mechanical())

    assert [f.quote for f in result.findings] == ['서윤은 웃엇다.']
    assert result.gaps == ['날짜 비교 대상 없음', service.DROPPED_FINDINGS.format(count=1)]


def test_no_gap_is_added_when_every_finding_is_valid(monkeypatch):
    fake_content(monkeypatch)
    fake_agent(monkeypatch, finding())
    assert service.review(mechanical()).gaps == []


def test_a_model_with_no_findings_is_an_empty_result_not_an_error(monkeypatch):
    fake_content(monkeypatch)
    fake_agent(monkeypatch)
    result = service.review(mechanical())
    assert (result.findings, result.gaps) == ([], [])


def test_both_drops_the_bad_findings_of_one_check_and_counts_the_total(monkeypatch):
    fake_content(monkeypatch)

    def review(check, draft, settings):  # Semantic은 전부 보내지 않은 근거, Mechanical은 맞는 지적
        found = [finding(category='setting', refs=['card:secret']), finding(category='setting', refs=['card:x'])] if check == 'semantic' else [finding()]
        return ReviewResult(findings=found, gaps=[]), {'model': 'm', 'providerResponseId': check, 'usage': None}

    monkeypatch.setattr(service.agent, 'review', review)
    result = service.review(ReviewRequest(workId=WORK, episode=3, check='both'))

    assert [f.category for f in result.findings] == ['repetition']
    assert result.gaps == [service.DROPPED_FINDINGS.format(count=2)]


def both():
    return ReviewRequest(workId=WORK, episode=3, check='both')


def test_both_without_any_world_runs_only_mechanical_once_and_says_why_settings_were_skipped(monkeypatch):
    calls = fake_content(monkeypatch, linked='other-work')
    seen = []

    def review(check, draft, settings):
        seen.append((check, settings))
        usage = {'inputTokens': 10, 'outputTokens': 2}
        return ReviewResult(findings=[finding()], gaps=['날짜 비교 대상 없음']), {'model': 'm', 'providerResponseId': 'resp-m', 'usage': usage}

    monkeypatch.setattr(service.agent, 'review', review)
    result = service.review(both())

    assert [tool for tool, _ in calls] == ['episode_read', 'world_studio_list', 'work_inherited_world']
    assert seen == [('mechanical', [])]
    # 실제로 한 검수만 돌았으므로 응답 check도 mechanical이고, 설정 검수를 못 한 이유와 해결 방법을 기존 gaps에 싣는다.
    assert result.check == 'mechanical' and [f.category for f in result.findings] == ['repetition']
    assert result.gaps == [service.NO_WORLD_GAP, '날짜 비교 대상 없음']
    assert '세계관 탭' in service.NO_WORLD_GAP and '연결된 세계관이 없어' in service.NO_WORLD_GAP
    assert (result.providerResponseId, result.usage.inputTokens, result.usage.outputTokens) == ('resp-m', 10, 2)


def test_both_candidate_review_without_a_world_takes_the_same_mechanical_only_path(monkeypatch):
    fake_content(monkeypatch, linked='other-work')
    seen = fake_agent(monkeypatch, finding())

    result = service.review_candidate(both(), {'body': '비가 왔다.', 'revision': 4}, {'text': '서윤은 웃엇다.'})

    assert seen['check'] == 'mechanical' and seen['draft'] == '비가 왔다.\n\n서윤은 웃엇다.' and seen['settings'] == []
    assert (result.check, result.gaps, result.revision) == ('mechanical', [service.NO_WORLD_GAP], 4)


def test_both_with_an_inherited_world_still_runs_both(monkeypatch):
    inherited = {**NO_INHERITED, 'worldId': 'world-1', 'upto': 3, 'cards': [{**WORLD['cards'][0], 'semanticMetadata': {'revealFromEpisode': 1}}]}
    fake_content(monkeypatch, linked='other-work', inherited=inherited)
    seen = []

    def review(check, draft, settings):
        seen.append(check)
        return ReviewResult(findings=[], gaps=[]), {'model': 'm', 'providerResponseId': check, 'usage': None}

    monkeypatch.setattr(service.agent, 'review', review)
    result = service.review(both())

    assert sorted(seen) == ['mechanical', 'semantic'] and result.check == 'both' and result.gaps == []


@pytest.mark.parametrize('world', [[], None])
def test_both_with_a_world_read_that_is_not_an_object_is_an_error_not_a_mechanical_only_success(monkeypatch, world):
    fake_content(monkeypatch, world=world)
    seen = fake_agent(monkeypatch)
    with pytest.raises(ContentMcpFailure) as error:
        service.review(both())
    assert error.value.status == 502 and seen == {}


def test_both_with_a_malformed_world_is_502_not_a_mechanical_only_success(monkeypatch):
    fake_content(monkeypatch, world={'worldId': 'world-1'})
    seen = fake_agent(monkeypatch)
    with pytest.raises(ReviewFailure) as error:
        service.review(both())
    assert (error.value.status, str(error.value), seen) == (502, service.BAD_CONTENT, {})


def test_both_with_a_failing_world_lookup_is_the_content_failure(monkeypatch):
    def call(tool, arguments):
        if tool == 'episode_read':
            return {'draft': {'title': '3화', 'body': '비가 왔다.', 'revision': 4, 'authorNote': None}}
        raise ContentMcpFailure(503, 'Content MCP 연결 실패')

    monkeypatch.setattr(service.content_mcp, 'call', call)
    seen = fake_agent(monkeypatch)
    with pytest.raises(ContentMcpFailure) as error:
        service.review(both())
    assert error.value.status == 503 and seen == {}

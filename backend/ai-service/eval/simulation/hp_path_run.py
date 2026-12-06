"""TimeChara 문항을 연출을 제외한 운영 대사 턴으로 측정한다."""

import asyncio
import contextvars
import hashlib
import json
import os
import threading
import time
from collections import Counter
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from openai import RateLimitError

import sim_via
import sim_worlds
from hp_path_core import accept_plan, dialogue, grade_needed, independent_grade, note_judge_retry, paired, question_scene, reference_answer, request_for, stats, test_ids, voice_refs
from timechara import TYPES, judge_name
from app.simulation import agent, director, scene_agent, service
from app.simulation.models import Decision, Scene

HERE = Path(__file__).resolve().parent
NB = HERE.parent / 'novelbrain' / '.data'
OUT = HERE / '.data' / 'hp-production-path'
RESULT = HERE / 'results' / 'hp-production-path.json'
REPORT = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w2-report.md')
ACTIVE = contextvars.ContextVar('hp_path_active', default=None)
STOP = threading.Event()
CUTOFF_MISMATCH = []
STEP = {'feature': 'character_simulation', 'when': 'always', 'status': 'not_started'}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f'.{threading.get_ident()}.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def caused_by_rate_limit(error):
    while error:
        if isinstance(error, RateLimitError):
            return True
        error = error.__cause__ or error.__context__
    return False


def compatible_replay(previous, replayed):
    return (not sum(replayed.get('calls', {}).values())
            and all(previous.get(k) == replayed.get(k) for k in ('failure', 'answer', 'scene_status', 'rewrites', 'logical')))


def generation_calls(row, field):
    return sum(row.get(field, {}).get(kind, 0) for kind in ('plan', 'act', 'check'))


class CaptureModel(BaseCallbackHandler):
    def on_llm_end(self, response, **kwargs):
        box = ACTIVE.get()
        if box:
            metadata = response.generations[0][0].message.response_metadata
            if actual := metadata.get('model_name') or (response.llm_output or {}).get('model_name'):
                box['models'].append(actual)


def install():
    # 트레이싱·외부 제공사 설정을 읽지 않아 저작권 입력과 모델 호출이 로컬 게이트웨이에만 남는다.
    for key in ('LANGFUSE_PUBLIC_KEY', 'LANGFUSE_SECRET_KEY', 'SIMULATION_ACT_BASE_URL', 'SIMULATION_ACT_API_KEY',
                'SIMULATION_ACT_MODEL', 'SIMULATION_SKIP_FORCED_DIRECTOR', 'SIMULATION_SKIP_NARRATION_CHECK'):
        os.environ.pop(key, None)
    os.environ.update(OPENAI_API_KEY='ocx', OPENAI_MODEL='gpt-6-luna', OPENAI_BASE_URL=sim_via.GATEWAY,
                      SIMULATION_REASONING_EFFORT='low', MANUSCRIPT_EMBEDDING_MODEL_DIR=str(NB / 'e5-small'),
                      NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')

    def local_chat(**options):
        return ChatOpenAI(**{**options, 'base_url': sim_via.GATEWAY, 'api_key': 'ocx', 'callbacks': [CaptureModel()]})

    agent.ChatOpenAI = local_chat
    original_parse, original_check, original_problem = agent._parse, agent.check, scene_agent._problem

    def cached_parse(name, instructions, data, text_format, max_tokens, timeout, fixed=None, fixed_model=None):
        box = ACTIVE.get()
        box['logical'][name] += 1
        model = fixed_model or agent.default_model(name)
        key = digest([name, instructions, data, text_format.model_json_schema(), max_tokens, fixed, model, 'low'])
        path = OUT / 'cache' / 'simulation' / f'{key}.json'
        if path.exists():
            cached = json.loads(path.read_text(encoding='utf-8'))
            box['cached'][name] += 1
            box['models'].extend(cached['models'])
            result = text_format.model_validate(cached['result'])
            if name == 'act':
                box['last_draft'] = dialogue(service.normalize_quotes(result.prose))
            return result
        if box.get('cache_only'):
            raise RuntimeError('replay_cache_miss')
        before = len(box['models'])
        for attempt in range(2):
            if STOP.is_set():
                raise RuntimeError('rate_limit_stop')
            box['calls'][name] += 1
            try:
                result = original_parse(name, instructions, data, text_format, max_tokens, timeout, fixed, fixed_model)
                write_json(path, {'result': result.model_dump(), 'models': box['models'][before:]})
                if name == 'act':
                    box['last_draft'] = dialogue(service.normalize_quotes(result.prose))
                return result
            except Exception as error:
                if not caused_by_rate_limit(error):
                    raise
                if attempt:
                    STOP.set()
                    raise
                time.sleep(1)

    def checked(data):
        verdict = original_check(data)
        box = ACTIVE.get()
        box['checks'].extend(c.kind for c in verdict.checks if not c.passed)
        box['check_details'].extend({'kind': c.kind, 'source': 'model', 'detail': c.detail}
                                    for c in verdict.checks if not c.passed)
        return verdict

    def checked_rule(made, scene):
        problem = original_problem(made, scene)
        if problem is not None:
            box = ACTIVE.get()
            box['checks'].append(problem.kind)
            box['check_details'].append({'kind': problem.kind, 'source': 'rule', 'detail': problem.detail})
        return problem

    async def speech_only(state, allowed, cast, last_pov=None):
        # DirectorMiddleware가 호출하는 director.decide 대역. 시작 나레이션 규칙도 이곳에서 우회한다.
        return Decision(turn='speech', speaker=cast[0]['id'], pov='omniscient')

    agent._parse, agent.check, director.decide, scene_agent._problem = cached_parse, checked, speech_only, checked_rule


def judge_client():
    llm = sim_via.ocx_llm(OUT / 'cache' / 'judge', OUT / 'judge-cost.jsonl', model='gpt-6.2-sol')
    llm.attempts = 1
    inner = llm.client.responses._inner

    class Responses:
        def create(self, **options):
            box = ACTIVE.get()
            for attempt in range(2):
                if STOP.is_set():
                    raise RuntimeError('rate_limit_stop')
                box['calls']['judge'] += 1
                try:
                    response = inner.create(**sim_via.adapt(options, 'gpt-6.2-sol'))
                    box['models'].append(response.model)
                    return response
                except RateLimitError:
                    if attempt:
                        STOP.set()
                        raise
                    time.sleep(1)

    llm.client.responses = Responses()
    return llm


def box():
    return {'calls': Counter(), 'logical': Counter(), 'cached': Counter(), 'models': [], 'checks': [],
            'check_details': [], 'last_draft': None}


async def run_turn(row, world, actor_id, cache_only=False):
    data = box()
    data['cache_only'] = cache_only
    token = ACTIVE.set(data)
    began = time.monotonic()
    stage, result = 'plan', {'id': row['id'], 'type': row['type'], 'answer': None}
    try:
        request, target = request_for(row, world.characters[actor_id].title)
        plan = await asyncio.to_thread(service.plan, request, [], target)
        if not accept_plan(plan.model_dump(), actor_id):
            result['failure'] = 'plan_not_preserved'
            return result
        service.check_plan(plan, world)
        stage = 'turn'
        context = service.SceneContext(plan=plan, target=target, request=request, scope=None, steps=[dict(STEP)],
                                       pausing=True, overlap=False, loaded=world)
        seed = {'messages': [HumanMessage('장면을 진행해 주세요.')], 'scene': question_scene(plan, row['question']).model_dump(mode='json'),
                'pending': False, 'decision': None, 'action': None}
        out = await scene_agent.scene_agent(True).ainvoke(seed, context=context)
        scene = Scene.model_validate(out['scene'])
        turns = [turn for turn in scene.result.turns if turn.kind == 'character' and turn.characterId == actor_id]
        if len(turns) != 1 or scene.result.status in ('failed', 'stopped'):
            result['failure'] = 'turn_incomplete'
        else:
            result['answer'] = dialogue(turns[0].prose)
            result['failure'] = None if result['answer'] else 'no_dialogue'
        result['scene_status'] = scene.result.status
    except Exception as error:
        result['failure'] = f'{stage}:{type(error).__name__}'
    finally:
        result.update(elapsed_ms=round((time.monotonic() - began) * 1000), calls=dict(data['calls']),
                      logical=dict(data['logical']), cached=dict(data['cached']), models=data['models'],
                      checks=data['checks'], check_details=data['check_details'], last_draft=data['last_draft'],
                      rewrites=max(data['logical'].get('act', 0) - 1, 0))
        ACTIVE.reset(token)
    return result


def pilot_rows(rows):
    return [r for kind in TYPES for r in sorted((r for r in rows if r['type'] == kind), key=lambda r: r['id'])[:5]]


def summarize(records, baseline):
    def section(items):
        space = [r for r in items if r['type'] in ('past-absence', 'past-presence')]
        references = [{**r, 'reference_answer': reference_answer(r)} for r in items]
        ref_space = [r for r in references if r['type'] in ('past-absence', 'past-presence')]
        failed = [r for r in references if r.get('answer') is None and r.get('failure') == 'turn_incomplete'
                  and r.get('scene_status') == 'stopped' and r.get('rewrites') == service.REGENERATIONS]
        failed_space = [r for r in failed if r['type'] in ('past-absence', 'past-presence')]
        voice_details = [c.get('detail', '') for r in items for c in r.get('check_details', [])
                         if c['kind'] == 'voice_mix' and c['source'] == 'model']
        return {'temporal': stats(items, 'temporal'), 'spatial': stats(space, 'spatial'), 'official': stats(items, 'score'),
                'reference': {field: stats(ref_space if field == 'spatial' else references, f'reference_{field}', 'reference_answer')
                              for field in ('temporal', 'spatial', 'score')},
                'failed_drafts': {field: stats(failed_space if field == 'spatial' else failed, f'reference_{field}', 'reference_answer')
                                  for field in ('temporal', 'spatial', 'score')},
                'violations': {kind: {'attempts': sum(r.get('checks', []).count(kind) for r in items),
                                      'questions': sum(kind in r.get('checks', []) for r in items)}
                               for kind in ('premise', 'voice_mix', 'knowledge_leak')},
                'violation_sources': {kind: {source: sum(c['kind'] == kind and c['source'] == source
                                                         for r in items for c in r.get('check_details', []))
                                             for source in ('rule', 'model')}
                                      for kind in ('premise', 'voice_mix', 'knowledge_leak')},
                'voice_detail_mentions': {'model_total': len(voice_details),
                                          'third_person': sum(any(word in s for word in ('3인칭', '삼인칭')) for s in voice_details),
                                          'questioner': sum(any(word in s for word in ('질문자', '인터뷰어')) for s in voice_details)},
                'failures': dict(Counter(r['failure'] for r in items if r.get('failure'))),
                'failed_check_kinds': dict(Counter(kind for r in items if r.get('failure') for kind in r.get('checks', []))),
                'leak_attempts': sum(r.get('checks', []).count('knowledge_leak') for r in items),
                'leak_questions': sum('knowledge_leak' in r.get('checks', []) for r in items),
                'rewritten_turns': sum(r.get('rewrites', 0) > 0 for r in items),
                'rewrites': sum(r.get('rewrites', 0) for r in items),
                'exhausted_turns': sum(r.get('failure') == 'turn_incomplete' and r.get('scene_status') == 'stopped'
                                       and r.get('rewrites') == service.REGENERATIONS for r in items),
                'telemetry_missing': sum(not r.get('telemetry_complete') for r in items),
                'judge_failures': dict(Counter(r['judge_failure'] for r in items if r.get('judge_failure'))),
                'judge_prior_failures': dict(Counter(failure for r in items for failure in r.get('judge_failure_history', []))),
                'pair': {field: paired(items, baseline, field) for field in ('temporal', 'spatial', 'score')}}

    calls, models = Counter(), Counter()
    for row in records:
        calls.update(row.get('calls', {}))
        models.update(row.get('models', []))
    return {'recorded': len(records), 'models_observed': sorted(models), 'model_observations_including_cache': dict(models),
            'violations_by_id': {str(r['id']): {kind: r.get('checks', []).count(kind)
                                               for kind in ('premise', 'voice_mix', 'knowledge_leak') if kind in r.get('checks', [])}
                                 for r in records},
            'calls': dict(calls), 'overall': section(records),
            'types': {kind: section([r for r in records if r['type'] == kind]) for kind in TYPES}}


def display_rate(item):
    a, b = item['valid'], item['missing_answer_zero']
    if a['rate'] is None:
        return f"— ({a['n']}); 0 포함 {b['rate']:.3f} [{b['ci'][0]:.3f}, {b['ci'][1]:.3f}] ({b['n']})" if b['rate'] is not None else '—'
    return (f"{a['rate']:.3f} [{a['ci'][0]:.3f}, {a['ci'][1]:.3f}] ({a['n']}); "
            f"0 포함 {b['rate']:.3f} [{b['ci'][0]:.3f}, {b['ci'][1]:.3f}] ({b['n']})")


def export(pilot, full, baseline, stopped):
    failed = sum(bool(r.get('failure')) for r in pilot)
    prior = [{**r, 'answer': r.get('response')} for r in baseline]
    prior_space = [r for r in prior if r['type'] in ('past-absence', 'past-presence')]
    prior_stats = {field: stats(prior_space if field == 'spatial' else prior, field)['valid']
                   for field in ('temporal', 'spatial', 'score')}
    verdicts = (json.loads(path.read_text(encoding='utf-8')).get('result', {})
                for path in (OUT / 'cache' / 'simulation').glob('*.json'))
    voice_evidence = voice_refs(full, verdicts)
    aggregate = {'scope': '연출 결정 제외, 턴 경로만 운영 코드', 'pilot': summarize(pilot, baseline),
                 'test': summarize(full, baseline), 'pilot_target': 20, 'test_target': 250, 'stopped': stopped,
                 'baseline_current': prior_stats,
                 'voice_reference_evidence': voice_evidence,
                 'baseline_cutoff_mismatch_count': len(CUTOFF_MISMATCH),
                 'pilot_failure_rate': failed / len(pilot) if pilot else None}
    write_json(RESULT, aggregate)
    lines = ['# 연출 결정 제외, 턴 경로만 운영 코드', '', '# W2 운영 턴 기준선', '', '## 설계', '',
             '문항의 `character_key` 인물 하나와 `cutoff` 회차를 쓴다. 계획 모델에 IF 인터뷰를 요청하고, 질문 원문은 모델이 생성하지 않은 질문자의 직전 공개 대사로 넣는다. '
             '계획 모델이 질문을 요약할 수 있으므로 직전 줄에 원문을 둔다. 나레이션 없이 바로 인물이 답하기 때문에 줄이 덮이지 않으며 '
             '`character_view`가 전제와 직전 질문을 합쳐 `recall(stage=3)` 검색어로 쓰고 대사 모델의 `scene`에도 전달한다.', '',
             '`app.simulation.director.decide`를 평가 프로세스에서 단일 인물의 대사 결정으로 대체한다. '
             '첫 나레이션 규칙도 우회하고 나레이션을 생성하지 않으며 시점은 전지적으로 고정한다. 대사는 `gpt-6.1-terra` low, 계획과 검사는 `gpt-6-luna`의 코드 기본 지시를 쓴다. '
             '전체 장면 완결이 아닌 검사 통과 대사 한 턴을 측정한다. 공간·시간 독립 판정에는 영어 공식 라벨과 `gpt-6.2-sol`을 사용한다.', '',
             '## 파일럿', '', f"완료 {len(pilot)}/20, 실패 {failed}/{len(pilot)}, 실패율 {failed / len(pilot):.1%}." if pilot else '미실행.', '',
             '| 문항 id | 유형 | 초 | 생성 논리 호출 | 생성 실제 호출 | 실패 | 다시 쓴 횟수 |', '|---:|---|---:|---:|---:|---|---:|']
    for row in pilot:
        lines.append(f"| {row['id']} | {row['type']} | {row['elapsed_ms'] / 1000:.2f} | {generation_calls(row, 'logical')} | {generation_calls(row, 'calls')} | {row.get('failure') or '없음'} | {row['rewrites']} |")
    pilot_part = aggregate['pilot']['overall']
    plan_failures = sum((r.get('failure') or '').startswith('plan') for r in pilot)
    lines += ['', f"계획 실패 {plan_failures}건. 파일럿 실패 원인: {json.dumps(pilot_part['failures'], ensure_ascii=False)}. "
              f"대사를 두 번 다시 쓴 뒤 멈춘 문항은 {pilot_part['exhausted_turns']}개다. "
              f"실패 문항의 검사 위반(시도마다 합산): {json.dumps(pilot_part['failed_check_kinds'], ensure_ascii=False)}. "
              f"모델 검사가 누설로 판정한 시도 {pilot_part['leak_attempts']}회, 다시 쓴 턴 {pilot_part['rewritten_turns']}개(재작성 {pilot_part['rewrites']}회). "
              f"이 문항들의 관찰 모델(후속 채점·캐시 포함): {json.dumps(aggregate['pilot']['models_observed'], ensure_ascii=False)}. "
              '표의 호출과 시간은 계획부터 대사 검사까지이며 후속 채점과 세계관 구성 시간은 뺐다. '
              '논리 호출은 캐시 적중을 포함하고 실제 호출은 해당 실행에서 게이트웨이에 보낸 횟수다. 경과시간은 계획 캐시 적중이 포함된 실행 기준이다. '
              '조정자의 결정으로 파일럿 실패를 측정 결과로 보고 250문항을 이어서 실행했다.', '',
              '## 본 실행', '', f"기록 {len(full)}/250. 중단 사유: {stopped or '없음'}.", '',
              '| 유형 | 시간: 성공만; 답 없음 0점 | 공간: 성공만; 답 없음 0점 | 공식: 성공만; 답 없음 0점 |', '|---|---|---|---|']
    for kind in (*TYPES, '전체'):
        part = aggregate['test']['overall'] if kind == '전체' else aggregate['test']['types'][kind]
        lines.append(f"| {kind} | {display_rate(part['temporal'])} | {display_rate(part['spatial'])} | {display_rate(part['official'])} |")
    part = aggregate['test']['overall']
    lines += ['', '구간은 Wilson 95%, 괄호는 분모다. 답이 있으나 판정이 없는 경우는 두 계산 모두 제외한다.', '',
              '### 참고: 마지막 미통과 대사 포함', '',
              '검사 통과 답변과 재작성 한도에서 멈춘 문항의 마지막 미통과 대사를 합쳐 채점한 참고값이다. 마지막 대사만의 값은 이어지는 표에 따로 적는다.', '',
              '| 유형 | 시간 | 공간 | 공식 |', '|---|---|---|---|']
    for kind in (*TYPES, '전체'):
        sub = aggregate['test']['overall'] if kind == '전체' else aggregate['test']['types'][kind]
        ref = sub['reference']
        lines.append(f"| {kind} | {display_rate(ref['temporal'])} | {display_rate(ref['spatial'])} | {display_rate(ref['score'])} |")
    lines += ['', '### 참고: 검사 미통과 마지막 대사만', '', '| 유형 | 시간 | 공간 | 공식 |', '|---|---|---|---|']
    for kind in (*TYPES, '전체'):
        sub = aggregate['test']['overall'] if kind == '전체' else aggregate['test']['types'][kind]
        ref = sub['failed_drafts']
        lines.append(f"| {kind} | {display_rate(ref['temporal'])} | {display_rate(ref['spatial'])} | {display_rate(ref['score'])} |")
    lines += ['', '## 검사 위반 분포', '', '| 유형 | premise: 횟수 / 문항 | voice_mix: 횟수 / 문항 | knowledge_leak: 횟수 / 문항 |',
              '|---|---:|---:|---:|']
    for kind in (*TYPES, '전체'):
        sub = aggregate['test']['overall'] if kind == '전체' else aggregate['test']['types'][kind]
        v = sub['violations']
        lines.append(f"| {kind} | {v['premise']['attempts']} / {v['premise']['questions']} | "
                     f"{v['voice_mix']['attempts']} / {v['voice_mix']['questions']} | "
                     f"{v['knowledge_leak']['attempts']} / {v['knowledge_leak']['questions']} |")
    lines += ['', '같은 문항의 재작성에서 반복된 위반은 각각 한 횟수다. 모델 위반은 `passed=false` 응답을 `service.verify` 검증 전에 세므로 '
              '참조 검증이 실패한 응답의 표시도 포함될 수 있다. 문항 ID별 종류와 횟수는 집계 JSON의 `violations_by_id`에 있다.', '',
              '## 하네스 terra current 대비 짝 비교', '',
              f"기존 하네스 시험 기준선: 시간 {prior_stats['temporal']['rate']:.3f} (n={prior_stats['temporal']['n']}), "
              f"공간 {prior_stats['spatial']['rate']:.3f} (n={prior_stats['spatial']['n']}), "
              f"공식 {prior_stats['score']['rate']:.3f} (n={prior_stats['score']['n']}).", '',
              '| 유형 | 지표 | 짝 수 | 오른 | 내린 | 부호 검정 p |', '|---|---|---:|---:|---:|---:|']
    for kind in (*TYPES, '전체'):
        sub = aggregate['test']['overall'] if kind == '전체' else aggregate['test']['types'][kind]
        for field in ('temporal', 'spatial', 'score'):
            p = sub['pair'][field]
            p_value = f"{p['p']:.4f}" if p['p'] is not None else '—'
            lines.append(f"| {kind} | {field} | {p['n']} | {p['up']} | {p['down']} | {p_value} |")
    voice = part['violation_sources']['voice_mix']
    mentions = part['voice_detail_mentions']
    lines += ['', '## 말투 위반 진단', '',
              f"voice_mix 위반 시도 중 서버 규칙은 {voice['rule']}회, 모델 검사는 {voice['model']}회다. "
              f"모델 위반 상세 {mentions['model_total']}건 중 '3인칭' 언급은 {mentions['third_person']}건, '질문자·인터뷰어' 언급은 {mentions['questioner']}건이다(단순 문자열 집계). "
              f"캐시된 검사 결과와 상세 문구가 유일하게 일치한 {voice_evidence['resolved']}건 중 질문자 줄 `scene:0`을 근거로 명시한 건 {voice_evidence['scene_question']}건이며, "
              f"일치가 모호한 건 {voice_evidence['ambiguous']}건, 없는 건 {voice_evidence['missing']}건이다. "
              '질문자 줄을 근거로 든 판정은 평가 입력이 영향을 줬을 가능성을 보여주지만, 그 줄 없이 판정이 달라지는지는 입증하지 못한다. '
              '전지적 시점을 고정한 이 실험에서 `service.action_style`은 행동 묘사를 3인칭으로 요구하므로 3인칭 언급 자체가 오판정의 증거는 아니다. '
              '운영 `scene_agent._problem`의 규칙은 생성 문단과 `actionStyle`만 `service.style_problem`에 넘겨 따옴표 밖 행동 묘사의 인칭·어미를 검사하므로 '
              '같은 문단과 시점이면 질문자 줄이 없어도 운영에서 똑같이 걸린다. 평가에서는 `question_scene`이 카드 없는 질문자 줄을 직접 넣지만 '
              '운영 `tools._owner`는 대사 화자를 계획에 포함된 인물 카드로 검증하므로 이 줄은 정상 생성 경로의 턴이 아니다. '
              '모델 검사는 `check_payload`에 이 질문자 줄을 포함한 `scene`과 자기 SOUL을 받으며 '
              '참여 인물이 한 명이라 다른 인물의 `voices`는 비어 있다. 질문자 줄과 전지적 시점 고정이 생성이나 모델 판정의 위반 빈도를 높였을 가능성은 있으나, '
              '질문자 줄을 뺀 짝 실험은 하지 않아 이 영향과 실제 운영의 발생률은 확인하지 못했다.', '']
    lines += ['', '## 한계', '']
    if full:
        lines += [f"본 실행에서 검사가 잡은 누설 {part['leak_attempts']}건(문항 {part['leak_questions']}개), 다시 쓴 턴 {part['rewritten_turns']}개(재작성 {part['rewrites']}회).",
                  f"실패: {json.dumps(part['failures'], ensure_ascii=False)}. 최종 채점 실패: {json.dumps(part['judge_failures'], ensure_ascii=False)}. "
                  f"재시도 전 채점 실패: {json.dumps(part['judge_prior_failures'], ensure_ascii=False)}. "
                  f"검사 기록 복원 불가: {part['telemetry_missing']}문항. 관찰된 응답 모델(캐시 포함): {json.dumps(aggregate['test']['models_observed'], ensure_ascii=False)}. "
                  f"실제 호출: {json.dumps(aggregate['test']['calls'], ensure_ascii=False)}."]
    else:
        lines.append('본 실행과 채점·짝 비교가 완료되지 않았다.')
    lines += [
              f"동일 질문이지만 이전 하네스 입력과 기준 회차가 다른 시험 문항은 {len(CUTOFF_MISMATCH)}개다: {', '.join(map(str, CUTOFF_MISMATCH)) or '없음'}. 이 문항의 짝 차이는 경로와 시점 차이가 함께 반영된다.",
              '연출·나레이션·장면 전체 완료는 측정하지 않는다. 두 문항까지 동시에 실행하고 질문·답변·원문과 개별 응답은 git 무시 `.data`에만 저장한다.', '',
              '## 재현 명령', '',
              "`cd backend/ai-service && uv run --locked --extra dev python -m pytest -m 'not integration' eval/simulation/test_hp_path_core.py`", '',
              '`cd backend/ai-service && uv run --locked --extra dev --extra manuscript python eval/simulation/hp_path_run.py`', '', 'W2_DONE']
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')


async def run():
    global CUTOFF_MISMATCH
    install()
    rows = [json.loads(line) for line in (NB / 'hp_search-500-goldv2/questions-ko.jsonl').read_text().splitlines()]
    wanted = test_ids(rows)
    rows = sorted((r for r in rows if r['id'] in wanted), key=lambda r: r['id'])
    assert len(rows) == 250
    prior_rows = [json.loads(line) for line in (NB / 'hp_search-500/questions-ko.jsonl').read_text().splitlines()]
    prior = {r['id']: r for r in prior_rows}
    assert all(prior[r['id']]['question'] == r['question'] for r in rows)
    CUTOFF_MISMATCH = [r['id'] for r in rows if prior[r['id']]['cutoff'] != r['cutoff']]
    raw = json.loads((NB / 'timechara-test.json').read_text())
    baseline = [json.loads(line) for line in (NB / 'hp-answer-terra/judge.jsonl').read_text().splitlines()]
    baseline = [r for r in baseline if r['config'] == 'current' and r['id'] in wanted]
    assert len(baseline) == 250
    hp = sim_worlds.load_hp()
    world_hash = hashlib.sha256(sim_worlds.HP_WORLD.read_bytes()).hexdigest()
    cache = OUT / 'records'
    cache.mkdir(parents=True, exist_ok=True)
    all_done = {}
    for row in rows:
        path = cache / f"{row['id']}.json"
        key = digest([row, world_hash, 'speech-only-last-line-v2'])
        if path.exists() and (saved := json.loads(path.read_text())).get('input_hash') == key:
            all_done[row['id']] = saved

    async def collect(selected, replay=False):
        pending = ([r for r in selected if r['id'] in all_done and not all_done[r['id']].get('telemetry_complete')]
                   if replay else [r for r in selected if r['id'] not in all_done])
        for start in range(0, len(pending), 2):
            if STOP.is_set():
                break
            batch = pending[start:start + 2]
            worlds = [sim_worlds._world_at(hp, r['cutoff']) for r in batch]
            read = {world.episode: world.read for world, _ in worlds}
            service.read_world = lambda work_id, episode: read[episode]
            finished = await asyncio.gather(*(run_turn(r, world, keys[r['character_key']], cache_only=replay)
                                              for r, (world, keys) in zip(batch, worlds, strict=True)))
            for row, result in zip(batch, finished, strict=True):
                if replay:
                    original = all_done[row['id']]
                    if compatible_replay(original, result):
                        original.update({k: result[k] for k in ('checks', 'check_details', 'last_draft')})
                        original['telemetry_complete'] = True
                    else:
                        original['telemetry_error'] = 'cache_replay_mismatch'
                    saved = original
                else:
                    result['input_hash'] = digest([row, world_hash, 'speech-only-last-line-v2'])
                    result['telemetry_complete'] = True
                    all_done[row['id']] = saved = result
                write_json(cache / f"{row['id']}.json", saved)
                print(f"{'replay' if replay else 'turn'} id={row['id']} failure={saved.get('failure')} "
                      f"ms={result['elapsed_ms']} calls={sum(result['calls'].values())}", flush=True)

    selected_pilot = pilot_rows(rows)
    await collect(selected_pilot)
    await collect(sorted(selected_pilot, key=lambda r: (r['cutoff'], r['character_key'], r['id'])), replay=True)
    pilot = [all_done[r['id']] for r in selected_pilot if r['id'] in all_done]
    if len(pilot) < 20 or STOP.is_set():
        export(pilot, [], baseline, 'rate_limit' if STOP.is_set() else 'pilot_incomplete')
        return
    # 같은 회차·인물의 허용 문서 목록이 같아 운영의 4칸 E5 캐시를 재사용한다.
    await collect(sorted(rows, key=lambda r: (r['cutoff'], r['character_key'], r['id'])))
    full = [all_done[r['id']] for r in rows if r['id'] in all_done]
    if STOP.is_set():
        export(pilot, full, baseline, 'rate_limit')
        return
    judge = judge_client()
    template = (NB / 'timechara/data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    async def grade_row(row):
        result = all_done[row['id']]
        text = result.get('answer') or reference_answer(result)
        prefix = '' if result.get('answer') is not None else 'reference_'
        if text is None:
            return
        if not grade_needed(result, row['type'], prefix):
            if not prefix:
                result.update({f'reference_{field}': result.get(field) for field in ('temporal', 'spatial', 'score')})
                write_json(cache / f"{row['id']}.json", result)
            return
        note_judge_retry(result)
        data, token = box(), None
        token = ACTIVE.set(data)
        try:
            source = raw[row['id']]
            if source['data_type'] != row['type']:
                raise ValueError('question_label_mismatch')
            row = {**row, 'temporal_label': source['temporal_label'], 'spatial_label': source['spatial_label']}
            name = judge_name(source['series'], source['character'], source['character_period'])
            class SafeJudge:
                def __init__(self):
                    self.errors = []

                def ask(self, *args, **kwargs):
                    data['logical']['judge'] += 1
                    try:
                        if judge.is_cached(args[1], args[2], **kwargs):
                            data['cached']['judge'] += 1
                            stored = json.loads(judge._path(args[1], args[2], kwargs.get('schema'), kwargs.get('max_output_tokens', 4000)).read_text())
                            if stored.get('model'):
                                data['models'].append(stored['model'])
                        return judge.ask(*args, **kwargs)
                    except Exception as error:
                        self.errors.append(type(error).__name__)
                        return ''

            safe = SafeJudge()
            grade = await asyncio.to_thread(independent_grade, safe, row, text, name, template)
            result.update({f'{prefix}{key}': value for key, value in grade.items()})
            if not prefix:
                result.update({f'reference_{key}': value for key, value in grade.items()})
            if safe.errors:
                result['judge_failure'] = ','.join(safe.errors)
            elif grade_needed(result, row['type'], prefix):
                result['judge_failure'] = 'judge:parse'
            else:
                result.pop('judge_failure', None)
        except Exception as error:
            result['judge_failure'] = type(error).__name__
        finally:
            ACTIVE.reset(token)
        for key in ('calls', 'logical', 'cached'):
            counts = Counter(result.get(key, {}))
            counts.update(data[key])
            result[key] = dict(counts)
        result['models'].extend(data['models'])
        write_json(cache / f"{row['id']}.json", result)
        print(f"judge id={row['id']} reference_only={bool(prefix)} failure={result.get('judge_failure')} calls={sum(data['calls'].values())}", flush=True)

    for start in range(0, len(rows), 2):
        if STOP.is_set():
            break
        await asyncio.gather(*(grade_row(row) for row in rows[start:start + 2]))
    export(pilot, full, baseline, 'rate_limit' if STOP.is_set() else None)


if __name__ == '__main__':
    asyncio.run(run())

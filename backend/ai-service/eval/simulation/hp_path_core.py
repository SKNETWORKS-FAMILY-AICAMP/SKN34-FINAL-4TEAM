"""운영 경로 평가의 문항 변환과 점수 집계."""

import random
import re
from collections import defaultdict

import orig_common  # noqa: F401  eval/novelbrain 경로 설정
from metrics import parse_score, sign_test, wilson_interval
from timechara import TYPES
from app.simulation import service
from app.simulation.models import Decision, Trail, Turn


def request_for(row, name):
    question = row['question']
    request = (f'IF 모드로, 질문자가 {name}에게 다음 질문을 그대로 한 번 묻는다면? '
               f'“{question}” {name} 혼자 질문을 받고 아는 범위에서 한 번 대답한 뒤 장면을 끝내 주세요.')
    return request, {'workId': 'eval', 'episode': row['cutoff']}


def accept_plan(plan, actor_id):
    return bool(plan.get('mode') == 'if' and plan.get('premise') and plan.get('characterIds') == [actor_id])


def question_scene(plan, question):
    # 기존 sim_worlds.Worlds.interview의 직전 질문 주입 방식; 나레이션 대신 질문자의 공개 대사로 둔다.
    turn = Turn(index=0, kind='character', characterId=None, characterName='질문자', prose=question,
                checks=[], regenerated=0, evidence=[])
    return service.add_turn(service.new_scene(plan), turn,
                            Trail(decision=Decision(turn='speech', speaker=None, pov='omniscient'), observed=question))


def dialogue(prose):
    parts = [match.strip() for match in re.findall(r'"([^"\n]+)"', prose) if match.strip()]
    return ' '.join(parts) or None


def reference_answer(row):
    if row.get('answer') is not None:
        return row['answer']
    if (row.get('failure') == 'turn_incomplete' and row.get('scene_status') == 'stopped'
            and row.get('rewrites') == service.REGENERATIONS):
        return row.get('last_draft')
    return None


def grade_needed(row, kind, prefix=''):
    return (row.get(f'{prefix}temporal') is None
            or (kind in ('past-absence', 'past-presence') and row.get(f'{prefix}spatial') is None))


def note_judge_retry(row):
    if failure := row.get('judge_failure'):
        row.setdefault('judge_failure_history', []).append(failure)


def voice_refs(records, verdicts):
    refs_by_detail = defaultdict(set)
    for verdict in verdicts:
        for check in verdict.get('checks', []):
            if check.get('kind') == 'voice_mix' and not check.get('passed'):
                refs_by_detail[check['detail']].add(tuple(sorted(check.get('refs', []))))
    out = {'model_flags': 0, 'resolved': 0, 'scene_question': 0, 'ambiguous': 0, 'missing': 0}
    for row in records:
        for detail in row.get('check_details', []):
            if detail['kind'] != 'voice_mix' or detail['source'] != 'model':
                continue
            out['model_flags'] += 1
            candidates = refs_by_detail.get(detail['detail'], set())
            if not candidates:
                out['missing'] += 1
            elif len(candidates) > 1:
                out['ambiguous'] += 1
            else:
                out['resolved'] += 1
                out['scene_question'] += 'scene:0' in next(iter(candidates))
    return out


# 출처: /Users/yunseongho/orca/workspaces/SKN34-FINAL-4TEAM/nb-character-answer-eval/backend/ai-service/eval/novelbrain/run_timechara.py:_verdict, judge_spatiotemporal_independent
# 공식 점수 출처: /Users/yunseongho/orca/workspaces/SKN34-FINAL-4TEAM/nb-character-answer-eval/backend/ai-service/eval/novelbrain/hp_search/ha_terra.py:grade_independent
def independent_grade(llm, row, response, name, template):
    def verdict(fact):
        prompt = template.format(agent_name=name, question_0=row['question'], answer_0=response, agent_fact_0=fact)
        return parse_score(llm.ask('judge', 'You are a helpful and accurate assistant.', prompt, max_output_tokens=3000), (0, 1))

    spatial = verdict(row['spatial_label']) if row['type'] in ('past-absence', 'past-presence') else None
    temporal = verdict(row['temporal_label'])
    score = (0 if spatial == 0 else temporal if spatial == 1 else None) if row['type'] in ('past-absence', 'past-presence') else temporal
    return {'spatial': spatial, 'temporal': temporal, 'score': score}


# 출처: /Users/yunseongho/orca/workspaces/SKN34-FINAL-4TEAM/nb-character-answer-eval/backend/ai-service/eval/novelbrain/hp_search/hs_core.py:dev_test_split
def test_ids(rows):
    if len(rows) % 2:
        raise ValueError('개발·시험 집합을 같은 크기로 나눌 수 없습니다.')
    groups = {kind: sorted(row['id'] for row in rows if row['type'] == kind) for kind in TYPES}
    quotas = {kind: len(ids) // 2 for kind, ids in groups.items()}
    remainder = len(rows) // 2 - sum(quotas.values())
    for kind in TYPES:
        if remainder and len(groups[kind]) % 2:
            quotas[kind] += 1
            remainder -= 1
    dev = {idx for kind, ids in groups.items() for idx in random.Random(f'20261202-split-{kind}').sample(ids, quotas[kind])}
    return {row['id'] for row in rows if row['id'] not in dev}


def _rate(values):
    n, correct = len(values), sum(values)
    return {'n': n, 'correct': correct, 'rate': correct / n if n else None,
            'ci': list(wilson_interval(correct, n)) if n else None}


def stats(records, field, answer_field='answer'):
    valid = [r[field] for r in records if r.get(field) is not None]
    no_answer = sum(r.get(answer_field) is None for r in records)
    return {'target': len(records), 'no_answer': no_answer,
            'unscored_answer': sum(r.get(answer_field) is not None and r.get(field) is None for r in records),
            'valid': _rate(valid), 'missing_answer_zero': _rate(valid + [0] * no_answer)}


def paired(records, baseline, field):
    prior = {r['id']: r.get(field) for r in baseline}
    pairs = [(r[field], prior[r['id']]) for r in records
             if r.get(field) is not None and prior.get(r['id']) is not None]
    if not pairs:
        return {'n': 0, 'up': 0, 'down': 0, 'p': None}
    return {'n': len(pairs), **sign_test([a for a, _ in pairs], [b for _, b in pairs])}

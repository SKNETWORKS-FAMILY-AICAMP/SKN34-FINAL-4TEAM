"""W7의 원고 근거와 기존 s3 문맥을 모델 호출 없이 재구성한다."""

import hashlib
import json
from collections import Counter

import kq_run as audit
import kt_run
import kv_analyze
from ko_diagnose import evidence_in_context, find_passages
from kt_common import KT
from kt_context import item_episode, item_kind
from run_timechara import GEN_TOKENS, context_message

V2C = KT / 'v2c'
ORACLE = V2C / 'oracle'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    audit.QUALITY = ORACLE
    audit.write_json(path, data)


def quotes_of(row):
    detail = row['evidence_detail']
    return [detail['event_quote'], detail['scene_quote'], *(fact['quote'] for fact in detail['facts'])]


def generation_key(row, context):
    text = context_message(row['question'], [item['text'] for item in context['items']])
    request = ['v2-gen', row['id'], 'gpt-6.1-terra', 'low',
               kt_run.ko_system_prompt(row['character'], row['cutoff']), text, GEN_TOKENS]
    return hashlib.sha256(json.dumps(request, ensure_ascii=False).encode()).hexdigest()


def cache_matches(row, context, previous, cache_dir=V2C / 'answers' / 'cache'):
    path = cache_dir / f'{generation_key(row, context)}.json'
    return path.exists() and read(path).get('result') == previous.get('response')


def prepare():
    ORACLE.mkdir(parents=True, exist_ok=True)
    rows = read(V2C / 'questions.json')
    works = {wid: read(KT / 'works' / wid / 'work.json') for wid in sorted({r['work'] for r in rows})}
    previous = read(V2C / 'answers' / 'rows-v2-pilot.json')
    print('원고 벡터 지문 확인 및 문맥 재구성 시작', flush=True)
    data = kv_analyze.data_readonly(works)
    contexts = kt_run.build_contexts(rows, data)
    output = {}
    for row in rows:
        wid, qid = row['work'], row['id']
        source = next(e['text'] for e in works[wid]['episodes'] if e['number'] == row['event_episode'])
        quotes = quotes_of(row)
        passages = find_passages(source, quotes)
        world = data[wid]['world']
        lookup = {'chunk': {c['id']: c['episode'] for c in data[wid]['chunks']}, 'when': world['when'],
                  'reveal': {c.id: c.revealFromEpisode for c in world['cards'] if c.revealFromEpisode}}
        ctx = contexts[row['idx']]
        s3 = ctx['s3']
        output[qid] = {'s3': s3, 'link_bm25': ctx['link_bm25'], 'passages': passages,
                       'reproduced': cache_matches(row, s3, previous.get(f'{qid}:s3', {})),
                       'evidence': evidence_in_context(s3['items'], quotes, passages, row['event_episode'], lookup),
                       'same_episode': any(item_episode(item['ref'], lookup) == row['event_episode'] for item in s3['items']),
                       'kinds': dict(Counter(item_kind(item['ref']) for item in s3['items']))}
    write(ORACLE / 'contexts.json', output)
    print(f"문맥 {len(output)}건 · 기존 응답 캐시 일치 {sum(x['reproduced'] for x in output.values())}건 · "
          f"문단 상한 없음 · 최장 문항별 합계 {max(sum(map(len, x['passages'])) for x in output.values())}자", flush=True)


if __name__ == '__main__':
    prepare()

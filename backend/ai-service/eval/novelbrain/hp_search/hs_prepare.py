"""TimeChara 문항을 고정 세계관의 회차·인물에 연결하고 번역한다."""
import ast
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / 'simulation')]
for key in list(os.environ):
    if key.startswith('LANGFUSE_') or key == 'OPENAI_BASE_URL':
        os.environ.pop(key)

from pydantic import BaseModel  # noqa: E402
from hs_core import SEED, map_question, stratified_sample  # noqa: E402
from sim_via import MODEL, ocx_llm  # noqa: E402
from timechara import parse_tables  # noqa: E402

DATA = HERE.parent / '.data'
DATASET = os.environ.get('HP_SEARCH_DATASET', '150')
if DATASET not in ('150', '500'):
    raise ValueError('HP_SEARCH_DATASET은 150 또는 500이어야 합니다.')
OUT = DATA / ('hp_search-500' if DATASET == '500' else 'hp_search')
VERSION = 'hp-search-v1'
TRANSLATE_PROMPT = ('당신은 평가용 번역자다. 이름표의 한국어 표기와 별칭을 우선하여 질문과 사건 요약을 한국어로 충실히 번역하라. '
                    '정보를 추가하거나 질문에 답하지 말고, question과 summary만 반환하라.')
JUDGE_PROMPT = ('사건 요약과 후보 근거를 각각 대조하라. 후보가 이 사건을 직접 서술하거나 직접 뒷받침할 때만 relevant=true다. '
                '단순 인물 언급, 같은 장소, 추측이나 일반 배경은 false다. 입력의 각 id를 한 번씩 판단하고 반환하라.')


class Translation(BaseModel):
    question: str
    summary: str


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def save_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records), encoding='utf-8')
    temp.replace(path)


def llm_client():
    OUT.mkdir(parents=True, exist_ok=True)
    return ocx_llm(OUT / 'cache', OUT / 'cost.jsonl', model=MODEL)


def names(row, world):
    cards = {c['key']: c for c in world['cards']}
    participants = ast.literal_eval(row['participants'])
    if not isinstance(participants, list):
        raise ValueError('participants')
    mapping = {}
    for english in dict.fromkeys([row['character'], *participants]):
        key = world['english'].get(english)
        card = cards.get(key)
        if card:
            mapping[english] = {'key': key, 'title': card['title'], 'aliases': card.get('aliases', [])}
    return participants, mapping


def prepare():
    world = json.loads((DATA / 'hp/hq/world-hq.json').read_text(encoding='utf-8'))
    source_path = DATA / ('timechara-test.json' if DATASET == '500' else 'timechara/valid.json')
    source = json.loads(source_path.read_text(encoding='utf-8'))
    tables = parse_tables((DATA / 'timechara/utils.py').read_text(encoding='utf-8'))
    rows = (stratified_sample(source, world, tables) if DATASET == '500' else
            [dict(row, idx=i) for i, row in enumerate(source) if row['series'] == 'harry_potter'])
    OUT.mkdir(parents=True, exist_ok=True)
    with source_path.open('rb') as file:
        source_hash = hashlib.file_digest(file, 'sha256').hexdigest()
    (OUT / 'sample.json').write_text(json.dumps({'dataset': DATASET, 'seed': SEED if DATASET == '500' else None,
                                                 'source_sha256': source_hash, 'selected_ids': [row['idx'] for row in rows]}))
    client = llm_client()

    def translate(row):
        mapped = map_question(row, world, tables)
        try:
            participants, mapping = names(row, world)
            request = json.dumps({'names': mapping, 'question': row['question'], 'summary': row['event_summary']}, ensure_ascii=False)
            response = client.ask('translation', TRANSLATE_PROMPT, request, schema=Translation, max_output_tokens=1600)
            if not response.question.strip() or not response.summary.strip():
                raise ValueError('empty')
            return {'id': row['idx'], 'type': row['data_type'], 'fake': row.get('fake_method') != '-',
                    'participants': participants, 'names': mapping, **mapped,
                    'question': response.question, 'summary': response.summary, 'failed': False}
        except Exception as error:
            return {'id': row['idx'], 'type': row['data_type'], 'fake': row.get('fake_method') != '-', **mapped,
                    'failed': True, 'failure': type(error).__name__}

    results = []
    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = [pool.submit(translate, row) for row in rows]
        for future in as_completed(futures):
            results.append(future.result())
            if len(results) % 25 == 0:
                print(f'translated: {len(results)}/{len(rows)}, failed: {sum(r["failed"] for r in results)}', flush=True)
    results.sort(key=lambda row: row['id'])
    save_jsonl(OUT / 'questions-ko.jsonl', results)
    print(f'translation complete: {len(results)}, failed: {sum(r["failed"] for r in results)}', flush=True)


if __name__ == '__main__':
    prepare()

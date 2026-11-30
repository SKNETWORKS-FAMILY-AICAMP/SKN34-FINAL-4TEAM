"""집필 v3 평가 고정 자료 업로드(#1029). 운영 실행기(app/evaluation/writing)가 읽는 동결 문항·해리 포터 세계관과 회차·공개 세계관 스냅샷을
로컬 `.data`에서 모아 self-host Langfuse Dataset `writing.v3.fixtures`에 올린다. 저작권 자료라 저장소·이미지에는 두지 않는다.

    cd backend/ai-service
    uv run --locked --extra dev python eval/writing/v3_seed.py --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더>            # 모을 파일·크기만 본다
    uv run --locked --extra dev python eval/writing/v3_seed.py --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --upload   # 올린다(LANGFUSE_* 필요)

--v3: frozen/·platform-cards.json·main/questions-frozen.json이 있는 v3 실행 폴더(그 위 폴더의 verification.json에서 TimeChara 기준 회차를 읽는다),
--hp: world.json·episodes/*.md(eval/simulation/.data/hp), --data: chara-sources/·datasets/research-public-worlds.json이 있는 v2 `.data`.
항목 id가 파일·조각에서 정해져 다시 올리면 같은 항목을 덮어쓴다.
"""
import argparse
import json
import sys
from pathlib import Path

from app import tracing
from app.evaluation.writing import fixtures


def collect(v3: Path, hp: Path, data: Path) -> dict:
    read = lambda path: json.loads(path.read_text(encoding='utf-8-sig'))  # noqa: E731
    files = {f'frozen/{name}.json': read(v3 / 'frozen' / f'{name}.json') for name in ('generation', 'search', 'pipeline', 'relations')}
    files |= {'platform-cards.json': read(v3 / 'platform-cards.json'), 'main/questions-frozen.json': read(v3 / 'main' / 'questions-frozen.json'),
              'timechara-basis.json': read(v3.parent / 'verification.json')['new_search_s']['shared_index_read_only']['timechara_basis_by_id'],
              'hp/world.json': read(hp / 'world.json'), 'datasets/research-public-worlds.json': read(data / 'datasets' / 'research-public-worlds.json')}
    files |= {f'hp/episodes/{path.name}': path.read_text(encoding='utf-8') for path in sorted((hp / 'episodes').glob('*.md'))}
    files |= {f'chara-sources/{key}/work.json': read(data / 'chara-sources' / key / 'work.json') for key in ('c01', 'c05')}
    return files


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='집필 v3 평가 고정 자료를 Langfuse Dataset에 올린다.')
    for name in ('--v3', '--hp', '--data'):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument('--upload', action='store_true')
    args = parser.parse_args(argv)
    if args.upload and not tracing.enabled():
        print('Langfuse 키(LANGFUSE_PUBLIC_KEY·SECRET_KEY)가 없어 올릴 수 없습니다.', file=sys.stderr)
        return 2
    items = fixtures.items(collect(args.v3, args.hp, args.data))
    print(json.dumps({'dataset': fixtures.DATASET, 'items': len(items), 'chars': sum(len(json.dumps(i['input'], ensure_ascii=False)) for i in items)}))
    if args.upload:
        client = tracing.client()
        client.create_dataset(name=fixtures.DATASET, description='집필 v3 평가 고정 자료(로컬 전용 원문 포함, 저장소에 두지 않음)')
        for item in items:
            client.create_dataset_item(dataset_name=fixtures.DATASET, input=item['input'], id=item['id'])
        client.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main())

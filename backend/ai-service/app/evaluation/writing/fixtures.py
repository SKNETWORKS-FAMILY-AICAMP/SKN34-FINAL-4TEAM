"""집필 v3 고정 자료(#1029): 동결 문항·해리 포터 세계관과 회차·공개 세계관 스냅샷. 저작권 자료라 저장소에 두지 않고 self-host Langfuse Dataset `writing.v3.fixtures`에만 둔다.

파일 하나를 JSON 조각(항목 하나 = 약 LIMIT 글자)으로 나눠 올리고(eval/writing/v3_seed.py), 실행 때 한 번 읽어 원래 값으로 합친다.
항목 input = {key: 파일 경로, part: 순번, parts: 조각 수, data: 조각}이고 id는 (key, part)에서 정해 다시 올리면 같은 항목을 덮어쓴다.
다시 올린 파일의 조각이 줄면 남은 옛 조각은 조각 0의 parts로 거른다(parts가 없는 옛 항목은 모두 합친다).
"""
import json
from uuid import NAMESPACE_URL, uuid5

DATASET = 'writing.v3.fixtures'
PAGE = 25  # 쪽당 조각 수(조각 하나는 LIMIT 이하)
READ_TIMEOUT = 120
LIMIT = 300_000  # Langfuse 공개 API 요청 본문 한도 안에 넉넉히 들어가는 조각 크기(글자)


def chunks(value, limit: int = LIMIT) -> list:
    """값을 merge로 되돌릴 수 있는 조각 목록으로 나눈다: dict는 키 묶음, list는 원소 묶음, 그 밖은 통째. 키 하나가 limit보다 크면 그 값의 list 칸을 다시 나눈다."""
    if isinstance(value, dict):
        parts, current, size = [], {}, 0
        for key, item in value.items():
            length = len(json.dumps(item, ensure_ascii=False))
            if length > limit and isinstance(item, dict) and any(isinstance(v, list) for v in item.values()):
                field = next(k for k, v in item.items() if isinstance(v, list))
                rest = {k: v for k, v in item.items() if k != field}
                parts += [{'__split__': [key, field, rest if n == 0 else {}, piece]} for n, piece in enumerate(chunks(item[field], limit))]
                continue
            if current and size + length > limit:
                parts.append(current)
                current, size = {}, 0
            current[key], size = item, size + length
        return parts + ([current] if current or not parts else [])
    if isinstance(value, list):
        parts, current, size = [], [], 0
        for item in value:
            length = len(json.dumps(item, ensure_ascii=False))
            if current and size + length > limit:
                parts.append(current)
                current, size = [], 0
            current.append(item)
            size += length
        return parts + ([current] if current or not parts else [])
    return [value]


def merge(parts: list):
    if not isinstance(parts[0], (dict, list)):
        return parts[0]
    if isinstance(parts[0], list):
        return [item for part in parts for item in part]
    merged: dict = {}
    for part in parts:
        if '__split__' in part:
            key, field, rest, piece = part['__split__']
            merged.setdefault(key, {}).update(rest)
            merged[key].setdefault(field, []).extend(piece)
        else:
            merged.update(part)
    return merged


def items(files: dict) -> list[dict]:
    """업로드할 Langfuse 항목들: {id, input}."""
    out = []
    for key, value in files.items():
        parts = chunks(value)
        out += [{'id': uuid5(NAMESPACE_URL, f'storyfork:writing-v3:{key}#{part}').hex, 'input': {'key': key, 'part': part, 'parts': len(parts), 'data': data}}
                for part, data in enumerate(parts)]
    return out


class Fixtures:
    def __init__(self, files: dict):
        self.files = files

    def json(self, key: str):
        return self.files[key]

    def episode(self, number: int) -> tuple[str, str]:
        """(제목, 본문): 첫 줄이 제목, 나머지를 앞뒤 공백 없이(v3 common.episode와 같다. Content 색인 위치의 기준)."""
        title, _, body = self.files[f'hp/episodes/{number:03d}.md'].partition('\n')
        return title.strip(), body.strip()

    def episodes(self) -> list[int]:
        return sorted(int(key[len('hp/episodes/'):-3]) for key in self.files if key.startswith('hp/episodes/'))


def load(client) -> Fixtures:
    """Langfuse에서 고정 자료를 모두 읽어 파일로 합친다(없으면 Langfuse가 404를 올린다: 업로드 명령을 먼저 돌려야 한다).
    약 1,500만 자라 다른 평가와 겹치면 SDK 기본 제한 시간(5초)을 넘겨 쪽마다 넉넉히 기다린다(E2E에서 확인)."""
    grouped: dict[str, dict[int, dict]] = {}
    page = 1
    while True:
        batch = client.api.dataset_items.list(dataset_name=DATASET, page=page, limit=PAGE, request_options={'timeout_in_seconds': READ_TIMEOUT})
        for item in batch.data:
            grouped.setdefault(item.input['key'], {})[item.input['part']] = item.input
        if page >= batch.meta.total_pages:
            break
        page += 1
    files = {}
    for key, parts in grouped.items():
        count = parts.get(0, {}).get('parts', len(parts))
        files[key] = merge([parts[n]['data'] for n in sorted(parts) if n < count])
    return Fixtures(files)

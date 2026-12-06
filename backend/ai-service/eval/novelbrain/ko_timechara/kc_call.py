"""Claude Code 구독의 소넷·하이쿠로 kq_run.ask를 대체하는 호출부. 모델 이름만 바뀌고 지시문·입력·판정 규칙은 그대로다."""

import fcntl
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import kq_run as audit
from kt_common import KT

QUALITY = KT / 'v2c'
EMPTY = Path(tempfile.gettempdir()) / 'kc-empty-cwd'   # 저장소 지침(CLAUDE.md)이 섞이지 않게 빈 폴더에서 부른다
TIMEOUT = 900
ROLE = {'gpt-6.2-sol': 'sonnet', 'gpt-6.1-terra': 'haiku'}   # 작성·1차 검증·감사 A → sonnet, 독립 2차 검증·감사 B → haiku
FLAGS = ['--output-format', 'json', '--tools', '', '--setting-sources', '', '--no-session-persistence',
         '--disable-slash-commands', '--strict-mcp-config']   # 도구 전부 끔, 한 번의 응답, 설정 미적용; 프롬프트는 stdin, 지시문은 --system-prompt
RATE_ERRORS = 0


def claude_model(name):
    return ROLE.get(name, name)


def cache_key(stage, qid, model, instructions, text):
    return hashlib.sha256(json.dumps([stage, qid, model, instructions, text], ensure_ascii=False).encode()).hexdigest()


def is_limit(text):
    return bool(re.search(r'limit|429|overloaded|rate', text or '', re.I))


def parse_reply(stdout):
    try:
        data = json.loads(stdout)
        text = data.get('result')
    except (TypeError, ValueError, AttributeError):
        return {'status': 'bad_output', 'text': None, 'models': []}
    models = sorted(data.get('modelUsage') or {})
    if data.get('is_error'):
        return {'status': 'rate_limit' if is_limit(text) else 'error', 'text': None, 'models': models}
    if not isinstance(text, str) or not text.strip() or data.get('stop_reason') == 'max_tokens':
        return {'status': 'incomplete', 'text': None, 'models': models}
    return {'status': 'success', 'text': text.strip(), 'models': models}


def ask(stage, qid, model, effort, instructions, text, max_tokens=2000):
    """kq_run.ask와 같은 인자. effort·max_tokens는 claude -p에 대응 옵션이 없어 쓰지 않는다(캐시 키에도 넣지 않는다)."""
    global RATE_ERRORS
    name = claude_model(model)
    path = QUALITY / 'cache' / f'{cache_key(stage, qid, name, instructions, text)}.json'
    if path.exists():
        return json.loads(path.read_text())['result']
    if audit.STOP.is_set() or (QUALITY / 'rate-limit.stop').exists():
        audit.STOP.set()
        return None
    EMPTY.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith('ANTHROPIC_')}   # API 키 과금 금지
    start = time.time()
    try:
        proc = subprocess.run(['claude', '-p', '--model', name, '--system-prompt', instructions, *FLAGS], input=text,
                              capture_output=True, text=True, timeout=TIMEOUT, cwd=EMPTY, env=env)
        out = parse_reply(proc.stdout)
    except subprocess.TimeoutExpired:
        out = {'status': 'timeout', 'text': None, 'models': []}
    with audit.GATE:
        RATE_ERRORS = RATE_ERRORS + 1 if out['status'] == 'rate_limit' else 0
        if RATE_ERRORS >= 3:   # 한도 오류가 연속되면 캐시를 남기고 멈춘다
            audit.STOP.set()
            (QUALITY / 'rate-limit.stop').write_text('repeated limit error\n', encoding='utf-8')
        if out['text'] is not None:
            audit.write_json(path, {'result': out['text']})
        with (QUALITY / 'calls.jsonl').open('a', encoding='utf-8') as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.write(json.dumps({'stage': stage, 'id': qid, 'model': name, 'actual': out['models'],
                                   'status': out['status'], 'secs': round(time.time() - start, 1)}) + '\n')
    return out['text']


def install():
    """kv_build·kq_run·kv_analyze가 부르는 audit.ask와 저장 폴더를 바꾼다. 모든 import 뒤에 한 번 부른다."""
    QUALITY.mkdir(parents=True, exist_ok=True)
    audit.QUALITY = QUALITY
    audit.ask = ask

"""집필 v3 평가 결과를 Langfuse에 남긴다(#1028, docs/evaluation/writing-v3.md). 정본은 Langfuse이고 운영은 AI가 읽어 준 값을 옮긴다(DEC-55).

- 실행 하나 = 실행 id에서 정한 trace 하나(`trace_id`). 그 trace에 관측을 한 번씩만 남기고 고치지 않는다:
  `writing_eval.accepted`(input = 실행 정보), `writing_eval.started`(워커가 시작), `writing_eval.finished`(output = {status, summary, error}).
- 결과 한 줄 = 점수 하나. 이름 `writing.<mode>.<role>.<metric>`, id는 결과 키(run·mode·role·case·rep·metric)에서 정해
  재시도·재채점·재이관이 같은 점수를 덮어쓴다(점수 시각 = 실행 시작 시각). 값이 있는 줄(채점·제품 실패 0점)은 NUMERIC, 없는 줄(미채점·비적용)은 상태 글의 CATEGORICAL이다.
"""
import json
from datetime import datetime
from uuid import NAMESPACE_URL, uuid5

import pandas as pd
from langfuse import Langfuse

from app.evaluation.writing.results import KEY

ACCEPTED = 'writing_eval.accepted'
STARTED = 'writing_eval.started'
FINISHED = 'writing_eval.finished'


def trace_id(run_id: str) -> str:
    return Langfuse.create_trace_id(seed=f'writing-eval:{run_id}')


def score_id(row: dict) -> str:
    return uuid5(NAMESPACE_URL, 'storyfork:writing-eval:' + '|'.join(str(row[key]) for key in KEY)).hex


def accepted(client: Langfuse, run: dict) -> None:
    _event(client, run['id'], ACCEPTED, input=run)


def started(client: Langfuse, run_id: str) -> None:
    _event(client, run_id, STARTED)


def finished(client: Langfuse, run_id: str, status: str, *, summary: dict | None = None, error: str | None = None) -> None:
    _event(client, run_id, FINISHED, output={'status': status, 'summary': summary, 'error': error}, level='ERROR' if status == 'failed' else 'DEFAULT')


def scores(client: Langfuse, results: pd.DataFrame, at: datetime) -> None:
    """at은 실행 시작 시각이다. Langfuse는 id·이름·날짜가 같을 때만 점수를 덮어쓰므로 다른 날 다시 올려도 같은 날짜를 쓴다."""
    for row in results.to_dict('records'):
        valued = row['status'] in ('scored', 'product_failure')
        client.create_score(name=f"writing.{row['mode']}.{row['role']}.{row['metric']}", value=float(row['value']) if valued else row['status'],
                            data_type='NUMERIC' if valued else 'CATEGORICAL', trace_id=trace_id(row['run']), score_id=score_id(row),
                            metadata={'case': row['case'], 'rep': int(row['rep']), 'status': row['status']}, timestamp=at)


def _event(client: Langfuse, run_id: str, name: str, **fields) -> None:
    client.start_observation(trace_context={'trace_id': trace_id(run_id)}, name=name, **fields).end()


def parsed(observation):
    """입출력이 JSON 글로 오면(관측 v2는 늘 글이다) 값으로 되돌린 사본. SDK 관측은 고정(frozen) 모델이라 고치지 않고 사본을 만든다."""
    update = {}
    for field in ('input', 'output'):
        value = getattr(observation, field, None)
        if isinstance(value, str):
            try:
                update[field] = json.loads(value)
            except ValueError:   # JSON이 아닌 글은 그대로 둔다
                pass
    if not update:
        return observation
    if hasattr(observation, 'model_copy'):
        return observation.model_copy(update=update)
    return type(observation)(**{**vars(observation), **update})

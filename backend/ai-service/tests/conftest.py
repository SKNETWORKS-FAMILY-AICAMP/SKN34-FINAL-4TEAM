from itertools import count
from types import SimpleNamespace

import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import agent_runtime, tracing

_keys = count()


@pytest.fixture
def fake_encoder(monkeypatch):
    """외부 모델 없이 작가 검색의 E5 입력과 순위를 대조한다."""
    from app.story_qa import service as story_qa

    class Encoder:
        def __init__(self, vector):
            self.vector = vector or (lambda text: [1.0, 0.0] if '흰할만' in text else [0.0, 1.0])
            self.calls = []
            self.tokenizer = SimpleNamespace(encode=lambda text: SimpleNamespace(
                offsets=[(0, 0), *((i, i + 1) for i in range(len(text))), (0, 0)]))

        def encode(self, texts):
            self.calls.append(list(texts))
            return [self.vector(text) for text in texts]

    def install(vector=None):
        encoder = Encoder(vector)
        monkeypatch.setattr(story_qa, 'get_encoder', lambda: encoder)
        return encoder

    return install


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    """일시 장애 재시도(DEC-61)의 1초 대기를 테스트에서 건너뛴다."""
    monkeypatch.setattr(agent_runtime, 'sleep', lambda seconds: None)


@pytest.fixture
def spans(monkeypatch):
    """Langfuse 추적을 켜되 메모리 exporter로만 내보낸다. 끝난 span 목록을 돌려주는 함수를 준다."""
    exporter = InMemorySpanExporter()
    # 같은 public key의 Langfuse는 내부 자원을 공유하므로 테스트마다 키를 바꾼다.
    client = Langfuse(public_key=f'pk-test-{next(_keys)}', secret_key='sk-test', base_url='http://127.0.0.1:9',
                      span_exporter=exporter, tracer_provider=TracerProvider())
    monkeypatch.setattr(tracing, 'client', lambda: client)

    def finished():
        client.flush()
        return exporter.get_finished_spans()
    return finished

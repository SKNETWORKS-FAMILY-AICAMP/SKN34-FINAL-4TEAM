"""운영 E5 임베딩을 작은 묶음으로 저장해 중단 뒤 이어 간다."""
import hashlib
import inspect
import json

import numpy as np
from tokenizers import Tokenizer

from hs_data import Corpus, WORLD_PATH, chapter_hash, sha256
from hs_prepare import DATA, OUT
from embed import MAX_CHARS, cached_embeddings

BATCH = 2000


def vector_inputs(corpus):
    from app.novelbrain import service
    return {'world': sha256(WORLD_PATH), 'chapters': chapter_hash(corpus.files),
            'model': sha256(DATA / 'e5-small/model_qint8_avx512_vnni.onnx'), 'tokenizer': sha256(DATA / 'e5-small/tokenizer.json'),
            'document_code': hashlib.sha256((inspect.getsource(Corpus.documents) + inspect.getsource(service._documents) +
                                             inspect.getsource(service._paragraphs) + inspect.getsource(service.relation_text)).encode()).hexdigest()}


def trimmed(texts, kind):
    """운영 512토큰을 넘는 경우 접두어를 포함한 앞부분만 쓴다."""
    tokenizer = Tokenizer.from_file(str(DATA / 'e5-small/tokenizer.json'))
    tokenizer.enable_truncation(max_length=512)
    prefix = f'{kind}: '
    out, truncated = [], 0
    for text in texts:
        value = text[:MAX_CHARS]
        tokens = tokenizer.encode(prefix + value)
        if tokens.overflowing:
            end = max((end for _, end in tokens.offsets), default=len(prefix))
            value = value[:max(0, end - len(prefix))]
            truncated += 1
        elif len(text) > MAX_CHARS:
            truncated += 1
        out.append(value)
    return out, truncated


def vectors():
    corpus = Corpus()
    docs = corpus.documents()
    folder = OUT / 'vectors'
    folder.mkdir(parents=True, exist_ok=True)
    total = 0
    for start in range(0, len(docs), BATCH):
        texts, cut = trimmed([doc['text'] for doc in docs[start:start + BATCH]], 'passage')
        total += cut
        cached_embeddings(folder / f'{start:06d}.npy', texts, 'passage')
        print(f'vectors: {min(start + BATCH, len(docs))}/{len(docs)}, truncated: {total}', flush=True)
    (folder / 'metadata.json').write_text(json.dumps({'documents': len(docs), 'truncated': total, 'batch': BATCH, 'inputs': vector_inputs(corpus)}))


def load_vectors(corpus, docs):
    folder = OUT / 'vectors'
    meta = json.loads((folder / 'metadata.json').read_text())
    if meta['documents'] != len(docs) or meta['batch'] != BATCH or meta.get('inputs') != vector_inputs(corpus):
        raise ValueError('임베딩과 문서 수가 일치하지 않습니다.')
    return np.concatenate([np.load(folder / f'{start:06d}.npy') for start in range(0, len(docs), BATCH)])


if __name__ == '__main__':
    vectors()

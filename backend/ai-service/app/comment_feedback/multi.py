"""Frozen v2 multi-aspect pipeline. The v1 primary-aspect endpoint stays separate."""
import json
import logging
import os
from pathlib import Path

from .service import CLASSES, VERSION, digest

ASPECT_THRESHOLDS = (0.7, 0.3, 0.7, 0.6, 0.6, 0.5, 0.5, 0.5)
DIRECTION_THRESHOLDS = (0.5, 0.3)
QUERIES = ("사건 전개와 구성", "설정의 일관성과 개연성", "인물 묘사와 관계 변화",
           "문체와 가독성", "오탈자와 표기", "연재와 분량", "작품 전반", "제목 표지 등 기타 작품 평가")
VERSIONS = {"binary": VERSION, "aspect": "A-a8a1320aa7ac", "direction": "58B-fde058f7524f"}
THRESHOLDS = {"binary": 0.5, "aspect": dict(zip(CLASSES, ASPECT_THRESHOLDS)),
              "positive": DIRECTION_THRESHOLDS[0], "negative": DIRECTION_THRESHOLDS[1]}


def classify(ids, texts, gate, aspect_scores, direction_scores):
    scores = gate(texts)
    result = [dict(id=i, isFeedback=p > THRESHOLDS["binary"], feedbackProbability=p, threshold=THRESHOLDS["binary"],
                   modelVersion=VERSION, versions=VERSIONS, thresholds=THRESHOLDS, aspects=[])
              for i, p in zip(ids, scores, strict=True)]
    eligible = [i for i, row in enumerate(result) if row["isFeedback"]]
    if not eligible:
        return result
    pairs, destinations = [], []
    for i, probs in zip(eligible, aspect_scores([texts[i] for i in eligible]), strict=True):
        for j, (p, threshold) in enumerate(zip(probs, ASPECT_THRESHOLDS, strict=True)):
            if p > threshold:
                pairs.append((texts[i], QUERIES[j]))
                destinations.append((i, CLASSES[j]))
    for start in range(0, len(pairs), 16):
        batch = pairs[start:start + 16]
        for (i, aspect), (pos, neg) in zip(destinations[start:start + 16], direction_scores(batch), strict=True):
            result[i]["aspects"].append(dict(aspect=aspect, positive=bool(pos > DIRECTION_THRESHOLDS[0]),
                                            negative=bool(neg > DIRECTION_THRESHOLDS[1])))
    return result


class Stage:
    def __init__(self, root, name, contract):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        folder = root / name
        for file in ("manifest.json", "model.onnx", "tokenizer.json"):
            if digest(folder / file) != contract[name + "/" + file]:
                raise ValueError("Invalid feedback model bundle")
        self.width = 8 if name == "A" else 2
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
        self.tokenizer.enable_truncation(256, strategy="only_first")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        self.session = ort.InferenceSession(str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"])

    def probabilities(self, values):
        import numpy as np
        rows = self.tokenizer.encode_batch(values)
        inputs = {key: np.array([getattr(x, attr) for x in rows], dtype=np.int64)
                  for key, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids"))}
        logits = self.session.run(["logits"], inputs)[0]
        if logits.shape != (len(rows), self.width) or not np.isfinite(logits).all():
            raise ValueError("Invalid feedback model output")
        return 1 / (1 + np.exp(-np.clip(logits, -80, 80)))


def load_stages():
    path = os.getenv("FEEDBACK_MULTI_DIR")
    if not path:
        return None
    try:
        root = Path(path)
        contract = json.loads(Path(__file__).with_name("bundle_hashes.json").read_bytes())
        return Stage(root, "A", contract), Stage(root, "58B", contract)
    except Exception:
        logging.getLogger(__name__).exception("Multi-aspect models unavailable")
        return None

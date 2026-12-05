import unittest
from app.comment_feedback import multi
from app.comment_feedback.multi import classify, CLASSES

class FrozenContractTest(unittest.TestCase):
    def test_mixed_and_undetermined_survive(self):
        def gate(texts): return [0.5, 0.9]
        def aspects(texts):
            self.assertEqual(texts, ["second"])
            return [[1, 1, 0, 0, 0, 0, 0, 0]]
        def directions(pairs):
            self.assertEqual(len(pairs), 2)
            return [[0.6, 0.4], [0.5, 0.3]]
        rows = classify(["1","2"], ["first","second"], gate, aspects, directions)
        self.assertEqual(rows[0]["aspects"], [])
        self.assertEqual(rows[1]["aspects"], [
            {"aspect": CLASSES[0], "positive": True, "negative": True},
            {"aspect": CLASSES[1], "positive": False, "negative": False}])
        self.assertEqual((rows[1]["thresholds"]["positive"], rows[1]["thresholds"]["negative"]),
                         multi.DIRECTION_THRESHOLDS)


def test_binary_threshold_comes_from_contract(monkeypatch):
    monkeypatch.setitem(multi.THRESHOLDS, "binary", 0.75)
    rows = classify(["1", "2", "3"], ["first", "second", "third"],
                    lambda texts: [0.6, 0.75, 0.8], lambda texts: [[0] * 8 for _ in texts], lambda pairs: [])
    assert [row["isFeedback"] for row in rows] == [False, False, True]
    assert [row["threshold"] for row in rows] == [0.75, 0.75, 0.75]

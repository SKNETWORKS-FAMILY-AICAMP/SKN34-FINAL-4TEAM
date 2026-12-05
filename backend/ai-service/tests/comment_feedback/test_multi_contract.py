import unittest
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

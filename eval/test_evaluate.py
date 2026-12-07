import unittest

import evaluate as e


def record(document, content):
    return {"document": document, "content": content}


class TestEvaluate(unittest.TestCase):
    def test_configs(self):
        self.assertEqual(len(e.configs()), 12)
        self.assertIn(e.BASELINE, e.configs())

    def test_rank_needs_all_evidence_from_right_file(self):
        records = [record("02-x", "เข้า VPN"), record("01-x", "ลาได้ 10 วัน"), record("04-x", "เปิด 2FA")]
        self.assertEqual(e.rank_of([("01", "10วัน")], records), 2)
        self.assertEqual(e.rank_of([("02", "VPN"), ("04", "2FA")], records), 3)
        self.assertEqual(e.rank_of([("02", "10 วัน")], records), 0)

    def test_scores(self):
        rows = [
            {"answerable": True, "rank": 1, "records": [1]},
            {"answerable": True, "rank": 2, "records": [1]},
            {"answerable": True, "rank": 0, "records": []},
            {"answerable": False, "rank": 0, "records": []},
        ]
        s = e.retrieval_scores(rows)
        self.assertAlmostEqual(s["hit_rate"], 2 / 3)
        self.assertAlmostEqual(s["mrr"], 0.5)
        self.assertEqual(s["unknown_empty"], 1)

    def test_pick(self):
        same = {n: {"hit_rate": 1, "mrr": 1} for n in e.configs()}
        self.assertEqual(e.pick(same), [e.BASELINE, "eval-150-line-e001"])
        better = {n: {"hit_rate": 0.5, "mrr": 0.5} for n in same}
        better["eval-600-line-e2"] = {"hit_rate": 1, "mrr": 1}
        self.assertEqual(e.pick(better)[0], "eval-600-line-e2")

    def test_questions(self):
        questions = e.load_questions()
        self.assertEqual(len(questions), 20)
        self.assertEqual(sum(1 for q in questions if q["evidence"]), 16)


if __name__ == "__main__":
    unittest.main()

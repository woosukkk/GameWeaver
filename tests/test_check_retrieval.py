import os
import unittest
from unittest.mock import patch

from scripts import check_retrieval


class RetrievalDiagnosticTests(unittest.TestCase):
    def evidence(self, project, limit):
        self.assertEqual(4, limit)
        self.assertEqual("Retrieval diagnostic", project["name"])
        self.assertEqual("Puzzle", project["genre"])
        self.assertEqual("PC", project["platform"])
        self.assertEqual(8, project["duration_weeks"])
        self.assertEqual([], project["mandatory_features"])
        self.assertEqual([], project["constraints"])
        expected, engine, _, _ = next(case for case in check_retrieval.CASES if project["description"] in case[2:])
        self.assertEqual(engine, project["engine"])
        mode = os.environ["GAMEWEAVER_RAG_MODE"]
        return [{"source_id": source_id, "retrieval_method": mode}
                for source_id in ("other-document", expected, "gas2022-1", "gas2022-2")]

    def test_runs_twelve_fixed_bilingual_queries_per_mode_without_changing_policy(self):
        with patch.dict(os.environ, {"GAMEWEAVER_RAG_MODE": "original"}), \
                patch.object(check_retrieval, "retrieve", side_effect=self.evidence) as retrieve:
            report = check_retrieval.check()
            self.assertEqual("original", os.environ["GAMEWEAVER_RAG_MODE"])
        self.assertEqual(36, retrieve.call_count)
        self.assertIn("독립 벤치마크가 아닙니다", report["label"])
        for mode, result in report["modes"].items():
            with self.subTest(mode=mode):
                self.assertEqual(12, result["queries"])
                self.assertEqual(12, result["mode_successes"])
                self.assertEqual(12, result["hits_at_4"])
                self.assertEqual(1, result["hit_at_4"])
                self.assertEqual(0, result["fallback_queries"])
                self.assertEqual(6, sum(row["language"] == "en" for row in result["results"]))
                self.assertEqual(6, sum(row["language"] == "ko" for row in result["results"]))
                self.assertTrue(all(row["expected_rank"] == 2 for row in result["results"]))
                self.assertTrue(all(row["elapsed_ms"] >= 0 for row in result["results"]))
                self.assertTrue(all(row["rows"][1]["method"] == mode for row in result["results"]))

    def test_fallback_hits_are_observable_but_never_count_as_vector_or_hybrid_success(self):
        def fallback(project, limit):
            evidence = self.evidence(project, limit)
            if os.environ["GAMEWEAVER_RAG_MODE"] != "lexical":
                for row in evidence:
                    row.update(retrieval_method="lexical-fallback", retrieval_warning="index-missing")
            return evidence

        with patch.dict(os.environ), patch.object(check_retrieval, "retrieve", side_effect=fallback):
            os.environ.pop("GAMEWEAVER_RAG_MODE", None)
            report = check_retrieval.check()
            self.assertNotIn("GAMEWEAVER_RAG_MODE", os.environ)
        self.assertEqual(12, report["modes"]["lexical"]["hits_at_4"])
        for mode in ("vector", "hybrid"):
            result = report["modes"][mode]
            with self.subTest(mode=mode):
                self.assertEqual(0, result["mode_successes"])
                self.assertEqual(0, result["hits_at_4"])
                self.assertEqual(0, result["hit_at_4"])
                self.assertEqual(12, result["fallback_queries"])
                self.assertTrue(all(row["expected_present"] for row in result["results"]))
                self.assertTrue(all(row["rows"][0]["warning"] == "index-missing" for row in result["results"]))


if __name__ == "__main__":
    unittest.main()

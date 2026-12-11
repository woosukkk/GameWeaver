import unittest
from unittest.mock import patch

from gameweaver import semantic_search
from gameweaver.rag import COMMUNITY, _applicable, _documents, _fuse, link_evidence, public_corpus, retrieve


class RagEvaluationTests(unittest.TestCase):
    def setUp(self):
        context = patch.dict("os.environ", {"GAMEWEAVER_RAG_MODE": "lexical"})
        context.start()
        self.addCleanup(context.stop)

    def test_curated_corpus_has_unique_attributed_documents(self):
        documents = _documents()
        ids = [item["source_id"] for item in documents]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(item.get("citation") and item.get("excerpt") for item in documents))

    def test_representative_queries_retrieve_expected_evidence(self):
        cases = [
            ({"genre": "Puzzle", "engine": "Godot", "platform": "Web", "description": "undo hint difficulty"}, "genre-puzzle-"),
            ({"genre": "Action", "engine": "Unity", "platform": "Mobile", "description": "touch memory build"}, "platform-android-"),
            ({"genre": "RPG", "engine": "Unreal Engine", "platform": "PC", "description": "save inventory progression"}, "unreal-"),
            ({"genre": "Roguelike", "engine": "Godot", "platform": "PC", "description": "dungeon item potion balance"},
             ("github-", "forum-", "itch-devlog-")),
        ]
        for project, prefix in cases:
            project.update({"name": "Evaluation", "duration_weeks": 8, "mandatory_features": [], "constraints": []})
            with self.subTest(prefix=prefix):
                self.assertTrue(any(item["source_id"].startswith(prefix) for item in retrieve(project, 8)))

    def test_public_corpus_contains_only_curated_documents_and_cases(self):
        records, fingerprint = public_corpus()
        documents = [row for row in records if row["_kind"] == "document"]
        self.assertEqual(33, sum(row["topic"] not in COMMUNITY for row in documents))  # curated engine/genre/platform notes
        self.assertTrue(any(row["topic"] in COMMUNITY for row in documents))
        self.assertEqual(440, sum(row["_kind"] == "case" for row in records))
        self.assertEqual(64, len(fingerprint))

    def test_default_quota_remains_two_documents_and_two_cases(self):
        project = {"engine": "Godot", "platform": "Web", "genre": "Puzzle", "description": "undo hint team scope"}
        for mode in ("lexical", "hybrid", "vector"):
            records, _ = public_corpus()
            with self.subTest(mode=mode), patch.dict("os.environ", {"GAMEWEAVER_RAG_MODE": mode}), \
                    patch.object(semantic_search, "rank", return_value=[row["source_id"] for row in reversed(records)]):
                evidence = retrieve(project)
                self.assertEqual(4, len(evidence))
                # Two curated notes, then experience: one postmortem case alternating with one community post.
                self.assertEqual(2, sum(row["topic"] in {"engine", "genre", "platform"} for row in evidence))
                self.assertEqual(1, sum(row["source_id"].startswith("gas2022-") for row in evidence))
                self.assertEqual(1, sum(row["topic"] in COMMUNITY for row in evidence))
                self.assertTrue(all(row["retrieval_method"] == mode for row in evidence))
                self.assertTrue(all(_applicable(row, project) for row in evidence))

    def test_filters_explicit_other_engines_and_platforms_but_allows_generic(self):
        project = {"engine": "Godot", "platform": "Web"}
        for tags in (["Unity"], ["Unreal Engine"], ["Android"], ["Windows"], ["Mobile"]):
            with self.subTest(tags=tags):
                self.assertFalse(_applicable({"topic": "issue", "tags": tags}, project))
        self.assertTrue(_applicable({"tags": ["Godot", "Web"]}, project))
        self.assertTrue(_applicable({"tags": ["planning", "team"]}, project))
        self.assertFalse(_applicable({"tags": ["Mobile", "iOS"]}, {"platform": "Android"}))
        documents = {row["source_id"]: row for row in _documents()}
        self.assertTrue(_applicable(documents["godot-export"], {"engine": "Godot", "platform": "PC"}))
        self.assertTrue(_applicable(documents["unity-build"], {"engine": "Unity", "platform": "PC"}))

    def test_dense_failure_exposes_lexical_fallback_without_exception_details(self):
        project = {"engine": "Godot", "platform": "Web", "description": "save team"}
        with patch.dict("os.environ", {"GAMEWEAVER_RAG_MODE": "hybrid"}), \
                patch.object(semantic_search, "rank", side_effect=semantic_search.SemanticUnavailable("index-missing")):
            evidence = retrieve(project)
        self.assertEqual(4, len(evidence))
        self.assertTrue(all(row["retrieval_method"] == "lexical-fallback" and row["retrieval_warning"] == "index-missing" for row in evidence))

    def test_invalid_mode_and_limits_are_explicit(self):
        with patch.dict("os.environ", {"GAMEWEAVER_RAG_MODE": "unknown"}):
            evidence = retrieve({"engine": "Godot", "description": "save team"})
        self.assertTrue(all(row["retrieval_warning"] == "rag-mode-invalid" for row in evidence))
        self.assertEqual([], retrieve({}, 0))
        for limit in (-1, 51, True, 1.5):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                retrieve({}, limit)

    def test_rrf_combines_rankings_deterministically(self):
        self.assertEqual(["shared", "left", "right"], _fuse(["left", "shared"], ["right", "shared"]))

    def test_evidence_linking_preserves_every_existing_ai_value_for_validation(self):
        evidence = [{"source_id": "public-1", "title": "save data"}]
        for value in (["public-1"], ["unknown"], [], "invalid", None):
            task = {"name": "save", "category": "data", "required_skills": {}, "evidence_source_ids": value}
            with self.subTest(value=value):
                link_evidence([task], evidence)
                self.assertIs(value, task["evidence_source_ids"])
        legacy = {"name": "save", "category": "data", "required_skills": {}}
        link_evidence([legacy], evidence)
        self.assertEqual(["public-1"], legacy["evidence_source_ids"])


if __name__ == "__main__":
    unittest.main()

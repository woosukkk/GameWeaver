from importlib.util import find_spec
import unittest

from scripts.build_knowledge_map import classify, neighbors, seed_category


class SeedCategoryTest(unittest.TestCase):
    def test_specific_area_wins_over_generic_bug_label(self):
        self.assertEqual("그래픽·렌더링", seed_category(["OpenRA/OpenRA", "open", "Bug", "Area: Rendering"]))

    def test_label_words_match_whole_words_only(self):
        self.assertIsNone(seed_category(["owner/repo", "closed", "Quickfix"]))  # "ui" inside a word is not UI
        self.assertEqual("UI·입력", seed_category(["topic:ui"]))

    def test_scope_tags_are_not_labels(self):
        self.assertIsNone(seed_category(["Godot", "Visual Novel", "itch.io"]))


@unittest.skipUnless(find_spec("numpy"), "optional numpy is not installed")
class ClassifyTest(unittest.TestCase):
    def test_unlabeled_rows_take_nearest_centroid_and_accuracy_is_leave_one_out(self):
        import numpy as np
        vectors = np.array([[1, 0, 0], [0.9, 0.1, 0], [0, 1, 0], [0.1, 0.9, 0], [0.95, 0.05, 0], [1, 0, 0]], dtype=float)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        seeds = ["a", "a", "b", "b", None, "b"]  # the last seed is deliberately wrong
        labels, scores, accuracy = classify(vectors, seeds)
        self.assertEqual("a", labels[4])
        self.assertLess(scores[4], 1.0)
        self.assertEqual(4 / 5, accuracy)

    def test_neighbors_are_most_similar_first_and_never_self_across_chunks(self):
        import numpy as np
        vectors = np.array([[1, 0], [0.9, 0.1], [0, 1], [0.1, 0.9]], dtype=float)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        result = neighbors(vectors, k=2, chunk=3)
        self.assertEqual([1, 3], [index for index, _ in result[0]])
        self.assertEqual([2, 1], [index for index, _ in result[3]])
        self.assertTrue(all(index != row for row, near in enumerate(result) for index, _ in near))
        self.assertEqual([[]], neighbors(vectors[:1]))


if __name__ == "__main__":
    unittest.main()

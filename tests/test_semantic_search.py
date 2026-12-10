import json
from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from gameweaver import semantic_search as search
from gameweaver.rag import public_corpus
from scripts import build_knowledge_index as builder


REVISION = "a" * 40
PACKAGES = {"qdrant-client": "1.15.1", "sentence-transformers": "5.1.2"}


class Vector(list):
    def tolist(self):
        return list(self)


class Vectors(list):
    @property
    def shape(self):
        return len(self), len(self[0])


class FakeEncoder:
    def __init__(self):
        self.inputs = []

    def encode(self, texts, **kwargs):
        self.inputs.append((texts, kwargs))
        return Vectors(Vector([1.0] + [0.0] * (search.DIMENSIONS - 1)) for _ in texts)


class FakeClient:
    opened = []
    points = None

    def __init__(self, path=None, location=None):
        self.path, self.closed, self.memory = (Path(path) if path else None), False, None
        if self.path:
            self.path.mkdir(parents=True, exist_ok=True)
        self.opened.append(self)

    def create_collection(self, *args, **kwargs):
        pass

    def upload_points(self, collection, points):
        rows = [{"id": point.id, "vector": list(point.vector), "payload": point.payload} for point in points]
        if self.path:
            (self.path / "records.json").write_text(json.dumps(rows), encoding="utf-8")
        else:
            self.memory = rows

    def _rows(self):
        return self.memory if self.path is None else json.loads((self.path / "records.json").read_text(encoding="utf-8"))

    def count(self, *args, **kwargs):
        return SimpleNamespace(count=len(self._rows()))

    def scroll(self, collection, limit, offset=None, **kwargs):
        start, rows = offset or 0, self._rows()
        batch = [SimpleNamespace(**row) for row in rows[start:start + limit]]
        return batch, (start + limit if start + limit < len(rows) else None)

    def query_points(self, **kwargs):
        points = self.points if self.points is not None else [SimpleNamespace(payload=row["payload"], score=1.0)
                                                              for row in self._rows()]
        return SimpleNamespace(points=points)

    def close(self):
        self.closed = True


class SemanticSearchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix=".rag-index-test-", dir=search.ROOT)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.index, self.cache = self.root / "knowledge", self.root / "models"
        self.cache.mkdir()
        self.encoder = FakeEncoder()
        self.real_load_encoder = search.load_encoder
        FakeClient.opened, FakeClient.points = [], None
        models = SimpleNamespace(VectorParams=lambda **kwargs: kwargs, Distance=SimpleNamespace(COSINE="Cosine"),
                                 PointStruct=lambda **kwargs: SimpleNamespace(**kwargs))
        modules = {"qdrant_client": SimpleNamespace(QdrantClient=FakeClient, models=models),
                   "numpy": SimpleNamespace(isfinite=lambda vectors: SimpleNamespace(all=lambda: True))}
        for context in (patch.dict(sys.modules, modules), patch.dict(os.environ, {"GAMEWEAVER_RAG_INDEX": str(self.index)}),
                        patch.object(search, "load_encoder", return_value=self.encoder),
                        patch.object(builder, "load_encoder", return_value=self.encoder),
                        patch.object(search, "package_versions", return_value=PACKAGES),
                        patch.object(builder, "package_versions", return_value=PACKAGES)):
            context.start()
            self.addCleanup(context.stop)
        search.close_index()
        self.addCleanup(search.close_index)
        self.records, self.fingerprint = public_corpus()
        self.ids = {row["source_id"] for row in self.records}

    def build(self):
        return builder.build(self.index, self.cache, REVISION)

    def rank(self):
        return search.rank("private project query", self.ids, self.fingerprint)

    def change_manifest(self, **values):
        path = self.index / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest.update(values)
        path.write_text(json.dumps(manifest), encoding="utf-8")

    def test_build_publishes_only_public_corpus_and_pinned_manifest(self):
        manifest = self.build()
        self.assertEqual(len(self.records), manifest["record_count"])
        self.assertEqual(REVISION, manifest["model_revision"])
        self.assertEqual(self.cache, (self.index / manifest["model_cache"]).resolve())
        self.assertEqual(self.ids, set(self.rank()))
        self.assertTrue(all(client.closed for client in FakeClient.opened if client.path))  # disk handles only; the in-memory copy stays
        self.assertTrue(all(text.startswith("passage: ") for text in self.encoder.inputs[0][0]))
        self.assertFalse(any("private project query" in path.read_text(encoding="utf-8")
                             for path in self.index.rglob("*.json")))

    def test_runtime_caches_encoder_but_closes_qdrant_between_threads(self):
        self.build()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: self.rank(), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(1, search.load_encoder.call_count)
        self.assertEqual(1, sum(client.path is None for client in FakeClient.opened))  # stored vectors copied to memory once
        self.assertTrue(all(client.closed for client in FakeClient.opened if client.path))  # disk handles only; the in-memory copy stays
        self.assertEqual(["query: private project query"], self.encoder.inputs[-1][0])

    def test_missing_and_corrupt_manifest_fail_with_safe_codes(self):
        with self.assertRaisesRegex(search.SemanticUnavailable, "^index-missing$"):
            self.rank()
        self.index.mkdir()
        (self.index / "manifest.json").write_bytes(b"\xff")
        with self.assertRaisesRegex(search.SemanticUnavailable, "^index-manifest-invalid$"):
            self.rank()

    def test_stale_revision_scope_and_ids_are_validated(self):
        self.build()
        path = self.index / "manifest.json"
        original = path.read_bytes()
        cases = [("corpus_sha256", "changed", "index-stale"), ("model_revision", "main", "index-manifest-invalid"),
                 ("source_ids", ["user-gdd-1"], "index-manifest-invalid"),
                 ("scope", "user documents", "index-manifest-invalid"),
                 ("schema_version", True, "index-manifest-invalid")]
        for key, value, code in cases:
            with self.subTest(key=key):
                path.write_bytes(original)
                self.change_manifest(**{key: value})
                with self.assertRaisesRegex(search.SemanticUnavailable, "^" + code + "$"):
                    self.rank()

    def test_dependency_and_local_cache_failures_are_explicit(self):
        self.build()
        with patch.object(search, "package_versions", return_value={}):
            with self.assertRaisesRegex(search.SemanticUnavailable, "^index-dependency-version-mismatch$"):
                self.rank()
        self.cache.rmdir()
        with self.assertRaisesRegex(search.SemanticUnavailable, "^local-model-missing$"):
            self.rank()

    def test_missing_dependency_is_optional(self):
        self.build()
        with patch.dict(sys.modules, {"qdrant_client": None}):
            with self.assertRaisesRegex(search.SemanticUnavailable, "^semantic-dependencies-missing$"):
                self.rank()

    def test_payload_must_cover_exactly_the_public_ids(self):
        self.build()
        valid = SimpleNamespace(payload={"source_id": next(iter(self.ids))}, score=1.0)
        for points in ([valid], [valid] * len(self.ids),
                       [SimpleNamespace(payload={"source_id": "user-gdd-1"}, score=1.0)],
                       [SimpleNamespace(payload=valid.payload, score=float("nan"))]):
            with self.subTest(size=len(points)), patch.object(FakeClient, "points", points):
                with self.assertRaisesRegex(search.SemanticUnavailable, "^index-payload-invalid$"):
                    self.rank()
        self.assertTrue(all(client.closed for client in FakeClient.opened if client.path))  # disk handles only; the in-memory copy stays

    def test_invalid_query_vector_closes_storage(self):
        self.build()
        with patch.object(self.encoder, "encode", return_value=Vectors([Vector([float("nan")])])):
            with self.assertRaisesRegex(search.SemanticUnavailable, "^query-vector-invalid$"):
                self.rank()
        self.assertTrue(all(client.closed for client in FakeClient.opened if client.path))

    def test_network_paths_are_rejected_without_opening_dependencies(self):
        for path in ("//server/share/index", "\\\\server\\share\\index"):
            with self.subTest(path=path), patch.dict(os.environ, {"GAMEWEAVER_RAG_INDEX": path}):
                with self.assertRaisesRegex(search.SemanticUnavailable, "^index-path-invalid$"):
                    self.rank()
        self.assertFalse(FakeClient.opened)

    def test_cross_process_lock_returns_busy_and_releases_after_exit(self):
        self.build()
        code = ("from pathlib import Path; import sys; from gameweaver.semantic_search import index_lock; "
                "lock = index_lock(Path(sys.argv[1])); lock.__enter__(); print('locked', flush=True); sys.stdin.read(1)")
        process = subprocess.Popen([sys.executable, "-c", code, str(self.index)], cwd=search.ROOT,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual("locked", process.stdout.readline().strip())
            with self.assertRaisesRegex(search.SemanticUnavailable, "^index-busy$"):
                self.rank()
        finally:
            process.communicate("\n", timeout=10)
        self.assertEqual(self.ids, set(self.rank()))

    def test_failed_rebuild_preserves_previous_index(self):
        self.build()
        previous = (self.index / "manifest.json").read_bytes()
        with patch.object(self.encoder, "encode", side_effect=RuntimeError("private error")):
            with self.assertRaises(RuntimeError):
                self.build()
        self.assertEqual(previous, (self.index / "manifest.json").read_bytes())
        self.assertEqual(self.ids, set(self.rank()))
        self.assertFalse(list(self.root.glob("knowledge-build-*")))

    def test_rebuild_replaces_completed_index_and_removes_staging(self):
        self.build()
        self.build()
        self.assertEqual(self.ids, set(self.rank()))
        self.assertFalse(list(self.root.glob("knowledge-build-*")))

    def test_publication_failure_rolls_back_previous_index(self):
        self.build()
        original_rename = Path.rename

        def fail_publication(path, destination):
            if path.name == "index" and path.parent.name.startswith("knowledge-build-"):
                raise OSError("publication failed")
            return original_rename(path, destination)

        with patch.object(Path, "rename", fail_publication):
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(self.ids, set(self.rank()))

    @unittest.skipUnless(os.name == "nt", "Windows transient rename handling")
    def test_transient_windows_publication_lock_is_retried(self):
        original_rename = Path.rename
        attempts = []

        def temporarily_locked(path, destination):
            if path.name == "index":
                attempts.append(path)
                if len(attempts) < 3:
                    raise PermissionError("scanner still reading")
            return original_rename(path, destination)

        with patch.object(Path, "rename", temporarily_locked), patch.object(builder, "sleep") as pause:
            self.build()
        self.assertEqual(3, len(attempts))
        self.assertEqual([unittest.mock.call(0.05), unittest.mock.call(0.15)], pause.call_args_list)
        self.assertEqual(self.ids, set(self.rank()))

    @unittest.skipUnless(os.name == "nt", "Windows bounded rename handling")
    def test_permanent_windows_publication_lock_has_bounded_retries_and_rolls_back(self):
        self.build()
        original_rename = Path.rename
        attempts = []

        def permanently_locked(path, destination):
            if path.name == "index":
                attempts.append(path)
                raise PermissionError("permanent denial")
            return original_rename(path, destination)

        with patch.object(Path, "rename", permanently_locked), patch.object(builder, "sleep") as pause:
            with self.assertRaises(PermissionError):
                self.build()
        self.assertEqual(4, len(attempts))
        self.assertEqual(3, pause.call_count)
        self.assertEqual(self.ids, set(self.rank()))

    def test_failed_rollback_preserves_recoverable_previous_directory(self):
        self.build()
        original_rename = Path.rename

        def fail_publication_and_rollback(path, destination):
            if path.name in {"index", "previous"} and path.parent.name.startswith("knowledge-build-"):
                raise OSError("filesystem failure")
            return original_rename(path, destination)

        with patch.object(Path, "rename", fail_publication_and_rollback):
            with self.assertRaises(OSError):
                self.build()
        saved = list(self.root.glob("knowledge-build-*/previous/manifest.json"))
        self.assertEqual(1, len(saved))
        self.assertEqual(len(self.records), json.loads(saved[0].read_text(encoding="utf-8"))["record_count"])

    def test_corpus_change_during_build_is_not_published(self):
        with patch.object(builder, "public_corpus", side_effect=[(self.records, self.fingerprint), (self.records, "changed")]):
            with self.assertRaisesRegex(ValueError, "변경"):
                self.build()
        self.assertFalse(self.index.exists())

    def test_only_explicit_download_resolves_a_remote_revision(self):
        api = unittest.mock.Mock()
        api.return_value.model_info.return_value.sha = REVISION
        with patch.dict(sys.modules, {"huggingface_hub": SimpleNamespace(HfApi=api)}):
            manifest = builder.build(self.index, self.cache, "main", download=True)
        self.assertEqual(REVISION, manifest["model_revision"])
        api.assert_called_once_with(token=False)
        api.return_value.model_info.assert_called_once_with(search.MODEL, revision="main")
        builder.load_encoder.assert_called_once_with(REVISION, self.cache, download=True)

    def test_foreign_directory_and_nested_cache_are_not_overwritten(self):
        self.index.mkdir()
        marker = self.index / "private.txt"
        marker.write_text("preserve", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual("preserve", marker.read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            builder.build(self.index, self.index / "models", REVISION)

    def test_offline_build_requires_exact_cached_revision(self):
        with self.assertRaisesRegex(ValueError, "40자리"):
            builder.build(self.index, self.cache)
        builder.load_encoder.assert_not_called()
        self.assertFalse(self.index.exists())

    def test_encoder_runtime_explicitly_disables_downloads_and_remote_code(self):
        with patch.dict(sys.modules, {"sentence_transformers": SimpleNamespace(SentenceTransformer=unittest.mock.Mock())}):
            from sentence_transformers import SentenceTransformer
            self.real_load_encoder(REVISION, self.cache)
            SentenceTransformer.assert_called_once_with(search.MODEL, revision=REVISION, cache_folder=str(self.cache),
                                                       device="cpu", local_files_only=True, trust_remote_code=False, token=False)


@unittest.skipUnless(find_spec("qdrant_client"), "optional qdrant-client is not installed")
class LocalQdrantIntegrationTests(unittest.TestCase):
    def test_real_local_storage_can_close_reopen_and_rebuild_without_a_model_download(self):
        with TemporaryDirectory(prefix=".rag-index-test-", dir=search.ROOT) as temporary:
            root = Path(temporary)
            index, cache = root / "knowledge", root / "models"
            cache.mkdir()
            encoder = FakeEncoder()
            with patch.object(builder, "load_encoder", return_value=encoder), \
                    patch.object(search, "load_encoder", return_value=encoder), \
                    patch.object(builder, "package_versions", return_value=PACKAGES), \
                    patch.object(search, "package_versions", return_value=PACKAGES), \
                    patch.dict(os.environ, {"GAMEWEAVER_RAG_INDEX": str(index)}):
                builder.build(index, cache, REVISION)
                records, fingerprint = public_corpus()
                ids = {row["source_id"] for row in records}
                with ThreadPoolExecutor(max_workers=2) as executor:
                    rankings = list(executor.map(lambda _: search.rank("save system", ids, fingerprint), range(2)))
                self.assertTrue(all(set(ranking) == ids for ranking in rankings))
                builder.build(index, cache, REVISION)
                self.assertEqual(ids, set(search.rank("save system", ids, fingerprint)))
            search.close_index()


if __name__ == "__main__":
    unittest.main()

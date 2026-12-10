"""Optional, offline-only public-knowledge vector search."""

import hashlib
from contextlib import contextmanager
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
from threading import RLock


MODEL = "intfloat/multilingual-e5-small"
DIMENSIONS = 384
COLLECTION = "gameweaver_public_knowledge"
ROOT = Path(__file__).resolve().parents[1]
SCOPE = "public repository JSON and postmortem TSV only; no user documents"
_lock = RLock()
_cached = None


class SemanticUnavailable(RuntimeError):
    """A safe code, never dependency exception text or user content."""


def corpus_fingerprint():
    files = sorted((ROOT / "knowledge/documents").glob("*.json"))
    files.append(ROOT / "knowledge/datasets/game-development-antipatterns/problems.tsv")
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def package_versions():
    return {name: version(name) for name in ("qdrant-client", "sentence-transformers")}


def load_encoder(revision, cache, *, download=False):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL, revision=revision, cache_folder=str(cache), device="cpu",
                               local_files_only=not download, trust_remote_code=False, token=False)


def local_path(value):
    """Only local filesystem paths may be used by the offline runtime."""
    try:
        if not str(value) or str(value).startswith(("\\\\", "//")):
            raise ValueError("network or empty path")
        path = Path(value).resolve()
        if str(path).startswith(("\\\\", "//")):
            raise ValueError("network path")
        return path
    except (OSError, ValueError, TypeError) as exc:
        raise SemanticUnavailable("index-path-invalid") from exc


@contextmanager
def index_lock(path):
    # OS locks are released after a crash; a leftover lock file is harmless.
    with _lock:
        try:
            handle = path.with_name(path.name + ".lock").open("a+b")
        except OSError as exc:
            raise SemanticUnavailable("index-lock-unavailable") from exc
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0, 2)
                if not handle.tell():
                    handle.write(b"\0")
                    handle.flush()
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise SemanticUnavailable("index-busy") from exc
            else:
                import fcntl
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise SemanticUnavailable("index-busy") from exc
            yield
        finally:
            handle.close()


def _read_manifest(path, fingerprint, source_ids):
    try:
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SemanticUnavailable("index-missing") from exc
    except (OSError, ValueError, UnicodeError) as exc:
        raise SemanticUnavailable("index-manifest-invalid") from exc
    if not isinstance(manifest, dict):
        raise SemanticUnavailable("index-manifest-invalid")
    if manifest.get("corpus_sha256") != fingerprint:
        raise SemanticUnavailable("index-stale")
    if (type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1 or manifest.get("model") != MODEL
            or manifest.get("dimensions") != DIMENSIONS
            or not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("model_revision", "")))
            or manifest.get("record_count") != len(source_ids)
            or manifest.get("source_ids") != sorted(source_ids)
            or not isinstance(manifest.get("model_cache"), str)
            or not manifest["model_cache"]
            or manifest.get("scope") != SCOPE
            or not isinstance(manifest.get("packages"), dict)):
        raise SemanticUnavailable("index-manifest-invalid")
    if not (path / "db").is_dir():
        raise SemanticUnavailable("index-storage-missing")
    return manifest


def _open_runtime(path, manifest, encoder=None):
    try:
        from qdrant_client import QdrantClient
        if package_versions() != manifest["packages"]:
            raise SemanticUnavailable("index-dependency-version-mismatch")
        cache = local_path(path / manifest["model_cache"])
        if not cache.is_dir():
            raise SemanticUnavailable("local-model-missing")
        if encoder is None:
            encoder = load_encoder(manifest["model_revision"], cache)
        client = QdrantClient(path=str(path / "db"))
        try:
            count = client.count(COLLECTION, exact=True).count
            if count != manifest["record_count"]:
                raise SemanticUnavailable("index-record-count-mismatch")
            return encoder, _memory_copy(client, count)
        finally:
            client.close()
    except SemanticUnavailable:
        raise
    except ImportError as exc:
        raise SemanticUnavailable("semantic-dependencies-missing") from exc
    except Exception as exc:
        raise SemanticUnavailable("index-or-local-model-unavailable") from exc


def _memory_copy(client, count):
    """Copy the stored collection into in-memory Qdrant once per index version: queries no longer reload every vector
    from disk (1.3 s at 8,631 records), and no file handle stays open while another process rebuilds the index."""
    from qdrant_client import QdrantClient, models
    points, offset = [], None
    while True:
        batch, offset = client.scroll(COLLECTION, limit=2048, offset=offset, with_vectors=True, with_payload=True)
        points += batch
        if offset is None:
            break
    if len(points) != count:
        raise SemanticUnavailable("index-record-count-mismatch")
    memory = QdrantClient(location=":memory:")
    memory.create_collection(COLLECTION, vectors_config=models.VectorParams(size=DIMENSIONS, distance=models.Distance.COSINE))
    memory.upload_points(COLLECTION, points=[models.PointStruct(id=point.id, vector=point.vector, payload=point.payload)
                                             for point in points])
    return memory


def close_index():
    global _cached
    with _lock:
        _cached = None


def rank(query, source_ids, fingerprint):
    """Rank existing public IDs; never ingest project text or call a network API."""
    global _cached
    path = local_path(os.getenv("GAMEWEAVER_RAG_INDEX", str(ROOT / ".rag-index")))
    if not path.is_dir():
        raise SemanticUnavailable("index-missing")
    with index_lock(path):
        manifest = _read_manifest(path, fingerprint, source_ids)
        key = (str(path), hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest())
        if _cached is None or _cached[0] != key:  # a rebuilt index has a new manifest, so it is reloaded here
            _cached = (key, *_open_runtime(path, manifest))
        _, encoder, client = _cached
        try:
            vector = encoder.encode(["query: " + query], normalize_embeddings=True,
                                    show_progress_bar=False)[0].tolist()
            if len(vector) != DIMENSIONS or not all(math.isfinite(value) for value in vector):
                raise SemanticUnavailable("query-vector-invalid")
            # The public corpus is small; rank all IDs before per-project filtering and quotas.
            points = client.query_points(collection_name=COLLECTION, query=vector,
                                         limit=len(source_ids), with_payload=True).points
            ranked = []
            for point in points:
                source_id = (point.payload or {}).get("source_id")
                if source_id not in source_ids or not math.isfinite(float(point.score)):
                    raise SemanticUnavailable("index-payload-invalid")
                ranked.append(source_id)
            if len(ranked) != len(source_ids) or len(ranked) != len(set(ranked)):
                raise SemanticUnavailable("index-payload-invalid")
            return ranked
        except SemanticUnavailable:
            raise
        except Exception as exc:
            raise SemanticUnavailable("semantic-query-unavailable") from exc

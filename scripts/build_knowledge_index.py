"""Build a local vector index from public repository knowledge only."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import mkdtemp
from time import sleep
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gameweaver.rag import public_corpus
from gameweaver.semantic_search import (COLLECTION, DIMENSIONS, MODEL, SCOPE, SemanticUnavailable,
                                       close_index, index_lock, load_encoder, local_path, package_versions)


def _rename(source, destination):
    # Windows scanners can briefly deny directory renames immediately after file writes.
    for delay in (0.05, 0.15, 0.3, None):
        try:
            source.rename(destination)
            return
        except PermissionError:
            if os.name != "nt" or delay is None:
                raise
            sleep(delay)


def build(index_dir, model_cache, revision="main", download=False):
    index_dir, model_cache = local_path(index_dir), local_path(model_cache)
    if model_cache == index_dir or model_cache.is_relative_to(index_dir):
        raise ValueError("모델 캐시는 교체할 인덱스 폴더 밖에 두세요.")
    index_dir.parent.mkdir(parents=True, exist_ok=True)
    with index_lock(index_dir):
        if index_dir.exists():
            if not index_dir.is_dir():
                raise ValueError("인덱스 출력 경로가 폴더가 아닙니다.")
            entries = {path.name for path in index_dir.iterdir()}
            if entries:
                try:
                    previous = json.loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
                except (OSError, ValueError, UnicodeError) as exc:
                    raise ValueError("확인되지 않은 기존 폴더는 교체하지 않습니다.") from exc
                if (entries != {"db", "manifest.json"} or not (index_dir / "db").is_dir()
                        or not isinstance(previous, dict) or previous.get("model") != MODEL
                        or previous.get("schema_version") != 1 or previous.get("scope") != SCOPE):
                    raise ValueError("확인되지 않은 기존 폴더는 교체하지 않습니다.")
        staging = Path(mkdtemp(prefix=index_dir.name + "-build-", dir=index_dir.parent))
        previous, published = staging / "previous", False
        try:
            staged = staging / "index"
            manifest = _build(staged, model_cache, revision, download)
            # The final cache path is relative to the published index, not its staging folder.
            manifest["model_cache"] = os.path.relpath(model_cache, index_dir)
            (staged / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            close_index()
            if index_dir.exists():
                _rename(index_dir, previous)
            try:
                _rename(staged, index_dir)
            except OSError:
                if previous.exists():
                    _rename(previous, index_dir)
                raise
            published = True
            return manifest
        finally:
            # Keep the previous index if even rollback fails; never delete the only copy.
            if published or not previous.exists():
                shutil.rmtree(staging)


def passage(row):
    return "passage: " + row.get("_text", " ".join(str(row.get(key, "")) for key in ("title", "topic", "excerpt", "lesson")))


def _build(index_dir, model_cache, revision, download):
    from qdrant_client import QdrantClient, models

    if download:
        from huggingface_hub import HfApi
        revision = HfApi(token=False).model_info(MODEL, revision=revision).sha
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("오프라인 빌드는 --revision에 캐시된 모델의 40자리 commit SHA가 필요합니다.")
    records, fingerprint = public_corpus()
    encoder = load_encoder(revision, model_cache, download=download)
    vectors = encoder.encode([passage(row) for row in records], batch_size=32, normalize_embeddings=True, show_progress_bar=True)
    if vectors.shape != (len(records), DIMENSIONS):
        raise ValueError("임베딩 차원이 예상과 다릅니다.")
    import numpy as np
    if not np.isfinite(vectors).all():
        raise ValueError("유효하지 않은 임베딩이 생성되었습니다.")
    index_dir.mkdir(parents=True, exist_ok=True)
    client = QdrantClient(path=str(index_dir / "db"))
    try:
        client.create_collection(COLLECTION, vectors_config=models.VectorParams(size=DIMENSIONS, distance=models.Distance.COSINE))
        client.upload_points(COLLECTION, points=[models.PointStruct(
            id=str(uuid5(NAMESPACE_URL, row["source_id"])), vector=vector.tolist(),
            payload={"source_id": row["source_id"], "kind": row["_kind"]}) for row, vector in zip(records, vectors)])
        if client.count(COLLECTION, exact=True).count != len(records):
            raise ValueError("벡터 인덱스 레코드 수가 일치하지 않습니다.")
    finally:
        client.close()
    # A manifest is published only after a complete build. Partial builds fail closed.
    if public_corpus()[1] != fingerprint:
        raise ValueError("빌드 중 지식 자료가 변경되었습니다. 새 경로에 다시 빌드하세요.")
    manifest = {"schema_version": 1, "model": MODEL, "model_revision": revision,
                "dimensions": DIMENSIONS, "corpus_sha256": fingerprint, "record_count": len(records),
                "source_ids": sorted(row["source_id"] for row in records), "packages": package_versions(),
                "model_cache": os.path.relpath(model_cache, index_dir),
                "scope": SCOPE}
    (index_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-dir", type=Path, default=ROOT / ".rag-index")
    parser.add_argument("--model-cache", type=Path, default=ROOT / ".model-cache")
    parser.add_argument("--revision", default="main")
    parser.add_argument("--download-model", action="store_true", help="Explicitly allow public Hugging Face model download.")
    args = parser.parse_args()
    try:
        manifest = build(args.index_dir, args.model_cache, args.revision, args.download_model)
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        reason = str(exc) if isinstance(exc, SemanticUnavailable) else type(exc).__name__
        parser.exit(1, f"인덱스 빌드 실패: {reason}. 의존성/모델 캐시/출력 경로를 확인하세요.\n")
    print(json.dumps({key: manifest[key] for key in ("record_count", "model", "model_revision", "corpus_sha256")}, ensure_ascii=False))

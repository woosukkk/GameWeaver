"""Classify the public knowledge corpus by its embeddings and project it to 2D for web/knowledge-map.html."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gameweaver.rag import public_corpus
from gameweaver.semantic_search import MODEL, load_encoder
from scripts.build_knowledge_index import passage

OUTPUT = ROOT / "web" / "knowledge-map.json"
GROUPS = ("GitHub 이슈", "엔진 포럼", "itch.io 개발일지", "실패 사례", "지식 문서")
SOURCES = {"issue": 0, "forum": 1, "devlog": 2}  # topics classified into the ISSUES categories
# The fixed evaluation scope: planner engines and genres (knowledge/engines, knowledge/genres).
ENGINES = ("Unity", "Unreal Engine", "Godot")
GENRES = ("Action", "Platformer", "Puzzle", "RPG", "Simulation", "Visual Novel", "Roguelike")
SCOPE = {name.casefold() for name in (*ENGINES, *GENRES, "itch.io", "open", "closed")}
CASES = {"team": "팀 구성", "planning": "기획·계획", "communication": "의사소통", "cutting-features": "기능 삭감",
         "scope": "범위 과다", "delays": "일정 지연", "crunch-time": "크런치", "feature-creep": "기능 팽창",
         "budget": "예산", "multiple-projects": "병행 프로젝트", "security": "보안"}
DOCUMENTS = {"engine": "엔진 시스템", "genre": "장르 시스템", "platform": "플랫폼·출시"}
# Issue categories matched against GitHub label words; the first matching category wins, so specific areas precede bug/feature.
ISSUES = (
    ("성능", ("perf", "performance", "optimization", "optimisation", "lag", "fps", "memory")),
    ("그래픽·렌더링", ("render", "rendering", "renderer", "graphics", "graphic", "shader", "shaders", "visual", "visuals",
                   "sprite", "sprites", "animation", "lighting", "vulkan", "opengl", "d3d12", "metal", "fx", "vfx")),
    ("오디오", ("audio", "sound", "music", "sfx")),
    ("네트워크·멀티플레이", ("network", "networking", "multiplayer", "netcode", "server", "online", "lobby", "net")),
    ("UI·입력", ("ui", "ux", "gui", "interface", "hud", "menu", "usability", "input", "controls", "controller")),
    ("빌드·플랫폼", ("build", "buildsystem", "platform", "windows", "linux", "macos", "android", "ios", "web", "html5",
                 "ci", "compile", "compilation", "packaging", "porting", "dependencies")),
    ("문서·현지화", ("doc", "docs", "documentation", "translation", "translations", "localization", "localisation",
                "i18n", "l10n")),
    ("게임플레이·콘텐츠", ("gameplay", "balance", "balancing", "mechanics", "ai", "map", "maps", "mission", "missions",
                   "campaign", "quest", "content", "mod", "mods", "modding", "scripting", "editor", "physics",
                   "navigation")),
    ("기능 요청", ("feature", "enhancement", "idea", "wishlist", "request", "proposal", "suggestion")),
    ("버그·크래시", ("bug", "crash", "regression", "defect", "error")),
)


def seed_category(tags):
    """Issue category from label/forum-category words, or None when no label says it.

    Scope tags are not labels: the genre "Visual Novel" must not read as the word "visual".
    """
    words = {word for tag in tags if str(tag).casefold() not in SCOPE for word in re.findall(r"[a-z0-9]+", str(tag).casefold())}
    return next((name for name, keys in ISSUES if words & set(keys)), None)


def classify(vectors, seeds):
    """Nearest-centroid labels for unseeded rows and leave-one-out accuracy on seeded rows.

    vectors: L2-normalised rows; seeds: category name or None per row.
    Returns (labels, scores, accuracy); accuracy is None with fewer than two seeded categories.
    """
    import numpy as np
    names = sorted({seed for seed in seeds if seed})
    sums = np.stack([vectors[[i for i, seed in enumerate(seeds) if seed == name]].sum(0) for name in names])
    counts = np.array([sum(seed == name for seed in seeds) for name in names], dtype=float)

    def nearest(vector, own=None):
        totals, sizes = sums.copy(), counts.copy()
        if own is not None:
            totals[own] -= vector
            sizes[own] -= 1
        norms = np.linalg.norm(totals, axis=1)
        scores = np.where((sizes > 0) & (norms > 0), totals @ vector / np.where(norms > 0, norms, 1), -np.inf)
        best = int(scores.argmax())
        return names[best], float(scores[best])

    labels, scores, hits, seeded = [], [], 0, 0
    for vector, seed in zip(vectors, seeds):
        if seed:
            seeded += 1
            hits += nearest(vector, names.index(seed))[0] == seed
            labels.append(seed)
            scores.append(1.0)
        else:
            label, score = nearest(vector)
            labels.append(label)
            scores.append(score)
    return labels, scores, (hits / seeded if len(names) > 1 else None)


def neighbors(vectors, k=5, chunk=1024):
    """Top-k cosine neighbours [[index, similarity], ...] per L2-normalised row, excluding the row itself."""
    import numpy as np
    k = min(k, len(vectors) - 1)
    result = []
    for start in range(0, len(vectors), chunk):
        for offset, row in enumerate(vectors[start:start + chunk] @ vectors.T):
            if k <= 0:
                result.append([])
                continue
            row[start + offset] = -np.inf
            top = np.argpartition(-row, k - 1)[:k]
            result.append([[int(i), round(float(row[i]), 3)] for i in top[np.argsort(-row[top])]])
    return result


def build(model_cache, revision):
    import numpy as np
    from sklearn.manifold import TSNE

    records, _ = public_corpus()
    # Issues, forum posts and devlogs embed their title only: the source boilerplate in their RAG passage
    # ("Godot forum question in …", the label list) would cluster by source and leak the label being predicted.
    texts = ["passage: " + row["title"] if row["_kind"] == "document" and row["topic"] in SOURCES else passage(row)
             for row in records]
    vectors = load_encoder(revision, model_cache).encode(texts, batch_size=64, normalize_embeddings=True,
                                                         show_progress_bar=True)
    issues = [i for i, row in enumerate(records) if row["_kind"] == "document" and row["topic"] in SOURCES]
    # Devlogs have no labels, so every devlog is classified by its embedding.
    seeds = [None if records[i]["topic"] == "devlog" else seed_category(records[i].get("tags", [])) for i in issues]
    labels, scores, accuracy = classify(vectors[issues], seeds)
    by_issue = dict(zip(issues, zip(labels, scores, seeds)))

    rows = []
    for i, row in enumerate(records):
        if i in by_issue:
            label, score, seed = by_issue[i]
            rows.append((SOURCES[row["topic"]], label, 0 if seed else 1, score))
        elif row["_kind"] == "case":
            rows.append((3, CASES.get(row["topic"], row["topic"] or "기타"), 0, 1.0))
        else:
            rows.append((4, DOCUMENTS.get(row["topic"], row["topic"]), 0, 1.0))
    scopes = [scope(row.get("tags", [])) for row in records]
    coverage = [[0] * (len(ENGINES) + 1) for _ in range(len(GENRES) + 1)]  # last row/column: not genre/engine specific
    for engine, genres in scopes:
        for genre in genres or [len(GENRES)]:
            coverage[genre][len(ENGINES) if engine < 0 else engine] += 1
    categories = sorted({(group, label) for group, label, _, _ in rows})
    index = {category: n for n, category in enumerate(categories)}

    points = TSNE(n_components=2, metric="cosine", init="pca", random_state=0,
                  perplexity=min(30, len(records) - 1)).fit_transform(vectors)
    points = (points - points.min(0)) / np.ptp(points, axis=0)
    seeded = sum(seed is not None for seed in seeds)
    majority = max((seeds.count(name) for name in set(seeds) - {None}), default=0)
    return {
        "generated": date.today().isoformat(), "model": MODEL, "projection": "t-SNE (cosine)",
        "stats": {"records": len(records), "issues": len(issues), "label_classified": seeded,
                  "embedding_classified": len(issues) - seeded,
                  "loo_accuracy": None if accuracy is None else round(accuracy, 3),
                  "majority_baseline": round(majority / seeded, 3) if seeded else None},
        "groups": list(GROUPS), "engines": list(ENGINES), "genres": list(GENRES), "coverage": coverage,
        "categories": [[label, group] for group, label in categories],
        # Point: x, y, category, title, url, method (0 label, 1 embedding), similarity, engine (-1 none), genre bitmask,
        # nearest neighbours in the full embedding space [[point index, cosine], ...].
        "points": [[round(float(x), 4), round(float(y), 4), index[(group, label)], row["title"], row.get("citation", ""),
                    method, round(score, 3), engine, sum(1 << genre for genre in genres), near]
                   for (x, y), row, (group, label, method, score), (engine, genres), near
                   in zip(points, records, rows, scopes, neighbors(vectors))],
    }


def scope(tags):
    """(engine index or -1, genre indexes) named by a record's tags."""
    names = {str(tag).casefold() for tag in tags}
    engine = next((i for i, name in enumerate(ENGINES) if name.casefold() in names), -1)
    return engine, [i for i, name in enumerate(GENRES) if name.casefold() in names]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-cache", type=Path, default=ROOT / ".model-cache")
    parser.add_argument("--revision", help="40-char model SHA; defaults to the one pinned in .rag-index/manifest.json")
    args = parser.parse_args()
    revision = args.revision or json.loads((ROOT / ".rag-index" / "manifest.json").read_text(encoding="utf-8"))["model_revision"]
    result = build(args.model_cache, revision)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(result["stats"], ensure_ascii=False))

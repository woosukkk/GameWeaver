"""Developer-authored bilingual retrieval smoke checks, not an independent benchmark."""

import argparse
import json
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gameweaver.rag import COMMUNITY, retrieve


CASES = (
    ("unity-data", "Unity", "save inventory persistence serialization", "저장 불러오기 인벤토리 직렬화"),
    ("unity-build", "Unity", "build profiler performance hardware", "빌드 성능 측정 기기 메모리"),
    ("unreal-ai-save", "Unreal Engine", "behavior blackboard enemy", "적 인공지능 행동 트리 상태 설계"),
    ("unreal-package", "Unreal Engine", "package cook stage distribution", "게임 패키징 배포 준비"),
    ("godot-save", "Godot", "save persistent serialize JSON", "진행 상황 저장 불러오기"),
    ("godot-export", "Godot", "export preset profiling memory", "내보내기 설정 성능 측정"),
)


def check():
    project = {"name": "Retrieval diagnostic", "genre": "Puzzle", "platform": "PC", "duration_weeks": 8,
               "mandatory_features": [], "constraints": []}
    report = {"label": "개발자 작성 smoke 진단이며 독립 벤치마크가 아닙니다.",
              "project": project, "limit": 4,
              "hit_policy": "기대 ID가 상위 4개에 있고 실제 검색 method가 요청 mode와 일치하며 warning이 없을 때만 Hit으로 집계합니다.",
              "modes": {}}
    previous_mode = os.environ.get("GAMEWEAVER_RAG_MODE")
    try:
        for mode in ("lexical", "vector", "hybrid"):
            os.environ["GAMEWEAVER_RAG_MODE"] = mode
            results = []
            for expected, engine, english, korean in CASES:
                for language, query in (("en", english), ("ko", korean)):
                    started = perf_counter()
                    evidence = retrieve({**project, "engine": engine, "description": query}, limit=4)
                    elapsed_ms = round((perf_counter() - started) * 1000, 3)
                    rows = [{"rank": rank, "source_id": row["source_id"], "method": row.get("retrieval_method"),
                             "warning": row.get("retrieval_warning"), "elapsed_ms": elapsed_ms}
                            for rank, row in enumerate(evidence, 1)]
                    expected_rank = next((row["rank"] for row in rows if row["source_id"] == expected), None)
                    succeeded = bool(rows) and all(row["method"] == mode and not row["warning"] for row in rows)
                    results.append({"engine": engine, "language": language, "query": query, "expected_source_id": expected,
                                    "expected_rank": expected_rank, "expected_present": expected_rank is not None,
                                    "mode_succeeded": succeeded, "hit_at_4": succeeded and expected_rank is not None,
                                    "elapsed_ms": elapsed_ms, "rows": rows})
            hits = sum(result["hit_at_4"] for result in results)
            report["modes"][mode] = {"queries": len(results), "mode_successes": sum(result["mode_succeeded"] for result in results),
                                     "fallback_queries": sum(any(row["method"] == "lexical-fallback" for row in result["rows"]) for result in results),
                                     "hits_at_4": hits, "hit_at_4": round(hits / len(results), 4), "results": results}
    finally:
        if previous_mode is None:
            os.environ.pop("GAMEWEAVER_RAG_MODE", None)
        else:
            os.environ["GAMEWEAVER_RAG_MODE"] = previous_mode
    return report


GENRES = ("Action", "Platformer", "Puzzle", "RPG", "Simulation", "Visual Novel", "Roguelike")
ENGINES = ("Unity", "Unreal Engine", "Godot")
SCOPE_QUERIES = (("ko", "핵심 플레이 루프와 MVP 범위, 일정 위험"), ("en", "core gameplay loop MVP scope schedule risk"))


def _ms(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 1)


def scope_check():
    """Every fixed genre x engine pair: does the evidence stay on its engine and bring in-scope community posts?"""
    previous_mode = os.environ.get("GAMEWEAVER_RAG_MODE")
    report = {"label": "장르 7 x 엔진 3 x 질의 2(한/영) 고정 범위 진단. 정답 문서가 없는 범위 적합성 측정입니다.", "modes": {}}
    try:
        for mode in ("lexical", "vector", "hybrid"):
            os.environ["GAMEWEAVER_RAG_MODE"] = mode
            rows, times = [], []
            for genre in GENRES:
                for engine in ENGINES:
                    for language, query in SCOPE_QUERIES:
                        project = {"name": "Scope diagnostic", "genre": genre, "engine": engine, "platform": "PC",
                                   "duration_weeks": 8, "mandatory_features": [], "constraints": [], "description": query}
                        started = perf_counter()
                        evidence = retrieve(project, limit=4)
                        times.append((perf_counter() - started) * 1000)
                        tags = [{str(tag).casefold() for tag in row.get("tags", [])} for row in evidence]
                        others = {name.casefold() for name in ENGINES if name != engine}
                        community = [t for row, t in zip(evidence, tags) if row.get("topic") in COMMUNITY]
                        rows.append({"genre": genre, "engine": engine, "language": language,
                                     "off_engine": sum(bool(t & others) for t in tags),
                                     "community": len(community),
                                     "community_in_scope": sum(genre.casefold() in t or engine.casefold() in t for t in community),
                                     "curated_scope": any(row.get("topic") in ("engine", "genre") for row in evidence),
                                     "source_ids": [row["source_id"] for row in evidence]})
            report["modes"][mode] = {
                "queries": len(rows), "off_engine_rows": sum(r["off_engine"] for r in rows),
                "with_community": sum(r["community"] > 0 for r in rows),
                "community_in_scope": sum(r["community_in_scope"] for r in rows), "community_rows": sum(r["community"] for r in rows),
                "with_curated_scope_note": sum(r["curated_scope"] for r in rows),
                "latency_ms": {"p50": _ms(times, 0.5), "p95": _ms(times, 0.95), "max": round(max(times), 1)}, "results": rows}
    finally:
        if previous_mode is None:
            os.environ.pop("GAMEWEAVER_RAG_MODE", None)
        else:
            os.environ["GAMEWEAVER_RAG_MODE"] = previous_mode
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="store_true", help="also run the genre x engine scope diagnostic")
    args = parser.parse_args()
    report = check()
    if args.scope:
        report["scope"] = scope_check()
    print(json.dumps(report, ensure_ascii=False, indent=2))

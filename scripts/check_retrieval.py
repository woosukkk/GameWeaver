"""Developer-authored bilingual retrieval smoke checks, not an independent benchmark."""

import argparse
import json
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gameweaver.rag import retrieve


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


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(check(), ensure_ascii=False, indent=2))

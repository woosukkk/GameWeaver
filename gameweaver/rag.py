"""Retrieve compact, attributed game-development evidence for the planning agent."""

import csv
import json
import os
import re
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path

from . import semantic_search


DATASET = Path(__file__).parent.parent / "knowledge" / "datasets" / "game-development-antipatterns" / "problems.tsv"
DOCUMENTS = Path(__file__).parent.parent / "knowledge" / "documents"
SOURCE = "https://doi.org/10.5281/zenodo.5828315"
TOKEN = re.compile(r"[0-9A-Za-z가-힣]+")
COMMUNITY = {"issue", "forum", "devlog"}


def public_corpus():
    fingerprint = semantic_search.corpus_fingerprint()
    documents = [{**row, "_kind": "document"} for row in _documents(fingerprint)]
    cases = [{**_evidence(index, row), "_kind": "case",
              "_text": " ".join((row.get("game", ""), row.get("problem_type", ""),
                                  row.get("problem_from_postmortem", ""), row.get("antipattern", "")))}
             for index, row in enumerate(_rows(fingerprint), 1)]
    records = documents + cases
    if len({row["source_id"] for row in records}) != len(records):
        raise ValueError("공개 지식 source_id가 중복되었습니다.")
    return records, fingerprint


def _applicable(row, project):
    tags = {str(tag).casefold() for tag in row.get("tags", [])}
    engines = {"unity", "unreal engine", "godot"}
    requested = str(project.get("engine", "")).casefold()
    typed = tags & engines
    if typed and requested and requested not in typed:
        return False
    # Engine notes use platform tags as related profiling/export topics.
    if row.get("topic") == "engine":
        return True
    aliases = {"steam": "pc", "windows": "pc", "linux": "pc", "macos": "pc",
               "android": "mobile", "ios": "mobile", "browser": "web"}
    requested = str(project.get("platform", "")).casefold()
    typed = {aliases.get(tag, tag) for tag in tags} & {"pc", "mobile", "web"}
    if typed and requested and aliases.get(requested, requested) not in typed:
        return False
    # Android/iOS are mutually exclusive only when the project names a specific OS.
    if requested in {"android", "ios"} and tags & {"android", "ios"} and requested not in tags:
        return False
    return True


def _lexical(project, records):
    query = _tokens(" ".join(_project_terms(project)))
    selectors = {str(project.get(key, "")).casefold() for key in ("genre", "engine", "platform")}
    ranked = []
    for index, row in enumerate(records):
        text = " ".join((row["title"], row["topic"], row["excerpt"], row["lesson"], *row.get("tags", [])))
        tags = {tag.casefold() for tag in row.get("tags", [])}
        if row["_kind"] == "case":
            score = len(query & _tokens(row["_text"])) + (3 if row["topic"].casefold() in query else 0)
        else:
            score = 5 * len(query & _tokens(text)) + 10 * len(selectors & tags)
        if score:
            ranked.append((score, index, row["source_id"]))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [source_id for _, _, source_id in ranked]


def _fuse(lexical, dense):
    scores, order = {}, {}
    for ranking in (lexical, dense):
        for rank, source_id in enumerate(ranking, 1):
            scores[source_id] = scores.get(source_id, 0) + 1 / (60 + rank)
            order.setdefault(source_id, len(order))
    return sorted(scores, key=lambda source_id: (-scores[source_id], order[source_id]))


def retrieve(project, limit=4):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= 50:
        raise ValueError("검색 수는 0~50 정수여야 합니다.")
    if not limit:
        return []
    corpus, fingerprint = public_corpus()
    records = [row for row in corpus if _applicable(row, project)]
    by_id = {row["source_id"]: row for row in records}
    lexical = _lexical(project, records)
    mode = os.getenv("GAMEWEAVER_RAG_MODE", "hybrid").casefold()
    warning, dense = None, []
    if mode not in ("lexical", "vector", "hybrid"):
        warning, mode = "rag-mode-invalid", "lexical-fallback"
    elif mode != "lexical":
        try:
            query = " ".join([str(project.get("description", "")), *map(str, project.get("mandatory_features", [])),
                              f"Engine: {project.get('engine', '')}. Genre: {project.get('genre', '')}. Platform: {project.get('platform', '')}."])
            dense = [value for value in semantic_search.rank(query, {row["source_id"] for row in corpus}, fingerprint) if value in by_id]
        except semantic_search.SemanticUnavailable as exc:
            warning, mode = str(exc), "lexical-fallback"
    rankings = {}
    for kind in ("document", "case"):
        left = [value for value in lexical if by_id[value]["_kind"] == kind]
        right = [value for value in dense if by_id[value]["_kind"] == kind]
        ids = right if mode == "vector" else _fuse(left, right) if mode == "hybrid" else left
        rankings[kind] = [by_id[source_id] for source_id in ids]
    # Half the slots stay with curated engine/genre/platform notes. The other half is project experience: postmortem
    # cases alternate with community posts (issues, forums, devlogs), so thousands of community titles add real
    # examples without pushing the curated planning notes out of the evidence.
    community = [item for item in rankings["document"] if item["topic"] in COMMUNITY]
    rankings["document"] = [item for item in rankings["document"] if item["topic"] not in COMMUNITY]
    rankings["case"] = [item for pair in zip_longest(rankings["case"], community) for item in pair if item is not None]
    document_limit = max(1, limit // 2)
    selected, topics = [], set()
    for item in rankings["document"]:
        if item["topic"] not in topics:
            selected.append(item)
            topics.add(item["topic"])
        if len(selected) == document_limit:
            break
    selected += [item for item in rankings["document"] if item not in selected][:document_limit - len(selected)]
    selected += rankings["case"][:limit - len(selected)]
    return [{**{key: value for key, value in row.items() if not key.startswith("_")},
             "retrieval_method": mode, **({"retrieval_warning": warning} if warning else {})} for row in selected]


def link_evidence(tasks, evidence, limit=2):
    for task in tasks:
        if "evidence_source_ids" in task:
            continue
        query = _tokens(" ".join((task["name"], task["category"], *task["required_skills"])))
        ranked = []
        for index, item in enumerate(evidence):
            text = " ".join(str(item.get(key, "")) for key in ("title", "topic", "excerpt", "lesson", "content"))
            score = len(query & _tokens(text))
            if score:
                ranked.append((score, index, item["source_id"]))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        task["evidence_source_ids"] = [source_id for _, _, source_id in ranked[:limit]]
    return tasks


def _project_terms(project):
    values = [project.get(key, "") for key in ("name", "genre", "engine", "platform", "description", "content_scale")]
    values += project.get("mandatory_features", []) + project.get("constraints", [])
    if project.get("duration_weeks", 52) <= 6:
        values += ["planning", "scope", "delays", "cutting-features"]
    if project.get("content_scale") == "대규모":
        values += ["scope", "feature-creep", "crunch-time"]
    values.append("team")
    return [str(value) for value in values]


@lru_cache(maxsize=32768)  # corpus texts repeat on every query; tokenizing 8,600 records each time took ~0.5 s
def _tokens(text):
    return frozenset(value.casefold() for value in TOKEN.findall(text) if len(value) > 2 and value.casefold() not in {"game", "게임", "project"})


@lru_cache
def _rows(fingerprint=None):
    with DATASET.open(encoding="utf-8-sig", newline="") as file:
        return tuple(row for row in csv.DictReader(file, delimiter="\t") if row.get("problem_from_postmortem"))


@lru_cache
def _documents(fingerprint=None):
    return tuple(document for path in sorted(DOCUMENTS.glob("*.json")) for document in json.loads(path.read_text(encoding="utf-8")))


def _evidence(index, row):
    excerpt = " ".join(row["problem_from_postmortem"].split())
    return {
        "source_id": f"gas2022-{index}",
        "title": f"{row.get('game') or 'Unknown game'} ({row.get('year') or 'unknown year'})",
        "topic": row.get("problem_type", ""),
        "excerpt": excerpt[:600],
        "lesson": row.get("antipattern", "").strip("()"),
        "citation": SOURCE,
    }

"""Concrete draft task outputs and structural contract checks."""

import json
from functools import lru_cache

from .catalog import KNOWLEDGE


CONTRACT_FIELDS = ("deliverables", "acceptance_criteria", "evidence_source_ids")


@lru_cache
def _templates():
    with (KNOWLEDGE / "common" / "task-contracts.json").open(encoding="utf-8") as source:
        return {name.casefold(): values for name, values in json.load(source).items()}


def rule_details(task, project):
    name = task["name"]
    values = _templates().get(name.casefold(), (
        ["초안: {engine}의 '{name}' 구현 장면 또는 모듈", "초안: '{name}'의 입력·예상 결과·관찰 결과 기록"],
        ["초안: '{name}'의 정상 입력과 예외 입력을 각각 1건 이상 실행해 예상 결과와 비교합니다.",
         "초안: {platform}에서 '{name}'의 진입·종료·재시작 상태와 선행 작업 연결을 확인합니다."],
    ))
    context = {key: str(project.get(key, "")) for key in ("engine", "dimension", "genre", "platform")}
    context["name"] = name
    return {"deliverables": [value.format(**context) for value in values[0]],
            "acceptance_criteria": [value.format(**context) for value in values[1]],
            "evidence_source_ids": []}


def contract_errors(task, known_evidence_ids=None):
    errors = []
    for field, label in (("deliverables", "산출물"), ("acceptance_criteria", "완료 기준")):
        values = task.get(field)
        if (not isinstance(values, list) or not 1 <= len(values) <= 10
                or any(not isinstance(value, str) or not value.strip() or len(value) > 500 for value in values)):
            errors.append(f"'{task.get('name', '')}'의 {label}은 비어 있지 않은 문자열 목록이어야 합니다.")
    sources = task.get("evidence_source_ids")
    if (not isinstance(sources, list) or len(sources) > 10
            or any(not isinstance(value, str) or not value.strip() or len(value) > 200 for value in sources)):
        errors.append(f"'{task.get('name', '')}'의 근거 ID 목록이 올바르지 않습니다.")
    elif len(sources) != len(set(sources)):
        errors.append(f"'{task.get('name', '')}'의 근거 ID가 중복되었습니다.")
    elif known_evidence_ids is not None and set(sources) - set(known_evidence_ids):
        errors.append(f"'{task.get('name', '')}'에 제공되지 않은 근거 ID가 있습니다.")
    return errors

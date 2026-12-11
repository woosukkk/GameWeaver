# Architecture

```text
브라우저 (5개 보기: 설계 · 실행 계획 · 업무와 일정 · 진행 기록 · 근거와 문서)
  │ 대화형 입력 ──────────► /api/intake ──► Intake (질문 1개 + 초안 검증, 완료 판단은 코드)
  │ 계획 만들기·수정 요청 ─► /api/plan, /api/refine  (Accept: application/x-ndjson → 진행 상황을 한 줄씩)
  │                           │
  │                           ├─► 자료 확인: 공개 지식 8,631건 하이브리드 검색 + 내 문서(FULLTEXT)
  │                           │      └─ 부족하면(장르·엔진 '기타', 템플릿 없는 필수 기능, 지식에 없는 팀원 기술, 공개 자료 2건 미만)
  │                           │         웹 검색(OpenAI web_search, 모르는 기능·기술 이름을 함께 전달) → 근거로 바로 사용, 계획 저장 뒤 'AI 수집' 문서로 저장
  │                           ├─► Harness Builder (knowledge/의 공통·장르·엔진 지식 → Context·Rule·Tool·Workflow)
  │                           ├─► Planning Agent (OpenAI Responses API, strict JSON Schema, 도구 3개)
  │                           │      search_knowledge · validate_plan · preview_assignment   ↺ 검증 오류로 재작성
  │                           ├─► Planning Engine (배정 · 일정) → Validator (가용 시간·의존성·편중·필수 기능·계약)
  │                           └─► MySQL (연결 풀) 저장: 입력·결과·버전
  │ 진행 기록·회고·문서 ──► /api/plans/{id}/outcomes · retrospective, /api/documents
  │ AI 보조 ──────────────► /api/plans/{id}/research (웹 자료 → 문서), /api/plans/{id}/draft (회고·GDD 초안)
  └ 내보내기 ─────────────► Markdown(브라우저), /api/export (JSON)
```

## 책임 경계

- **LLM은 제안, 코드는 판단**: 모델은 질문 문장, 업무·핵심 루프, 자료 요약, 초안 문장만 만듭니다. 배정·일정·검증, 대화 입력의 완료 여부, 허용값(장르·엔진·기간·숙련도) 검사, 사용자가 말하지 않은 값의 "확인 필요" 판정은 코드가 합니다.
- 모든 AI 응답은 strict JSON Schema로 받고 코드가 다시 거릅니다. 웹·문서·대화 내용은 지시가 아닌 데이터로만 다룹니다. AI 요청은 OpenAI에 저장하지 않습니다(`store: false`).

## 구성 요소

- **Web UI** (`web/`): 순수 HTML/CSS/JS. 주소 해시로 전환하는 5개 보기, 대화형 입력, 진행 상황 패널(스트리밍), 담당자별 카드, 상태 버튼 자동 저장(바뀐 업무 한 줄만, 누른 계획에만).
- **HTTP API** (`app.py`): 표준 라이브러리 서버. 인증·CSRF·호출 제한(로그인, 대화 입력, AI 보조), 입력 검증, NDJSON 진행 스트림, 요청 ID와 JSON 한 줄 로그(`ai_call` 이벤트에 토큰 사용량). 시작 시 검색 모델을 백그라운드로 미리 불러옵니다.
- **Intake** (`gameweaver/intake.py`): 빠진 항목만 한 번에 하나씩 묻고, 모델이 채운 값은 사용자의 마지막 말(별칭 포함)과 대조해 근거가 없으면 "확인 필요"로 돌립니다. 다 채워지면 요약을 보여 주고, 사용자가 동의한 다음 턴에만 완료됩니다.
- **Assist** (`gameweaver/assist.py`): 자료 부족 판단, 웹 자료 수집(https만), 회고·GDD 초안. 초안은 화면에만 채우고 저장은 사용자가 합니다.
- **Harness Builder · Planning Engine · Validator** (`gameweaver/planner.py`): 장르별 업무, 스킬 매칭 배정, 의존성 일정, 검증. 일정 초과 오류는 "가장 늦게 끝나는 담당자: N주 / 기간 M주"처럼 숫자를 알려 줍니다.
- **Planning Agent** (`gameweaver/ai.py`): 팀 가용 시간을 미리 계산해 입력에 넣고, 모델 최대 3회·도구 최대 6회·시간 예산 120초(`GAMEWEAVER_AI_TIMEOUT`), `reasoning.effort=low`. 저장·확정 도구는 없습니다. 진행 소식을 `on_event`로 알립니다. 실패하면 같은 Harness의 규칙 기반 계획으로 전환합니다.
- **RAG** (`gameweaver/rag.py`, `semantic_search.py`): 공개 지식 요약 75건 + CC BY 4.0 포스트모템 440건을 키워드·태그와 multilingual-e5-small 임베딩으로 검색해 RRF로 결합합니다. 벡터는 Qdrant Local, 엔진·플랫폼 필터와 요약/사례 수량 제한을 적용합니다. 인덱스 불일치 시 이유를 표시하고 키워드 검색으로 전환하며, 런타임은 모델을 내려받지 않습니다. 사용자 문서는 공개 인덱스에 넣지 않습니다.
- **MVP 범위 축소** (`gameweaver/scope.py`): 필수·선행 작업을 보호하고 선택 업무를 연기해 기존 배정·일정·검증으로 다시 계산합니다. 적용하면 새 초안 버전을 만들며 LLM 호출은 없습니다.
- **Repository** (`gameweaver/repository.py`): MySQL 연결 풀(반납 시 세션 초기화로 GET_LOCK 잠금도 해제, 풀이 차면 일반 연결로 대체), 계획 버전과 프로젝트 이름 잠금, 동시 저장 데드락(1213) 최대 3회 재시도. 입력·결과·수정 요청·실측·회고·문서(GDD·플레이테스트·AI 수집)를 보존합니다.

## 측정

화면(Lighthouse), 서버 부하(`scripts/load_test.py`), 검색 품질(`scripts/check_retrieval.py`), AI 품질·속도·비용(`scripts/ai_benchmark.py`, `promptfooconfig.yaml`)을 저장소 안에서 다시 잴 수 있습니다. 결과와 대시보드는 `docs/benchmarks/`, 절차는 README의 "벤치마크와 성능 측정"에 있습니다.

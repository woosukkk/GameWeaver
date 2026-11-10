# Architecture

```text
Web form → HTTP API → Project Analyzer → Harness Builder ← Knowledge Retriever
                                      → Planning Agent → OpenAI Responses API
                                              ↓                 ↑ retry
                                        Planning Engine → Tools → Validator
                                              ↓
                                      Structured Result → MySQL
```

- Web UI는 구조화 입력과 결과 표시만 담당합니다.
- API는 입력 검증, 계획 요청 전달, 오류 응답을 담당합니다.
- Harness Builder는 `knowledge/`의 공통·장르·엔진 지식에서 프로젝트에 필요한 Context, Rule, Tool, Workflow를 선택합니다.
- Knowledge Retriever는 프로젝트 조건과 관련된 공개 게임 개발 사례를 검색해 출처가 포함된 짧은 근거를 Harness에 추가합니다.
- Planning Engine은 장르별 태스크를 만들고 등록된 계산 도구로 담당자를 배정합니다.
- Validator는 필수 태스크, 담당자, 가용 시간, 의존성, 결과 구조를 검사합니다.
- Planning Agent는 strict JSON Schema로 핵심 루프와 태스크를 생성합니다. 등록된 `search_knowledge`, `validate_plan`, `preview_assignment`를 호출하며 재검증을 포함해 모델 최대 3회·도구 최대 6회로 제한합니다. 저장·확정 도구는 없습니다.
- 태스크는 산출물·완료 기준·근거 ID를 포함하며 규칙 fallback도 같은 형식을 사용합니다. 최종 Validator는 계약 필드와 허용된 근거 ID도 검사합니다.
- AI 키가 없거나 호출이 실패하면 같은 Harness의 규칙 기반 태스크로 안전하게 전환합니다.
- 수정 요청은 기존 입력을 유지한 채 Agent 또는 규칙 엔진의 추가 제약조건으로 해석하여 재계산합니다.
- MVP 범위 축소는 저장된 업무 중 필수·선행 작업을 보호하고 선택 업무를 연기한 뒤 기존 배정·일정·검증 함수를 재사용합니다. 적용 시 서버 저장본과 편집 권한을 확인해 새 초안 버전을 만들며 추가 LLM 호출은 없습니다.
- MySQL은 프로젝트 입력, 결과, 수정 요청, 실측·회고와 사용자별 GDD·플레이테스트 문서를 보존합니다. 문서는 FULLTEXT로 검색해 Planning Agent 컨텍스트에 추가합니다.

LLM은 의미 이해와 태스크 제안만 담당하고, 점수 계산·배정·일정·검증은 재현 가능한 코드 계층에 유지합니다.

공개 지식 요약 75건과 CC BY 4.0 포스트모템 데이터셋 440건을 대상으로 키워드·태그 검색과 multilingual-e5-small 임베딩 검색을 RRF로 결합합니다. 벡터는 Qdrant Local에 저장하며 엔진·플랫폼 필터와 요약/사례 수량 제한을 공통으로 적용합니다. 인덱스의 모델 revision·자료 해시·라이브러리 버전을 확인하고 누락·불일치 시 이유를 표시한 키워드 fallback을 사용합니다. 런타임은 모델을 다운로드하지 않습니다. 사용자 문서는 공개 인덱스에 포함하지 않습니다.

모델·도구의 호출 횟수는 계획 1회 전체에 적용합니다. 동일 입력의 반복 호출을 차단하고, HTTP에는 남은 시간 제한을 적용하며 모델·도구 실행 전후에 시간 예산을 검사합니다. 초기 Harness 검색과 동기 CPU 작업의 강제 취소는 지원하지 않습니다. 기록에는 고정 도구명·상태·횟수·토큰 사용량만 남기고 도구 인수와 문서 내용은 남기지 않습니다.

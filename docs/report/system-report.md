# 시스템 보고서

## 1. 시스템 개요

| 항목 | 내용 |
| --- | --- |
| 이름 | GameWeaver |
| 한 줄 소개 | 2~6명 게임 개발팀의 프로젝트와 팀원 역량을 받아, 바로 시작할 수 있는 업무·담당자·주차별 일정을 만들고 검증하는 웹 서비스 |
| 사용자 | 대학생·소규모 인디 게임 개발팀 |
| 핵심 아이디어 | LLM은 업무와 핵심 루프를 **제안**하고, 코드가 배정·일정·검증을 **판단**한다. 프로젝트마다 필요한 지식·규칙·도구를 골라 쓰는 Dynamic Harness |
| 저장소 | https://github.com/woosukkk/GameWeaver (`feature/7-mvp-scope` → `main` PR) |

## 2. 전체 구성

```mermaid
flowchart TB
    subgraph Browser["브라우저 (web/ · HTML/CSS/JS)"]
        UI["5개 보기<br/>설계 · 실행 계획 · 업무와 일정 · 진행 기록 · 근거와 문서"]
        Map["지식 지도<br/>임베딩 분포 · 유사 자료"]
    end
    subgraph Offline["scripts/ (오프라인 데이터 파이프라인)"]
        Collect["수집<br/>GitHub · 포럼 · itch.io"]
        Build["인덱스 빌드 · 분류 · t-SNE"]
    end
    subgraph Server["app.py (Python 3.11 표준 HTTP 서버)"]
        API["HTTP API<br/>인증 · CSRF · 호출 제한 · NDJSON 스트림"]
        Intake["Intake<br/>대화형 입력 · 확인 하네스"]
        Assist["Assist<br/>자료 부족 판단 · 웹 수집 · 초안"]
        Harness["Harness Builder<br/>장르·엔진 지식 → 규칙·도구·워크플로"]
        Agent["Planning Agent<br/>도구 3개 · 호출 3회 · 120초 예산"]
        Engine["Planning Engine · Validator<br/>배정 · 일정 · 검증"]
        Scope["MVP 범위 축소"]
        Repo["Repository<br/>연결 풀 · 버전 · 잠금"]
    end
    subgraph Data["데이터"]
        MySQL[("MySQL<br/>계획 · 기록 · 문서")]
        Qdrant[("Qdrant Local<br/>공개 지식 8,631건 벡터")]
        Knowledge["knowledge/<br/>장르 7 · 엔진 3 · 업무 계약"]
    end
    OpenAI["OpenAI Responses API<br/>strict JSON Schema · web_search"]

    UI <--> API
    API --> Intake & Assist & Harness & Scope
    Harness --> Agent --> Engine
    Scope --> Engine
    Intake & Assist & Agent --> OpenAI
    Harness --> Knowledge & Qdrant
    API --> Repo --> MySQL
    Collect --> Knowledge
    Knowledge --> Build --> Qdrant
    Build -->|"knowledge-map.json"| Map
```

## 3. 구성 요소

| 구성 요소 | 파일 | 하는 일 |
| --- | --- | --- |
| Web UI | `web/index.html`, `app.js`, `ui.css` | 해시 라우팅 5개 보기, 대화형 입력, 진행 상황 패널, 담당자별 카드, 상태 버튼 자동 저장, Markdown 내보내기 |
| HTTP API | `app.py` | 회원·세션, CSRF, 호출 제한(로그인·대화·AI 보조), 입력 검증, 계획 생성 스트림, 요청 ID와 JSON 로그(AI 토큰 사용량 포함), 시작 시 검색 모델 미리 불러오기 |
| Intake | `gameweaver/intake.py` | 빠진 항목만 하나씩 질문. 모델이 채운 값은 사용자의 말과 대조해 근거가 없으면 "확인 필요". 요약에 동의한 다음 턴에만 완료 |
| Assist | `gameweaver/assist.py` | 자료 부족 판단(장르·엔진 "기타", 템플릿에 없는 기능, 모르는 팀원 기술, 공개 자료 2건 미만) → 웹 검색으로 출처 있는 자료 수집, 회고·GDD 초안 |
| Harness Builder | `gameweaver/planner.py` | 공통·장르·엔진 지식에서 Context·Rule·Tool·Workflow를 골라 프로젝트별 실행 환경 구성 |
| Planning Agent | `gameweaver/ai.py` | strict JSON Schema 출력, 읽기 전용 도구 3개(`search_knowledge`, `validate_plan`, `preview_assignment`), 모델 최대 3회·도구 최대 6회, 검증 오류를 받아 다시 작성, 실패하면 규칙 기반 계획 |
| Planning Engine · Validator | `gameweaver/planner.py` | 스킬 매칭 배정, 의존성 일정, 실측 공수 보정, AI 코딩 도구 가정, 가용 시간·의존성·편중·필수 기능·업무 계약 검증 |
| MVP 범위 축소 | `gameweaver/scope.py` | 필수·선행 업무를 지키고 선택 업무를 연기해 다시 계산. LLM 호출 없음 |
| RAG | `gameweaver/rag.py`, `semantic_search.py` | 공개 자료 8,631건을 키워드 + multilingual-e5-small 벡터로 검색해 RRF로 합침. 근거 4건 = 정리 문서 2 + 포스트모템 1 + 커뮤니티 글 1. 벡터는 인덱스 버전마다 메모리 Qdrant로 한 번 복사해 질의당 약 0.27초. 사용자 문서는 MySQL FULLTEXT로 따로 검색 |
| 데이터 수집 | `scripts/refresh_github_issues.py`, `refresh_game_sources.py` | GitHub 이슈(저장소 14곳), Godot·Unreal 포럼, itch.io 개발일지를 장르 7 × 엔진 3 범위로 수집. 제목·태그·링크만 저장, 5xx 재시도, 출처별로 끝난 것만 저장 |
| 인덱스·지도 빌드 | `scripts/build_knowledge_index.py`, `build_knowledge_map.py` | 고정 모델 SHA로 임베딩해 Qdrant 인덱스 생성(실패 시 이전 인덱스 보존). 임베딩 중심점 분류, leave-one-out 정확도, t-SNE 좌표, 이웃 5건을 `web/knowledge-map.json`으로 출력 |
| 지식 지도 | `web/knowledge-map.html`, `knowledge-map.js` | 캔버스 산점도, 출처·엔진·장르 필터, 분류 강조, 유사 자료 패널, 장르 × 엔진 자료 수 표. 서버 API 없이 정적 JSON만 읽음 |
| Repository | `gameweaver/repository.py` | 연결 풀, 계획 버전, 프로젝트 잠금, 데드락 재시도, 권한 검사 |

## 4. 핵심 처리 흐름: 계획 만들기

```mermaid
sequenceDiagram
    participant U as 사용자
    participant W as 브라우저
    participant S as 서버
    participant R as 검색(RAG)
    participant O as OpenAI
    participant D as MySQL
    U->>W: 대화로 프로젝트·팀 입력 후 동의
    W->>S: POST /api/plan (NDJSON)
    S->>D: 내 문서 검색
    S->>R: 공개 자료 검색
    alt 자료 부족
        S-->>W: "자료가 부족해요 (이유). 웹에서 찾아볼게요"
        S->>O: web_search (모르는 기능·기술 이름 포함)
        O-->>S: 출처 URL + 요약
    end
    S->>O: Planning Agent (하네스 + 근거 + 팀 가용 시간)
    O-->>S: 도구 호출 / 업무·핵심 루프 JSON
    S->>S: 배정 · 일정 · 검증 (코드)
    alt 검증 실패
        S->>O: 오류를 넘겨 다시 작성 (최대 3회)
    end
    S->>D: 계획 버전 저장, 웹 자료를 문서로 저장
    S-->>W: 결과
    W-->>U: 실행 계획 화면
```

진행 상황은 각 단계마다 한 줄씩 브라우저로 보내, 1분 안팎의 대기 동안 무엇을 하는지 보여 줍니다.

## 5. AI 설계

- **책임 경계**: 모델은 질문 문장, 업무 목록, 핵심 루프, 자료 요약, 초안 문장만 만듭니다. 배정·일정·검증, 대화 완료 여부, 허용값 검사, "확인 필요" 판정은 코드가 합니다.
- **구조화 출력**: 모든 응답을 strict JSON Schema로 받고 코드가 다시 거릅니다. 형식이 틀리면 재시도하거나 규칙 기반으로 전환합니다.
- **하네스로 묶기**: 에이전트는 등록된 읽기 전용 도구만 쓰고, 저장·확정 도구는 없습니다. 호출 횟수와 시간 예산이 넘으면 멈춥니다.
- **근거 표시**: 업무마다 근거 ID를 달고, 존재하지 않는 근거 ID는 검증에서 걸러집니다.
- **입력 안전**: 웹 페이지·문서·대화 내용은 지시가 아닌 데이터로만 다룹니다. AI 요청은 OpenAI에 저장하지 않습니다(`store: false`). 웹 자료는 https 출처만 저장합니다.

## 6. 데이터

테이블 8개(회원, 세션, 계획 버전, 프로젝트 멤버, 초대, 진행 기록, 회고, 문서). 자세한 구조는 [ERD](erd.md)에 있습니다. 도메인 지식은 코드와 분리된 `knowledge/` JSON(장르 7종, 엔진 3종, 업무별 산출물·완료 기준)과 공개 자료 8,631건(정리 문서·이슈·포럼·개발일지 8,191건 + CC BY 4.0 포스트모템 440건)입니다.

## 7. 보안

| 위협 | 대응 |
| --- | --- |
| 비밀번호 유출 | PBKDF2-SHA256 해시만 저장 |
| 세션 탈취 | HttpOnly·SameSite 쿠키, DB에는 토큰 해시만 저장 |
| CSRF | 이중 제출 토큰 검사 |
| 무차별 로그인, AI 비용 남용 | 로그인·대화 입력·AI 보조 호출 제한 |
| XSS | 화면 출력 전 escape(따옴표 포함), 저장 입력의 HTML 주입 차단 |
| 권한 우회 | 편집 권한(owner·editor)을 SQL 조건에서 확인, 보기 전용은 서버에서 403 |
| 프롬프트 주입 | 외부 내용은 데이터로만 전달, 출력은 스키마와 코드로 재검증 |
| 비밀 값 | `.env`로만 관리, 저장소에는 `.env.example`만 |

점검 기록, 배포 서버 확인 결과, 남은 위험은 [결과 보고서 6.7](result-report.md#67-보안-설계와-점검-2026-12-11-기준)에 있습니다.

## 8. 품질 보증

- **자동 테스트**: 파이썬 단위·통합 테스트 164개(19개 파일, 12-11 기준)와 브라우저 로직 JS 테스트 5개 파일. GitHub Actions CI(`.github/workflows/ci.yml`)에서 실행.
- **실제 환경 점검**: 실제 MySQL·실제 모델로 시험해 테스트가 놓친 버그(팀 초대 수락 실패, 동시 저장 데드락, 문서 폼 초기화)를 찾아 고치고 회귀 테스트를 추가.
- **벤치마크**: Lighthouse, 서버 부하(`scripts/load_test.py`), 검색 품질(`scripts/check_retrieval.py`), AI 품질·속도·비용(`scripts/ai_benchmark.py`, promptfoo). 결과는 [대시보드](../benchmarks/dashboard.html)와 README에 기록.

| 항목 (2026-12-02, 로컬) | 결과 |
| --- | --- |
| AI 계획 고정 시나리오 6개 | 6/6 검증 통과, 중앙값 58.6초, 근거 인용 업무 84% |
| 대화형 입력 3개 | 3/3 완료, 턴당 중앙값 3.9초 |
| Lighthouse (로그인 + 5개 보기) | 접근성·모범 사례·SEO 모두 100점 |
| 서버 응답 (연결 풀 전 → 후) | 최근 계획 조회 1,167ms → 33ms, 계획 저장 1,712ms → 102ms |
| 근거 검색 Hit@4 | 하이브리드 11/12 |

| 항목 (2026-12-11, 로컬, 공개 자료 8,631건) | 결과 |
| --- | --- |
| 근거 검색 Hit@4 | 키워드 6/12, 임베딩 12/12, 하이브리드 12/12 |
| 장르 × 엔진 범위 진단 42개 | 다른 엔진 자료 0건, 같은 장르·엔진 커뮤니티 글 42/42(하이브리드) |
| 검색 시간 (하이브리드) | 질의당 중앙값 1,450ms → 271ms(메모리 Qdrant 복사본·토큰 캐시) |
| Lighthouse 지식 지도 | 데스크톱·모바일 접근성·모범 사례·SEO 100점 |
| 임베딩 분류 | leave-one-out 45.5%(기준선 31.7%) |
| AI 계획 고정 시나리오 6개 | 5/6 검증 통과(RPG 4명 8주가 모델 호출 한도로 규칙 기반 대체), 중앙값 58.9초, 근거 인용 업무 79% |
| 서버 부하(동시 10~20건, AI 제외 4개 요청) | 실패 0건, 중앙값 8~139ms |
| 배포 환경(Railway 싱가포르, 한국에서, 12-11) | 동시 10건 실패 0건, 중앙값 메인 255ms·상태 확인 267ms·지도 데이터 698ms(gzip 605KB). 미국 동부일 때 509·499·919ms. Lighthouse 메인 데스크톱·모바일 100점, 지식 지도 100/100/100/99(CLS 0.066) |
| 보안 헤더 | 모든 응답에 `nosniff`·`X-Frame-Options: DENY`·`Referrer-Policy` |

## 9. 개발·실행 환경

| 구분 | 내용 |
| --- | --- |
| 언어·런타임 | Python 3.11, 순수 JavaScript |
| DB | MySQL 8 (mysql-connector-python 9.7, 연결 풀) |
| AI | OpenAI Responses API `gpt-5.6-terra`, `reasoning.effort=low` |
| 검색 | sentence-transformers(multilingual-e5-small), qdrant-client 1.15 (선택 설치, 없으면 키워드 검색) |
| 도구 | Git·GitHub(이슈·PR), GitHub Actions, Chrome DevTools(Lighthouse), promptfoo |
| 실행 | `pip install -r requirements.txt` → `.env` 작성 → `python migrate.py` → `python app.py` |
| 배포 | Docker 이미지(CPU용 torch, 빌드 때 고정 모델 다운로드·벡터 인덱스 생성, 실행 중 외부 모델 접속 없음) + Railway 싱가포르(앱 서비스 + MySQL, 서비스 설정의 `/api/health` 헬스체크, `PORT` 사용, 복제본 1개). 배포 후 `scripts/smoke_test.py`로 가입·계획·정리 점검 |

## 10. 한계

- 성능 수치는 따로 적지 않으면 로컬 측정입니다. 운영은 Railway 싱가포르(앱 + MySQL, 복제본 1개)이며 헬스체크·마이그레이션·벡터 검색(`/api/health`의 `retrieval: hybrid`)을 확인했습니다. 다중 워커용 공유 호출 제한 저장소, 오류 알림·모니터링, DB 백업 정책은 없습니다.
- 서버 시작 직후 첫 검색은 모델 로드와 벡터 복사로 약 18초가 걸립니다(시작 시 미리 실행). 지식 지도 데이터 1.9MB는 Railway 엣지에서 gzip으로 605KB가 됩니다(로컬 서버는 압축하지 않음).
- AI 계획은 1분 안팎이 걸리고 계획당 약 2만 토큰을 씁니다.
- 대화 입력의 "말하지 않은 값" 판정은 키워드 대조라 바꿔 말한 표현을 놓칠 수 있습니다.
- 규칙 기반 계획(AI를 끈 경우)은 장르 템플릿 업무만 써서, 템플릿에 없는 역할(예: 로그라이크의 아트)은 일을 받지 못할 수 있습니다.
- 공수 보정과 AI 코딩 도구 비율은 실제 팀 기록이 쌓여야 정확해집니다.

# GameWeaver

Dynamic Harness 기반 게임 개발 태스크·인력 배분 AI입니다. 프로젝트 특성에 맞춰 Context, Rule, Tool, Workflow를 구성하고, 계산 가능한 항목은 코드로 점수화·검증합니다.

## 한눈에 보기

**2~6명 게임 개발팀이 "무엇을, 누가, 언제 만들지"를 정하는 실행 계획 도구**입니다. 하고 싶은 게임을 AI에게 말로 설명하면, 업무를 나누고 담당자와 주차별 일정을 짜고, 그 계획이 팀의 시간 안에 들어가는지 코드가 검증합니다.

- **문제**: 학생·인디 팀은 첫 주에 업무 분담과 일정을 감으로 정하고, 일반 챗봇에게 물으면 검증되지 않은 역할 추천만 돌아옵니다.
- **해결**: LLM은 업무를 제안하고, 배정·일정·검증은 재현 가능한 코드가 맡습니다. 계획에는 산출물·완료 기준·근거가 붙고, 실행 중에는 진행 기록과 회고로 다음 계획을 보정합니다.
- **운영 중**: https://gameweaver-production.up.railway.app (Railway 싱가포르, 앱 + MySQL)

| 대화로 프로젝트 입력 | 실행 계획 | 담당자별 업무 |
| --- | --- | --- |
| ![AI가 빠진 것만 묻는 대화형 입력 (예시 대화)](docs/images/intake.png) | ![실행 계획 화면](docs/images/plan.png) | ![업무와 일정의 담당자별 카드](docs/images/schedule.png) |

**지식 지도** ([열기](https://gameweaver-production.up.railway.app/knowledge-map.html)): 계획 근거로 쓰는 공개 자료 8,631건을 한 화면에 펼친 지도입니다. 점 하나가 자료 하나이고, 의미가 비슷한 자료끼리 모입니다.

![지식 지도: 공개 자료 8,631건의 임베딩 분포와 유사 자료 패널](docs/images/knowledge-map.png)

### 핵심 기능

- **대화형 입력**: AI가 빠진 항목만 하나씩 묻고, 사용자가 말하지 않은 값은 "확인 필요"로 남깁니다. 게임 이름은 AI가 정하지 않고 마지막에 후보 3개를 추천하며, 사용자가 고르거나 원하는 이름을 직접 적습니다. 요약에 동의해야만 계획 단계로 넘어갑니다. 완료 판단은 모델이 아니라 코드가 합니다.
- **검증된 실행 계획**: 업무·담당자·주차별 일정. 가용 시간 초과, 의존성, 70% 편중, 필수 기능 누락을 코드가 검사하고, 일정이 넘치면 필수 작업을 지키는 범위 축소안을 냅니다.
- **근거 있는 계획**: 공개 게임 개발 자료 8,631건(장르 7 × 엔진 3) 하이브리드 검색(E5 + Qdrant Local)과 내 프로젝트 문서. 자료가 부족하면 웹에서 자료를 먼저 모아 첫 계획부터 출처와 함께 씁니다.
- **AI 코딩 도구 가정**: "AI 코딩 도구 사용"을 켜면 프로그래밍 업무만 담당자 숙련도에 따라 조정합니다(입문 −30%, 중급 −15%, 숙련 +10%). 화면에 "가정"으로 표시하고, 진행 기록으로 실측 보정이 생기면 그 값을 우선합니다.
- **기다리는 동안 진행 상황 표시**: 자료 확인, 부족한 이유, 찾은 자료, AI 작성 차례, 검증 결과를 한 줄씩 보여 줍니다.
- **지식 지도**: 공개 자료 8,631건을 임베딩으로 자동 분류해 2차원 지도로 보여 주고, 자료를 고르면 비슷한 자료 5건을 띄웁니다(`/knowledge-map.html`).
- **실행 이후**: 상태 버튼 한 번으로 진행 기록 자동 저장, 회고·GDD 초안 AI 작성, 팀 초대·보기 전용 권한, Markdown·JSON 내보내기.

### 측정 결과 (2026-12-11 기준)

| 항목 | 결과 |
| --- | --- |
| AI 계획 (고정 시나리오 6개) | **6/6 검증 통과**(AI 계획 5 + 호출 한도에 닿은 1건은 규칙 기반 자동 전환), 소요 중앙값 58.9초, AI 계획 업무의 79%가 근거 인용 |
| 범용 LLM 대비 (45회, 12-12) | 같은 모델·입력에서 계획당 제약 위반 범용 LLM 2.4건 → GameWeaver **0건**, 필수 기능 반영 67% → **100%** ([범용 LLM 대비 비교](docs/benchmarks/compare-2026-12-12.md)) |
| 대화형 입력 (3개) | **3/3 완료**(사용자 동의로 종료), 턴당 중앙값 4.6초 |
| 근거 검색 (공개 자료 8,631건) | 하이브리드 Hit@4 **12/12**, 장르 × 엔진 42개 질의에서 다른 엔진 자료 **0건**, 질의당 중앙값 1,450ms → **271ms** |
| Lighthouse (로그인 + 5개 보기 + 지식 지도) | 접근성·모범 사례·SEO **100점**(배포 서버 포함) |
| 서버 응답 (연결 풀 적용 후) | 최근 계획 조회 1,167ms → **33ms**, 계획 저장 1,712ms → **102ms** |
| 배포 서버 (한국에서 동시 10건) | 실패 0건, 중앙값 메인 **255ms**·상태 확인 **267ms**(미국 동부에서 싱가포르로 옮기기 전 509·499ms) |
| 자동 테스트 | Python 164개 + JS 5개 파일, GitHub Actions CI |

[![벤치마크 대시보드](docs/images/benchmark-dashboard.png)](docs/benchmarks/dashboard.html)

전체 대시보드는 [`docs/benchmarks/dashboard.html`](docs/benchmarks/dashboard.html)(파일 하나로 오프라인에서 열림)이고, 측정 방법과 다시 재는 법은 [벤치마크와 성능 측정](#벤치마크와-성능-측정)에 있습니다.

### 기술 스택

Python 3.11 표준 라이브러리 HTTP 서버 · MySQL(연결 풀, 버전형 마이그레이션) · OpenAI Responses API(`gpt-5.6-terra`, strict JSON Schema, 웹 검색 도구) · multilingual-e5-small + Qdrant Local 하이브리드 검색 · scikit-learn t-SNE 지식 지도(오프라인 빌드) · 순수 HTML/CSS/JS(5개 보기 + 지식 지도, 스트리밍 진행 표시) · Railway(Dockerfile 빌드, CPU 전용 torch·모델·벡터 인덱스 포함, 앱 + MySQL, 싱가포르) · GitHub Actions CI · Lighthouse·promptfoo 벤치마크

### 빠른 시작

**Railway 배포** (운영 중: https://gameweaver-production.up.railway.app, 싱가포르 리전): Railway는 `railway.json`(Config as Code)을 2026-12-01부터 읽지 않으므로 설정은 CLI로 합니다. Dockerfile은 자동으로 감지됩니다.

```powershell
railway init --name gameweaver
railway add --database mysql
railway add --service gameweaver --variables 'MYSQL_HOST=${{MySQL.MYSQLHOST}}' --variables 'MYSQL_PORT=${{MySQL.MYSQLPORT}}' --variables 'MYSQL_USER=${{MySQL.MYSQLUSER}}' --variables 'MYSQL_PASSWORD=${{MySQL.MYSQLPASSWORD}}' --variables 'MYSQL_DATABASE=${{MySQL.MYSQLDATABASE}}' --variables 'APP_ENV=production'
railway scale --service MySQL asia-southeast1-eqsg3a=1 us-west2=0
railway scale --service gameweaver asia-southeast1-eqsg3a=1 us-west2=0
railway up --service gameweaver --detach
railway domain --service gameweaver
```

리전 별칭(`southeast-asia`)은 기존 리전 항목과 섞일 수 있으니 정확한 ID를 쓰고, 기본 리전이 다르면 `=0` 쪽 이름을 바꿉니다. 헬스체크는 서비스 설정의 Healthcheck Path에 `/api/health`를 넣습니다(또는 공개 API의 `serviceInstanceUpdate`로 `healthcheckPath` 지정). `OPENAI_API_KEY`는 셸 기록에 남지 않게 `railway variable set OPENAI_API_KEY --stdin --service gameweaver`로 넣습니다. 배포 뒤에는 `python scripts/smoke_test.py <주소> [--ai]`로 가입·계획 생성·목록·정리를 한 번에 점검합니다. 앱 서비스 변수에 `MYSQL_HOST=${{MySQL.MYSQLHOST}}`, `MYSQL_PORT=${{MySQL.MYSQLPORT}}`, `MYSQL_USER=${{MySQL.MYSQLUSER}}`, `MYSQL_PASSWORD=${{MySQL.MYSQLPASSWORD}}`, `MYSQL_DATABASE=${{MySQL.MYSQLDATABASE}}`, `OPENAI_API_KEY`, `APP_ENV=production`을 넣고 공개 도메인을 생성합니다(HTTPS 자동). 배포 후 `/api/health`의 `retrieval`이 `hybrid`면 벡터 검색이 동작하는 것이고, `lexical-fallback:<이유>`면 키워드 검색으로 대체된 것입니다(시작 직후 몇십 초는 `warming`). 앱은 Railway가 주는 `PORT`에서 실행됩니다. 임베딩 모델과 벡터 인덱스는 이미지 안에 있어 볼륨이 필요 없고, 모델을 메모리에 올리므로 RAM 1GB를 넘는 요금제(Hobby 이상)가 필요합니다. 로그인 시도 제한이 프로세스 메모리에 있으므로 복제본(replica)은 1개로 둡니다.

**직접 실행**:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env   # OPENAI_API_KEY와 MYSQL_* 값을 입력
python migrate.py
python app.py                 # http://localhost:8000
```

자세한 설정은 [실행](#실행)을 보세요.

### 목차

[지식 지도](#지식-지도) · [제품 정의](#제품-정의) · [핵심 설계 원칙](#핵심-설계-원칙) · [Dynamic Harness](#dynamic-harness) · [LLM과 일반 코드의 책임 경계](#llm과-일반-코드의-책임-경계) · [구성](#구성) · [실행](#실행) · [명령어](#명령어) · [벤치마크와 성능 측정](#벤치마크와-성능-측정) · [API](#api) · [현재 구현 상태](#현재-구현-상태) · [개발 과정](#개발-과정) · [초기 기획 대비 달라진 점](#초기-기획-대비-달라진-점) · [향후 개선 계획](#향후-개선-계획) · [수익 모델](#수익-모델)

**제출 문서**: [결과 보고서](docs/report/result-report.md) · [시스템 보고서](docs/report/system-report.md) · [화면설계서](docs/report/screen-design.md) · [ERD](docs/report/erd.md) · [시연 영상 대본](docs/report/demo-script.md)

**문서**: [아키텍처](docs/architecture.md) · [기술 검증 기록](docs/technical-validation.md) · [데이터 수집](docs/data-sources.md) · [MVP 범위 검증](docs/mvp-scope-validation.md) · [파일럿 계획](docs/pilot-plan.md) · [수익 모델](docs/business-model.md) · [벤치마크 결과](docs/benchmarks/)

## 지식 지도

AI 계획의 근거는 공개 자료 8,631건(GitHub 이슈 2,151 · Godot/Unreal 포럼 1,605 · itch.io 개발일지 4,387 · 정리 문서 33 · 이슈 예시 15 · 포스트모템 440)에서 검색합니다. 지식 지도는 이 자료가 무엇이고 어디에 몰려 있는지 보여 주는 화면입니다. 배포 서버의 [`/knowledge-map.html`](https://gameweaver-production.up.railway.app/knowledge-map.html)이나 로컬 `http://localhost:8000/knowledge-map.html`에서 열고, 로그인은 필요 없습니다.

| 할 수 있는 것 | 방법 |
| --- | --- |
| 자료 분포 보기 | 모든 자료를 E5 임베딩으로 바꾼 뒤 t-SNE(코사인)로 2차원에 펼침. 가까운 점일수록 내용이 비슷함 |
| 걸러 보기 | 출처(GitHub 이슈·엔진 포럼·itch.io 개발일지·정리 문서·포스트모템), 엔진 3개, 장르 7개 필터 |
| 개발 분류 강조 | 이슈·포럼·개발일지 8,158건을 버그·기능 요청·그래픽·네트워크·UI 등 10개 분류로 자동 분류해 색으로 표시 |
| 비슷한 자료 찾기 | 점을 누르면 원문 링크와 임베딩이 가장 가까운 자료 5건(유사도 포함) |
| 빈 곳 확인 | 장르 × 엔진 자료 수 표. 21개 조합 모두 131건 이상 |

분류는 라벨·포럼 카테고리가 있는 1,368건을 라벨 단어로 정하고, 나머지 6,790건은 분류별 임베딩 중심점과의 코사인 유사도로 배정합니다. 분류 색은 자료의 성격을 훑어보는 안내용입니다. t-SNE는 가까운 이웃만 보존하므로 멀리 떨어진 덩어리 사이의 거리에는 의미가 없습니다.

지도 데이터(`web/knowledge-map.json`, 1.9MB, 배포 시 gzip 605KB)는 `python scripts/build_knowledge_map.py`로 오프라인에서 만듭니다(`requirements-rag.txt`에 더해 scikit-learn을 따로 설치). 서버는 파일만 내려 주므로 화면을 여는 데 모델이 필요 없습니다. Lighthouse는 배포 서버에서 100/100/100/99입니다.

> 이 README는 실행 안내이자 프로젝트의 기준 기획서입니다. 개발자와 AI 에이전트는 작업 전에 아래 제품 원칙과 책임 경계를 먼저 확인합니다.

## 제품 정의

GameWeaver는 단순히 LLM에 팀원 정보를 넣고 역할을 추천받는 챗봇이 아니다. 게임 프로젝트의 장르, 엔진, 규모, 일정, 목표와 팀 역량을 분석하고, 그 프로젝트에 필요한 실행 환경을 Dynamic Harness로 구성한 뒤 실제 개발 가능한 태스크와 담당자를 배분하는 서비스다.

주 사용자는 2~6명 규모의 대학생 또는 소규모 인디 게임 개발팀이다. 초기 범위는 게임 개발 프로젝트로 한정하지만, 도메인 지식 모듈을 교체해 다른 프로젝트 유형으로 확장할 수 있어야 한다.

```text
프로젝트·팀 입력
→ 프로젝트 분석
→ Dynamic Harness 구성
→ 태스크 및 요구 역량 생성
→ 팀원 매칭과 배정
→ 계산·검증
→ 근거가 포함된 구조화 결과
→ 사용자 수정 요청을 반영한 재계산
```

핵심 목표는 역할 추천이 아니라 팀이 바로 개발을 시작할 수 있는 현실적인 업무 분담안을 만드는 것이다.

## 핵심 설계 원칙

1. 모든 프로젝트에 같은 프롬프트와 작업 흐름을 적용하지 않는다.
2. 프로젝트 입력은 AI가 빠진 항목만 묻는 대화로 받되, 결과는 구조화된 입력으로 바꿔 플래너에 넘긴다. 사용자가 말하거나 승인한 값만 확정하고, 나머지는 "확인 필요"로 남긴다. 직접 입력 Form은 수정용으로 유지한다.
3. Dynamic Harness가 프로젝트별 Context, Rules, Tools, Workflow를 선택한다.
4. Agent는 Harness 안에서만 동작하며 도구와 실행 순서를 임의로 확장하지 않는다.
5. LLM은 의미 이해와 제안에, 일반 코드는 계산과 검증에 사용한다.
6. AI 결과는 설명문만이 아니라 검증 가능한 Structured Output으로 반환한다.
7. 초기 버전은 Single Agent로 완성하며 Multi-Agent를 먼저 도입하지 않는다.
8. 장르·엔진 지식은 코드가 아니라 교체 가능한 데이터(`knowledge/`)로 두고, 공개 자료는 평가 시나리오와 같은 범위(장르 7 × 엔진 3)를 정해 늘린다.
9. 계획의 근거는 검색으로 찾아 업무마다 근거 ID로 남기고, 사용자가 원문을 확인할 수 있게 한다.
10. 좋아졌다는 판단은 같은 평가(검색 Hit@4, AI 시나리오, Lighthouse, 부하)를 다시 돌린 수치로 하고, 배포 환경에서도 같은 동작인지 다시 확인한다.

## 프로젝트별 입력 컨텍스트

사용자로부터 다음 정보를 받는다. 현재 UI에 없는 항목은 향후 입력 모델에 추가한다.

### 게임 프로젝트

- 프로젝트명
- 게임 장르와 참고 게임
- 게임 엔진
- 2D 또는 3D
- 대상 플랫폼
- 팀 규모
- 개발 기간과 마감일
- 프로젝트 목표: MVP, 학습, 포트폴리오, 공모전, 완성작
- 기술 스택
- 핵심 게임 루프와 프로젝트 설명
- 필수 기능과 제외할 기능
- 예상 콘텐츠 규모: 스테이지, 캐릭터, 적, 아이템 등의 수
- 이미 완성된 기능과 보유 에셋
- 우선순위와 외부 제약: 모바일 성능, 무료 에셋, 온라인 기능 제외 등

### 팀원

- 이름 또는 닉네임
- 기술 스택과 기술별 숙련도(0~5)
- 게임 개발 경험과 관련 프로젝트 경험
- 선호 역할과 기피 역할
- 주당 작업 가능 시간
- 학습하고 싶은 분야

숙련도는 팀 안에서 일관된 기준을 사용한다.

```text
0 경험 없음
1 튜토리얼을 따라 해본 수준
2 도움을 받아 작은 작업 가능
3 독립적으로 일반 작업 가능
4 복잡한 작업과 문제 해결 가능
5 설계·리뷰·교육 가능
```

## GameWeaver가 보유해야 할 도메인 컨텍스트

사용자가 매번 설명할 필요가 없는 게임 개발 지식은 GameWeaver 내부 데이터로 관리한다. 정적 JSON 지식과 출처가 명확한 공개 데이터셋을 로컬 벡터·키워드 하이브리드 검색으로 Planning Agent에 전달한다. 프로젝트·사용자 문서는 MySQL에 보존하고 공개 자료의 검색 인덱스는 Qdrant Local로 분리한다.

### 공통 개발 단계

```text
기획 → 프로토타입 → Vertical Slice → 콘텐츠 제작 → 통합 → 테스트 → 최적화 → 빌드·배포
```

목표에 따라 필요한 단계와 완료 조건이 달라진다. 예를 들어 짧은 MVP는 핵심 조작과 게임 루프를 우선하고 최종 아트, 대규모 콘텐츠, 세부 최적화를 후순위로 둔다.

### 장르별 시스템

각 장르는 별도의 Context, Workflow, 태스크 후보와 의존성을 가진다.

- Roguelike: Core Loop, Combat, Enemy, Item, Progression, Randomization, Map Generation, Replayability
- Visual Novel: Scenario, Dialogue, Character, Branching Narrative, Save/Load, UI, Localization
- RPG: Character, Quest, Dialogue, Inventory, Combat, Progression, World, Save/Load
- Puzzle: Puzzle Rule, Level Design, Hint, Progression, Input, Feedback
- Platformer: Movement, Physics, Camera, Level, Checkpoint, Enemy, Collectible
- Simulation: Simulation Rule, Economy, State, Time, AI, UI, Data Persistence
- Action: Controller, Combat, Enemy, Animation, Feedback, Level, Balancing

Roguelike와 Visual Novel에 같은 Workflow를 사용해서는 안 된다.

### 엔진별 기술

- Unity: C#, Input System, Scene, Prefab, ScriptableObject, Animator, Physics, Addressables, Profiler, Build Settings
- Unreal Engine: C++, Blueprint, Actor/Component, Gameplay Framework, Animation Blueprint, Niagara, Packaging
- Godot: GDScript/C#, Node/Scene, Signal, Resource, AnimationTree, Physics, Export Preset

엔진 컨텍스트는 사용법 전체가 아니라 시스템 구현에 필요한 기술, 선행 작업, 일반적인 위험을 알려주는 데 집중한다.

### 역할과 역량

- Gameplay Programmer: Engine, Programming, Physics, Debugging
- Game Designer: Core Loop, System Design, Level Design, Balancing, Documentation
- UI/UX Designer: Information Architecture, Layout, Interaction, Engine UI
- Artist/Animator: Art Pipeline, Asset Production, Animation, Engine Import
- Technical Artist: Shader, VFX, Art Pipeline, Optimization
- Scenario Writer: Narrative, Dialogue, Branching, Content Management
- QA: Test Design, Reproduction, Regression, Build Verification

### 태스크 의존성

```text
Player Controller → Combat System → Enemy Combat → Combat Balancing
Item Data Model → Inventory → Inventory UI → Save/Load
Dialogue Data Format → Dialogue Runtime → Choice Branching → Dialogue UI
```

태스크 생성 시 가능한 경우 dependency를 반드시 포함하고, 일정과 배정은 그 순서를 고려한다.

### 작업량 기준

고정 시간 하나보다 목표 수준별 시간 범위와 복잡도 보정값을 사용한다.

```json
{
  "system": "Inventory",
  "effort_hours": {
    "prototype": [6, 12],
    "mvp": [16, 30],
    "production": [40, 80]
  },
  "modifiers": {
    "multiplayer": 1.8,
    "drag_and_drop_ui": 1.3,
    "persistence": 1.2
  }
}
```

초기 추정치는 절대값으로 간주하지 않고 실제 프로젝트 결과가 쌓이면 보정한다.

## Dynamic Harness

Project Analyzer가 입력을 해석하면 Harness Config Builder가 다음 구성을 동적으로 선택한다.

- Context: Agent가 참고할 프로젝트·장르·엔진·기간·목표 지식
- Rules: 반드시 지켜야 하는 배정 및 범위 규칙
- Tools: 현재 프로젝트에 필요한 계산·검증 함수
- Workflow: 분석부터 검증까지의 실행 순서
- Role Candidates: 프로젝트에 필요한 역할 후보
- Validation Conditions: 결과가 충족해야 할 완료 조건
- Permissions: Agent가 읽거나 실행할 수 있는 범위

예를 들어 `Unity + 2D + Roguelike + 4명 + 4주 + MVP`에는 Unity, 2D, Roguelike, Small Team, Short Project, MVP Context가 선택된다. 반면 Visual Novel에는 Scenario, Dialogue, Branching, UI, Content Scale 중심의 Context와 Workflow가 선택된다.

## LLM과 일반 코드의 책임 경계

### LLM 또는 Planning Agent

- 자연어 프로젝트 설명 이해
- 핵심 게임 루프와 필요한 시스템 추론
- 프로젝트에 맞는 태스크 후보 생성
- 태스크별 요구 역량 추론
- 전체 배정안 판단과 근거 설명
- 사용자 수정 요청의 의도 해석

### Tools와 Validator

- Skill Match 점수 계산
- 작업량과 가용 시간 계산
- 일정 초과 검사
- 필수·중복·미배정 태스크 검사
- 존재하지 않는 팀원 검사
- 태스크 의존성과 순환 검사
- 역할 및 핵심 업무 편중 검사
- JSON Schema와 제약조건 검증
- 검증 실패 내용을 Agent에 전달

LLM의 주관적 판단만으로 점수, 시간, 제약 충족 여부를 결정하지 않는다. Agent가 만든 결과는 Validator를 통과한 뒤에만 사용자에게 반환하며, 실패하면 필수 태스크를 유지한 상태로 수정을 요청한다.

## 매칭 기준

개념적인 매칭 요소는 다음과 같다.

```text
Match Score = Skill + Experience + Preference + Availability + Learning Interest
```

- 핵심 기술과 경험을 가장 높은 비중으로 둔다.
- 가용 시간이 부족한 팀원에게 태스크를 배정하지 않는다.
- 선호 역할과 학습 관심사는 가산 요소다.
- 기피 역할은 강한 감점 또는 배정 금지 조건이다.
- 학습 목적이라도 핵심 시스템 전체를 경험이 없는 한 명에게 집중하지 않는다.
- 모든 배정에는 사람이 확인할 수 있는 근거가 있어야 한다.

가중치는 구현과 실제 사용 데이터를 바탕으로 조정하며 README의 개념식을 고정된 정책으로 간주하지 않는다.

## Structured Output

최종 응답에는 최소한 다음 데이터가 포함되어야 한다.

```json
{
  "project_analysis": {},
  "harness": {
    "contexts": [],
    "rules": [],
    "tools": [],
    "workflow": [],
    "role_candidates": [],
    "validation_conditions": []
  },
  "tasks": [],
  "assignments": [],
  "member_workload": [],
  "validation": {
    "valid": true,
    "errors": []
  }
}
```

프론트엔드는 프로젝트 분석, 카테고리별 태스크, 담당자별 역할·작업량, 태스크별 배정 근거, 검증 상태를 표시한다. 초기 결과는 확정안이 아니며 사용자가 자연어나 Form으로 제약을 추가해 재계산할 수 있다.

## 구성

- `gameweaver/`: 프로젝트 분석, Harness 구성, 태스크 생성, 매칭, 검증, AI Agent, RAG, 범위 축소, MySQL 저장소
- `web/`: 프로젝트/팀 입력과 분석 결과를 보여주는 단일 페이지 UI
- `app.py`: Python 표준 라이브러리 기반 API·정적 파일 서버
- `knowledge/`: 공통 규칙·업무 템플릿, 장르·엔진 지식, RAG용 공개 자료와 데이터셋
- `migrations/`, `migrate.py`: 버전형 MySQL 스키마 마이그레이션
- `scripts/`: 검색 인덱스 생성, 검색 모드 비교, 공개 이슈 메타데이터 갱신
- `tests/`: 계획·검증·저장·API·UI 테스트
- `docs/`: [아키텍처](docs/architecture.md), [데이터 수집](docs/data-sources.md), [기술 검증](docs/technical-validation.md), [범위 축소 검증](docs/mvp-scope-validation.md)

## 실행

Python 3.11 이상과 MySQL 서버가 필요합니다. MySQL에 `gameweaver` 데이터베이스와 접근 계정을 먼저 만들고 환경변수에 입력합니다. 앱 실행 전에 버전형 SQL 마이그레이션을 적용합니다.

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# .env의 OPENAI_API_KEY와 MYSQL_* 값을 입력
python migrate.py
python app.py
```

브라우저에서 `http://localhost:8000`을 엽니다.

첫 실행 후 이메일과 8자 이상의 비밀번호로 계정을 만듭니다. 비밀번호는 PBKDF2-SHA256 해시로, 로그인 세션은 원문이 아닌 해시로 MySQL에 저장됩니다. 계획·회고·공수 데이터는 로그인한 소유자 기준으로만 조회하거나 변경할 수 있습니다. HTTPS 운영 환경에서는 `.env`에 `APP_ENV=production`을 설정해 세션 쿠키의 `Secure` 속성을 활성화합니다.

인증 API는 이메일 기준 5회, IP 기준 20회의 5분 로그인 시도 제한을 적용합니다. 상태 변경 요청은 CSRF 토큰을 검증하고 만료된 세션은 앱 시작과 로그인 시 정리합니다. 현재 시도 제한은 단일 서버 프로세스용이므로 여러 서버 인스턴스로 확장할 때 Redis 같은 공유 저장소로 옮겨야 합니다.

서버는 각 요청에 `X-Request-ID` 응답 헤더를 반환하고 표준 오류 출력에 JSON 한 줄 로그를 기록합니다. 로그에는 요청 ID, HTTP 메서드, 경로, 상태 코드, 처리 시간과 인증된 사용자 ID만 포함하며 요청 본문·쿠키·비밀번호·API 키는 기록하지 않습니다.

## 명령어

- 실행: `python app.py`
- DB 마이그레이션: `python migrate.py`
- 테스트: `python -m unittest discover -s tests -v`
- 문법 검사: `python -m compileall app.py gameweaver tests`
- 설치: `python -m pip install -r requirements.txt`
- 공개 이슈 메타데이터 갱신: `python scripts/refresh_github_issues.py`
- 데이터베이스: MySQL 8.x 및 Connector/Python 9.7.0

AI 계획을 사용하려면 `.env`에 `OPENAI_API_KEY`를 설정합니다. 모델은 기본적으로 `gpt-5.6-terra`이며 `OPENAI_MODEL`로 바꿀 수 있습니다. 키가 없거나 API 호출이 실패하면 규칙 기반 계획으로 자동 전환합니다. 구현은 OpenAI [Responses API](https://developers.openai.com/api/reference/cli/resources/responses/methods/create)와 strict JSON Schema Structured Outputs를 사용하며 API 응답 저장은 끕니다.

### 로컬 하이브리드 검색

영문 자료를 한국어로 검색하려면 선택 의존성과 공개 모델을 한 번 설치하고 인덱스를 만듭니다. 별도 벡터 DB 서버나 임베딩 API 키는 필요하지 않습니다.

```powershell
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-rag.txt
python scripts/build_knowledge_index.py --download-model
```

공개 지식 요약 75건과 포스트모템 440건을 [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)의 384차원 임베딩으로 변환해 Qdrant Local에 저장합니다. `query:`/`passage:` 접두사와 정규화를 적용하고, 다운로드 시 확정한 모델 commit SHA·자료 해시·라이브러리 버전을 `.rag-index/manifest.json`에 기록합니다. `.rag-index/`와 `.model-cache/`는 Git에서 제외합니다. 모델 다운로드는 위 빌드 명령에서만 허용하며 앱 검색은 로컬 캐시만 읽습니다.

기본 `GAMEWEAVER_RAG_MODE=hybrid`는 키워드·태그 순위와 벡터 순위를 RRF로 결합합니다. `lexical`, `vector`로 각각 비교할 수 있습니다. 엔진·플랫폼 적용 범위를 필터링한 뒤 기본 4건(정리 문서 2건, 그다음 포스트모템과 커뮤니티 글(이슈·포럼·개발일지)을 번갈아 2건)을 전달합니다. 인덱스 누락·자료 변경·버전 불일치·잠금·모델 로드 실패 시 키워드 검색으로 전환하고 결과의 `retrieval_method`와 `retrieval_warning`에 이유를 남깁니다. 자료나 의존성을 바꾸면 인덱스를 다시 만듭니다.

사용자 GDD·플레이테스트 문서는 기존 MySQL FULLTEXT 검색과 소유자 범위를 유지하며 공개 벡터 인덱스에 넣지 않습니다. `--index-dir`, `--model-cache`로 저장 경로를 지정할 수 있으며 모델 캐시는 인덱스 폴더 밖에 둡니다. 오프라인 재빌드는 `--revision <manifest의 40자리 SHA>`를 지정합니다.

검색 모드 비교는 `python scripts/check_retrieval.py`로 재실행합니다. 서버 동시 요청 부하는 `python scripts/load_test.py http://127.0.0.1:8000`(AI 없는 엔드포인트만, 시험 계획은 끝나면 삭제)으로 잽니다. 실제 로컬 모델·API 검증 결과와 남은 제한은 [기술 검증 기록](docs/technical-validation.md)에 정리했습니다.

### 계획 도구와 업무 완료 기준

단일 Planning Agent가 등록된 `search_knowledge`, `validate_plan`, `preview_assignment`만 호출합니다. 검색은 공개 근거만 추가하고 나머지 도구는 기존 배정·일정·검증 함수를 실행합니다. 도구는 저장·확정을 수행하지 않습니다. 재검증을 포함해 모델 호출 최대 3회, 도구 호출 최대 6회이며 동일 도구·입력 반복과 중복 호출 ID를 차단합니다. API 요청에는 남은 시간 제한을 적용하고 각 모델·도구 실행 전후에 시간 예산(기본 120초, `GAMEWEAVER_AI_TIMEOUT`, 최대 180초)을 확인합니다. 초기 검색과 동기 CPU 연산을 강제로 취소하는 시간 제한은 아닙니다. 2026-12-01 실측에서 `gpt-5.6-terra`는 호출당 13~30초가 걸려 예전 60초 예산으로는 세 번째 호출이 항상 시간 초과로 끝났습니다. 그래서 예산을 늘리고 모든 AI 요청에 `reasoning.effort=low`(`OPENAI_REASONING_EFFORT`, 빈 값이면 보내지 않음)를 붙입니다. 같은 실측에서 AI 계획은 약 60~80초에 끝났고, 마지막 계획이 여전히 검증에 걸리면 호출 상한 때문에 규칙 기반 계획으로 대체됩니다. 의미 검색 모델은 처음 불러올 때 13~26초가 걸리므로, AI 키가 있으면 서버 시작 시 백그라운드에서 미리 불러옵니다. `ai.tool_trace`에는 도구명·상태·호출 수·토큰 수만 남깁니다.

대화형 입력(`gameweaver/intake.py`): 프로젝트 설계 화면에서 AI가 빠진 항목만 한 번에 하나씩 묻고(장르 → 팀원 → 기간 → 목표 → 엔진 → 2D/3D → 필수 기능 → 핵심 루프 → 이름), 답을 계획 입력 형식의 초안으로 돌려줍니다. 모델 응답은 strict JSON Schema로 받고 `clean_draft`가 장르·엔진·기간·숙련도 같은 값을 허용 목록과 범위로 다시 걸러, 계획 생성에는 검증된 값만 넘어갑니다. 빠진 항목과 완료 여부는 코드가 계산합니다. 장르·팀원·기간·목표·엔진·2D/3D·필수 기능은 사용자가 말하거나 승인해야 하며, 모델이 기본값이나 '알아서 정해줘'로 채운 값은 `assumed`로 표시되어 확인받을 때까지 남은 항목으로 다룹니다. 다 채워지면 모델은 요약을 보여 주고 '이대로 계획을 만들까요?'를 묻고, 사용자가 그 요약에 동의한 다음 턴에만 완료(`done`)가 되어 계획 버튼이 나타납니다. 다른 게임으로 바꾸면 이전 초안을 비우고 같은 팀인지 다시 묻습니다(2026-12-01 실측: 게임 전환을 포함한 대화 9턴). 대화는 브라우저에만 있고 서버·OpenAI 어디에도 저장하지 않습니다(`store: false`). 대화는 메시지 30개·메시지당 1,000자, 사용자당 10분에 40턴으로 제한합니다. AI 키가 없으면 대화창을 숨기고 기존 입력 폼을 펼칩니다.

각 업무는 `deliverables`(산출물), `acceptance_criteria`(관찰 가능한 완료 기준), `evidence_source_ids`를 포함하며 화면과 MySQL 결과 JSON에 보존합니다. 규칙 기반 업무는 `knowledge/common/task-contracts.json`의 40개 템플릿을 사용합니다. 템플릿이 없는 기능은 검토가 필요한 초안으로 표시합니다. AI의 잘못된 필드와 검색 범위 밖 근거 ID는 검증 오류로 처리하고, 예전 저장 결과는 그대로 열 수 있습니다. 최종 배정·의존성·가용 시간 검사는 코드가 수행하며 완료 기준의 실제 충족 여부는 팀이 확인합니다.

### 일정 초과 시 MVP 범위 축소

저장된 계획의 공수나 의존성 일정이 초과하면 결과 상단에 필수 유지·축소 가능·다음 버전 연기 작업과 전후 예상 공수·일정·검증 결과를 표시합니다. 사용자 필수 기능, `mandatory=true`인 업무와 이들의 모든 선행 작업은 유지합니다. 선택 업무를 연기할 때 그 업무가 필요한 후속 선택 업무도 함께 연기합니다. 남은 업무의 예상 시간을 임의로 낮추지 않습니다.

적용 버튼은 서버에 저장된 원본으로 다시 계산하여 새 `draft` 버전을 만들고 원본을 부모 계획으로 연결합니다. 새 입력의 제외 기능에도 연기한 작업을 넣으며, 이후 생성·수정에서 같은 이름이 다시 포함되면 검증 오류가 됩니다. 이름이 달라지거나 여러 작업으로 분해된 기능의 의미상 일치까지 자동 판정하지는 않습니다. 원본 계획과 실측 기록은 변경하지 않으며, 새 버전에서 확정 여부를 다시 결정합니다.

기간·인원·가용 시간을 고려해 시간 초과를 줄이는 선택 업무 묶음을 순차적으로 찾습니다. 전체 조합의 최적해를 보장하지 않습니다. 필수 작업만으로도 초과하면 그 사실과 남은 오류를 표시합니다. 검증에 실패한 계획은 화면에서도 확정을 막습니다. 작업 명세나 의존성 자체가 잘못된 계획은 먼저 재생성해야 합니다.

규칙 데이터는 기본적으로 필수로 취급하고, 장르마다 다른 업무가 의존하지 않는 마무리 업무 하나를 선택 업무로 설정합니다: Puzzle `Hint System`, Action `Combat Balance`, Platformer `Game Feel Pass`, Roguelike `Item & Progression`, RPG·Visual Novel `Save / Load`, Simulation `Persistence`. 장르를 모르는 기본 템플릿에는 선택 업무가 없습니다. 사용자가 이를 필수 기능으로 입력하면 다시 보호합니다. AI가 선택 업무로 구분한 작업도 같은 보호·검증 규칙으로 제안할 수 있습니다. 예전 저장 계획의 필수 표시를 자동으로 낮추지는 않습니다.

범위 축소 조회는 프로젝트 멤버에게 허용하고 적용은 소유자·편집자에게만 허용합니다. 저장 트랜잭션에서 편집 권한을 다시 확인하고, 프로젝트 단위 잠금은 커밋·롤백 이후 연결이 종료될 때 해제합니다. 추가 DB 마이그레이션이나 외부 API 호출은 필요하지 않습니다. [범위 축소 검증 기록](docs/mvp-scope-validation.md)에 실제 확인 범위와 한계를 정리했습니다.

## 벤치마크와 성능 측정

제출·배포 전, 그리고 AI 지시문·모델·검색·DB 코드를 바꾼 뒤에 아래 순서로 잽니다. 최근 결과(2026-12-11 재측정)와 이전 결과(2026-12-02)는 이 절 아래에 남겨 두었으니, 해당 코드를 바꾸지 않았다면 다시 돌릴 필요가 없습니다.

### 도구

| 무엇을 | 도구 | 비고 |
| --- | --- | --- |
| 화면 성능·접근성·모범 사례 | Lighthouse (Chrome 개발자 도구에 내장) | 로컬 주소에서도 됨. 로그인 화면과 5개 보기를 각각 측정 |
| 페이지 로딩 지표 | 브라우저 성능 API (FCP·LCP·CLS) | 개발자 도구 콘솔에서 `performance.getEntriesByType` |
| 공개 사이트 속도 | Lighthouse, PageSpeed Insights, WebPageTest | 배포 주소 https://gameweaver-production.up.railway.app 에서 측정 |
| 배포 후 점검 | `python scripts/smoke_test.py <주소> [--ai]` | 헬스 → 시험 계정 가입 → 규칙·AI 계획 → 목록 → 정리 → 로그아웃. 운영 DB에 빈 시험 계정 1개가 남음 |
| 서버가 동시 요청을 버티는지 | `python scripts/load_test.py http://127.0.0.1:8000` (표준 라이브러리) / 더 큰 시험은 k6, Locust, hey/oha | AI 없는 엔드포인트만. 시험 계획은 끝나면 삭제. Windows에서는 `localhost` 대신 `127.0.0.1` |
| 근거 검색 품질 | `python scripts/check_retrieval.py [--scope]` | 6개 주제 × 영어/한국어 Hit@4, `--scope`는 장르 × 엔진 42개 범위 진단·검색 시간 |
| 결과 대시보드 | `python scripts/build_benchmark_report.py` | 최신 `docs/benchmarks/*.json`으로 `docs/benchmarks/dashboard.html` 생성(오프라인에서 열림) |
| AI 품질·속도·비용 | `python scripts/ai_benchmark.py` | 고정 시나리오 6개 + 대화 3개, 결과 JSON을 `docs/benchmarks/`에 저장. 실제 호출(과금) |
| AI 회귀 판정 | promptfoo 0.125.1 (`promptfooconfig.yaml`) | 같은 시나리오에 통과/실패 규칙. 보고서 화면 `npx promptfoo@0.125.1 view`. 실제 호출(과금) |

### 실행 순서

1. **코드 검사**: `python -m unittest discover -s tests -q`, `node --check web/app.js` (CI에서도 자동 실행)
2. **화면**: 서버를 켜고 1분쯤 기다린 뒤(검색 모델 로딩) Lighthouse를 로그인 화면과 각 보기에서 실행
3. **서버 부하**: `python scripts/load_test.py http://127.0.0.1:8000`
4. **검색 품질**: `python scripts/check_retrieval.py`
5. **AI**: AI 지시문·모델·검색을 바꿨을 때만. promptfoo로 통과 여부를 보고, 수치가 필요하면 벤치마크 스크립트를 돌립니다.
   ```powershell
   $env:PROMPTFOO_PYTHON = ".venv\Scripts\python.exe"; npx promptfoo@0.125.1 eval --no-cache
   .venv\Scripts\python.exe scripts\ai_benchmark.py
   ```
   promptfoo 1회 전체 실행은 AI 계획 6회와 대화 3개로 약 10분, 토큰 약 18만 개입니다(1건 시험: 16,687토큰, 1분 24초).
6. **배포 후**: `/api/health`의 `retrieval`이 `hybrid`인지 보고, `python scripts/smoke_test.py <배포 주소> --ai`와 배포 주소 Lighthouse를 실행

### 최근 결과 (2026-12-11 재측정, 공개 자료 8,631건, 같은 모델·예산)

**AI 계획 생성** (`docs/benchmarks/ai-2026-12-11.json`): 6개 시나리오 모두 검증 통과(AI 계획 5 + 호출 한도에 닿은 1건은 규칙 기반 자동 전환), 소요 중앙값 58.9초, 계획당 토큰 평균 20,140개, AI 계획 업무의 79%가 근거 인용.

| 시나리오 | 계획 | 웹 수집 | 모델 호출 | 토큰 | 업무 | 근거 인용 | 필수 기능 | 결과 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | --- |
| 로그라이크 3인 4주 | 64.2초 | 없음 | 3 | 20,140 | 8 | 4 | 1/1 | AI 계획 |
| 플랫포머 2인 3주 | 52.6초 | 없음 | 3 | 17,216 | 6 | 5 | 1/1 | AI 계획 |
| RPG 4인 8주 | 113.9초 | 없음 | 3 | 20,705 | 5 | 5 | 2/2 | 모델 호출 한도 → 규칙 기반 대체 |
| 비주얼 노벨 2인 4주 | 46.3초 | 없음 | 3 | 16,929 | 6 | 5 | 1/1 | AI 계획 |
| 자료 부족: 리듬 던전 | 53.5초 | 5건 19.7초 | 3 | 21,076 | 5 | 5 (웹 5) | 2/2 | AI 계획 |
| 자료 부족: 고양이 카페 | 64.2초 | 5건 24.6초 | 3 | 24,774 | 8 | 7 (웹 7) | 2/2 | AI 계획 |

**대화형 입력**: 3/3 완료, 형식 오류 0, 턴당 중앙값 4.6초.

| 대화 | 턴 | 시간 | 토큰 | 확인 요청한 추정값 |
| --- | ---: | ---: | ---: | --- |
| 정보를 한 번에 많이 줌 | 3 | 13.9초 | 5,932 | 없음 |
| 모호하게 시작하고 '너가 정해줘' | 10 | 46.5초 | 21,593 | 장르, 팀원 |
| 중간에 다른 게임으로 바꿈 | 6 | 26.5초 | 11,773 | 없음 |

**검색** (`docs/benchmarks/retrieval-2026-12-11.json`): Hit@4 키워드 6/12, 벡터 12/12, 하이브리드 12/12. 장르 × 엔진 42개 질의에서 다른 엔진 자료 0건, 질의당 중앙값 271ms(메모리 Qdrant 복사본·토큰 캐시 전 1,450ms).

**배포 서버** (`docs/benchmarks/web-2026-12-11.json`, Railway 싱가포르, 한국에서): 동시 10건 실패 0건, 중앙값 메인 255ms·상태 확인 267ms·지도 데이터 698ms(gzip 605KB). Lighthouse 메인 데스크톱·모바일 100점, 지식 지도 100/100/100/99(CLS 0.066).

### 이전 결과 (2026-12-02, 로컬 Windows 11 · 로컬 MySQL · `gpt-5.6-terra` · `reasoning.effort=low` · AI 예산 120초)

**AI 계획 생성** (`docs/benchmarks/ai-2026-12-02.json`): 6/6 성공(AI 계획 사용 + 검증 통과), 소요 중앙값 58.6초·최대 92.9초, 계획당 토큰 평균 20,830개, 근거를 인용한 업무 84%.

| 시나리오 | 계획 | 웹 수집 | 모델 호출 | 토큰 | 업무 | 근거 인용 | 필수 기능 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 로그라이크 3인 4주 | 61.1초 | 없음 | 3 | 20,179 | 6 | 4 | 1/1 |
| 플랫포머 2인 3주 | 38.5초 | 없음 | 3 | 15,798 | 6 | 5 | 1/1 |
| RPG 4인 8주 | 92.9초 | 없음 | 3 | 26,400 | 11 | 8 | 2/2 |
| 비주얼 노벨 2인 4주 | 48.4초 | 없음 | 3 | 16,810 | 6 | 6 | 1/1 |
| 자료 부족: 리듬 던전 (장르 기타, 리듬 판정) | 56.9초 | 4건 18.7초 | 3 | 22,285 | 9 | 8 (웹 8) | 2/2 |
| 자료 부족: 고양이 카페 (손님 취향 매칭) | 60.2초 | 5건 21.2초 | 3 | 23,508 | 7 | 7 (웹 6) | 2/2 |

**대화형 입력**: 3/3 완료(사용자 동의로 종료), 형식 오류 0, 턴당 중앙값 3.9초.

| 대화 | 턴 | 시간 | 토큰 | 확인 요청한 추정값 |
| --- | ---: | ---: | ---: | --- |
| 정보를 한 번에 많이 줌 | 3 | 14.3초 | 6,106 | 없음 |
| 모호하게 시작하고 '너가 정해줘' | 11 | 38.8초 | 23,010 | 장르, 필수 기능 |
| 중간에 다른 게임으로 바꿈 | 6 | 23.3초 | 11,945 | 없음 |

**화면**: Lighthouse 로그인 화면·5개 보기 모두 접근성·모범 사례·SEO 100점. FCP 0.72초, LCP 0.95초, CLS 0.065, 보기 전환 6ms, 앱 파일 약 100KB.

**서버 부하** (연결 풀 적용 후): 정적 화면 초당 289~404건(중앙값 9~10ms), 최근 계획 조회 초당 270~332건(28~33ms, 적용 전 8.6건·1,167ms), 규칙 기반 계획 생성 초당 76~88건(51~102ms, 적용 전 2.9건·1,712ms), 동시 10건 저장 60회 실패 0건.

**검색 품질**: 키워드 6/12, 벡터 12/12, 하이브리드 11/12.

측정 방법·원인 분석은 [기술 검증 기록](docs/technical-validation.md)에 있습니다. 따로 적지 않은 수치는 로컬 측정입니다.

## API

`/api/health`와 회원가입·로그인을 제외한 API는 로그인이 필요하며, 상태를 바꾸는 `POST`·`DELETE` 요청은 CSRF 토큰을 검증합니다.

인증

- `GET /api/health`: 상태, AI 키 설정 여부, 실제 검색 방식(`retrieval`: `hybrid` / `lexical-fallback:<이유>` / 시작 직후 `warming`)
- `POST /api/intake`: 대화형 프로젝트 입력 한 턴. 요청 `{messages:[{role,content}], draft, assumed, review_asked}` → 응답 `{reply, quick_replies, draft, missing, assumed, review_asked, done}`
- `POST /api/auth/register`, `POST /api/auth/login`: 회원가입·로그인 (`email`, `password`)
- `POST /api/auth/logout`: 로그아웃
- `GET /api/auth/me`: 현재 사용자 조회

계획

- `POST /api/plan`: 프로젝트와 팀 정보를 분석해 계획 생성 후 저장
- `POST /api/refine`: 기존 계획에 수정 제약조건을 적용해 새 버전으로 재배정 (`input`, 선택 `parent_plan_id`)
- `GET /api/projects`: 최근 계획 목록
- `GET /api/plans/{id}`: 저장된 입력과 계획 조회 (`GET /api/projects/{id}`도 같은 동작)
- `GET /api/projects/{project_key}/plans`: 프로젝트의 계획 버전 목록
- `POST /api/plans/{id}/confirm`: 계획 확정
- `GET /api/plans/{id}/scope-reduction`: 저장된 계획의 MVP 범위 축소안과 전후 검증 조회
- `POST /api/plans/{id}/scope-reduction`: 본문 `{}`로 축소안을 새 초안 버전에 적용, 새 입력도 반환
- `DELETE /api/projects/{project_key}`: 프로젝트와 모든 계획 버전 삭제

실측과 회고

- `POST /api/plans/{id}/outcomes`: 작업별 실제 공수·재작업·차단 사유·완료 여부 저장 (`outcomes`)
- `POST /api/plans/{id}/retrospective`: 프로젝트 회고 저장
- `GET /api/plans/{id}/feedback`: 저장된 실측과 회고 조회
- `GET /api/calibrations`: 완료 작업 실측으로 계산한 공수 보정계수 조회

팀과 문서

- `POST /api/projects/{project_key}/invitations`: 팀원 초대 토큰 발급 (`email`, 선택 `role`, 7일 유효)
- `POST /api/invitations/accept`: 초대 수락 (`token`)
- `GET /api/projects/{project_key}/members`: 프로젝트 멤버 조회
- `POST /api/documents`: 프로젝트 GDD 또는 플레이테스트 문서 저장 (`project_key`, `document_type`, `title`, `content`, 선택 `source_url`)
- `GET /api/documents?project_key=...`: 프로젝트 문서 목록
- `POST /api/plan`, `POST /api/refine`에 `Accept: application/x-ndjson`을 보내면 진행 상황을 JSON 한 줄씩 바로 받는다(`{message, items?}` … 마지막 줄 `{result}` 또는 `{error}`). 화면은 이 방식으로 자료 확인·자료 부족 이유·찾은 웹 자료·AI 작성 차례·검증 결과·저장을 떠 있는 진행 패널에 하나씩 보여 준다. 헤더가 없으면 지금처럼 결과를 한 번에 돌려준다
- `POST /api/plan`, `POST /api/refine`의 응답에는 자료가 부족해 웹 자료를 자동으로 찾았을 때 `auto_research: {reasons, saved}`가 붙음
- `POST /api/plans/{id}/research`: AI가 웹 검색으로 자료 3~5건을 찾아 출처 URL과 함께 `research`(AI 수집) 문서로 저장. 이미 저장한 URL은 건너뜀. 편집 권한 필요, 사용자당 10분에 20회
- `POST /api/plans/{id}/draft`: `{kind: "retrospective" | "gdd"}` 초안 반환(저장하지 않음). 회고는 진행 기록의 실제 수치만 사용
- `GET /api/export`: 내가 볼 수 있는 계획·입력·결과·진행 기록·회고·문서 목록을 JSON 한 파일로 내보내기
- `DELETE /api/documents/{id}`: 문서 삭제

예제 요청은 `examples/project.json`에 있습니다.

## MVP 범위

게임 프로젝트 입력, 팀원 입력, Dynamic Harness 구성, 장르별 태스크 생성, 스킬 매칭, 작업량 계산, 의존성/배정 검증, 배정 근거, 수정 요청을 지원합니다. 계획을 실행하는 동안의 가벼운 기록(업무별 상태와 실제 시간, 완료 회고)과 Markdown 내보내기도 포함합니다. 이 기록은 공수 보정과 다음 계획의 근거로 쓰기 위한 것이며, 일정 알림·담당자 재배정 같은 실시간 프로젝트 관리 도구는 만들지 않습니다. GitHub/Jira/Slack/Calendar 연동과 Multi-Agent는 제외합니다.

## 현재 구현 상태

현재 버전은 Single Planning Agent와 규칙 기반 fallback을 모두 실행할 수 있는 MVP다.

- 완료: 확장된 프로젝트·팀원 Form, 외부 지식 기반 Harness, AI 태스크·핵심 루프 생성, 스킬 매칭, 배정, 작업량·일정 계산, 수정 요청, 결과 UI
- AI 보조: 웹 자료 수집·저장(`006` 마이그레이션 필요), 회고 초안(진행 기록 기반), GDD 초안. 초안은 화면에만 채우고 사용자가 확인 후 저장. 대화 입력·자료 수집·초안의 토큰 사용량은 서버 로그(`ai_call`)에 기록
- 대화형 입력: AI가 빠진 항목만 묻고 사용자가 확인한 값과 요약 동의로만 끝나는 프로젝트 입력(`/api/intake`). 팀원 카드는 역할 프리셋으로 기술을 채울 수 있고, 직접 입력 폼은 접어서 유지
- 화면: 주소 해시로 전환하는 5개 보기(프로젝트 설계 `#design` · 실행 계획 `#plan` · 업무와 일정 `#schedule` · 진행 기록 `#progress` · 근거와 문서 `#evidence`), 계획 전에는 02~05 잠금. 업무와 일정은 담당자별 카드가 먼저, 상세 명세는 접음. 다크 사이버펑크 테마
- Planning Agent: strict Structured Outputs와 등록된 읽기 전용 도구 3개 사용, Validator 재검증까지 모델 호출 총 3회로 제한
- RAG: 공개 자료 8,631건의 로컬 벡터·키워드 하이브리드 검색, 사용자별 문서는 MySQL FULLTEXT 검색 후 별도 전달
- 업무 명세: 산출물·완료 기준·근거 ID 생성, 검증, 저장 및 화면 표시
- 지식 지도: 공개 자료 8,631건의 임베딩 자동 분류, t-SNE 산점도, 출처·엔진·장르 필터, 유사 자료 5건 패널(`/knowledge-map.html`)
- 배포: Railway 싱가포르(앱 + MySQL) 운영 중. 헬스체크, 보안 헤더, HTML 재확인 캐시, 배포 후 점검 스크립트
- MVP 범위 축소: 필수·선행 작업 보호, 선택 업무 연기 제안, 전후 검증과 새 버전 적용
- 계획 확정: 실행 계획의 "이 계획 확정"을 누르면 상태를 저장하고 업무와 일정 보기로 넘어감(이미 확정된 계획은 바로 이동)
- 진행 기록: 업무마다 상태 버튼(시작 전·진행 중·완료·차단)을 누르면 바로 저장하고, 실제 시간·재작업·이슈·차단 사유는 접어서 입력. 초안 계획은 첫 기록 때 한 번 확인 후 확정(검증 통과 계획만, 거절·실패 시 되돌림). 완료율과 예상 대비 실제 시간을 요약 (`005` 마이그레이션 필요, 공수 보정에는 완료 업무만 사용)
- 내보내기: 결과 화면에서 실행 계획을 Markdown으로 복사하거나 `.md` 파일로 저장 (이번 주 작업, 업무 표, 작업량, 완료 기준 포함, 팀원 이메일과 RAG 발췌는 제외)
- 전용 데이터 보유: Roguelike, Visual Novel, RPG, Puzzle, Platformer, Simulation, Action
- 엔진 데이터 보유: Unity, Unreal Engine, Godot
- 저장: 프로젝트 입력, 생성 결과와 수정 이력을 MySQL에 저장하고 최근 계획 조회
- 검증 완료: 결과 구조, 필수·중복·미배정 태스크, 존재하지 않는 팀원, 작업량 초과, dependency 누락·순환, 일정 초과, 70% 초과 업무 편중
- 후속 개선: 아래 [향후 개선 계획](#향후-개선-계획) 참고
- 보류: 균형형·일정 우선·학습 우선 계획 모드(#9). 같은 의도를 수정 요청으로 전달할 수 있어 입력 항목을 늘리지 않고, 파일럿에서 수정 요청이 같은 방향으로 반복될 때 다시 검토

도메인 지식은 아래 `knowledge/` 구조로 분리되어 있다.

```text
knowledge/
├── common/
│   ├── planning.json          # 공통 규칙·도구·검증 조건
│   └── task-contracts.json    # 업무별 산출물·완료 기준 템플릿
├── genres/                    # 장르별 Context·Workflow·역할·태스크
│   ├── action.json  platformer.json  puzzle.json  roguelike.json
│   ├── rpg.json  simulation.json  visual-novel.json
│   └── default.json           # 전용 데이터가 없는 장르의 공통 템플릿
├── engines/                   # 엔진별 기술 목록
│   ├── unity.json  unreal-engine.json  godot.json
├── documents/                 # RAG 공개 지식 (정리 문서·GitHub 이슈·엔진 포럼·itch.io 개발일지)
├── datasets/
│   └── game-development-antipatterns/   # 포스트모템 440건 (CC BY 4.0)
└── sources.json               # 출처 URL과 검토일
```

현재 장르 태스크는 `name`, `category`, `required_skills`, `estimated_hours`(단일값), `dependencies`를 가진다. 플랫폼 지식은 별도 파일 없이 `documents/platform-release.json`의 RAG 문서로만 제공한다.

장기적으로 각 시스템 지식은 아래처럼 적용 조건, 태스크, 요구 역량, 의존성, 목표별 작업량 범위와 검증 규칙을 갖는 형태로 발전시킨다.

```json
{
  "system": "Inventory",
  "applies_when": ["RPG", "Roguelike"],
  "tasks": ["Item Data Model", "Inventory Logic", "Inventory UI"],
  "required_skills": {"Programming": 3, "UI": 2},
  "dependencies": ["Item Data Model"],
  "effort_hours": {"prototype": [6, 12], "mvp": [16, 30]},
  "validation": ["Save strategy must be defined"]
}
```

## 개발 과정

Git 커밋 기록을 기준으로 정리한 단계별 발전 과정이다. 각 단계는 앞 단계의 사용·검증 결과에서 드러난 문제를 해결하는 방향으로 이어졌다.

| 시기 | 단계 | 한 일 | 계기와 배운 점 |
|---|---|---|---|
| 2026-08-16 | 준비 | 저장소, 이슈 단위 개발·승인·커밋 규칙 | 기능마다 이슈와 PR로 추적한다 |
| 2026-09-08 | MVP 골격 | 장르·엔진 지식 카탈로그, Dynamic Harness 계획 엔진, 계획 API와 웹 화면, AI 계획 생성과 검증 재시도, MySQL 저장, 계획 버전·확정, 실측 공수 보정, 회고를 유사 사례로 재사용 | "역할 추천 챗봇"이 아니라 계산·검증 가능한 업무 분담안을 목표로 했다. LLM은 제안하고 코드가 배정·일정·검증을 맡는 경계를 이때 정했다 |
| 2026-09-14~15 | 서비스화 | 회원·프로젝트 소유권, 버전형 마이그레이션, CSRF·로그인 시도 제한, 저장 입력의 HTML 주입 차단, 계획 버전 동시성, 팀 초대·공동 편집, 요청 추적 로그 | 여러 사람이 같은 계획을 쓰기 시작하면서 보안과 데이터 무결성이 먼저 필요해졌다 |
| 2026-09-16~17 | 근거 기반 계획(RAG) | 게임 개발 안티패턴·포스트모템 데이터셋, 근거 유형별 검색, 사용자 프로젝트 문서 검색, 업무별 근거 표시, 일정 내 담당자 배정 버그 수정(#3) | AI 계획의 근거를 사용자가 확인할 수 있어야 신뢰할 수 있다(#2, #4) |
| 2026-10-06 | 화면 실험 | 입력 단순화, 실행 중심 결과 화면, 시네마틱 다크·앰비언트 모션 등 여러 시각 방향 시도 | 장식과 반복 모션이 많을수록 업무 도구로서 읽기 어려워졌다. 이후 단계에서 걷어냈다 |
| 2026-11-10 | 기술 보완 | 공개 지식 515건 하이브리드 검색(E5 + Qdrant Local, 한국어 질의 보완 #13), 업무별 산출물·완료 기준(#11), 에이전트 도구 3개·호출·시간 예산 제한(#12), 필수 작업을 보호하는 MVP 범위 축소안(#7), 공동 편집 잠금 수정(#14) | 기술 검토 피드백을 이슈로 나눠 반영했다. "잘 동작함" 대신 관찰 가능한 완료 기준을 쓰게 했다 |
| 2026-11-30 | 범위 정리·사용성 | README를 실제 코드 기준으로 정리, 단일 테마와 팀원별 실 색 타임라인, 장르별 선택 업무, Markdown 내보내기(#6), 업무별 진행 상태·실제 시간 기록(#10), 한국어 업무 용어, 파일럿 검증 계획, GitHub Actions CI | 다크 테마는 글자 대비는 통과했지만 카드·배경 밝기 차이가 1.04~1.12배라 영역이 보이지 않았다. 표면 대비도 수치로 재기 시작했다 |
| 2026-12-01 | AI 중심 사용 경험 | 한 페이지(6,654px)를 5개 보기로 분할, 다크 사이버펑크 테마(테두리로 영역 대비 1.89배 확보), 진행 기록 원클릭 자동 저장, 팀원 역할 프리셋, 대화형 프로젝트 입력과 확인 하네스, 담당자별 업무 카드, AI 시간 예산 수정, 제출 전 보안 점검(XSS 등) | 사용자가 직접 채우는 칸을 줄이고 AI가 묻게 했다. 실제 모델 시험에서 드러난 문제(필수 기능 이름 불일치, 60초 예산 초과, 모델이 대화를 임의로 끝냄)는 지시문이 아니라 코드 검증으로 막았다 |
| 2026-12-02 | 제출 전 점검·측정 | 자료 부족 시 계획 전 자동 웹 수집, 계획 진행 상황 실시간 표시(스트리밍), Lighthouse 감점 정리(전 화면 100점), MySQL 연결 풀(조회 1,167ms → 33ms)과 동시 저장 데드락 재시도, 팀 초대 수락 버그 수정, AI 벤치마크·promptfoo·정적 대시보드 | 측정해 보니 느린 곳과 숨은 버그가 나왔다. 같은 시나리오를 다시 돌려 비교할 수 있게 벤치마크를 저장소에 남겼다 |
| 2026-12-10~11 | 기획 피드백 보완 | 공개 자료 515건 → 8,631건(GitHub 이슈·Godot/Unreal 포럼·itch.io 개발일지, 장르 7 × 엔진 3 고정), 임베딩 자동 분류와 지식 지도 화면(유사 자료 패널), 근거 구성 변경(Hit@4 12/12), 메모리 Qdrant 캐시로 검색 1,450ms → 271ms, 범위 진단 42개, Docker 이미지 벡터 검색 포함, Railway 운영 배포(싱가포르, 헬스체크, 보안 헤더, 배포 후 점검 스크립트), 계획 화면 복귀 시 로그인 창이 보이던 버그 수정, 경쟁 서비스 비교와 피드백 반영표 | 자료를 늘리면 검색이 좋아질 거라 생각했지만 실제로는 한국어 질의 Hit@4가 절반으로 떨어졌다. 양을 늘릴 때마다 같은 평가를 다시 돌려야 한다. 배포에서는 설정 파일을 넣는 것만으로는 부족했다: `railway.json`이 더는 읽히지 않아 헬스체크가 꺼져 있었고, 배포된 서비스 설정을 직접 조회하고서야 알았다 |
| 2026-12-12 | 실제 사용자 인터뷰·시연 | 학생 2명이 배포 서버를 직접 쓰는 대면 인터뷰, 피드백 6가지 당일 반영·배포(기간 → 팀원 순서와 주당 시간 제안, 대화에서 AI 코딩 도구 질문, 질문을 따라가는 입력 예시, 첫 안내 예시, 팀원 표 입력, 팀원별 배정 비율 비교), 배포 버전으로 시연 영상 녹화 | 시뮬레이션은 "값을 다 모으는가"만 봤는데, 실제 사용자는 대화가 "설문 같다"고 했다. 녹화하면서 직접 써 보니 테스트가 놓친 버그 2건이 나왔다 |

### 단계마다 확인한 원칙

- **LLM은 제안, 코드는 판단**: 계획 검증, 대화 입력의 완료 여부, 허용값 검사를 모두 코드가 한다. 실제 모델이 `done`이나 "추정 아님" 표시를 임의로 바꾸는 것을 시험에서 확인하고 코드 조건으로 옮겼다.
- **실측으로 고친다**: AI 시간 예산(호출당 13~30초 → 60초에서 120초로), 검색 모델 첫 로딩(13~26초 → 서버 시작 시 미리 불러오기), 화면 대비(1.05배 → 1.89배)를 측정값을 근거로 바꿨다.
- **운영에서 다시 확인한다**: 로컬에서 통과해도 배포 서버에서 설정·검색 방식·지연을 다시 쟀다. 헬스 응답에 실제 검색 방식을 드러냈고, 한국 접속 지연을 보고 리전을 싱가포르로 옮겨 응답 시간을 절반으로 줄였다.
- **사용자 일은 줄이고 확인은 남긴다**: 진행 기록은 35칸 입력에서 버튼 7번으로 줄였지만, 초안 확정은 한 번 묻는다. 대화 입력도 AI가 채우되 사용자가 말하거나 승인한 값만 확정으로 본다.

## 초기 기획 대비 달라진 점

초기 기획은 "프로젝트·팀 입력 → 업무·담당자·일정 계획"까지였다. 개발과 검증 과정에서 아래 기능이 추가되거나 방식이 바뀌었다.

| 영역 | 초기 기획 | 현재 | 바꾼 이유 |
|---|---|---|---|
| 입력 | 구조화 Form 70% + 자연어 30% | AI가 빠진 항목만 묻는 대화형 입력. 결과는 같은 구조화 입력으로 변환되고 코드가 검증. Form은 직접 수정용으로 유지 | 입력 칸이 18개가 넘어 처음 쓰는 팀이 부담스러웠다. 원칙(구조화된 입력을 플래너에 전달)은 그대로 지킨다 |
| 근거 | 장르·엔진 지식 JSON | 공개 지식·포스트모템·커뮤니티 글 8,631건 하이브리드 검색, 업무별 근거 ID, 사용자 문서 검색 | 계획을 믿고 쓰려면 근거가 보여야 했다 |
| 업무 정의 | 업무 이름·요구 기술·시간 | 산출물·관찰 가능한 완료 기준·근거까지 구조화 | 팀이 "언제 끝난 것인지"를 합의할 기준이 필요했다 |
| 일정 초과 | 검증 오류 표시 | 필수·선행 작업을 보호하는 MVP 범위 축소안과 새 초안 적용 | 오류만 보여 주면 팀이 무엇을 뺄지 다시 고민해야 했다 |
| 실행 이후 | 계획 생성까지 | 업무별 진행 상태·실제 시간 기록, 완료율 요약, 회고, 실측 공수 보정, 유사 사례 재사용 | 계획이 실제와 얼마나 달랐는지가 다음 계획의 품질을 정한다 |
| 협업 | 개인 사용 | 회원, 팀 초대, 공동 편집, 보기 전용 권한, 계획 버전 | 2~6명 팀이 같은 계획을 본다 |
| 화면 | 단일 결과 화면 | 5개 보기, 담당자별 업무 카드, Markdown 내보내기 | 한 화면에 모든 정보가 이어져 읽기 어려웠다 |
| 지식 탐색 | 없음 | 지식 지도(임베딩 자동 분류, 유사 자료 5건) | 자료가 8,631건으로 늘면서 무엇이 있는지 보여 줄 화면이 필요했다 |
| 실행 환경 | 로컬 실행 | Docker 이미지 + Railway 운영(앱 + MySQL, 싱가포르) | 평가자와 팀이 설치 없이 바로 써 볼 수 있어야 했다 |

## 향후 개선 계획

우선순위 순서다. 각 항목은 이번 개발과 실제 시험에서 찾은 개선 과제에서 나왔다.

1. **AI 계획 성공률 높이기 (2026-12-01 1차 완료)**: 일정 초과 검증 메시지에 "가장 늦게 끝나는 담당자: 몇 주 / 기간 몇 주"를 넣고, 팀 가용 시간(사람별 주당 시간 × 기간)을 미리 계산해 에이전트에 넘겼다. 같은 시나리오 실측에서 AI 계획 성공이 4회 중 2회(60~80초)에서 4회 중 4회(45~64초)로 올랐다. 남은 일: 장르·팀 규모를 바꾼 시나리오로 성공률을 더 모으고, 그래도 마지막 계획이 검증에 걸리는 경우 버리지 않고 "검토 필요"로 보여 주며 범위 축소안과 연결할지 판단한다.
2. **AI가 자료를 찾아 저장하기 (2026-12-01 완료)**: 근거와 문서 보기의 "AI로 자료 찾기"가 OpenAI 웹 검색으로 자료를 찾아 출처 URL과 함께 "AI 수집" 문서로 저장한다. https가 아닌 URL은 버리고, 웹 내용은 지시가 아닌 데이터로만 다룬다. 실측: 25초에 4건 저장, 다음 계획의 문서 검색에 걸리는 것까지 확인. 또한 계획을 만들 때 자료가 부족하면 웹 자료를 먼저 자동으로 찾는다. 부족함의 기준은 코드가 정한다: 장르·엔진이 "기타", 업무 템플릿에 없는 필수 기능, 지식에 없는 팀원 기술(예: Shader, Blender), 관련 공개 자료 2건 미만 중 하나이고 같은 프로젝트에 아직 웹 수집 자료가 없을 때. 찾은 자료는 첫 계획의 근거로 바로 쓰고 계획 저장 뒤 문서로 저장하며, 화면에 이유와 건수를 보여 준다(실측: "기타" 장르·"리듬 판정" 프로젝트에서 5건 수집, AI 업무 7개가 인용, 총 116초). 모르는 기능·기술 이름은 웹 검색에 함께 넘겨, 그것이 이 프로젝트 업무에 어떻게 들어가는지 설명하는 자료를 최소 1건 찾게 한다(실측: "콤보 전투"·Shader·Blender 팀에서 20초에 5건, 그중 3건이 각 항목을 다룸). 남은 일: 자료의 신뢰도 표시, 오래된 자료 갱신.
3. **남은 입력도 AI로 채우기 (2026-12-01 대부분 완료)**: 회고 초안(실제 진행 기록 수치만 사용, 실측 5초)과 한 장짜리 GDD 초안(데이터에 없는 항목은 "정하지 않음", 실측 7초)을 화면에 채운다. 기술·숙련도는 대화형 입력이 "그림 잘 그림" 같은 문장을 기술 점수로 바꾸므로 따로 만들지 않았다. 남은 일: 직접 입력 폼의 경험 문장에서도 기술을 추정하는 버튼.
4. **대화 입력 신뢰도 (2026-12-01 완료)**: 모델이 "추정" 표시를 지우거나 사용자가 말하지 않은 장르·기간·목표·엔진·2D/3D를 새로 채우면, 사용자의 마지막 메시지에 그 값(별칭 포함: 유니티, 한 달 = 4주 등)이나 동의 표현이 있는지 코드가 대조해 없으면 다시 "확인"으로 돌린다. 키워드 대조라 바꿔 말한 표현은 놓칠 수 있다. 토큰 사용량은 서버 로그에 기록한다.
5. **권한과 계정 (2026-12-01 일부 완료)**: 보기 전용 멤버에게는 진행 기록 버튼과 AI 버튼을 처음부터 비활성화하고(서버도 403), "내 데이터 내보내기"로 내가 볼 수 있는 데이터를 JSON으로 받는다. 점검 중 팀 초대 수락이 실제 MySQL에서 항상 실패하던 버그(딕셔너리 행을 숫자 인덱스로 읽음)를 찾아 고쳤다. 남은 일: 계정 삭제. 다른 멤버가 있는 프로젝트의 소유권을 넘길 규칙을 먼저 정해야 한다.
6. **파일럿 검증과 보정**: [파일럿 검증 계획](docs/pilot-plan.md)에 따라 실제 팀의 예상 대비 실제 시간, 재작업, 수정 요청을 모아 작업 시간·매칭 가중치를 보정하고, 독립 정답셋으로 검색·생성 품질을 평가한다.
7. **운영 배포 (2026-12-11 1차 완료)**: Railway 싱가포르에 앱과 MySQL을 배포했다. 컨테이너 시작 시 마이그레이션, 헬스체크, 헬스 응답의 실제 검색 방식, 보안 헤더, 배포 후 점검 스크립트까지 갖췄다. 남은 일: 다중 워커용 공유 호출 제한 저장소, 오류 알림·모니터링, DB 백업 정책.

6번은 운영 서버로 실제 팀 파일럿을 진행하며 이어 간다. 범용 LLM과의 45회 비교는 12-12에 실행했다([범용 LLM 대비 비교](docs/benchmarks/compare-2026-12-12.md)). 보류 중인 계획 모드(#9)는 파일럿에서 같은 방향의 수정 요청이 반복될 때 다시 검토한다.

## 수익 모델

비용은 실측했고, 가격과 사용량은 파일럿에서 검증할 가설입니다. 결제 기능은 파일럿 이후 붙입니다. 자세한 계산과 출처는 [수익 모델과 운영 비용](docs/business-model.md)에 있습니다.

- **비용**: AI 계획 1회 $0.08~0.14(약 110~200원). 팀 한 달 AI 비용은 보통 약 900원, 많이 쓰면 약 5,300원입니다. 서버 고정비는 월 $15~25로 추정합니다(Railway, 앱 1GB + MySQL 0.4GB).
- **요금제(가설)**: 계획은 팀이 함께 쓰고 AI 비용은 팀 수에 비례하므로 팀 단위로 받습니다.
  - 무료: 규칙 기반 계획 무제한 + AI 계획 월 3회
  - 팀: 월 9,900원, AI 계획 월 20회
  - 학기 패스: 4개월 29,000원
  - 교육·동아리 라이선스
- **손익분기**: 유료 5팀(고정비 월 약 3.5만 원 기준). 팀 요금제의 AI 비용은 매출의 9~54%입니다.
- **결제 전에 필요한 것**: 팀별 사용량 저장과 요금제별 제한, 결제 대행 연동, 약관, 계정 삭제, 비용 경보
- **검증**: [파일럿](docs/pilot-plan.md)에서 첫 계획을 만든 팀 비율, 계속 쓰는 팀 비율, 지불 의사, 활성 팀당 AI 비용을 잽니다.

## 초기 버전에서 제외하는 기능

- GitHub, Jira, Slack, Discord, Google Calendar 연동
- 실시간 프로젝트 관리 도구(일정 알림, 자동 재배정). 업무별 상태와 실제 시간 기록은 포함
- 자동 배포 및 외부 서비스 변경
- Multi-Agent

이 기능들은 Single Agent와 Dynamic Harness의 품질이 검증된 뒤 필요성이 확인될 때 추가한다.

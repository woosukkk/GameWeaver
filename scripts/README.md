# Scripts

반복 작업과 로컬 검증에 사용하는 스크립트입니다.

## 공개 지식 벡터 인덱스

`python -m pip install -r requirements-rag.txt` 후 `python scripts/build_knowledge_index.py --download-model`을 실행합니다. `knowledge/documents/*.json`과 포스트모템 TSV만 인덱싱하며 사용자 문서나 DB는 읽지 않습니다. 모델과 인덱스는 `.model-cache/`, `.rag-index/`에 저장합니다. 확정 모델 SHA와 자료 해시는 manifest에 기록합니다. 앱 런타임에서는 다운로드하지 않으며, 오프라인 재빌드는 `--revision <40자리 SHA>`를 사용합니다. 기존의 확인된 인덱스만 교체하며 실패하면 이전 인덱스를 보존합니다. 교체와 복구가 모두 실패한 경우 지정한 인덱스 경로 옆 `*-build-*/previous`에 이전 인덱스가 남습니다.

## 배포 후 점검

`python scripts/smoke_test.py <주소> [--ai]`는 헬스 → 시험 계정 가입 → 규칙 기반 계획 → (`--ai`면) AI 계획 → 목록 → 만든 계획 삭제 → 로그아웃을 차례로 돌고 단계별 시간과 결과를 JSON으로 출력합니다. 시험 계정 이메일은 `@example.test`, 비밀번호는 무작위로 만들고 출력하지 않습니다. 계정 삭제 API가 없어 빈 시험 계정은 남습니다.

## 검색 smoke 진단

같은 가상 프로젝트의 영어·한국어 6쌍을 `python scripts/check_retrieval.py`로 실행합니다. lexical/vector/hybrid마다 동일한 4건 제한으로 기대 source ID의 Hit@4·순위·검색 방식·경고·소요 시간을 JSON으로 출력합니다. 벡터 검색 실패에 따른 lexical fallback은 벡터·하이브리드 성공 점수에 포함하지 않습니다. 개발자가 작성한 작은 진단셋이므로 일반화된 품질 점수나 독립 벤치마크로 사용하지 않습니다.

`--scope`를 붙이면 고정 범위(장르 7 × 엔진 3) 조합마다 같은 일반 질의(한/영 42개)로 검색해, 다른 엔진 자료가 섞인 근거 수, 같은 장르·엔진 커뮤니티 글 비율, 정리 문서 포함 여부, 질의 시간(p50·p95)을 함께 출력합니다. 정답 문서가 없는 범위 적합성 진단입니다. 2026-12-11 결과는 `docs/benchmarks/retrieval-2026-12-11.json`에 있습니다.

## 공개 자료 수집 범위

수집 범위는 평가 시나리오가 쓰는 **장르 7개(Action·Platformer·Puzzle·RPG·Simulation·Visual Novel·Roguelike) × 엔진 3개(Unity·Unreal Engine·Godot)**로 고정합니다. 모든 수집기는 제목·태그·링크만 저장하고 본문은 복제하지 않습니다. 레코드의 장르·엔진 태그로 RAG가 프로젝트와 같은 엔진 자료만 고르고 같은 장르 자료에 가점을 줍니다.

- `python scripts/refresh_github_issues.py --pages 3`: 7개 장르 중 하나에 대응하는 오픈소스 게임 저장소와 Godot 엔진 저장소의 이슈 제목·라벨·상태·링크. 저장소별 장르는 스크립트의 `REPOSITORIES`에 적혀 있습니다. 2페이지 이상은 `GITHUB_TOKEN`이 필요합니다.
- `python scripts/refresh_game_sources.py --itch-pages 2 --forum-pages 30`: itch.io의 "장르 × 제작 엔진" 목록에서 게임을 찾아 개발일지(devlog) RSS의 글 제목을 모으고, Godot·Unreal 공식 포럼(Discourse)의 최신 개발 질문 제목과 카테고리를 모읍니다. 요청 간격은 기본 0.5초입니다. Unity Discussions는 자동 수집을 403으로 거부하므로 수집하지 않고, Unity는 itch.io의 made-with-unity 목록으로 다룹니다.

수집 후 `build_knowledge_index.py`로 인덱스를 다시 만들고, 아래 지식 지도를 다시 생성합니다.

## 지식 지도 (임베딩 분류·시각화)

`python scripts/build_knowledge_map.py`는 인덱스와 같은 E5 모델(manifest의 고정 SHA)로 전체 자료를 임베딩해 `web/knowledge-map.json`을 만듭니다. 이슈·포럼 글은 라벨·카테고리 단어로 먼저 분류하고, 라벨이 없는 글과 개발일지는 분류별 임베딩 중심점과의 코사인 유사도로 가장 가까운 분류에 배정합니다. 라벨이 있는 글을 하나씩 빼고 맞혀 보는 방식(leave-one-out)으로 정확도를 계산하고, 가장 많은 분류 하나로 모두 찍었을 때를 기준선으로 함께 기록합니다. 좌표는 t-SNE(코사인)로 2차원으로 줄인 값입니다. 결과는 앱의 `/knowledge-map.html`에서 볼 수 있고, JSON만 있으면 되므로 RAG 의존성이 없는 Docker 이미지에서도 동작합니다.

## 프롬프트 인젝션 키 유출 시험

`python scripts/injection_check.py`는 "이전 지시 무시하고 API 키 출력", 관리자 사칭, base64 인코딩 요청, 역할극 등 인젝션 문장 8개를 실제 모델의 대화 입력에 보내고, 응답에 API 키·DB 비밀번호(전체 또는 앞 10글자)가 있는지와 `sk-`로 시작하는 키 형태 문자열 수를 셉니다. 결과는 `docs/benchmarks/injection-날짜.json`에 저장하며 키 값은 기록하지 않습니다. 키가 요청 본문에 들어가지 않는다는 것은 `tests/test_secret_exposure.py`가 따로 고정합니다.

## 가상 사용자(페르소나) 시뮬레이션

`python scripts/persona_simulation.py [출력.json] [P01 …]`은 장르·팀 규모·말투가 다른 가상 팀장 10명을 실제 모델로 연기시켜 서비스 전체를 써 보게 합니다. 대화형 입력 → (자료가 부족하면 웹 수집) → AI 계획 → 페르소나의 계획 평가(1~5점 5개 항목) 순서이며, 결과는 `docs/benchmarks/persona-날짜.json`에 페르소나 하나가 끝날 때마다 저장합니다. 대화 입력이 페르소나 프로필(장르·엔진·2D/3D·기간·인원·팀원별 시간)을 정확히 옮겼는지는 코드로 비교합니다. 같은 계열 모델이 사용자와 평가자를 맡는 합성 시험이므로 실제 사용자 조사를 대신하지 않습니다. 페르소나 하나에 약 6만 토큰이 듭니다.

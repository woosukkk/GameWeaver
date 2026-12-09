# Scripts

반복 작업과 로컬 검증에 사용하는 스크립트입니다.

## 공개 지식 벡터 인덱스

`python -m pip install -r requirements-rag.txt` 후 `python scripts/build_knowledge_index.py --download-model`을 실행합니다. 공개 JSON·포스트모템 515건만 인덱싱하며 사용자 문서나 DB는 읽지 않습니다. 모델과 인덱스는 `.model-cache/`, `.rag-index/`에 저장합니다. 확정 모델 SHA와 자료 해시는 manifest에 기록합니다. 앱 런타임에서는 다운로드하지 않으며, 오프라인 재빌드는 `--revision <40자리 SHA>`를 사용합니다. 기존의 확인된 인덱스만 교체하며 실패하면 이전 인덱스를 보존합니다. 교체와 복구가 모두 실패한 경우 지정한 인덱스 경로 옆 `*-build-*/previous`에 이전 인덱스가 남습니다.

## 검색 smoke 진단

같은 가상 프로젝트의 영어·한국어 6쌍을 `python scripts/check_retrieval.py`로 실행합니다. lexical/vector/hybrid마다 동일한 4건 제한으로 기대 source ID의 Hit@4·순위·검색 방식·경고·소요 시간을 JSON으로 출력합니다. 벡터 검색 실패에 따른 lexical fallback은 벡터·하이브리드 성공 점수에 포함하지 않습니다. 개발자가 작성한 작은 진단셋이므로 일반화된 품질 점수나 독립 벤치마크로 사용하지 않습니다.

## GitHub 이슈 메타데이터 갱신

`python scripts/refresh_github_issues.py`는 OpenRA, OpenTTD, SuperTuxKart의 최근 공개 이슈에서 제목, 라벨, 상태, 링크만 수집합니다. 이슈 본문은 복제하지 않습니다. 익명 API 제한을 피하려면 선택적으로 `GITHUB_TOKEN`을 설정합니다.

## 가상 사용자(페르소나) 시뮬레이션

`python scripts/persona_simulation.py [출력.json] [P01 …]`은 장르·팀 규모·말투가 다른 가상 팀장 10명을 실제 모델로 연기시켜 서비스 전체를 써 보게 합니다. 대화형 입력 → (자료가 부족하면 웹 수집) → AI 계획 → 페르소나의 계획 평가(1~5점 5개 항목) 순서이며, 결과는 `docs/benchmarks/persona-날짜.json`에 페르소나 하나가 끝날 때마다 저장합니다. 대화 입력이 페르소나 프로필(장르·엔진·2D/3D·기간·인원·팀원별 시간)을 정확히 옮겼는지는 코드로 비교합니다. 같은 계열 모델이 사용자와 평가자를 맡는 합성 시험이므로 실제 사용자 조사를 대신하지 않습니다. 페르소나 하나에 약 6만 토큰이 듭니다.

# Design skills

## Anthropic Frontend Design

- Source: [anthropics/skills/skills/frontend-design](https://github.com/anthropics/skills/tree/main/skills/frontend-design)
- Status: 프론트엔드 디자인 작업의 기본 스킬
- Use for: 디자인 방향 설정, 타이포그래피와 색상 체계, 개성 있는 프로덕션 UI 구현

## Taste Skill

- Source: [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill)
- Status: 프론트엔드 디자인 작업의 보완 스킬
- Use for: 시각적 밀도와 움직임 조절, 일반적인 AI 디자인 패턴 억제, 결과 검토와 개선

## Recommended order

1. Anthropic Frontend Design으로 방향을 정하고 초기 화면을 구현합니다.
2. Taste Skill로 시각적 품질과 일관성을 검토하고 다듬습니다.

두 스킬의 내용을 `AGENTS.md`에 복사하지 않고, 설치된 스킬을 필요한 디자인 작업에서만 사용합니다.

## GameWeaver 현재 디자인 방향

2026-11-30 unslop 개편 이후 `web/ui.css` 한 파일이 유일한 스타일 기준이다.

- 세계: 베틀. 팀원은 날실, 업무는 씨실
- 표면(2026-12-01 사용자 선택으로 변경): 다크 사이버펑크 HUD. 배경 `#0f0f23`, 카드 `#1a1830`, 테두리 진보라 `#4c2a99`, 주색 네온 보라 `#7c3aed`(채움)·`#b69cff`(글자), 경고 장미색 `#fb7185`. 카드/배경 1.09배라 테두리(배경 대비 1.89배)로 영역을 구분한다. 네온 빛 번짐은 선택된 탭·주요 버튼·로고에만, 움직이지 않음. 숫자·로고는 Orbitron. 이전: 라이트 graphite(11-30), 그 전 다크는 영역 대비 1.04~1.12배·테두리 약해서 실패
- 시그니처: 팀원별 실 색 점(`data-thread`). 팀원 카드, 다음 작업, Task Map, 작업량, 타임라인에 같은 색을 쓴다
- 글꼴: Pretendard, 굵기 400~600, 메타는 mono, 지표 숫자·로고는 Orbitron 700(Google Fonts)
- 반복 애니메이션 없음. 계획 생성 진행 표시만 움직인다
- 구조(2026-12-01): 한 페이지를 해시 보기 5개로 나눈다 — `#design` 프로젝트 설계, `#plan` 실행 계획, `#schedule` 업무와 일정, `#progress` 진행 기록, `#evidence` 근거와 문서(`app.js`의 `showView`). 계획이 없으면 02~05는 잠기고 설계로 돌아간다. 탭 전환은 150ms 페이드인만(페이드아웃 없음), 새 계획이 나올 때만 결과 그룹 등장. 760px 이하에서 메뉴는 가로로 미는 한 줄

아래 21st.dev 레퍼런스는 결과 화면의 정보 구조에만 남아 있고 시각 스타일은 위 방향을 따른다.

## GameWeaver UI references

21st.dev의 공개 컴포넌트를 화면 구조 참고 자료로 사용한다. React 코드를 프로젝트에 복사하거나 의존성을 추가하지 않고, 현재 `web/`의 HTML/CSS로 필요한 패턴만 재구현한다.

### Project Detail View

- Source: [Kavi Katiyar / Project Detail View](https://21st.dev/@kavikatiyar/components/project-detail-view)
- Use for: 결과 화면의 프로젝트 상태, 요약 지표, 담당자·태스크·일정 정보 구조
- Applied to: `web/index.html`, `web/ui.css`

### AI Planning

- Source: [Arun Dass / AI Planning](https://21st.dev/@arunjdass/components/ai-planning)
- Use for: 계획 생성 중 분석, Harness 구성, 태스크 매칭 진행 상태
- Applied to: `web/index.html`, `web/ui.css`

21st.dev는 공개 컴포넌트를 MIT 라이선스로 안내하지만, 새 자료를 사용할 때는 해당 컴포넌트와 종속 패키지의 라이선스를 다시 확인한다. GameWeaver에는 외부 이미지, 예제 데이터, 원본 소스 코드를 포함하지 않는다.

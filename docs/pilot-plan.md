# 파일럿 검증 계획

GameWeaver가 실제 팀의 착수를 돕는지 확인하고 다음 개발 우선순위를 데이터로 정하기 위한 계획입니다. 운영 서버(Railway)로 바로 진행할 수 있습니다.

## 대상과 기간

- 2~6명 학생 또는 인디 게임 팀 2~3곳
- 4~6주 프로젝트 하나를 처음부터 끝까지
- 팀마다 계정을 만들고 계획 생성, 확정, 주 1회 진행 기록, 종료 회고를 진행

개인 생산성 순위나 메시지 내용은 수집하지 않습니다. 팀에게 아래 세 지표만 집계한다는 점을 먼저 알리고 동의를 받습니다.

## 지표

아래 목표값은 처음 세운 가설입니다. 결과를 보고 고칩니다.

| 지표 | 무엇을 뜻하나 | 가설 |
| --- | --- | --- |
| 수정 없이 확정한 비율 | 첫 계획이 그대로 쓸 만했는가 | 확정 계획의 절반 이상 |
| 확정 전 수정 요청 횟수 | 계획을 맞추는 데 드는 수고 | 프로젝트당 2회 이하 |
| 완료 업무의 실제/예상 시간 | 공수 추정이 맞는가 | 0.8~1.5 |

보조로 회고의 만족도(1~5)와 핵심 루프 달성 여부를 봅니다.

## 집계 쿼리

`005` 마이그레이션 이후 MySQL에서 그대로 실행할 수 있습니다.

```sql
-- 수정 없이 확정한 비율: 확정·완료 계획 중 부모가 없는(첫 버전) 비율
SELECT AVG(parent_plan_id IS NULL) AS confirmed_without_revision
FROM plans WHERE status IN ('confirmed', 'completed');

-- 프로젝트별 수정 요청 횟수
SELECT project_key, project_name, SUM(revision_request <> '') AS revisions, MAX(version) AS versions
FROM plans GROUP BY project_key, project_name;

-- 완료 업무의 실제/예상 시간 (장르·엔진별)
SELECT genre, engine, COUNT(*) AS tasks, ROUND(SUM(actual_hours) / SUM(estimated_hours), 2) AS actual_to_estimate
FROM task_outcomes WHERE status = 'done' AND actual_hours > 0
GROUP BY genre, engine;
```

범위 축소로 만든 새 버전도 부모가 있으므로 "수정 없이 확정"에서 빠집니다. 수정 요청과 범위 축소를 나눠 보려면 `revision_request`가 빈 버전을 범위 축소로 봅니다.

## 결과에 따른 결정

- 수정 요청이 많고 같은 방향으로 반복되면: 그 방향을 입력 항목으로 올립니다. 보류한 계획 모드(#9)가 여기에 해당합니다.
- 실제/예상 시간이 1.5를 넘으면: 장르 데이터의 기본 공수를 먼저 고치고, 완료 업무가 쌓이면 자동 보정에 맡깁니다.
- 진행 기록이 거의 남지 않으면: 기록 위치와 입력 수를 줄이는 것이 공수 보정 기능보다 먼저입니다.

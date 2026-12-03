# ERD (데이터베이스 설계)

MySQL 8 · `utf8mb4` · 마이그레이션 `migrations/001`~`006`을 적용한 최종 스키마 기준입니다. 서버를 시작하면 `gameweaver/migrations.py`가 아직 적용되지 않은 파일만 순서대로 실행하고 `schema_migrations`에 기록합니다.

## 다이어그램

실선은 외래 키(FK), 점선은 `project_key`(UUID)로 묶이는 논리 관계입니다. 프로젝트 자체는 별도 테이블이 없고, 같은 `project_key`를 가진 계획 버전들이 하나의 프로젝트입니다.

```mermaid
erDiagram
    users ||--o{ sessions : "로그인 세션"
    users ||--o{ plans : "소유 (owner_user_id)"
    users ||--o{ project_members : "참여"
    users ||--o{ project_invitations : "초대함 (invited_by)"
    users ||--o{ knowledge_documents : "작성 (created_by)"
    plans ||--o{ plans : "수정 버전 (parent_plan_id)"
    plans ||--o{ task_outcomes : "업무별 진행 기록"
    plans ||--o| project_retrospectives : "완료 회고"
    plans }o..o{ project_members : "project_key"
    plans }o..o{ project_invitations : "project_key"
    plans }o..o{ knowledge_documents : "project_key"

    users {
        BIGINT id PK
        VARCHAR email UK
        VARCHAR password_hash "PBKDF2-SHA256"
        TIMESTAMP created_at
    }
    sessions {
        CHAR token_hash PK "SHA-256, 원문 토큰은 저장 안 함"
        BIGINT user_id FK
        TIMESTAMP expires_at
        TIMESTAMP created_at
    }
    plans {
        BIGINT id PK
        BIGINT owner_user_id FK
        CHAR project_key "UUID, (project_key, version) UK"
        VARCHAR project_name
        INT version
        BIGINT parent_plan_id FK
        VARCHAR status "draft / confirmed / completed"
        JSON input_json "프로젝트·팀 입력"
        JSON result_json "업무·배정·일정·검증·근거"
        VARCHAR revision_request
        TIMESTAMP created_at
    }
    project_members {
        CHAR project_key PK
        BIGINT user_id PK, FK
        VARCHAR role "owner / editor / viewer"
        TIMESTAMP created_at
    }
    project_invitations {
        CHAR token_hash PK
        CHAR project_key
        VARCHAR email
        VARCHAR role
        BIGINT invited_by FK
        TIMESTAMP expires_at
        TIMESTAMP created_at
    }
    task_outcomes {
        BIGINT id PK
        BIGINT plan_id FK "(plan_id, task_id) UK"
        VARCHAR task_id
        VARCHAR task_name
        VARCHAR genre
        VARCHAR engine
        DECIMAL estimated_hours
        DECIMAL actual_hours
        ENUM status "todo / in_progress / done / blocked"
        BOOLEAN completed
        DECIMAL rework_hours
        JSON blockers
        INT playtest_issues
        TIMESTAMP created_at
        TIMESTAMP updated_at
    }
    project_retrospectives {
        BIGINT id PK
        BIGINT plan_id FK, UK
        CHAR project_key
        VARCHAR project_name
        VARCHAR genre
        VARCHAR engine
        TINYINT satisfaction "1~5"
        BOOLEAN core_loop_achieved
        TEXT summary "FULLTEXT"
        TEXT went_well
        TEXT problems
        TEXT recommendations
        TIMESTAMP created_at
        TIMESTAMP updated_at
    }
    knowledge_documents {
        BIGINT id PK
        CHAR project_key
        ENUM document_type "gdd / playtest / research"
        VARCHAR title "FULLTEXT"
        VARCHAR source_url
        MEDIUMTEXT content "FULLTEXT"
        BIGINT created_by FK
        TIMESTAMP created_at
    }
```

## 테이블 설명

| 테이블 | 역할 | 주요 제약 |
| --- | --- | --- |
| `users` | 회원. 비밀번호는 PBKDF2-SHA256 해시만 저장 | `email` 고유 |
| `sessions` | 로그인 세션. 쿠키 토큰의 SHA-256만 저장 | 회원 삭제 시 함께 삭제(CASCADE) |
| `plans` | 계획의 한 버전. 입력과 결과를 JSON으로 통째로 보존 | `(project_key, version)` 고유, 수정 버전은 `parent_plan_id`로 이전 버전을 가리킴 |
| `project_members` | 프로젝트별 권한(소유자·편집자·보기 전용) | `(project_key, user_id)` 기본 키 |
| `project_invitations` | 팀 초대 링크. 토큰 해시와 만료 시각 | 초대한 회원 삭제 시 함께 삭제 |
| `task_outcomes` | 업무별 진행 상태와 실제 시간. 실측 공수 보정의 원자료 | `(plan_id, task_id)` 고유, `(genre, engine, task_name)` 인덱스로 보정 계수 집계 |
| `project_retrospectives` | 완료 회고. 다음 계획의 유사 사례로 재사용 | 계획당 1건, FULLTEXT 검색 |
| `knowledge_documents` | 사용자 문서(GDD·플레이테스트)와 AI 웹 수집 자료 | `title, content` FULLTEXT 검색, 다음 계획의 근거로 사용 |
| `schema_migrations` | 적용한 마이그레이션 파일 이름 | 그림에서는 생략 |

## 설계 판단

- **계획을 JSON으로 저장한 이유**: 업무·배정·일정·검증·근거는 항상 한 번에 만들어지고 한 번에 읽힙니다. 버전마다 통째로 남겨야 수정 전후를 비교할 수 있어서, 정규화한 업무 테이블 대신 버전 단위 JSON을 택했습니다. 집계가 필요한 진행 기록과 회고만 별도 테이블로 뺐습니다.
- **프로젝트 테이블이 없는 이유**: 프로젝트는 "같은 `project_key`를 가진 계획 버전 묶음"입니다. 권한·초대·문서는 `project_key`로 연결되고, 최신 버전은 `MAX(version)`으로 찾습니다.
- **동시 저장**: 같은 프로젝트에 두 사람이 동시에 새 버전을 저장하면 MySQL `GET_LOCK`과 `(project_key, version)` 고유 제약으로 버전 번호 충돌을 막고, 데드락(1213)은 최대 3회 재시도합니다.
- **권한 검사 위치**: 편집 가능 여부(`owner`·`editor`)는 SQL 조건에서 함께 확인해, 보기 전용 멤버는 화면을 우회해도 저장할 수 없습니다.

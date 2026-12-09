# meeting-minutes 변경 이력

## 2026-12-05 — 초안 수정 루프 1차 (`feat/mm-edit-loop`)

배경: 10/28~12/3 회의 15건에서 AI 첫 초안 vs 승인본 유사도 중앙값 0.73. 거의 전 회의를 손수정 후 공유. 반복 수정 상위 → 제목 정량화, 맥락·이어받을 안건 누락, `[확인 필요]` 미해소, 화자 라벨, 길이 기준 진동.

### 추가
- `mm_run.py draft` — 첫 초안(v0)을 문서별 보존 (`.mm/drafts/<stem>.md`, 읽기 전용). 처음부터 다시 쓸 때만 `--reset`.
- `approve` 시 초안→승인본 수정량 자동 기록 → `.mm/edit_log.jsonl`(유사도·추가/삭제 줄·바뀐 제목) + `runs/<id>/edit.diff`. 기록 실패는 `edit.error`로 보고, 승인·lease는 유지.
- `mm_lint.py` — 초안 제시 전 결정론 점검, error 있으면 exit 1.
  - error: 화자 라벨(`(조직):`·`ㄴ 조직:`·`이름 직함:`), 한 안건 3줄+ 발언 로그, carry 후보가 있는데 "미해소 안건 없음", 분수와 안 맞는 비율, `**후속**`, AI 냄새 표현, 날짜와 안 맞는 요일(`weekday` — 회의 날짜 기준 연도로 계산, frontmatter description 포함, `[확인 필요 …]` 안 인용은 제외. 볼트 회의록 ~50곳이 2025년 달력 요일이었다)
  - warn: 행두 `조직:` 1줄, 시각 `HH시` / info: `[확인 필요]` → 질문 묶음
  - 조직명 = `profiles/<p>/lint.yaml` (boot 예산 밖)

### 변경
- lookback = 직전 `## 이전 회의 연계` + `carry 후보`(직전 회의 미완 Action, 담당 표기). `categories.<cat>.lookback_also`로 추가 출처 지정 — 데일리 ← 직전 정기. 출처별 상한, 줄 단위 절단.
- SKILL.md §1 — Write 후 lint → error 수정 → `draft`로 v0 보존 → `[확인 필요]`는 질문 묶음으로 제시.

### 수정
- dry-run이 `{{slack_bot_dm_id}}`를 미해결로 보고 → DRY-RUN FAIL. 매핑 추가로 PASS.

### 검증
- pytest 384 통과, `verify.sh` PASS, `dry_run.py` PASS, boot 29,697B (상한 30,000).
- 실데이터: 12/3 데일리 이어받을 안건 6건 중 5건 carry 후보로 자동 포착 (기존 0). 화자 라벨 금지 이후 회의 4건 → 초안 error 111건, 승인본 2건 (1건은 승인본의 실제 비율 오기).

### 비공개 프로필 (gitignore, 설치본별 반영)
- conventions 2026-12-04 공통 MUST: 결과만 · 뼈대 먼저 · 일정 순 · carry 판정 · `[확인 필요]` 최소화 · 사실 확인. 시각 `HH:MM`, 제목 `(결정)` 태그 금지, 영문 기술용어 원표기, axis 라벨 규칙 정정.
- `lint.yaml` 조직명, `config.yaml` daily `lookback_also: [regular]` + 이력 주석 정리.

### 다음 루프 후보
- edit_log 누적분으로 규칙 효과 측정 (목표 유사도 중앙값 0.85+).
- 과거 15건 (입력, 승인본) 골드셋으로 초안 재생성 평가.
- 자료(PPT/PDF) 판독 `pptx-distill` 연동, ship 후 후속 산출물(메일·슬랙·To-Do) 제안.

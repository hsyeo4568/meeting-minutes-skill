# 변경 이력

- 날짜 = 이 저장소 반영일 기준
- 버전은 배포 단위 표기이며 패키지 버전 아님 → 설치는 최신 상태 복사로 충분

---

## [2.1.0] — 2026-12-09

**요약**
1. 준비·발행을 스크립트가 순서대로 처리 → `mm_prep.py`가 분류·직전 회의·작성 지시·저장 경로를 한 번에 산출, `mm_run.py ship`이 승인 스냅샷 기준 Canvas → 볼트 → Gmail 발행
2. 초안 제시 전 `mm_lint.py` 점검 + 첫 초안(v0) 보존 → 승인 때 초안 대비 수정량 자동 기록
3. 초안 작성 = 작성 서브에이전트(`hemingway`) 우선. 없으면 세션 에이전트가 같은 파일 하나를 쓰고, 대체 사실을 먼저 알림 (v2.0.1 방식 변경)
4. 공개 사본 누출 게이트 복구 (8/24 이후 차단) → 테스트 고유명사 가상 이름 교체, 비공개 프로필 전용 테스트는 공개본에서 건너뜀

### 추가
- `scripts/mm_prep.py` — 분류, 직전 회의 발췌, 작성 지시(`hemingway_task`), 작업 MD·볼트 경로를 JSON 하나로 출력. 카테고리별 필수 필드·밀도 포함
- `scripts/mm_ship.py` (`mm_run.py ship`) — 승인 스냅샷만으로 Canvas → 볼트 → Gmail 발행. 산출물마다 gate → record → verify
- `scripts/publish_gmail_draft.py` — Gmail API로 초안만 생성 (발송 안 함). 파일·.eml만 남은 상태는 완료 아님. 토큰 없을 때만 파일 fallback
- `scripts/mm_lint.py` — 초안 결정론 점검, error 있으면 exit 1
  - error: 화자 라벨(`(조직):` 등), 한 안건 3줄 이상 발언 로그, 분수와 안 맞는 비율, 날짜와 안 맞는 요일, AI 냄새 표현
  - warn: 행두 `조직:` 1줄, 시각 `HH시` / info: `[확인 필요]` → 질문 묶음
  - 조직명 → `profiles/<p>/lint.yaml`
- `scripts/mm_edit_log.py` — `mm_run.py draft`로 v0 보존, `approve` 때 초안→승인본 유사도·추가/삭제 줄을 `.mm/edit_log.jsonl`에 기록
- `scripts/mm_frontmatter.py` — 볼트 정본 frontmatter를 YAML로 작성·검증 (빈 `description`이 다음 키로 밀리는 문제 차단)
- `scripts/mm_topics.py` — `paths.topics_moc` 설정 시 주제 노트 동기화를 ship 게이트로 강제. 회의록이 건드린 주제가 회의록을 인용하지 않으면 exit 7, `noise:` 사유로만 면제
- `references/engine/category-labels.yaml`, `profiles/example-acme/lint.yaml`

### 변경
- **초안** — 전 카테고리 작성 서브에이전트 우선, 부모는 직전 회의 발췌·경로만 전달. 시계열 → `conventions-draft.md`만, 축 → `conventions.md`. 서브에이전트 없으면 `본문 작성: parent fallback` 먼저 출력 후 세션 에이전트가 1회 작성
- **직전 회의 연계** — 직전 `## 이전 회의 연계` + 직전 회의 미완 Action(carry 후보, 담당 표기). `categories.<cat>.lookback_also`로 출처 추가 (예: 데일리 ← 직전 정기)
- **핵심 논의** — 번호 붙인 한 줄 색인
- **녹취 우선** — 자료와 녹취가 다르면 녹취만 기록, 자료/녹취 비교쌍 금지 (PROMPT-ONLY 포함)
- **공유 메일 분리** — `gmail: false` + profile에 해당 카테고리 메일 절이 있으면 → ship 뒤 스냅샷 기준으로 공유 메일 따로 작성, 사용자 확인 후 Gmail 초안 1회

### 수정
- Slack이 거부하거나 깨뜨리는 Canvas 마크다운 정규화, `---` 구분선을 본문 누락으로 판정하던 문제
- read-back이 소수로 시작하는 줄의 `48.`을 지우던 문제
- dry-run이 `{{slack_bot_dm_id}}`를 미해결로 보고 FAIL하던 문제
- Gmail 생성 오류 → `api_error` 반환. 파일 fallback은 토큰 없을 때만
- 볼트 컴파일이 주제 노트 `last_updated`를 올리면 주제 동기화 게이트가 그냥 통과하던 문제 → 날짜 대신 회의록 인용 여부로 판정

### 삭제
- `scripts/mm_schema.py`, `scripts/transcript_handoff.py`, `scripts/verify_degradation.py`와 각 테스트 → 엔진에서 더 이상 사용 안 함
- `tests/test_engine_contract.py`, `tests/test_mm_ontology_runner.py` → 원본 저장소에서 정리된 테스트
- `profiles/example-acme/conventions-draft.md` → 예시 profile은 `conventions.md` 하나

### 설치 · 업데이트
- 재설치 금지. 엔진만 교체:

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```


STT 변경 없음 (테스트 예시 용어만 교체).

---

## [2.0.2] — 2026-09-07

**요약**
1. Slack Canvas 발행 시 목록 안 중첩 >> / BlockQuote를 상위 bullet으로 내림 — canvases.create 실패 감소
2. 공개 엔진에 scripts/publish_canvas.py 추가 (파일에서 본문 읽어 올림)

### 변경
- **Canvas publish** — prepare_markdown이 목록 내부 BlockQuote를 top-level bullet로 demote

### 설치 · 업데이트
- 재설치 금지. 엔진만 교체:

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```

---

## [2.0.1] — 2026-08-28

**요약**
1. 공개 엔진은 전용 작성 서브에이전트를 전제하지 않음. 세션 에이전트가 profile 표기 규칙 + writing-principles로 파일 하나 작성
2. 시계열은 `conventions-draft.md`가 있으면 그것만, 없으면 `conventions.md`

### 변경
- **초안 계약(공개)** — `SKILL.md` §1이 named writer Task를 호출하지 않음. 초안 후 재작성·형제 재작성 파일 없음
- README·릴리즈 노트에서 프라이빗 로스터 작성기 언급 제거. 팀원 Claude Code만으로 같은 경로

### 설치 · 업데이트
- 재설치 금지. 엔진만 교체:

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```

STT는 `update_install.py`가 건드리지 않음. 같은 clone에서 `skills/stt-transcript-fix` 폴더를 덮어쓸 것.

---

**요약**
1. 작업 폴더 첫 회의록 = 파일 하나. 세션 에이전트가 profile 표기 규칙 + writing-principles로 1회 작성. 초안 후 재작성 단계 없음. 형제 재작성 파일 없음
2. 시계열 `body_mode` → `conventions-draft.md` 있으면 그것만, 없으면 `conventions.md`. 둘 다 읽지 않음
3. STT 신규 파일은 녹취·glossary 전문을 열지 않음. 후보는 `sections` 출력만 사용

### 추가
- 시계열순 논의 내용 초안 작성용 `conventions-draft.md` (축·워크샵·발행 장 제외). 있으면 그것만 읽음, 없으면 `conventions.md`. 둘 다 읽지 않음
- STT `stamp=1`: `fixstamp.py sections <glossary> <target>` stdout이 후보. 녹취 Grep·glossary 파일 Read 금지
- 테스트: 초안이 파일 하나인지, stamp=1 Read/Grep 초대가 남으면 fail

### 변경
- **초안 계약** — 전 카테고리 첫 작업 MD = 파일 하나. 세션 에이전트가 profile 표기 규칙 + writing-principles로 1회 작성. 초안 후 재작성 단계 없음. 형제 재작성 파일 없음
- **시계열순 vs 축** — chronological → `conventions-draft.md` 있으면 그것만, 없으면 `conventions.md`. 둘 다 읽지 않음. axis(워크샵·외부·내부) → `conventions.md` 전문
- **STT 신규** — 녹취·glossary Read 금지, scan JSON/`-v` 세션 붙여넣기 금지. `scan` → `$manifest` → `--json` dry-run → `fix_template` → stamp

### 개선
- glossary `sections`가 권장 표기가 원문에 맞게 나온 것만으로 행을 남기던 문제
- 짧은 문맥 토큰 부분문자열로 문맥 행이 남던 문제
- `scan auto=0`이 Tier-C 위치 미리보기를 덤프하던 문제

### 설치 · 업데이트
- 재설치 금지. 엔진만 교체:

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```

STT는 `update_install.py`가 건드리지 않음. 같은 clone에서 `skills/stt-transcript-fix` 폴더를 덮어쓸 것.

---

## [1.1.2] — 2026-08-27

**요약** — 공유 전에 목적지를 확인하고, 캔버스는 한 번만 만든 뒤 사용자가 열 수 있을 때 URL을 내고, 그다음 볼트에 저장한다

### 추가

- 공유 전 목적지 확인 (`share-check`). 목적지가 비어 있으면 Exit 8로 막음
- `tests/test_share_guard.py` — 목적지 가드 회귀

### 변경

- **공유 순서** — 목적지 확인 → Path로 캔버스 1회 생성 → 열림 확인 후 URL → 그다음 볼트
- 승인 후 캔버스를 다시 만들지 않음

### 고침

- 목적지 없는 공유를 성공으로 치던 경로를 Exit 8로 차단

### 설치 · 업데이트

- 재설치 금지. 엔진만 교체:

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```

---

## [1.1.1] — 2026-08-27

**요약** — ① 부트 라우터가 vault·ontology/phase 7을 항상 읽지 않음, ② canvas/gmail/vault 공유는 승인 스냅샷만 (녹취 재읽기 없음), ③ register-gate 예시에서 머신 경로 제거

### 추가

- `tests/test_skill_router.py` — 부트 라우터가 writing-principles / pipeline / vault / glossary / ontology를 항상 로드하지 않는지 고정
- `tests/test_share_remap.py` — 공유 본문이 승인 스냅샷에서만 오는지 고정

### 변경

- **부트 라우터** — SKILL.md가 설정·카테고리만 읽고 멈춤. vault·glossary·ontology·phase 7은 해당 단계가 아니면 로드하지 않음. phase 7 default OFF
- **스냅샷 공유 (phase 5)** — canvas/gmail/vault는 승인 스냅샷 remap. 녹취·glossary·writing-principles를 다시 읽지 않음. `share-check` Exit 8 유지

### 고침

- register-gate 예시가 머신 절대 경로를 담고 있어 공개 배포 leak scan에 걸리던 문제. 지금은 `python prose_lint.py "<path>" --register "<id>" --json`

### 설치 · 업데이트

- 재설치 금지. 엔진만 교체:

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```

---

## [1.1.0] — 2026-08-06

**요약** — ① 긴 회의를 논점별로 묶는 본문 모드, ② 첨부자료 선(先)이해 단계, ③ 공유 결과를 확인으로 남기는 게시 절차

### 추가

**1. 본문 구성 방식 `body_mode`**

- 회의 종류별로 `config.categories.<종류>.body_mode`에 지정
- `chronological` (기본) — 안건 발생 순 나열
  - 데일리처럼 짧고 잦은 운영 회의에 적합 ("오늘 뭐가 있었나"가 곧 구조)
  - 이런 회의에 논점축 강제 불필요
- `axis` — 녹취 순서는 입력으로만 사용, 본문은 논점별 재편
  - 논점 1개 = `## N.` 1개, 하위는 `1) 2) 3)`으로 배경·전제 → 주체별 입장 → 쟁점 → 결론
  - 논점마다 결정 / 미합의 / 보류 중 하나로 착지, 어디에도 안 붙는 내용은 맨 뒤 `## N. 기타`에 1줄씩
  - 대상: 외부 회의·워크샵 등 같은 쟁점이 반복 등장하는 회의 → 발생 순 나열 시 쟁점이 묻히는 문제 해소
- 규칙 전문: `references/engine/writing-principles.md` §11
- 오타값(`axes` 등)은 `python scripts/dry_run.py`가 FAIL 처리 (이전에는 무시됨)

**2. 자료 이해 단계 (phase 1.5)**

- `/meeting-minutes <폴더>`로 폴더 전달 시 녹취 외 폴더 내 파일 전체를 목록화
- 확장자별 핸들러로 덱·시트·리포트 요약 → **초안 작성 전** 반영
- 핸들러는 `config.materials.handlers`에 선언, 미설치 항목은 건너뛰고 다음 핸들러가 수신, 최종적으로 기본 핸들러 `scripts/materials_digest.py`가 처리
- 덱이 폴더에 있는데 파일명만 보고 안건 작성하는 것은 실패한 run으로 간주

**3. 게시 절차 강제 (publish gate)**

- `scripts/mm_run.py` — `approve → gate → record → verify → close`
- 승인 시점 MD를 스냅샷으로 고정 → 공유 본문은 `gate`가 반환한 `snapshot_path`에서만 생성
- 종료 코드별 차단 사유
  - `3` = 승인 후 MD 변경 (재승인 필요)
  - `4` = 게시본과 재확인본 불일치
  - `5` = 다른 세션이 lease 보유
  - `7` = 미검증 산출물을 남긴 채 종료 시도
- 전문: `references/engine/RUNTIME-PROTOCOL.md`
- Python·PyYAML 미설치 환경은 이 절차 생략하고 진행 (실패 아님)

### 변경

- **게시 후 재확인(read-back) 방식을 채널별로 분리**
  - 기존 전체 바이트 비교는 Slack Canvas가 `-` 불릿을 `*`로 치환하고 날짜를 임베드로 감싸는 순간 매번 불일치 처리됨
  - Canvas → 장식 제거 후 줄 단위 누락만 확인 / Gmail 평문 → 78열 하드랩은 손실로 미집계
  - 실제 누락 줄은 종전대로 검출
- 엔진 문서(`references/engine/*`) 영어로 정리 — 산출물 언어와 무관, 모델이 읽는 계약 문서만 해당

### 고침

- 본문 대조 시 `1)`을 목록 번호로 인식 → `axis` 모드 하위 항목이 본문 텍스트로 오인되던 문제 해소
- 승인 후 작업 MD 파일명 변경 시 해당 run이 조용히 고아가 되던 현상 표면화
- 회의 종류 판별 기준·마커 처리 설명 보강
- phase 6.5(주제 동기화)는 해당 줄의 실제 반영 위치를 재확인하도록 요구

### 설치 · 업데이트

- **`INSTALL.md` 추가** — 저장소 주소만 전달하면 Claude가 그대로 따라가는 설치 런북
  - 사람이 직접 설치할 경우 `skills/meeting-minutes/SETUP.md`가 정본
- **`scripts/update_install.py` 추가** — 1.0.0 기설치자용, 재설치 아닌 엔진 교체
  - `config.yaml` · 사용자 profile · `verify-denylist.local` · `.mm/` 미접근 (읽기·삭제 모두 없음)
  - `--apply` 전 스킬 폴더 통째 백업
  - `--apply` 없이 실행 시 변경 계획만 출력, 파일 미기록
  - 완료 후 신규 설정 키 안내 (`body_mode`, `materials`, `runtime.*` — 미설정이어도 동작)

  ```bash
  python skills/meeting-minutes/scripts/update_install.py --target ~/.claude/skills/meeting-minutes --apply
  ```

---

## [1.0.0] — 2026-07-27

최초 공개 (사내 세미나 공유용)

- `skills/meeting-minutes` — 회의 종류별 산출물(팀챗 MD / Canvas / 메일), 이전 회의 연계, 조직별 Action Items, config + profile 구동
- `skills/stt-transcript-fix` — STT 녹취 오타·문맥 교정, `(*...)` 코멘트 자동 마킹
- 설치 없이 사용하는 `PROMPT-ONLY.md`, `profiles/_template` · `profiles/example-acme` 동봉

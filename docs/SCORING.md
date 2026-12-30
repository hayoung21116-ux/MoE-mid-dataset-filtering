# 채점 방식 — Rule v2 · Judge v2 (지금 코드 기준)

이 문서는 **지금 코드가 실제로 매기는 방식**을 적는다. 숫자는 모두 `scripts/eval_config.json` 에 있고 하영님이 정한다 (`CLAUDE.md`).
숫자를 바꾸면 이 문서의 표도 같이 고친다. 왜 그렇게 정했는지는 `DECISIONS.md`. 실행법은 `RUN.md`.

## 0. 큰 그림

- 같은 **단위**를 두 번, 서로 모르게 채점한다.
  - **Rule (Stage 2)** — 코드로 객관적으로 확인되는 구조 결함만 본다 (형식 · 대상 연결 · 반복 · 손상).
  - **Judge (Stage 3)** — LLM 이 의미를 본다 (행동이 목표에 맞나 · 설명이 맞나 · 학습 가치).
- 둘을 합친 최종 등급은 만들지 않는다. Rule 등급 × Judge 등급 교차표 (`judge_check.md`) 로 어긋난 것을 사람이 본다.
- 등급: **A ≥ 90 · B ≥ 70 · C < 70 · drop** (`grade_bounds`). 판단할 근거가 없으면 등급 대신 **hold** (점수 없음).
- 어느 쪽도 데이터를 지우지 않는다. 채택 · sampling weight 는 따로 정한다.

### 단위 (Stage 1 뒤 `dataset_types.csv` 로 정함)

| 종류 | 무엇 | 단위 | Rule 검사 | Judge 프롬프트 |
|---|---|---|---|---|
| T | trajectory (목표 · 화면 · 행동) | step, 그리고 episode | 1절 | T (2절) |
| E | 환경 원문 (페이지 · 트리 · 화면 주석 · QA · 변환 쌍) | record | 1-4 | E (2절) |
| S | 보존 · 평가 유예 | — | 안 함 (deferred_S) | 안 함 |
| X | 제외 | — | 안 함 | 안 함 |

T 의 target_type: `action` (다음 행동) · `evaluation` (후보 행동에 매긴 점수 · 판정) · `next_state` (행동 뒤 화면 예측).
E 의 역할 (`e_role`): `raw` 원문 · `pair` 변환 (입력 → 출력) · `annotation` 원자료 + 주석 · `qa` 화면 + 질문 + 답.

---

## 1. Rule v2 (`scripts/rules_v2.py`)

### 1-1. 검사 하나의 결과 (check)

| status | 뜻 |
|---|---|
| pass | 통과 |
| fail | 결함 확인. severity 가 감점을 정한다 |
| not_applicable | 이 단위에 해당 없음 (대상 없는 행동 등). 또는 Judge 에 위임 (`delegated=judge`) |
| missing_evidence | 필수 근거가 없음 (관찰 없음 · 잘림 등) → 단위 hold |
| parser_error | 형식을 못 읽음 (미지원 형식) → 단위 hold. **감점 아님** |

### 1-2. 점수와 등급

- 시작 100 (`rule.start`). fail 마다 severity 감점 (`rule.severity_points`):

| severity | 감점 |
|---|---:|
| warning | 0 (기록만) |
| minor | 5 |
| moderate | 15 |
| major | 35 |

- 같은 근본 결함 (`issue_id`) 이 여러 검사에 걸리면 **가장 큰 감점 한 번만**. 0 아래로 내려가지 않는다.
- **hold**: 필수 검사 중 missing_evidence · parser_error 가 하나라도 있거나, 적용 가능한 필수 검사가 0개 (근거 없이 A 를 주지 않음). `hold_reasons` 에 이유.
- **drop**: severity `critical` 인 fail 이 있을 때만 (원본 · 역할을 확인했고 단위 전체가 복구 불가능할 때). **지금 critical 을 내는 검사는 없다** → Rule drop 은 나오지 않는다.
- 나머지: 점수로 A / B / C.

### 1-3. T 검사 (step)

예전 ID (B = browser, G = GUI) 를 유지한다. GUI 데이터셋은 같은 검사가 G 이름으로 기록된다 (B1 → G1 등).

| ID | 검사 | 결과 |
|---|---|---|
| B9 / G12 목표 | 목표 글이 있나 | 없음 → missing_evidence (hold) |
| | placeholder (`{x}` · `TODO` · `N/A` · `???` …) | major |
| | 같은 단어 10번 이상 반복 (`spam_repeat`) | major |
| B7 / G5 관찰 | 화면 · 트리 · 글 · 이미지 참조가 있나 | 없음 · placeholder 뿐 → missing_evidence (hold) |
| B1 / G1 행동 형식 | 행동 글이 있나 | 없음 → missing_evidence (hold) |
| | 형식별 parser 로 읽히나 (JSON · 함수 · bracket · Mind2Web · 좌표 · 자연어 · tool call · 객관식 `Selection: A`) | 못 읽음 → parser_error (hold, 감점 없음) |
| | 선언된 실행 계약 (`action_contract`) 과 다름 | minor |
| | click · type · select · hover · long_press 인데 대상 없음 | moderate |
| | type 인데 입력값 없음 / goto 인데 URL 없음 | moderate |
| | 객관식 보기가 관찰의 보기 목록에 없음 | moderate |
| B2 / G2 대상 연결 | (대상이 필요한 행동만) 행동의 id 가 관찰의 id 목록에 있나 | 있음 → pass |
| | 관찰에 같은 id 체계가 없음 | not_applicable → Judge 에 위임 |
| | id 없음 + 관찰이 잘림 | missing_evidence (hold) |
| | id 없음 + 관찰이 전체 화면으로 확인됨 (`obs_complete`) | major |
| | id 없음 + 완전성 미확인 | moderate |
| | id 대신 글로 가리킴: 글이 관찰에 있음 / 없음 | pass / Judge 위임 |
| B2-b / G3 역할 | type 의 대상이 입력란이 아님 (div · span · generic 등은 허용) | minor |
| G4 좌표 | 좌표 체계 불명 | missing_evidence (hold) |
| | bbox 가 뒤집힘 · 정규화 좌표 범위 밖 · 화면 밖 | moderate |
| | 화면 크기 미상 | not_applicable (Judge) |
| N2 문자 손상 | 목표 · 관찰의 mojibake · 대체 문자 (10자당 표식 비율 ≥ 0.05 moderate, ≥ 0.3 major `mojibake`), 제어 문자 30% 초과 major | moderate / major |
| B6 / G11 오류 화면 | 관찰에 오류 · 팝업 표시 | warning (기록만). 다음 행동이 바뀌면 복구 후보로 기록 |
| B3 / G8 출처 라벨 | 성공 · 실패 · reward | metadata 로만. **점수 없음** |
| B11 템플릿 token | 목표에 특수 token 누출 | warning |

target_type 별 추가:
- **evaluation (V1)**: 후보 행동 · 평가값 · 척도가 있나 (없으면 hold, 척도를 지어내지 않음). 값이 척도 밖이면 major. 후보 행동이 틀린 것은 결함이 아니다.
- **next_state (V2)**: 행동 · 예측된 다음 상태가 있나 (없으면 hold). 의미 대응은 Judge.
- 그 밖의 target_type: 행동 검사 안 함.

### 1-4. E 검사 (record)

| ID | 검사 | 결과 |
|---|---|---|
| N1 필수 근거 | raw: 원문 · pair: 입력 + 출력 · annotation: 원자료 (또는 이미지) + 주석 · qa: 화면 (또는 이미지) + 질문 + 답 | 빠지면 missing_evidence (hold). 열 역할을 모르면 `e_fields.json` 필요 |
| N2 문자 손상 | 위 필드마다 1-3 의 N2 와 같음 | moderate / major |
| N10 숫자 보존 | pair 이고 adapter 에 `preserve_check` 가 있을 때만: 출력에 원문에 없는 숫자 | minor |

### 1-5. Episode (T, `rule_episodes.jsonl`)

step 등급과 별도로 episode 하나에 한 줄.
- **B4 / G9 무진행 반복**: 같은 행동 (동사 · 대상 · 인자) + 같은 화면이 3번 이상 연속 (`repeat_min_run`) → 3번째부터 그 step 에 감점 (scroll 은 minor, 나머지 moderate, wait 은 제외). 2번 연속은 재시도로 warning.
- **B5 / G10 연결**: 종료 (stop) 뒤 행동 → moderate. history 의 마지막 행동이 직전 step 과 다른 비율이 절반 넘음 → minor. 같은 step 번호 중복 → warning.
- episode 점수 = step 점수 평균 (drop step 은 0) − 연결 결함 감점 (`episode_link_points`, issue 마다 최대 한 번).
- step 중 하나라도 hold → episode hold. 표본이라 episode 전체가 없으면 `excerpt` (step 만 확정).

### 1-6. 품질과 분리된 것 (eligibility)

점수에 넣지 않고 `eligibility` 필드에만 적는다. 자동 학습 승인 (`approved`) 은 항상 false.
- 완전 중복 → `selection: duplicate` (첫 것은 canonical). 숫자만 다른 묶음 → `near_duplicate_candidate` (검토용).
- 개인정보 후보 (이메일 · 비밀번호 · 카드번호) → `pii_candidate:*`.
- 평가 오염 → `contamination: not_checked` (B10 보류).

---

## 2. Judge v2 (`scripts/judge_v2.py`)

### 2-1. 요청

- 대상 = Rule 의 `units.jsonl` 전부 (Rule 등급으로 거르지 않음). `judge.exclude_datasets` 의 데이터셋은 뺀다.
- **T**: episode 하나를 한 요청에. 12 step 을 넘으면 12 step 창으로 나누고 2 step 겹친다 (`judge.window`). 겹친 step 은 한 번만 채점.
- **E**: record 하나를 한 요청에.
- LLM 에게 Rule 점수 · 데이터셋 이름 · 출처 성공 여부 · 예전 답을 **보여 주지 않는다**.
- 관찰이 6,000자 (`budget.obs_chars`) 를 넘으면 자른다. 행동의 대상 id (`[id]` · `id="x"` · `backend_node_id` · `ref=` · JSON `"id": N`) 를 찾아 **그 주변 창**과 앞부분을 남긴다. 대상 근처가 잘려 q1 이 판단 불가면 hold (`대상 근처가 잘림`).
- `max_tokens` = 600 + 260 × 단위 수, 최대 12,000 (`judge.max_tokens`). 실행 인자 `--max-tokens` 가 더 작으면 그 값.
- 요청 uid = 입력 · 프롬프트 · 설정의 hash. 같은 uid 는 다시 보내지 않는다 (재과금 없음).

### 2-2. 문항

모든 문항은 `[점수, status, 짧은 관찰, 근거 id 목록]`. 점수는 정수 0–5 또는 null.
- 5 명확하고 충실 · 4 작은 흠 · 3 확인 가능한 부분 성공 또는 중요한 누락 · 2 큰 결함이지만 일부 유효 · 1 대부분 틀림 · 0 명백한 모순 · 무용.
- **3 은 "모르겠다" 가 아니다.** 판단할 근거가 없으면 null + `insufficient_evidence`, 해당 없으면 null + `not_applicable`.

**T (step 마다)**

| 문항 | 질문 | 언제 |
|---|---|---|
| q1 핵심 정합성 | action: 목표와 그때 화면에서 이 행동이 맞나 (유효한 대안 인정). evaluation: 후보에 매긴 점수 · 판정이 맞나. next_state: 예측한 다음 화면이 맞나 | 항상 |
| q2 사실 근거 | 설명의 사실 주장이 화면 · 도구 응답 · 이력과 맞나 | 설명 (추론) 이 있을 때 |
| q5 설명의 논리 | 이유가 목표와 행동을 타당하게 잇나 (길이는 장점 아님) | 설명이 있을 때 |
| q4 학습 가치 | 정확성과 별개로 이 예시가 담은 기술 · 정보량 | 항상. **점수에 안 씀** |

과제마다 한 번: **q3 목표 명확성**. episode 를 한 요청에 다 담았을 때 (창으로 안 나눴을 때) 만: `outcome` (success · partial · fail · unknown) · `first_wrong_uid` · `recovery_pairs` · **goal_progress** · **coherence** (둘 다 0–5).
step 마다 `issues` (wrong_target · wrong_value · unsupported_claim · loop · bad_transition · label_conflict · missing_context · broken_pair) · `recovered_at` · `usable_signal`.

**E (record 마다)**

| 문항 | 질문 | 언제 |
|---|---|---|
| p1 환경 정보 | 페이지 · 트리 · 화면에서 의미 있는 환경 정보를 읽을 수 있나 | 항상 |
| p2 구조 완전성 | 목적에 필요한 구조 · 문맥 · 관계가 보존되나 (의도적 발췌 허용) | 항상 |
| p3 대응 충실도 | 변환 · 주석 · 답이 원문 · 화면에 근거하나 (추가 · 누락 · 반전 · 잘못된 영역) | pair · annotation · qa |
| p4 요구 명확성 | 요청과 출력의 관계가 분명한가 | qa, 또는 질문이 있을 때 |
| q4 학습 가치 | T 와 같음 | 항상. 점수에 안 씀 |

### 2-3. 응답 검증

- 요청한 unit id 가 정확히 한 번씩 있어야 한다. 없거나 중복이면 그 unit 은 **parser_error**.
- 적용 문항 (mask) 인데 답이 없으면 `parser_error: q 누락` (지어서 채우지 않는다).
- `[점수, status, 관찰, ids]` 꼴이 아니거나 · scored 인데 점수가 0–5 정수가 아니거나 · null status 인데 점수가 있으면 parser_error.
- **관대 읽기** (`lenient_format: true`, 12/29 하영님): 근거 id 를 펼쳐 쓴 것 · 문자열로 쓴 것, status 를 `ok`/`supported` 로 쓴 것, q2–q5 가 `scores` 밖으로 나온 것은 고쳐 읽고 경고 (`lenient:*`) 만 남긴다.
- 허용되지 않은 근거 id 는 버리고 경고. mask 밖 문항의 점수는 버린다. `recovered_at` 이 앞 step 을 가리키면 버린다.
- parser_error 응답은 `judge_v2.py invalid` → `call` 로 다시 받는다 (최대 2번, `--max-tries`).

### 2-4. 단위 점수와 등급

1. 가중 평균 (`judge.weights`). not_applicable 문항은 빼고 남은 가중치로 다시 나눈다. 적용 문항이 insufficient_evidence 면 **hold**.

| 역할 | 가중치 | 핵심 문항 (`core`) |
|---|---|---|
| T | q1 0.6 · q2 0.2 · q5 0.2 | q1 |
| E raw | p1 0.6 · p2 0.4 | p1, p2 |
| E pair · annotation | p1 0.2 · p2 0.2 · p3 0.6 | p3 |
| E qa | p1 0.15 · p2 0.1 · p3 0.6 · p4 0.15 | p3, p4 |

2. base = 20 × 가중 평균 (0–100). base 로 A / B / C.
3. 상한 (`judge.caps`): 핵심 문항 최소값 ≤ 2 → 최대 C, = 3 → 최대 B. T 에서 q2 또는 q5 ≤ 1 → 최대 C.
4. **drop**: `usable_signal=false` 이고 핵심 문항 0 이고 issue 가 있을 때만. 사람 확인 큐 (`review_queue`) 에도 넣는다.

예 (T):

| q1 | q2 | q5 | base | 등급 |
|---:|---:|---:|---:|---|
| 5 | – | – | 100 | A |
| 4 | – | – | 80 | B |
| 3 | 5 | 5 | 76 | B (q1 = 3 상한 B) |
| 2 | 5 | 5 | 64 | C |
| 5 | 0 | 5 | 80 | C (설명 ≤ 1 상한) |
| 5 | 5 | 4 | 96 | A |

E raw: p1 5 · p2 4 → 92 A. qa 에서 p3 = 1 → 최대 C.

함께 기록하는 값 (등급에는 안 씀):
- `action_score` = 20 × q1 (q1 만), `explanation_score` = q2 · q5 평균 × 20.
- `grades_by_bounds`: 같은 점수를 90/70 · 85/65 · 80/60 경계로 본 등급 (`bound_sets`).
- `compare.T_50_25_25`: 예전 가중치 (q1 0.5 · q2 0.25 · q5 0.25) 로 다시 계산한 점수 · 등급.

### 2-5. Episode 점수 (T, `judge_episodes.jsonl`)

- step 중 하나라도 hold · parser_error · 미실행 → episode hold.
- 모든 step 이 drop → drop.
- 창으로 나눴거나 episode 답이 없으면 `steps_only` (step 평균 점수만, 등급 없음).
- 점수 = step 평균 × 0.7 + goal_progress × 20 × 0.2 + coherence × 20 × 0.1 (`judge.episode`). drop step 은 0 으로 평균에 넣는다.
- 상한: outcome = fail 이고 복구 (recovery_pairs · recovered_at) 가 없으면 최대 C. q3 ≤ 2 → 최대 C, q3 = 3 → 최대 B.

### 2-6. 상태 (judge_units 의 status)

| status | 뜻 |
|---|---|
| graded | 등급 있음 (A · B · C · drop) |
| hold | 근거 부족 (insufficient_evidence · 대상 근처 잘림) |
| parser_error | 응답 형식 오류 (재요청 뒤에도) |
| api_error | API 호출 실패 |
| not_run | 아직 안 보냄 (예산 · 끊김) |

`targets.jsonl` 에는 요청 전 상태: ok · not_sampled (`--per-dataset` 표본 밖) · deferred_S · join_hash_mismatch · pre_input_hold.

---

## 3. 교차표 읽는 법 (`judge_check.md`)

같은 step_uid 로 Rule 등급 × Judge 등급을 맞춘다. 검토 우선순위일 뿐 자동 삭제가 아니다.

| Rule \ Judge | A | B | C | drop |
|---|---|---|---|---|
| A | 우선 후보 | 후보 | 의미 검토 | 집중 검토 |
| B | 후보 | 조건부 후보 | 검토 | 검토 |
| C | Rule 오탐 확인 | 검토 | 보존 · 후순위 | 제외 후보 |
| drop | 집중 검토 | Rule 사유 확인 | 제외 후보 | 제외 후보 |

12/30 10행 시험: Judge 가 Rule 보다 훨씬 엄격했다 (Rule A 인 단위 중 Judge B 129 · C 157).

---

## 4. 아직 안 정한 것 (하영님 결정 대기)

- B10 (평가 오염) · B11 (템플릿 token) · B12 (개인정보) 는 eligibility 로만 기록. 처리 단계는 아직 없음.
- q4 (학습 가치) 를 sampling weight 에 쓸지.
- Rule 이 C · drop 으로 본 단위도 Judge 에 보낼지 (지금은 전부 보냄).
- Judge 범위 · 예산 · 데이터셋당 행 상한.

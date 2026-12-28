# 점수 규칙 — 지금 기준 (2026-12-23)

이 문서는 **지금 코드가 실제로 매기는 점수**를 한곳에 모은 것이다. 리팩터링할 때는 이 문서의 동작을 바꾸지 않는다.
숫자 · 규칙은 하영님이 정한다. 리팩터링 중에 숫자를 바꾸거나 규칙을 더하거나 빼지 않는다 (`CLAUDE.md`).
왜 이렇게 정했는지는 `DECISIONS.md` 에 있다 (날짜 · 이유 · 누가 정했나).

각 step(행)에 점수를 두 번 매긴다.
- **규칙 점수**: Stage 2, 코드 (정규식 · 비교).
- **LLM 점수**: Stage 3, GPT 판정 (프롬프트 v4, trajectory 단위).

두 점수는 서로 독립이다. 둘을 축으로 cross table 을 만들어, 어긋난 샘플을 사람이 확인한다. 최종 등급(둘을 합친 등급)은 만들지 않는다 (12/23 하영님).

---

## 1. 규칙 점수 (Stage 2)

### 1-1. 점수와 등급

- 행 점수 = **100 + 걸린 케이스 감점의 합** (0 아래로 내려가지 않음). 감점은 `0` · `−10` · `−20`.
- **치명(CRIT)** 케이스가 하나라도 있으면 점수와 상관없이 **drop**.
- 등급 (`stage2_row_scores.grade_of`, `GRADE_A, GRADE_B = 90, 70`):

| 등급 | 조건 | 학습 가중치 (`WEIGHT`) |
|---|---|---:|
| A | 90 이상 | 1.0 |
| B | 70~89 | 0.5 |
| C | 70 미만 | 0 |
| drop | 치명 케이스 있음 | 0 |

- `GRADES = ("A", "B", "C", "drop")`. **review 등급은 12/23 에 없앴다.** `row_rules_sim.REVIEW_CASES` 가 비어 있어서 안 나온다. 케이스를 다시 넣으면 review 가 살아난다.
- 예전 결과에 review 가 있을 수 있다. viewer 와 `stage3_traj report` 는 review 가 있을 때만 보인다.

### 1-2. browser-use 규칙 (R) — `scripts/row_rules_sim.py`

0점 케이스(정상)는 줄였다. 전체 케이스는 `rules-explained.md` 와 `rule-case-scoring.md` 에 있다.

| 규칙 | 무엇을 보나 | 케이스 → 점수 |
|---|---|---|
| B1 | action 을 읽을 수 있나 | B1-b 느슨한 형식으로만 읽힘 −10 · B1-d (d1 추론이 끊김 / d2 · d3) action 없음 **치명** |
| B2 | action 이 화면의 요소를 가리키나 | B2-b 역할 안 맞음 −20 (보류) · B2-c id 없음, 관찰이 잘림 **치명** · B2-d id 없음, 관찰은 온전함 **치명** |
| B3 | 성공한 trajectory 인가 | B3-c 라벨 없음, 성공 · 실패가 섞였을 수 있음 −20 · B3-d 실패, 이유 없음 **−20** (12/21 치명 → −20) · B3-g 무작위 action 이 정답 **치명** (보류) |
| B4 | 같은 action 반복 | B4-b scroll 3연속 −10 · B4-d 과거 3연속 −20 (보류) · B4-e 정답 action 이 3번째 반복 **치명** |
| B5 | action 뒤 화면이 바뀌었나 | B5-c 안 바뀜 −10 · B5-e 맨 끝에서 scroll −10 |
| B6 | 오류 화면 대응 | B6-d 오류 화면에서 계속 클릭 · 입력 −20 |
| B7 | 관찰이 빈 자리표시자 | B7-d 지금 관찰이 자리표시자 **치명** (지난 관찰 · base64 는 지우고 0) |
| B8 | 관찰 길이 | B8-b 32K token 초과 0 (기록만, 12/24) |
| B9 | 과제 문장 품질 | B9-b 5단어 미만 −10 · B9-c 모호함 −10 · B9-d 검색어 꼴 −10 · B9-f 깨진 문장 **−20** (12/23 의심 · review → −20) |
| B13 | 같은 · 비슷한 과제 | B13-c 비슷한 과제 4번째부터 −10 · B13-d 한 episode 의 3번째 objective 부터 −20 · B13-e 완전히 같은 행 **치명** (하나만 남김) |

- **보류(꺼 둠):** B10 (평가 벤치와 겹침) · B11 (특수 token) · B12 (개인정보). `PAUSED_RULES = ["B10", "B11", "B12"]`.
- **(보류) 표시:** 지금 점수로 돌리되, 다음에 다시 정할 케이스 (B2-b, B3-g, B4-d).
- **확신도** (`row_rules_sim.confidence`): `HEURISTIC_CASES = {B4-f, B6-d, B9-b, B9-c, B9-d, B9-f, B13-b, B13-c, B13-d}` 는 "휴리스틱", 나머지는 "확정". 점수에는 영향이 없고 표시만 한다.

### 1-3. GUI agent 규칙 (G1–G13) — 12/23 새로 정리 (`scripts/gui_rules.py`)

GUI 데이터는 R 대신 G 규칙만 본다 (12/23 하영님 요청: "R 과 겹쳐도 G 를 따로"). 겹치는 규칙은 R 의 판정 코드를 쓰고 이름만 G 다 (괄호 안이 같은 R).
점수는 12/23 채팅 제안값 = **초안**. 12/23 사내 GUI-360 앞 3000행 표본을 보고 하영님이 G1-c · G3 (scroll · 좌표 확인) · G4-f · G9 · G10 을 정했다 (`DECISIONS.md`).

| 규칙 | 케이스 → 점수 |
|---|---|
| G1 action 형식 (B1) | G1-b args 가 dict 가 아님 −10 · G1-c click 인데 좌표도 대상도 없음 (실행할 수 없음) **치명** · G1-d action 이 없음 (마지막 step 아님) **치명** |
| G2 누른 대상이 화면에 있나 (B2-d) | G2-b 번호가 목록에 없음 (없는 것을 누름 · 지어낸 번호) · Android 는 좌표가 어느 노드에도 안 걸림 **치명** |
| G3 있는 그 대상이 맞나 (B2-b) | G3-c (Android) 대상에 resource id 만 있음 −10 · G3-d ② 대상에 이름이 없음 → 무엇을 눌렀는지 글로 알 수 없음 (scroll 대상은 이름 없어도 G3-a) −20 · G3-e ③ 이름이 다르고, 좌표도 label 의 컨트롤 위 (또는 좌표로 확인 못 함) → 말과 행동이 다름 −20 · G3-f ① 글을 넣을 수 없는 대상에 글 입력 (단축키 `{ENTER}` · `^s` 는 제외) −20 |
| G4 클릭 좌표가 맞음 | G4-b 대상 상자가 8px 미만 −20 · G4-c 창 좌표와 데스크톱 좌표의 차이가 상자 차이와 다름 −10 · G4-d 좌표가 대상 상자 밖 −20 · G4-e 좌표가 화면 밖 **치명** · G4-f 대상 상자가 0×0 (클릭이 아무 데도 안 감) **치명** |
| G5 화면 정보 있음 | G5-b 노드는 있는데 이름 있는 것 0개 −20 · G5-c 트리 · 컨트롤 목록 없음 **치명** |
| G6 화면 정보 길이 (B8) | G6-b 32K token 초과 (기록만, 12/24 하영님: 긴 trajectory 도 필요해서 감점 안 함) 0 (기록만) |
| G7 이전 action 기록 | G7-c 이름으로 못 바꾸는 이전 action 이 있음 (기록 지움) −10 |
| G8 성공 라벨 (B3) | G8-b 일부 성공 (하위 항목 일부만 yes) −10 · G8-c 실패 −20 · G8-d 라벨 없음 −20 |
| G9 반복 · 제자리걸음 (B4) | G9-b scroll 3번 이상 연속 −10 · G9-e 이 step 의 정답 action 이 3번째 이상 반복 **치명** · G9-f 이 step 이 A → B → A → B 왕복의 끝 −20 |
| G10 action 뒤 화면이 바뀜 (B5) | G10-c 버튼 · 메뉴 · 탭을 눌렀는데 다음 step 컨트롤 목록이 같음 (헛클릭 추정) −10 |
| G11 오류 창 · 팝업 (B6) | G11-d 오류 창이 있는데 다른 조작을 계속 −20 |
| G12 과제 문장 (B9) | G12-b 5단어 미만 −10 · G12-c 구체적인 대상 없음 −10 · G12-d 과제가 아닌 검색어 형태 −10 · G12-f 깨진 문장 −20 |
| G13 비슷한 과제 몰림 · 중복 (B13) | G13-c 비슷한 과제 묶음의 4번째 이후 −10 · G13-e 다른 행과 완전히 같음 (과제 · action · 화면) **치명** |

- **어느 데이터셋에:** `vyokky/GUI-360` 은 G1–G13 모두 (R 은 안 돎). `ckg/AndroidControlParsed-20k` 는 예전 G1–G4 를 새 이름으로 옮김
  (G1 → G2 · G3 · G4, G2 → G7, G3 → G6, G4 → G5. 점수 그대로) 이고 나머지는 아직 B1 · B4 · B6 · B8 · B9 · B13. agentnet 등 다른 GUI 데이터셋은 아직 G 코드가 없다.
- **확신도:** G10-c, G11-d, G12-b, G12-c, G12-d, G12-f, G13-b, G13-c, G3-e, G3-g, G9-f 는 "휴리스틱".
- **보류 조건:** 이름 없는 대상 click (G2-b · G3-d · G4-b) 이 대상 있는 click (G2) 의 50% 이상이면 데이터셋 "보류" (예전 G1 이름 없는 click 과 같은 뜻, summary 필드 `unnamed_click_rate`).

### 1-4. N 규칙 — action 없는 데이터 (`scripts/stage2_generic.py`)

12/24 하영님: **B 는 browser-use (12/28 R 에서 이름 바꿈), G 는 GUI agent, N 은 action 없는 데이터** (페이지 · HTML · 화면 · 과제 · QA). action 없는 데이터도 환경 형식을 익히는 데 쓸 수 있어 학습 후보. N6–N11 점수는 하영님이 정함 (감지 기준은 Claude 시작값).

| 규칙 | 케이스 → 점수 |
|---|---|
| N1 | 20자 미만 (비어 있음) **치명** |
| N2 | 20~100자 −10 |
| N3 | 100만 자 초과 −20 |
| N4 | 깨진 글자 · 제어문자 1% 이상 −20, 5% 이상 **치명** |
| N5 | 같은 데이터셋 안에서 앞 행과 똑같음 **치명** |
| N6 | HTML · AX tree · view hierarchy · DOM 없음 (과제 · QA 글만) −20 |
| N7 | 잘림 · 깨짐 (HTML 태그 중간 끊김 · JSON 안 닫힘 · `[truncated]`) −20 |
| N8 | HTML 의 50% 이상이 script · style · svg · 주석 −10 |
| N9 | 거의 중복 (태그 · 숫자 · 공백을 빼면 앞 행과 같음) −10 |
| N10 | 입력 → 출력 쌍에서 출력 단어의 50% 미만이 입력에 있음 −20 |
| N11 | 32K token 초과 0 (기록만) |

### 1-5. 돌지 않은 규칙

`row_rules_sim.rules_not_run(...)` 이 데이터셋마다 안 돈 규칙과 이유를 `rules_not_run` 에 적는다. viewer 는 규칙별 표에 "안 돎 — 이유" 로 보인다.

---

## 2. LLM 점수 (Stage 3, 프롬프트 v4)

- 코드: `scripts/stage3_traj.py` 의 `llm_step_score`. 설정: `scripts/stage3_llm_score.json` (version `s8-2026-12-23`).
- 숫자는 모두 JSON 에 있다. 코드에 숫자를 박지 않는다. **JSON 키 이름은 바꾸지 않는다** (사내에서 이 파일을 고쳐 쓴다).
- 판정(GPT 호출)은 `stage3_judge.py call` 이 하고, `report` 는 이미 받은 `responses.jsonl` 만 읽는다 (API 호출 없음).

### 2-1. GPT 가 주는 값 (`SYSTEM_V4`, `parse_traj_answer`)

| 값 | 단위 | 뜻 |
|---|---|---|
| q1_action_correct | step | action 이 과제에 맞나 (0~5) |
| q2_reasoning_matches_page | step | 추론이 화면에 있는 내용을 말하나 (0~5, 추론 없으면 null) |
| q5_reasoning_quality | step | 추론이 action 의 이유를 잘 설명하나 (0~5, 추론 없으면 null) |
| q4_learning_value | step | 맞는 예시로서 배울 가치 (0~5). **점수에 안 씀** |
| problem | step | none · wrong_element · wrong_value · hallucinated_reasoning · stuck · error_page · unclear_task · wasted · other |
| recovered_at | step | 이 step 의 실수를 고친 뒤 step 번호, 또는 null |
| e1_outcome | trajectory | success · partial · fail |
| q3_task_clear | trajectory | 과제가 분명한가 (0~5) |
| first_wrong_step | trajectory | 끝내 안 고쳐진 첫 실수 step 번호, 또는 null |
| *_why | 각 값 | 15단어 이내 이유. 점수에 안 씀 |

### 2-2. step 점수 계산 (순서대로)

1. **기본 점수** = 값이 있는 q1 · q2 · q5 의 가중 평균 × 20 (`q_to_100`).
   - 가중치 `weights`: q1 0.5 · q2 0.25 · q5 0.25.
   - null 인 q 는 빼고, 남은 가중치를 다시 합이 1 이 되게 나눈다. 추론이 없으면 q1 만 쓴다 (q1 × 20).
2. **위치**: `first_wrong_step` 이 있고 step 번호 ≥ first_wrong_step 이면 **after**, 아니면 **before**. first_wrong_step 이 null 이면 모두 before.
3. **trajectory 보정** (`trajectory_adjust[e1][위치]`):

| e1 | before | after |
|---|---:|---:|
| success | 0 | 0 |
| partial | −10 | −20 |
| fail | −10 | −20 |
| 없음 (unknown) | 0 | 0 |

4. **wasted**: `problem == "wasted"` 이고 e1 = success 이면 −20 (`wasted_in_success`). 다른 e1 에는 없음.
5. **cap**: 위치 = after 이고 `cap_after[e1]` 이 있으면 점수를 그 값 이하로 묶는다. 지금은 **fail 만 60** (partial 은 cap 없음, 12/23 되돌림).
6. 0~100 으로 자르고 소수 첫째 자리로 반올림.
7. **등급** (`cut`): A ≥ 90 · B ≥ 70 · C.
8. **drop** (`drop`): `q3_task_clear ≤ q3_max (0)` 이면 그 trajectory 의 모든 step 이 drop, 점수 0.
   - `q1_zero` 는 **false** (12/23): q1 = 0 은 drop 하지 않는다. 기본 점수가 최대 50 (C) 이고 action loss 도 없다.

### 2-3. train_action (action 에 loss 를 줄지)

step 은 데이터(문맥)에 남기되, 아래면 그 step 의 action 에 loss 를 주지 않는다 (`train_action=False`).
- 뒤 step 이 고친 실수 (`recovered_at` 이 있음). 모델은 실수를 보고, 고치는 다음 step 에서 배운다.
- q1 ≤ 1 (틀린 action).
- cap 이 걸린 step (fail run 의 첫 실수와 그 뒤).

### 2-4. trajectory 값 (`judgments_traj.jsonl`)

- `llm_score_min` · `llm_score_mean` · `llm_score_worst_grade`: **고쳐진 step 을 뺀** step 들로 계산한다 (전부 고쳐졌으면 전체 step).

### 2-5. 예: "빨간 셔츠 사기", e1 = fail, first_wrong_step = 2, q3 = 5

| step | action | q1 | q2 | q5 | 기본 | 위치 | 보정 | 최종 | train_action |
|---|---|---:|---:|---:|---:|---|---|---:|---|
| 0 | "shirt" 검색 | 5 | 5 | 5 | 100 | before | −10 | 90 (A) | O |
| 1 | 셔츠 목록 열기 | 5 | 5 | 5 | 100 | before | −10 | 90 (A) | O |
| 2 | 파란 셔츠 클릭 ← 처음 틀림 | 1 | 3 | 3 | 40 | after | −20, 최대 60 | 20 (C) | X |
| 3 | 파란 셔츠 장바구니 담기 | 5 | 5 | 5 | 100 | after | −20, 최대 60 | 60 (C) | X |

같은 trajectory 가 partial 이면 step 3 = 80 (B), train_action O.

### 2-6. 예전 LLM 등급 (그대로 남아 있음)

- `llm_grade` = `stage3_judge.stage3_grade`: Q1 4–5 A · 2–3 B · 0–1 C, Q2 = 0 이면 C.
- step 판정(프롬프트 v1–v3)과 v4 report 1절에서 쓴다. LLM 점수(`llm_score_grade`)와는 별개다. 지우지 않는다.

---

## 3. 출력 (`stage3_traj.py report`)

| 파일 | 내용 |
|---|---|
| `judgments_steps.jsonl` | step 마다 q · why · `llm_grade` · `llm_score` · `llm_score_grade` · `llm_drop_reason` · `train_action` · 규칙 등급 |
| `judgments_traj.jsonl` | trajectory 마다 e1 · q3 · first_wrong_step · `llm_worst_grade` · `llm_score_min/mean/worst_grade` |
| `stage3_traj.md` | 0절 규칙 등급 × LLM 점수 등급 (step) · 0b (trajectory) · 0c 점수 분포 · 1–4절 (예전 등급 · 라벨 × e1 · 평균) |
| `cross_rule_llm_steps.csv` · `cross_rule_llm_traj.csv` | 행 = 규칙 등급, 열 = LLM 점수 A/B/C/drop, 칸 = `개수(%)`. 등급 칸 % = 그 행 안의 비율, total 열 · total 줄 % = 블록 전체 대비. `(전체)` 블록 먼저, 그다음 데이터셋마다, 블록 끝에 total 줄 |
| `human_check_traj.csv` | 사람 확인용. 어긋난 step 먼저, 데이터셋마다 `--human-n` (50) 개 |

---

## 4. 아직 안 정한 것 (리팩터링에서 건드리지 않음)

- e1 = fail 인데 first_wrong_step 이 null 이면 모든 step 이 before (−10) 로만 감점된다. 마지막 step 을 after 로 볼지.
- q4 (학습 가치) 를 학습 가중치로 쓸지.
- partial 의 정의가 프롬프트에 없다 (v5 후보).
- q2 의 "minor slip (4)" 과 "one wrong claim (3)" 경계가 모호하다. 추론의 숫자 · 제약이 틀리면 최대 3 으로 할지 (v5 후보).
- 추론이 없는 데이터셋은 데이터셋을 섞는 단계에서 따로 다룬다 (step 점수에서 감점하지 않음).

## 5. 리팩터링 확인법

- 가짜 데이터로 리팩터링 **전 · 후** 출력이 같은지 비교한다. Stage 2 는 `stage2_summary.jsonl` 의 등급 수와 `stage2_rows.jsonl` 의 행별 점수 · 등급, Stage 3 는 `judgments_steps.jsonl` 의 `llm_score` · `llm_score_grade` · `train_action` 과 cross table csv.
- 만드는 법은 `HANDOFF-stage1-2.md` 5절 ("이 세션에서 시험하는 법").
- 위 2-5 의 빨간 셔츠 예가 90 · 90 · 20 · 60 (fail), 90 · 90 · 20 · 80 (partial) 으로 나오는지.

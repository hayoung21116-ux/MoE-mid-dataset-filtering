# Phase 2–4: Rule v2 · Judge v2 · 교차표 · 다양성 (2026-12-28)

요청: "MoE Mid-Training Dataset Filtering — Phase 2~4 구현 요청" (12/28). 설계 기준은 `docs/RULE_V2.md` · `docs/JUDGE_V2.md` (원문 그대로 보존).
우선순위: 그 요청 > RULE_V2 · JUDGE_V2 > Phase 1 문서 > 예전 초안.

**이번에 하지 않은 것 (요청대로):** 유료 LLM 호출, 전체 데이터 재채점, 기존 runs · CURRENT 변경, 데이터 삭제, 학습 적합성 자동 승인.
모든 결과는 새 폴더 · 새 버전 (`rule-v2.0`, `judge-v2.0`, prompt `j2-20261228`, 설정 `eval-v2-20261228`) 으로 나온다.
기존 Stage 2 (`stage2_row_scores.py`) · Stage 3 (`stage3_traj.py`) · viewer 는 그대로 돈다.

## 1. 바뀐 구조

```
Stage 1 (그대로) ── stage1_gates.json
        │
        ▼
eval_units.py      단위 만들기 (T = step · episode, E/S = record). Rule · Judge 가 같은 함수로 같은 단위를 만든다.
        │           step_uid · source_uid · episode_uid · input_hash · row_idx (원본 다시 읽기용) · 표현 속성
        ▼
rules_v2.py score  ── units.jsonl · rule_steps.jsonl · rule_episodes.jsonl · rule_summary.jsonl
        │  rescore (설정만 바꿔 저장된 check 로 재집계)
        ▼
judge_v2.py prepare ── requests.jsonl · targets.jsonl · prepare_coverage.jsonl
        │  (call)  stage3_judge.py call --requests …   ← 기존 호출기 그대로 (이어 보내기 · 재시도 · 같은 uid 재과금 없음)
        │  mock    API 없는 schema 응답 (good · random · malformed)
        ▼
judge_v2.py score  ── judge_units.jsonl · judge_episodes.jsonl · judge_summary.jsonl
        ▼
cross_v2.py        ── cross_report.json · cross_rows.jsonl · eval_v2_viewer.html
```

숫자 (감점 · 경계 · 가중치 · 상한 · 창 크기 · 예산 · selection_preview) 는 모두 `scripts/eval_config.json` 한 곳에 있다.
코드에는 없다. 결과 파일마다 `config_hash` 가 붙고 실행 폴더에 `eval_config.snapshot.json` 이 남는다.

## 2. 파일별 변경

| 파일 | 상태 | 무엇 |
| --- | --- | --- |
| `scripts/action_parse.py` | 새 | 형식 중립 action parser. Mind2Web `[span] X -> CLICK`, bbox, 좌표, JSON · tool call (`arguments` · `parameters` · 문자열 JSON), Android `!FUNCTIONCALL`, 함수 호출 (`do(...)`, BrowserGym, pyautogui, 여러 줄 순서), bracket, 자연어. 결과 = parsed · unknown_format · empty. `norm_key` = (동사, 대상 id, 대상 글, 인자, 좌표) |
| `scripts/eval_units.py` | 새 | 공통 단위. 출력 안 설명 (JSON `thought` · `<think>` · `Thought:`) 분리, E 역할 (raw · pair · annotation · qa) 과 필드 찾기, 표현 속성 (obs · action · reasoning · layout · platform) |
| `scripts/rules_v2.py` | 새 | Rule v2 검사 · 점수 · episode · eligibility · score/rescore CLI. 규칙 대장 `REGISTRY` (예전 ID 유지 · v1→v2 변경 · deprecated · moved) |
| `scripts/judge_v2.py` | 새 | prepare · mock · score. T/E 프롬프트 두 개 + 역할 설명 · mask, episode 창, 응답 검증, 가중치 · 상한 · 경계 세트 · 50/25/25 비교, episode 70/20/10 |
| `scripts/cross_v2.py` | 새 | 4×4 교차표 (전체 · 유형 · 데이터셋 · step/episode · 관찰 형식 · action 형식 · platform), 일치 · 인접 · κw · Spearman · 심한 불일치 · aspect 비교 · coverage · 다양성 |
| `scripts/eval_v2_viewer.html` | 새 | 첫 화면 Evaluation Coverage → Quality Cross-table → Diversity Preservation → Drill-down |
| `scripts/eval_config.json` | 새 | 모든 숫자 |
| `scripts/step_readers.py` | 고침 | 공통 reader `GENERIC`: `chat_steps` (대화 · tool call), `aitw_step` (AitW/AitZ, yx→xy, tap/swipe), `events_steps`. neulab 이름 정규화 · 이미지 관찰 |
| `scripts/stage2_adapters.py` | 고침 | adapters.json 새 키: `reader`, `fields` (메타), action `{"fields": …}`, `concat`, `action_format`, `action_contract`, `obs_complete`, `e_role`, `e_fields`, `value_scale` |
| `scripts/row_rules_sim.py` | 고침 | reader 분기. matbee (llama3 템플릿) 관찰: 마지막 user 차례 본문 (예전엔 빈 글 = obs 0%) |
| `scripts/dataset_types.py` · `stage2_row_scores.py` · `stage3_traj.py` | 고침 | **T 인데 adapter 없음 → `hold_adapter` (평가 보류)**. N 규칙 · no-action Judge 로 대신 채점하지 않음 |
| `scripts/data_loader.py` | 고침 | `archive:.json@<glob>` 압축 안 파일 이름 고르기 |
| `scripts/dataset_types.csv` | 고침 | AitZ: `android_in_the_zoo.zip`, train 만 (`archive:.json@**/train/**`) |
| `scripts/adapters.json` | 고침 | 44개 (확정 24 · 후보 포함 43). oumi 확정. 후보: AitZ · webchain · mind2web-utg · computer-use-psai · betterwright · rmems · Skyler215 · Trelis · isaiahbjork 2개 · Reduced-A11y-CUA · AgentBank · miniwob · checklist · Workarena · thuml · LangAGI reward/value. MT-Mind2Web 에 `target_id` (backend_node_id) |
| `scripts/adapter_validate.py` | 고침 | action 판정을 정규식 → `action_parse` (형식별 수 `action_formats`), 파일 전체 reservoir 표본, `evaluable_rate` (전체 step 중 평가 가능) 와 `rates` (그 안의 추출률) 분리, E 역할별 필수 근거율 |
| `tests/test_rules_v2.py` · `test_judge_v2.py` · `test_cross_v2.py` · `test_readers_v2.py` | 새 | 아래 4절 |

## 3. 예전 정책과 새 정책

| | 예전 (Stage 2 · Stage 3 v4/n1) | 새 (v2) |
| --- | --- | --- |
| 근거가 없을 때 | 100점 또는 치명 | `missing_evidence` → 등급 null · `hold` · 사유. 필수 검사 0개면 hold (A 금지) |
| 읽지 못한 형식 | B1 치명 | `parser_error` → hold (감점 아님) |
| 대상 ID 가 관찰에 없음 | 치명 | 관찰이 잘렸거나 ID 가 범위 밖 → 근거 부족 · 전체 화면 확인 (`obs_complete`) → major · 그 밖 → moderate · ID 체계 없음 → Judge 위임 |
| 반복 (B4) | 같은 action 문자열 3번 = 치명 | (동사, 대상 id, 글, 인자) + 같은 화면이 3번 이상일 때 그 구간만 moderate (scroll 은 minor). 다른 backend_node_id 는 반복 아님 |
| 출처 성공 · 실패 · reward (B3) | 실패 −20 | labels (metadata), 점수 없음 |
| 개인정보 · 중복 · 오염 | 품질 감점 | `eligibility` (pii_candidate · duplicate/canonical · near_duplicate_candidate · contamination=not_checked · approved=false) |
| 감점 합산 | 규칙마다 더함 | issue_id 마다 가장 큰 감점 한 번 (minor 5 · moderate 15 · major 35), critical 만 drop |
| 추출률 | 점수에 곱하기 계획 | 곱하지 않음 (coverage 로 따로) |
| episode | 행 단위 | 완전한 episode 만 등급 (step 평균 − 연결 결함, drop step = 0, 보류 step 있으면 hold). 발췌는 `excerpt` |
| E 환경 없음 (N6) | 일괄 −20 | 폐지. 역할별 필수 근거 (N1) |
| Judge 질문 | v4 q1–q5 · n1 p1–p4 | T: Q1–Q5, E: P1–P4 + Q4, 역할 mask, 0–5 정수 또는 null + 사유 (3 ≠ 모름) |
| Judge 입력 | 행 · 규칙 정보 일부 | episode 한 번 (긴 것은 창 12 · 겹침 2), 데이터셋 이름 · Rule 점수 · 출처 성공 숨김 |
| Judge 등급 | 모델이 반환 | 코드가 계산 (T .6/.2/.2, 50/25/25 비교, E 역할별, 상한, 경계 세트 90/70 · 85/65 · 80/60) |
| 응답 오류 | drop | `parser_error` (id 누락 · 중복 · 범위 밖 · 잘못된 null · mask 위반 · 근거 id · 복구 순서) |
| 교차표 | Judge 없으면 규칙 등급으로 보기도 | step_uid + input_hash 로만 잇고, 등급 밖 상태는 따로 센다 |

## 4. 테스트 (이 세션, 62 passed)

`pytest` (네트워크 · 실제 데이터 불필요). 새로 추가한 것:

- RULE_V2 필수 회귀: 잘린 HTML 의 ID 없음 → missing_evidence · 같은 화면 scroll 3번 · 화면 바뀌는 scroll 3번 (정상) · 입력 실패 뒤 복구 · 화면만 있고 control 목록 없음 · 한 단어 한국어 목표 · 정상/잘못된 bbox · 틀린 후보 + 맞는 reward · B2/B8 같은 issue 한 번 · 중복 고품질 (등급 유지 · selection 만 다름)
- MT-Mind2Web: 20행 → 원본 step 수와 같고 uid 유일 · `[span] -> CLICK` 3번이지만 backend_node_id 34146 → 37858 → 41380 → 반복 아님 · 같은 id 라도 화면이 바뀌면 반복 아님
- 형식 중립 (JSON · 함수 · 자연어 · `do()` 가 같은 key), 출력 없음 vs 미지원 형식, adapter 오류 · 검사 0개 → hold, labels 점수 없음, 종료 뒤 행동 = episode 결함 한 번, rescore (moderate 15 → 25 로 점수만 바뀌고 check 는 그대로)
- JUDGE_V2 점수 예시 전부 (100 A · 80 B · 76 B · 64 C · 80 → 상한 C · E raw 92 A · QA P3=1 → C), 근거 부족 → hold, 50/25/25, 응답 검증 (누락 · 중복 · 범위 밖 · 범위 밖 점수 · null 에 0 · mask 위반 · malformed · 근거 id · 복구 순서), episode 70/20/10 · 실패 미복구 상한 · 창 episode = steps_only, 경계 설정만 바꿔 재집계
- 교차표 합계 = 단위 수, input_hash 다르면 `join_hash_mismatch`, Judge 없는 단위에 Rule 등급을 넣지 않음, mock end-to-end (prepare → mock → score, 같은 uid 재생성 없음), 메시지에 데이터셋 이름 · Rule 결과 없음
- reader: chat_steps (tool call · 관찰 · 설명), aitw yx→xy tap/swipe/type, AitZ ZIP 에서 train 만, T adapter 없음 → hold_adapter

가짜 데이터 (`scratchpad/t17`, 13개 데이터셋 × 100행) 로 score → prepare → mock (good · random · malformed) → score → cross → viewer 렌더 (JS 오류 0) 까지 확인.
여기서 찾아 고친 것: Android `!FUNCTIONCALL{"parameters": …}` 를 대상 없음으로 보던 것, matbee 관찰 0%, `fill(...)\nkeyboard_press(...)` 여러 줄, JSON `thought` 를 설명으로 못 읽던 것, validator 가 출력 마지막 줄만 봐서 WebEvolver · nnetnav-live 를 "action 아님" 으로 본 것.

## 5. 5-2 (T partial) 원인 나누기 — 이 세션에서 알 수 있는 만큼

| 데이터셋 | 판정 | 근거 |
| --- | --- | --- |
| WebEvolver · nnetnav-live | **validator 형식 편향** | 마지막 줄만 parser 에 줘서 unknown. 출력 전체는 읽힘 (가짜 데이터에서 valid). Rule v2 는 원래 출력 전체를 준다 |
| WebEvolver obs 17% | 데이터 + adapter 확인 필요 | 가짜 데이터에서도 관찰 없음 18% → 원본에 관찰이 없는 행인지 사내 `samples/` 로 확인 |
| web_policy_sft obs 0% | **adapter** | llama3 템플릿의 user 글 끝에 다음 차례 머리가 붙어 빈 글을 읽음 → 고침 (가짜 데이터 0% → 99%) |
| AgentBank · miniwob · checklist target 0% | adapter | 후보 `chat_steps` 로 바꿈. 사내 `--candidates` 검증 필요 |
| webarena-world-model-cot output 0% | adapter 확인 필요 | next_state 출력 열 이름 미확인 (데이터 없이 확정하지 않음) |
| browser-use-text 23% · Workarena 37% | validator 형식 편향 가능성 | 예전 정규식에 없던 형식. 새 `action_formats` 수로 확인 |
| RICO-SCA | **validator** | bbox 를 action 문자열로 봄 → parser 가 bbox 로 읽음, action 규칙 제거 · 메타만 |
| Mind2Web reward/value | **adapter (역할 혼동)** | 후보에서 `target_type: evaluation`, 후보 행동 · 값 · 척도를 따로 (척도는 추정 → `value_scale` 하영님 확인) |
| neulab 22/71 보류 | adapter | class 이름 정규화 (camel/underscore) 로 줄 것으로 예상, 사내 확인 |

## 6. 남은 것 · 모르는 것

- **실제 데이터 없이 확정하지 않은 것:** 후보 adapter 16개의 열 이름 (사내 `adapter_validate.py --candidates` 필요), LangAGI value 의 척도, thuml next_state 출력 열, lamshiu (tar 안 이미지 + npy, 지원 안 함).
- `value_scale` 이 없는 evaluation 데이터셋은 Rule V1 에서 hold 로 남는다 (척도를 지어내지 않음).
- S 는 `deferred` (보존 · 평가 유예). 계획대로.
- 오염 검사는 `not_checked` 로만 둔다 (벤치마크 목록이 필요, 하영님 결정).
- tokenizer: `--tokenizer <로컬 경로>` 를 주면 실제 tokenizer (units.jsonl 은 잘린 글이라 길이 비율로 보정), 없으면 글자 수 / 4.
- Judge 실호출은 하지 않았다. calibration (작은 표본 → 사람 대조) → pilot → batch 는 사내에서 승인 뒤.
- Rule hold 단위도 Judge 대상에 들어간다 (Rule 등급으로 거르지 않음). 단 adapter 가 근거를 못 읽은 단위 (`pre_input_hold`) 는 보내지 않는다.
- selection_preview 는 다양성 비교용 가상 선택이다. 채택 · sampling weight 가 아니다.

## 7. 사내에서 돌릴 명령

```bash
git fetch upstream && git reset --hard upstream/main
pytest -q                                            # 62 passed 가 나와야 한다
```

```bash
# 0. adapter 검증 (후보 포함) — 5-1 · 5-2 확인
python scripts/adapter_validate.py --stage1 runs/<날짜>/stage1/stage1_gates.json --out runs/adapter-check-v2 --candidates -k 200
```

```bash
# 1. Rule v2 (데이터셋마다 reservoir 200행, 새 폴더)
python scripts/rules_v2.py score --stage1 runs/<날짜>/stage1/stage1_gates.json --out runs/rule-v2-1228 --sample 200 --seed 0
#    MT-Mind2Web 만 빠르게
python scripts/rules_v2.py score --stage1 runs/<날짜>/stage1/stage1_gates.json --out runs/rule-v2-mt --only magicgh/MT-Mind2Web --limit 20
```

```bash
# 2. Judge v2 요청 만들기 + mock 으로 끝까지 (과금 없음)
python scripts/judge_v2.py prepare --rule runs/rule-v2-1228 --stage1 runs/<날짜>/stage1/stage1_gates.json --out runs/judge-v2-1228
python scripts/judge_v2.py mock --judge runs/judge-v2-1228 --mode random
python scripts/judge_v2.py score --judge runs/judge-v2-1228
python scripts/cross_v2.py --rule runs/rule-v2-1228 --judge runs/judge-v2-1228 --out runs/cross-v2-1228-mock
```

```bash
# 3. (승인 뒤) 실제 calibration: mock 응답을 지운 새 폴더에서 소량만
python scripts/stage3_judge.py call --requests runs/judge-v2-1228/requests.jsonl --limit 20
```

```bash
# 4. 설정만 바꿔 재집계 (검사 · 호출 다시 안 함)
python scripts/rules_v2.py rescore --run runs/rule-v2-1228 --config my_config.json --out runs/rule-v2-1228-alt
python scripts/judge_v2.py score --judge runs/judge-v2-1228 --config my_config.json --out runs/judge-v2-1228-alt
```

## 8. 결과 읽는 법

- `rule_summary.jsonl`: 첫 줄 = 실행 정보. 데이터셋마다 `status` (graded · hold · deferred · not_scored · hold_adapter · read_error) · `grades` · `hold_reasons` (무엇이 근거 부족이었나) · `fail_aspects` (6관점 중 어디서 감점) · `eligibility`.
- `rule_steps.jsonl`: 단위마다 `checks` (rule · check · aspect · status · severity · issue_id · evidence), `required` (적용 · 완료 · 빠진 사유), `issues` (issue 별 최대 감점), `eligibility`, `repr`.
- `rule_episodes.jsonl`: `status` graded · hold · excerpt, `step_grades`, `checks` (episode 결함), `recovery_pairs`.
- `judge_v2 prepare` 출력의 `join_missing` · `join_hash_mismatch` 가 0 이 아니면 Rule 과 Judge 가 다른 입력을 본 것 (adapter 가 바뀌었거나 파일이 바뀜) → 그 데이터셋은 교차표에서 빠진다.
- `judge_units.jsonl`: `scores` · `statuses` (scored · not_applicable · insufficient_evidence) · `score` · `grade` · `cap` · `grades_by_bounds` · `action_grade` / `explanation_grade` (따로) · `compare.T_50_25_25` · `q4` (학습 가치, 품질과 별도).
- `eval_v2_viewer.html` (파일 하나, 브라우저로 열기): Coverage (분모 · 상태) → Cross-table (4×4 + 등급 밖 상태 + 묶음별 + aspect + 심한 불일치) → Diversity (before → after, 사라진 값은 빨강) → Drill-down (필터 · 검색).

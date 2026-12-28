# Phase 1: 데이터셋 유형 (T/E/S/X) · 원본 파일 선택 · adapter · step 매핑 (2026-12-28)

요청: `docs/dataset-review-1228/PHASE1_PROMPT.md` (하영님, 12/28). 함께 받은 자료: `TESX_GUIDE.md` · `ADAPTER_GUIDE.md` · `TESX.csv` (113개) · `adapter_audit.csv` (44개), 같은 폴더.
이 문서는 결과 보고서이자 구조 설명서다. 점수 규칙 · 임계값 · Q1–Q5 · P1–P4 · 가중치 · cross table 정책은 **바꾸지 않았다** (범위 밖).

## 1. 기존 문제와 원인

| 문제 | 원인 | 영향 |
|---|---|---|
| **MT-Mind2Web step 귀속 오류** (20행 → step 406개 중 370개가 다른 행에, 79개가 범위 밖) | 행 하나를 turn × action 으로 펼친 뒤 step 위치를 **원본 행 번호처럼** 썼다. `per_row` 키 · `row_idx` · `uid` · 행 단위 규칙(B3 · B5) 결과가 모두 펼친 위치로 붙었다 | 규칙 점수가 엉뚱한 행에 붙음. Stage 3 가 같은 `row_idx` 로 원본을 다시 읽어 다른 step 을 판정 |
| 데이터 파일 오선택 | 폴더 안 데이터 파일을 모두 읽거나 split 이름만으로 골랐다 | webgym_task_3k 가 상품 CSV 를, browser-tasks 가 candidates 를, utg 가 header 행을 읽음. AitZ 는 ZIP 안 JSON 을 못 읽음 |
| 숫자 · 다음 화면 줄을 action 으로 읽음 | `action` 설정이 없으면 출력 마지막 줄을 target 으로 썼다 | web-value-sft (가치 점수) · WM-webarena (다음 화면) 에 B1 · B2 · B4 가 action 규칙을 걸었다 |
| 근거 없이 A | adapter 가 아무 필드도 못 읽어도 감점이 없어 100점 | agentnet-success (예전 중첩 형식) 213행이 A |
| adapter 오류 = drop | `_guard` 예외를 CRIT 로 처리 | 코드 문제가 데이터 품질 drop 으로 집계 |
| Stage 2 · 3 adapter 불일치 | go-browse · agentnet 은 Stage 3 전용 reader 만 있었다 | 규칙은 빈 값을 보고 판정 |
| tool call 손실 | `messages_of` 가 `content` 만 읽었다 | function-calling 데이터의 action 이 빈 값 |
| trajectory 묶음 덮어쓰기 | 같은 episode · step 번호가 두 번 나오면 뒤 것이 앞 것을 덮었다. split 도 안 나눴다 | Stage 3 trajectory 가 잘못 이어짐 |

## 2. 새 구조와 데이터 흐름

```
Stage 1 gates ──► dataset_types.csv (유형 · target_type · 입력 파일 · 행 필터 · 혼합 단위)
                       │
            route(ds): T → adapter (B · G)   /  T(adapter 없음) → N (adapter 필요 표시)
                       E → N   /   S → N (N6 뺌)   /   X · 분류 보류 → 점수 없음   /   미분류 → 예전 경로
                       │
data_loader.data_files(entry)  ── 파일 선택: dataset_types.csv > adapters.json "files" > 자동
data_loader.iter_rows_loc      ── (파일, 파일 안 위치, 행)  →  source_uid = ds|split|파일|위치
                       │
row_rules_sim.build_steps      ── adapter (builtin · config · step_readers) → step 목록
   step = {src 원본 행, sub, n_sub, turn_idx, act_idx, instruction, obs, target, raw_output, …}
   adapter 오류 · 근거 없음 · 빈 확장 → 평가 보류 (등급 아님, 분모 밖)
                       │
score_steps (B · G 규칙, step 단위)  ─►  stage2_rows.jsonl (step 하나 = 레코드 하나)
   uid · source_uid · step_uid · src_file · src_pos · src_sub · turn_idx · act_idx · adapter (이름@hash) · hold_reasons
                       │
Stage 3 (pick → prepare): data_loader.rows_at(같은 파일 · 위치) → 같은 adapter → steps[src_sub]
   source_uid 가 바뀌었으면 보류 · target_type 이 action 이 아니면 v4 판정 보류 · 요청에 step_uids
```

- **step-level / trajectory-level 평가는 따로 저장된다.** Stage 2 레코드는 step 단위, Stage 3 v4 요청은 trajectory 단위이며 `step_uids` 로 Stage 2 의 step 을 가리킨다. 서로 덮어쓰지 않는다.
- **원본 표현은 바꾸지 않는다.** 평가용 step 은 읽기 전용 사본이다. 학습 데이터 파일은 건드리지 않는다.
- 평가 보류 (`grade=None`, `hold_reasons`) 는 A/B/C/drop 과 다르다. 데이터셋 요약에 `units_held` · `held_reasons` 로 따로 센다.

## 3. 파일 목록

| 파일 | 새로 / 고침 | 무엇 |
|---|---|---|
| `scripts/dataset_types.csv` | 새로 | 113개 공식 유형 설정 (dataset · type · status · role · target_type · input_files · input_exclude · row_filter · units · basis · check · next_step) |
| `scripts/dataset_types.py` | 새로 | 위 설정 읽기 · `route` · `input_spec` · `unit_type` (혼합 데이터셋 파일 · 필드별 유형) |
| `scripts/step_readers.py` | 새로 | Stage 2 · 3 공통 reader (go-browse · agentnet 평면 형식 · neulab 후보) |
| `scripts/adapter_validate.py` | 새로 | adapter 검증 (추출률 · 상태 · 표본 대조) |
| `scripts/data_loader.py` | 고침 | `data_files` · `iter_rows_loc` · `rows_at` · `source_uid` · 압축 안 JSON |
| `scripts/row_rules_sim.py` | 고침 | `build_steps` · `score_steps` · 평가 보류 · 행 단위 규칙을 원본 행 첫 step 에 매핑 · 후보 adapter 분리 |
| `scripts/stage2_adapters.py` | 고침 | 메타 (`dataset_type` · `target_type` · `layout` · `observation_type` · `status`) · 마지막 줄 fallback 제거 · tool_calls 보존 |
| `scripts/stage2_row_scores.py` | 고침 | 유형 경로 · step 레코드 필드 · 보류 집계 · adapter hash · `--types` / `--no-types` |
| `scripts/stage3_traj.py` · `stage3_judge.py` · `stage3_pick.py` | 고침 | 같은 파일 · 위치로 원본 다시 읽기 · `src_sub` 로 step 선택 · split 별 묶음 · 변형(`:v{n}`) |
| `scripts/stage2_viewer.html` | 고침 | 유형 칸 (T/E/S/X), 보류 수, step 단위 표시 |
| `scripts/viewer_server.py` | 고침 | `/row` 가 `rows_at` 사용, source_uid 반환 |
| `scripts/adapters.json` | 고침 | 중복 키 (MT-Mind2Web · AgentTrek) 정리, 후보 3개 (`status: candidate`) |
| `tests/` | 새로 | pytest 18개 (아래 6절) |

## 4. adapter 구성

| 종류 | 어디 | 언제 |
|---|---|---|
| config | `adapters.json` | 기본. 열 · 메시지 · regex 로 읽힘 |
| builtin | `row_rules_sim.DATASETS` · `step_readers.READERS` | 구조가 복잡 (JSON 문자열 안 대화, 행 하나에 episode 전체) |
| auto | Stage 2 실행 폴더 `adapters.auto.json` | **후보만 제안**. `adapter_validate --auto` 로 확인한 뒤 `adapters.json` 에 옮긴다 |
| candidate | `status: "candidate"` · `step_readers.CANDIDATES` | 실제 행 확인 전. Stage 2 · 3 에서 안 쓰고 `adapter_validate --candidates` 만 쓴다 |

새 후보 (실제 데이터 확인 전, 모두 **불확실**):
- `shanghong/oumi-web-agent` (config): task · axtree · next_action · action_history.
- `bevaya/RICO-SCA` (config): captions → bbox (단일 grounding), view_hierarchy 를 관찰로.
- `leosltl/Android-in-the-Zoo-mirror` (config): train ZIP 안 JSON, episode_id · step_id. 관찰 텍스트 열 이름은 추정.
- `neulab/agent-data-collection` (reader): `content` 의 관찰 · action 교대 목록 → action 마다 step.
- webchain · mind2web-utg 는 관찰이 URL 뿐이거나 header/action 행이 섞여 있어 adapter 를 만들지 않았다. 입력 지정 (utg: `execution_trace.jsonl` + `has:format_version`) 만 넣었다. 사내 `adapter_validate` 표본을 보고 정한다.

## 5. Task 7: N→T 후보 검토

`dataset_types.csv` 의 `status` = proposed (TESX 제안 그대로) / checked (근거를 더 적음). **제외한 데이터셋은 없다.**
- webchain · oumi-web-agent · neulab · mind2web-utg · RICO-SCA · AitZ: T 로 두고 adapter 후보 / 입력 지정까지. 실제 행 확인 전이라 proposed.
- `html-boilerplate-labeled`: B → E 확인 (checked). HTML 블록 라벨링이라 action 이 없다 → N 규칙.
- `Trelis/qwen-web-agent`: T 지만 adapter 없음 → N 규칙 + "adapter 필요".
- lclan · neulab 은 혼합 데이터셋: `units` 로 webshop 파일만 T, 나머지 X 또는 보류.

## 6. 검증 결과 (이 세션, 가짜 데이터)

실제 데이터는 이 세션에 없다. `make_test_root.py` 가짜 폴더 (14개 데이터셋, 데이터셋마다 300행) 와 합성 fixture 로 돌렸다.

- **pytest 18개 통과** (`python3 -m pytest -q tests`):
  - `test_step_mapping.py`: 예전 매핑 버그 재현 (합성 MT 20행 → step 299, 잘못 귀속 267 · 범위 밖 13) 과 새 매핑 (B1 이 모든 step 에 한 번씩, 범위 밖 0), 빈 행 = 보류, 마지막 행이 깨져도 앞 행 결과 그대로, adapter 오류 = 보류.
  - `test_stage2_stage3_e2e.py`: 합성 MT → Stage 2 → Stage 3 pick · prepare. step 의 (원본 행, turn, action) 이 정답과 같고, 요청의 STEP i 가 Stage 2 의 같은 step_uid 이며 그 step 의 action 이 들어 있다. test split 이 섞이지 않는다. API 호출 없음.
  - `test_data_files.py`: webgym tasks.jsonl · browser-tasks dataset.jsonl · test split 제외 · utg header 제외 (위치 유지) · AitZ ZIP 안 JSON · 혼합 단위 · 113개 설정 무결성.
  - `test_adapters.py`: 가치 점수 줄을 action 으로 안 읽음 · target_type 이 action 이 아니면 B1 · B2 · B4 제외 · tool_calls 보존 · go-browse 공통 reader · 후보 reader 는 플래그가 있을 때만 · agentnet 근거 없음 = 보류.
- **회귀 (예전 경로, `--no-types`)**: 12/28 R→B 결과와 uid 2,922개 일치, 점수 · 등급 차이는 agentnet-success 213행뿐 (A → 평가 보류, 근거를 못 읽음 — 의도한 변경).
- **유형 경로 (기본)**: 경로 auto 3 · generic 1 (Trelis, T 인데 adapter 없음) · generic_s 1 (insta-150k, N6 뺌) · traj 9.
- **Stage 3 prepare**: 모든 adapter 데이터셋이 steps 모드, 원본 위치 바뀜 0. insta (target none) 는 no-action 프롬프트로.
- **adapter_validate (`--candidates`)**: valid 7 · partial 1 (matbee 관찰 0% — 가짜 데이터가 HTML 을 비워 둠) · failed 2 (Trelis adapter 없음, agentnet-success 근거 없음) · 파일 없음 3.

## 7. 예전 실행과 달라지는 것 (사내에서 다시 돌리면)

- MT-Mind2Web: 레코드가 step 단위로 원본 행 · turn · action 에 바르게 붙는다. 등급 분포 자체가 달라질 수 있다 (예전엔 행 단위 규칙이 엉뚱한 step 에 붙음).
- agentnet-success (중첩 형식 행): A → 평가 보류. 평면 형식 행은 reader 로 읽혀 B 규칙이 실제로 걸린다.
- target_type 이 evaluation · next_state 인 T (web-value-sft · WM-webarena-sft · thuml · LangAGI reward/value): B1 · B2 · B4 가 빠진다. Stage 3 v4 판정은 보류 (평가 기준을 따로 정해야 함).
- X 4개 · 분류 보류 12개: 점수를 매기지 않는다 ("범위 밖 (X)" · "분류 보류"). 예전엔 N 으로 채점된 것도 있다.
- S: N6 (환경 없음 −20) 을 걸지 않는다.
- webgym · browser-tasks · utg · AitZ · Rico · WebSRC: 읽는 파일이 바뀐다.
- `stage2_rows.jsonl` 스키마 `stage2.v3`: source_uid · step_uid · src_file · src_pos · src_sub · turn_idx · act_idx · dataset_type · unit_type · adapter · hold_reasons. 예전 결과도 viewer · Stage 3 가 그대로 읽는다.

## 8. 남은 문제 · 다음 단계

- **사내 실제 데이터로 확인 필요**: `adapter_validate` 를 113개 전체에 돌려 후보 adapter 4개와 T 중 adapter 없는 데이터셋 (아래 표 adapter 칸 빈 것) 을 확인. 자동 adapter 가 있는 것은 `--auto` 로.
- target_type 이 evaluation · next_state 인 T 의 평가 기준 (규칙 · LLM) — 하영님 결정.
- 분류 보류 12개: 파일 확보 · 내용 분리.
- `dataset_types.csv` status 가 proposed 인 것은 하영님 확인 후 checked 로.
- Stage 3 이미 판정한 결과 (traj-v4-1221) 는 예전 row_idx 기준이라 MT-Mind2Web 은 다시 판정해야 맞다 (유료 호출이라 하영님 결정).

## 9. 사내에서 돌릴 명령

```bash
git fetch upstream && git reset --hard upstream/main
python -m pytest -q tests                        # 18개, 데이터 · 네트워크 불필요
```

```bash
# adapter 검증 (점수 · LLM 없음). 데이터셋마다 30행, 여러 파일에서 seed 0
python scripts/adapter_validate.py --stage1 runs/1218-0900/stage1/stage1_gates.json \
    --out runs/adapter-check-1228 --candidates --auto runs/1218-0900/stage2/1228-1307-s200
```

```bash
# Stage 2 (유형 경로 기본). 예전 경로와 비교하려면 --no-types
python scripts/stage2_row_scores.py score --stage1 runs/1218-0900/stage1/stage1_gates.json --limit 200
```

```bash
# Stage 3 준비까지만 (API 호출 없음)
python scripts/stage3_traj.py pick --stage2 <Stage 2 폴더> --out <폴더>
python scripts/stage3_traj.py prepare --traj <폴더>
```

결과에서 볼 것: `adapter_validation.md` 의 상태 · 사유, `samples/<데이터셋>.md` 의 원문 ↔ 추출 대조, Stage 2 log 의 `경로:` 줄과 데이터셋별 `보류` 수, Stage 3 prepare log 의 `원본 위치 바뀜` (0 이어야 함).

## 10. 데이터셋별 유형 (113개, `scripts/dataset_types.csv`)

adapter 칸이 빈 T 는 adapters.json · builtin 에 없다 (Stage 2 자동 추정 adapter 로 채점될 수 있고, 아니면 N + "adapter 필요").

| 유형 | 수 |
|---|---:|
| T | 58 |
| E | 20 |
| S | 19 |
| pending | 12 |
| X | 4 |

| 데이터셋 | 유형 | target_type | 상태 | adapter | 입력 지정 | 근거 · 확인할 것 |
|---|---|---|---|---|---|---|
| `Anish13/web-agent-graph-dataset` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `AutoSurfer/WebArenaSFT_V4_Refined` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `BlitherBoom/AutoDroid-V2-Dataset` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `CognitiveKernel/WebCoT` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `CognitiveKernel/WebEvolver` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `Dheeraj46329/Workarena_SFT_version_1` | T | action | proposed |  |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `LangAGI-Lab/Mind2Web-HTML-cleaned-lite-with-tao` | T | action | proposed |  |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `LangAGI-Lab/Mind2Web-axtree-cleaned` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `LangAGI-Lab/Mind2Web-cleaned-lite-reward-model` | T | evaluation | proposed |  |  | 가치·상태 예측 / 후보·점수의 일치 검증. 후보를 정답 행동으로 간주 금지 |
| `LangAGI-Lab/Mind2Web-cleaned-lite-value-model` | T | evaluation | proposed |  |  | 가치·상태 예측 / 후보·점수의 일치 검증. 후보를 정답 행동으로 간주 금지 |
| `LangAGI-Lab/webagent_policy_rationale_formatted` | T | action | proposed |  |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `Marquis03/G-Skill_WebShop_SFT_Data` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `ProCreations/betterwright-agent-traces` | T | action | proposed |  |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `Skyler215/webshop-agent-cot` | T | action | proposed |  |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `Solaris99/AgentBank` | T | action | proposed |  | units field:id~(?i)mind2web/webshop/webarena/miniwob=T; *=pending | HTML 선택 예시 확인. AgentBank 내 비웹 과제 분리 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `TIGER-Lab/BrowserAgent-Data` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `Trelis/qwen-web-agent` | T | action | checked |  |  | 화면 기반 행동 후보 / 12/24 가짜 데이터 · 사내 표본: messages 안 tool call trajectory (no-action judge 초안에서 kind=trajectory 로 나온 예) / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `WPRM/checklist_dataset_sharegpt_for_offline_ppo_axtree` | T | action | proposed |  |  | checklist와 실행 행동 구분 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `agent-eto/eto-sft-trajectory` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `anaisleila/computer-use-data-psai` | T | action | proposed |  |  | events, dom_snaps_file, screenshots 참조 연결 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `apurvaga/go-browse-wa` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / adapter_audit: builtin 이 페이지를 못 읽고 Stage 3 만 gobrowse_step 로 읽음 → 12/28 공통 reader 로 옮김 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `berkeley-hci/Reduced-A11y-CUA` | T | action | proposed |  |  | window·focus·cursor와 입력 이벤트 시간 정렬 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `bevaya/RICO-SCA` | T | action | proposed | config 후보 |  | click 지시와 bbox 확인. 화면 연결 시 단일 grounding / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `ckg/AndroidControlParsed-20k` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `cloot2/browser-use-text` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `explcre/tcod-webshop-action-only-sft` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `explcre/tcod-webshop-rollouts` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `gui-wm/agentnet-success-v1` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / adapter_audit: builtin adapter 가 instruction · obs · target 0 (B3 라벨만 씀) → 12/28 부터 근거 없음 = 평가 보류 (A 아님) / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `isaiahbjork/web-agent-mind2web` | T | action | proposed |  |  | action과 coordinates는 확인. 화면 누락 시 S / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `isaiahbjork/webagent-dom` | T | action | proposed |  |  | current page 문구와 도구 호출. 실제 DOM 포함 검증 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `jadeleiyu/WM-webarena-sft` | T | next_state | proposed |  |  | 가치·상태 예측 / auto adapter 의 target 이 다음 화면 → target_type=next_state, B1 · Q1 안 씀 / 현재 상태 및 행동과 다음 화면의 연결 확인 |
| `jadeleiyu/web-value-sft` | T | evaluation | proposed |  |  | 가치·상태 예측 / auto adapter 가 마지막 줄(가치 점수)을 target 으로 읽음 → target_type=evaluation, B1 · Q1 안 씀 / 후보·점수의 일치 검증. 후보를 정답 행동으로 간주 금지 |
| `johannhartmann/nnetnav-exploration-browseruse` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `lamshiu/gui-world-model-data` | T | action | proposed |  | units file:*settings*/*paint*=T; *=pending | ttt_all/img-000.tar + clicks.npy. 게임과 settings·paint 분리 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `leosltl/Android-in-the-Zoo-mirror` | T | action | proposed | config 후보 | files **/*train*.zip; filter archive:.json | train/install ZIP에서 PNG와 JSON 확인. episode_id, step_id, result_touch_yx, image_path 사용 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `magicgh/MT-Mind2Web` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `matbee/web_policy_sft` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `mlfoundations-utg-dev/mind2web-utg-crawl-outputs` | T | action | proposed |  | files **/execution_trace.jsonl; filter has:format_version | execution_trace.jsonl 첫 헤더 제외. from_state_id/action_type/to_state_id와 페이지 연결 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `neulab/agent-data-collection` | T | action | proposed | reader 후보 | files **/*webshop*; units file:*webshop*=T; *=pending | webshop_0~2에서 text_observation과 message_action 확인. 다른 과제 별도 분리 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `oottyy/Synatra` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `osunlp/Mind2Web` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `patrickamadeus/srr-webshop-memo-train` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `patrickamadeus/srr-webshop-memosim-invfix-train` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `patrickamadeus/srr-webshop-srrel-train` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `patrickamadeus/srr-webshop-train` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `rmems/browser-tool-use-episodes` | T | action | proposed |  |  | navigate 호출과 Observation 표식. 실제 응답과 연결 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `saital/browser-agent-phase1-sft-action-only` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `saital/browser-agent-phase1-sft-reasoning-action` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `shanghong/oumi-web-agent` | T | action | proposed | config 후보 |  | axtree, screenshot, next_action, action_history / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `stanfordnlp/nnetnav-live` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `stanfordnlp/nnetnav-wa` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `thuml/webarena-world-model-cot` | T | next_state | proposed |  |  | 가치·상태 예측 / 현재 상태 및 행동과 다음 화면의 연결 확인 |
| `vulture/miniwob-sft-data` | T | action | proposed |  |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `vyokky/GUI-360` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `webagentlab/webchain` | T | action | proposed |  |  | trace_uid, source_step_index, action_type, 좌표. included_in_sft와 제외 사유 확인 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `weizhepei/WebArena-Lite-SFT` | T | action | proposed | builtin |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `xlangai/AgentTrek` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `yczhuang/webagent-r1-distill` | T | action | proposed | config |  | 화면 기반 행동 후보 / 관찰과 실제 행동의 대응 확인. 단일 step과 episode 구분 |
| `Jiraya/html_to_json_information_extraction_dataset` | E | transformation | proposed |  |  | 웹 구조·변환 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `MHkhan50/a11ybridge-web-agents` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `Mozilla/smart-form-fill-e2e` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `Mozilla/smart-form-fill-field-detection` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `Mozilla/smart-form-fill-forms_en-GB` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `Mozilla/smart-form-fill-non-standard-field-detection` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `Mozilla/smart-form-fill-relevant-tabs` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `VeduisWeb/wcag-2-2-html-fail-pass-pairs` | E | transformation | proposed |  |  | 웹 구조·변환 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `X-LANCE/WebSRC_v1.0` | E | transformation | proposed |  | exclude *test* | train+dev와 test ZIP 분리. train만 검토 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `bevaya/RICO-Screen2Words` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `bevaya/RICO-ScreenAnnotation` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `bevaya/RICO-WidgetCaptioning` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `cowWhySo/selenium-finetuning-dataset` | E | transformation | proposed |  |  | 테스트 코드 생성 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `creative-graphic-design/Rico` | E | annotation | proposed |  | files **/ui-screenshots-and-view-hierarchies/** | data 인덱스 대신 ui-screenshots-and-view-hierarchies parquet의 screenshot/activity 확인 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `espsluar/crawlerlm-html-to-json` | E | transformation | proposed |  |  | 웹 구조·변환 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `franktheglock/html-to-markdown-10000-pairs` | E | transformation | proposed |  |  | 웹 구조·변환 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `kgmyh/html_to_content_1240_sft_trainset` | E | transformation | proposed |  |  | 웹 구조·변환 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `macpaw-research/Screen2AX-Tree` | E | annotation | proposed |  |  | UI 이해·주석 / 화면·요소·주석 연결 확인. 지시와 행동이 함께 있으면 T 분리 |
| `williambrach/html-boilerplate-labeled` | E | transformation | checked |  |  | html, clean_text, labeled_html. B에서 E로 변경 / 12/28 adapter_audit: auto adapter 가 target 0 · raw_output 0 (action 없음) → B 규칙이 볼 action 이 없다. E 확정 후보 / 원문과 변환 결과의  |
| `zstanjj/HtmlRAG-train` | E | transformation | proposed |  |  | 웹 QA·조사 / 원문과 변환 결과의 대응, 구조 및 보존 확인 |
| `DataCreatorAI/tool-calling-browser-agent-tasks` | S | none | proposed |  |  | 행동·도구 호출 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `Nanbeige/ToolMind-Web-QA` | S | none | proposed |  |  | 검색 및 HTML 표식. 실제 페이지 기반 구간만 E/T 재검토 / 검색·탐색 과정이 남은 행만 유지. 일반 QA는 X, 화면과 행동이 연결되면 T |
| `OpenResearcher/OpenResearcher-Dataset` | S | none | proposed |  |  | 검색 및 브라우저 표식. 최종 QA 단독 제외 / 검색·탐색 과정이 남은 행만 유지. 일반 QA는 X, 화면과 행동이 연결되면 T |
| `QuantumNGP/NL-E2E-Cypress-Playwright` | S | none | proposed |  |  | 테스트 코드 생성 / 브라우저 조작 절차가 구체적인 테스트만 유지 |
| `QuantumNGP/user-story-playwright` | S | none | proposed |  |  | 테스트 코드 생성 / 브라우저 조작 절차가 구체적인 테스트만 유지 |
| `WootzappLab/browser-agent-tasks` | S | none | proposed |  |  | 과제 정의 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `ai2lumos/lumos_web_agent_ground_iterative` | S | none | proposed |  |  | CLICK(Env, Query) 형식. 실제 화면 연결 여부 미확인 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `ai2lumos/lumos_web_agent_plan_iterative` | S | none | proposed |  |  | 계획·절차 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `allenai/molmoweb2-rl-tasks` | S | none | proposed |  |  | 과제 정의 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `data-for-agents/insta-150k-v3` | S | none | proposed |  |  | 계획·절차 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `hqsandbox/webgym_task_3k` | S | none | proposed |  | files **/subsets/r4_train/tasks.jsonl | 상품 CSV 대신 subsets/r4_train/tasks.jsonl의 instruction/start_url 사용. evaluator 분리 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `iMeanAI/Mind2Web-Live` | S | none | proposed |  |  | 평가 필드 포함. 벤치마크 격리 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `jdaddyalbs/playwright-mcp-toolcalling` | S | none | proposed |  |  | 행동·도구 호출 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `merve/browser-tasks` | S | none | proposed |  | files **/dataset.jsonl; exclude **/candidates.jsonl | candidates.jsonl 대신 dataset.jsonl. rejection_reason, split, label_confidence 확인 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `microsoft/webgym_tasks` | S | none | proposed |  |  | evaluator_reference 제외 및 평가셋 대조 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `osanseviero/browser-actions` | S | none | proposed |  |  | 행동·도구 호출 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `ranjith035/mcp-browser-toolcall-dataset` | S | none | proposed |  |  | 행동·도구 호출 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `xlangai/CUA-Gym` | S | none | proposed |  |  | setup 파일·reward_member와 instruction 분리 / 실제 사이트 또는 UI 조작 조건이 명확한 지시만 유지. 평가셋 대조 |
| `zwright/hermes-flight-recorder-browser-tool-calling-trajectories` | S | none | proposed |  |  | episode_id, action, label, reward. 음성 예시 분리 / 도구 인자와 절차의 타당성. 관찰이 복원되면 T |
| `OS-Copilot/OS-Genesis-web-data` | pending | none | proposed |  |  | README만 확인 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `OpenHandsCommunity/eval-output-miniwob` | pending | none | proposed |  |  | MiniWoB 평가 출력. 벤치마크 격리 후 history 확인 / 실제 학습 단위를 확인하고 재분류 |
| `ST-WebAgentBench/st-webagentbench` | pending | none | proposed |  |  | browsergym 하위 파일 없음 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `convergence-ai/webgames` | pending | none | proposed |  |  | test.jsonl만 확인. 평가용 격리 / 실제 학습 단위를 확인하고 재분류 |
| `earakely-scale/CuaDriverBench-AgentEnv` | pending | none | proposed |  | units field:replay~.=T; *=X | passed 등 집계만 있으면 X, replay로 화면과 행동 복원 가능하면 T / 실제 학습 단위를 확인하고 재분류 |
| `hkust-nlp/WebExplorer-QA` | pending | none | proposed |  |  | QA 후보 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `hyungjoochae/webagent-gym-sites` | pending | none | proposed |  | units field:.html~.=E; *=X | websites-all.tar.gz의 실제 페이지는 E, 실행 코드만 있으면 X / 실제 학습 단위를 확인하고 재분류 |
| `lclan/webshop_expert_trajectories` | pending | none | proposed |  | units field:info~[Ww]eb[Ss]hop=T; *=X | 표본은 방에서 물체 이동. WebShop 행만 T, 일반 시뮬레이션은 X 후보 / 12/24 에는 "실제 trajectory, adapter 필요" 로 봤으나 TESX 표본은 방 안 물체 이동 (ALFWorld 꼴) → 섞인 데이터. 행 단위 분리 전 보류 / 실제 학습 단위를 확인하고 |
| `lukakuma/web-agent-rollouts` | pending | none | proposed |  |  | rollout 후보 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `lukakuma/web-trajectories-dpo` | pending | none | proposed |  |  | 선호쌍 후보 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `lukakuma/web-trajectories-recovery-sft` | pending | none | proposed |  |  | 복구 행동 후보 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `lukakuma/web-trajectories-sft` | pending | none | proposed |  |  | 행동 SFT 후보 / 로컬에 본문 미확인. 데이터 확보 후 재판정 |
| `Alibaba-NLP/WebShaper` | X | none | proposed |  |  | question, answer, urls. 링크만으로 화면 근거 부족 / 답이 웹에서 왔다는 사실만으로는 부족. 원문 구조가 필수면 E, 탐색 기록은 재분류 |
| `CognitiveKernel/WebAggregatorQA` | X | none | proposed |  |  | 일반 스포츠 질문 표본. context 안의 페이지 구조 확인 / 답이 웹에서 왔다는 사실만으로는 부족. 원문 구조가 필수면 E, 탐색 기록은 재분류 |
| `Lemaqwq/AndroidWorldAvd` | X | none | proposed |  |  | AndroidWorldAvd.avd.zip / 가상 장치 자체는 학습 텍스트에서 제외. 환경 자산으로 보존 |
| `callanwu/WebWalkerQA` | X | none | proposed |  |  | 일반 사실 질문과 root_url. 벤치마크 분리 / 답이 웹에서 왔다는 사실만으로는 부족. 원문 구조가 필수면 E, 탐색 기록은 재분류 |

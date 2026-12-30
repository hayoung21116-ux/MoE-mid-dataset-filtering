# 인수인계: MoE mid-training 데이터 필터 Stage 1 · 2 코드 (마지막 갱신 2026-12-28)

새 세션이 이 문서 하나로 코드를 이해하고 다음 일을 정할 수 있게 쓴 안내서.
**먼저 읽을 것:** 이 문서 → `DECISIONS.md`(**왜** 이렇게 했나, 하영님이 정한 것) → `TODO.md`(할 일) → `stage1-2-run.md`(실행법 · 출력 형식) → `row-filter-rules.md`(규칙 정의).
커밋 메시지는 "무엇"만 짧게 적으므로 **이유는 `DECISIONS.md` 에서** 찾는다. `git log` 만으로는 부족하다.

---

## 0. 새 세션에 붙여 넣을 첫 메시지 (예시)

```
docs/HANDOFF-stage1-2.md 를 읽고 MoE 데이터 필터 Stage 1 · 2 코드 작업을 이어 가 줘.
지금은 사내에서 Stage 1 을 다시 돌리는 중이고, 로그를 받으면 붙여 넣을게.
```

---

## 1. 무슨 일인가

하영님(AI 엔지니어, MoE mid-training 파트)은 **browser-use · GUI agent trajectory 데이터셋**을 HF 에서 모아
mid-training 데이터로 쓸지를 고른다. 사람이 다 볼 수 없어서 세 단계로 거른다.

| 단계 | 단위 | 하는 일 | 문서 | 코드 |
|---|---|---|---|---|
| Stage 1 | 데이터셋 | gate 5개 (rights · benchmark · text_obs · provenance · duplicate) → 통과 / 보류 / 제외 | `row-filter-rules.md` 1절 | `stage1_dataset_gates.py` |
| Stage 2 | 행(step) | 규칙 B1–B13, G1–G4 로 감점 → 점수 · 등급 A/B/C/drop | `row-filter-rules.md` 2절, `rule-case-scoring.md` | `stage2_row_scores.py` (+ `row_rules_sim.py`) |
| Stage 3 | 행 | LLM judge (아직 코드 없음, 설계만) | `stage3-llm-judge.md` | — |

- **코드는 이 클라우드 세션에서 쓰고, 실행은 하영님이 사내 서버(CPU, 오프라인)에서** 이미 받아 둔 데이터에 한다.
  그래서 **로그가 곧 결과 확인 수단**이다. 하영님이 로그 · 결과를 붙여 넣으면 그것을 보고 고친다.
- 사내 데이터 위치: `/group-volume/lit/data/MoE_mid-training/{browser-use,gui-agent}/<owner>__<name>/`
  (HF snapshot 그대로. 폴더 이름의 첫 `__` 이 `/`). 지금 browser-use 102개, gui-agent 17개 정도.
- Stage 2 는 **점수 매기기만** 한다 (하영님 지시: "do not add other processes without scoring").
  재작성 · 변환 · 저장 같은 처리를 덧붙이지 않는다.

---

## 2. 파일 지도 (`scripts/`, 12/30 리팩터링 뒤)

12/30 하영님 요청으로 전체 실행 경로 (stage1 → rules_v2 → judge_v2 prepare/score → stage3_judge call → rule_check · judge_check) 가 쓰는 파일만 남겼다.
지운 것 (git 기록에 있음): v1 Stage 2 (`stage2_row_scores` · `stage2_generic` · `stage2_autoconfig`), viewer html 5개 · `viewer_server`, `cross_v2`, `peek_rows`, `adapter_validate`, `download_datasets`, `make_test_root`, `runs_layout`, `count_tokens` · `token_table`, `stage3_cell_check`, `stage3_llm_score.json`, `tests/` 전체, 옛 문서 18개.

| 파일 | 역할 |
|---|---|
| **`run_pipeline.py`** | **한 명령으로 Rule → Judge (12/30)**. 데이터셋마다 원본 한 번 읽기 → Rule · Judge 요청 → 바로 API. `--max-requests` 상한 · `--no-call` · `--mock` · `--resume` · `--reuse`. 조각 읽기 (`--chunk-rows` · `--chunk-mb`). 끝나면 Judge score · rule_check · judge_check |
| `stage1_dataset_gates.py` | Stage 1 CLI. 데이터셋 gate → `stage1_gates.json` |
| `data_loader.py` | 폴더 훑기 · 형식별 행 읽기 · 실행 폴더 이름 |
| `dataset_types.py` · `dataset_types.csv` | 유형 T/E/S/X · target_type · 입력 파일 · 행 필터 |
| `rules_v2.py` | **Rule v2** (`score` · `rescore`, `--workers`, `--overwrite`) |
| `row_rules_sim.py` | adapter 등록 · step 만들기 (`build_steps` · `adapt`) · AX id 읽기. 이름은 예전 그대로 |
| `stage2_adapters.py` · `adapters.json` | adapter spec (path · regex · concat · compact · skip_actions …) |
| `step_readers.py` | 공통 reader (chat_steps · events_steps …) |
| `gui_rules.py` | GUI-360 읽기 · 컨트롤 목록 (`@[l,t,r,b]`) · 데스크톱 규칙 |
| `action_parse.py` | 형식 중립 action parser |
| `text_fields.py` | 행에서 텍스트 뽑기 (eval_units 가 씀) |
| `eval_units.py` · `e_fields.json` | Rule · Judge 공통 단위 (step · episode · record, input_hash, E 역할 · 근거 열) |
| `judge_v2.py` | **Judge v2** (`prepare` · `mock` · `invalid` · `score`) |
| `stage3_judge.py` | Judge API 호출 (`call`, 이미 받은 uid 건너뜀). v1 모듈 `stage3_pick` · `stage3_traj` 를 아직 import 함 (정리 보류, 12/30 하영님) |
| `rule_check.py` · `judge_check.py` | 사내 결과 점검 md |
| `estimate_full.py` | 10행 시험 × Stage 1 행 수 → 전체 Judge 요청 · token · 시간, Rule 시간 예상 (파일만 읽음) |
| `eval_config.json` | v2 의 숫자 · Judge 설정 (lenient_format · exclude_datasets · max_tokens · budget) |

### 2.1 `data_loader.py`
- `scan_root(root)` → `[{id, path, category, downloading}]`. `.cache/huggingface/download/**/*.incomplete` 가 있으면 받는 중.
- `splits(path)` → `{split: [files]}`. 우선순위 save_to_disk 폴더 > `.parquet` > `.arrow` > `.jsonl/.json`. `.cache` 는 뺀다.
- `iter_rows(files, limit)` — **메모리 주의 지점**:
  - parquet: pyarrow `iter_batches(columns=가벼운 열)`. **binary · 이미지 struct 열은 아예 읽지 않고** `"<bytes skipped>"` 로 채운다
    (12/11 수정. 그전엔 스크린샷 1GB parquet 에서 사내 실행이 죽었다). pyarrow 가 없으면 `datasets` streaming.
  - arrow / save_to_disk: `select(range(limit))` 먼저, 그다음 Image 열 `decode=False`.
  - `.json` 1GB 초과 → `ValueError` (통째로 읽어야 하므로). `.jsonl` 은 줄 단위.
  - bytes 는 `_slim` 이 `"<bytes N>"` 로 바꾼다. Stage 1 의 text_obs 는 `<bytes …>` 를 이미지로 센다.
- `count_rows`: parquet 은 메타데이터, jsonl 2GB 초과는 앞 64MB 로 추정.
- `new_run_dir(stage)` → `runs/<MMDD-HHMM>/<stage>` (같은 분이면 `-2`). `latest_run_dir(stage, need)` → 가장 최근.

### 2.2 `stage1_dataset_gates.py`
- 흐름: `main` → (`scan_root` 또는 `--list`) → `run()` → 데이터셋마다 `gate_one()` 
  (`local_meta` 로 50행 · 카드 읽기 → gate 4개) → 결과를 **바로** `stage1_partial.jsonl` 에 적고 행은 버림 →
  끝에서 duplicate gate (데이터셋 간 instruction 겹침) → `stage1_gates.json/.md`, `stage1_passed.txt`.
- gate 함수: `g_rights`(NC → fail, TRAIN_BAN 문구 → fail, 라이선스 없음 → hold), `g_benchmark`(`EVAL_BENCHMARKS` 와 겹치면),
  `g_text_obs`(AXTree · HTML · Android VH · a11y 표식이 없고 이미지뿐 → fail), `g_provenance`(1M token 미만 → hold),
  `g_duplicate`(instruction 겹침 ≥ 0.3 또는 FAMILY 정규식 → 뒤의 것 hold).
- 판정: fail 하나라도 → 제외, 아니면 hold 하나라도 → 보류, 아니면 통과. `--overrides` JSON 이 사람 결정을 덮어쓴다.
- CPU 배려: `--nice 10`(기본), `--rows 50`, `--resume`(죽으면 이어 하기), MemoryError → 보류로 두고 계속, 데이터셋마다 `gc.collect()`.
- 결과 폴더: `--out` 없으면 `runs/<MMDD-HHMM>/stage1`. `--resume` 만 주면 가장 최근 것을 이어 간다.

## 3. 지금 상태 (2026-12-28)

**12/30:** Judge 시험 p20e 까지 마침 (graded 86%). 코드 리팩터링으로 실행 경로 파일만 남김 (2절). `run_pipeline.py` 로 Rule · Judge 를 한 명령으로. 첫 전체 실행 (`--workers 6`, 표본 없이) 에서 사내 CPU 서버가 메모리 부족으로 멈춤 → Rule 이 데이터셋을 조각씩 읽고 바로 파일에 쓰도록 고침. 멈춘 원인은 입출력 (하영님: 사내 컨테이너는 입출력이 아주 크면 내려감). 메모리 (조각 읽기 · Judge 흘려 읽기) 와 입출력 (`--no-call` 본문 안 씀 · 임시 조각 로컬 · 데이터셋별 입출력 로그) 을 줄임. 다음은 새 컨테이너 (CPU 4, 28GiB) 에서 `--workers 2 --no-call` 전체. MT-Mind2Web 단독은 최대 1.3GB. 멈추기 전 63개 데이터셋만으로 Judge 요청 45만+ → 전체 Judge 범위 결정 필요.

- **사내 adapter-check (12/29 밤):** T valid 52 · partial 4 · failed 2, E valid 20 (전부), S 18 · 1. 남은 T: WPRM · lamshiu (failed, 유형 결정 대기), WebCoT obs 79% (planner 차례, 정상), psai obs 20% (event 안 tree 드묾), isaiahbjork mind2web obs 0% (관찰 없음, S 후보), mind2web-utg instruction 0% (과제 없음). 다음 = Rule v2 → Judge prepare → mock → score → cross_v2 사내 실행.
- **join 세 가지 (12/29 저녁):** 키 (webchain traces), 같은 폴더 json (Reduced-A11y metadata), 같은 압축 안 파일 (WebSRC 페이지 html). 모두 data_files → row_filter 로 실려 읽기 경로 공통. pytest 88.
- **peek-1229c (12/29 저녁):** 사내 T valid 49 · partial 6 · failed 3 (webchain 파일 glob · AutoDroid JSON 줄바꿈 고침 → 다음 실행에서 오를 것), E 18 · 1 · 1. pytest 86.
- **peek-1229b (12/29 오후):** 사내 adapter-check T valid 49 · partial 7 · failed 2, E 16 · 2 · 2. 다른 파일 열 붙이기 (`join`, webchain), E `files`, neulab · WebEvolver 중복 · 다른 target 파일 제외, peek `--fail-only` · `--show`. pytest 82. 다음은 `--preset v2-check3 --fail-only`.
- **peek-1229 (12/29):** parser 공통 형식 (태그 action · tool_call · OpenHands XML · 메서드 script · 좌표 dict) 과 adapter 15곳 · E 설정 6개 고침, pytest 76. 남은 확인은 `peek_rows.py --preset v2-check2 --all-files`, 유형 재검토 5개는 하영님 결정 (DECISIONS 12/29).
- **사내 adapter-check-v2 (12/29):** T 35/17/6 · E 9/2/9 · S 18/1/0. parser (browser-use) · validator (이미지 관찰) 편향 고침, 나머지는 `peek_rows.py --preset v2-check` 결과 대기 (DECISIONS 12/29).
- **Phase 2–4 (12/28 하영님 요청): Rule v2 · Judge v2 · 교차표 · 다양성 · viewer.** 보고서 `docs/phase2-4-eval-v2.md` (구조 · 파일별 변경 · 예전/새 정책 · 사내 명령 · 결과 읽는 법). 새 스크립트 `rules_v2.py` → `judge_v2.py` → `cross_v2.py`, 숫자는 `eval_config.json` 에만. 유료 호출 · 전체 재채점 · 기존 runs 변경 없음. mock 으로 end-to-end 확인, pytest 62. 사내 실데이터 실행 전. 기존 Stage 2 · 3 는 그대로 돈다 (T 인데 adapter 없음만 N 대신 `hold_adapter`).

- **이미지 GUI 데이터를 `download_datasets.py` 에 넣음 (12/28, 하영님 결정).** `gui-image-traj` 19개 · `gui-image-ground` 24개, 이미지 포함, `--category gui-image` 로만 받음. 계획 합계 8,540GB. 사내에서 아직 안 받음. Stage 1 · 2 adapter 없음. `DECISIONS.md` 12/28.

- **Phase 1 (12/28 하영님 요청): 유형 T/E/S/X · 파일 선택 · adapter · step 매핑.** 보고서 `docs/phase1-types-adapters.md`. 유형 설정 `scripts/dataset_types.csv` (113개) 로 Stage 2 경로를 고른다. MT-Mind2Web step 귀속 버그를 고쳤고 Stage 2 레코드는 step 단위 (source_uid · step_uid · turn · action). adapter 오류 · 근거 없음은 평가 보류 (등급 아님). Stage 3 는 같은 파일 · 위치 · adapter 로 같은 step 을 읽는다. 사내 실데이터 확인 전 (TODO "Phase 1 뒤").

- **viewer 데이터셋 표에 trajectory 칸 (12/28 하영님):** trajectory / 아님 (추정) / 모름 + 필터.
- **규칙 이름 R → B (browser-use) · N 데이터셋 판정 (12/28 하영님).** 규칙 묶음은 B · G · N. 예전 결과의 R 이름은 viewer · Stage 3 가 읽을 때 B 로 바꾼다. N 데이터셋도 사용 / 보류 판정을 받는다 (예전엔 늘 "보류 (trajectory 아님 후보)"). summary 에 `rule_set`.

- **이미지 있는 GUI 데이터 조사 (12/24, 하영님 요청).** `docs/gui-image-datasets-survey.md`: 지금 목록과 안 겹치는 trajectory 21개 · grounding 20여 개 · 빼야 할 것 · 이미 받은 데이터셋의 이미지 판. 받기 전 하영님 결정 대기 (`TODO.md`).

- **no-action LLM 판정 (12/24).** Stage 2 N 데이터셋의 표본은 `SYSTEM_N` (p1 진짜 환경 · p2 구조 · p3 쌍 · p4 과제 + kind · problem) 으로 판정, 점수 = p 평균 ×20. prepare 기본. report 5절 · cross viewer "판정" 선택. 사내 시험 호출 전.

- **B · G · N 규칙 묶음, N6–N11 (12/24 하영님, 12/28 R → B).** B = browser-use, G = GUI agent, N = action 없는 데이터 (페이지 · HTML · 화면 · 과제 · QA). N 에 환경 내용 없음 −20 · 잘림 −20 · boilerplate −10 · 거의 중복 −10 · 쌍 불일치 −20 · 32K 초과 기록만을 더함 (`stage2_generic.py`). 사내 Stage 2 를 N 데이터셋만 다시 돌려야 반영. lclan · webchain 은 trajectory 인데 adapter 가 없어 N 으로 감 → adapter 대기.

- **Stage 3 prepare 가 adapters.json · 자동 adapter 를 안 읽던 버그 고침 (12/24).** adapter 데이터셋 ≈35개가 raw 모드로 판정됐다. 다시 prepare · call 해야 반영 (하영님 결정 대기).

- **cross table viewer (12/24).** `cross_viewer.html` 로 report 의 cross table 칸마다 표본을 본다. `python scripts/viewer_server.py` → `http://localhost:8765/cross_viewer.html?dir=<stage3 traj 폴더>`. 가짜 데이터로만 확인.

- **GUI-360 전체 Stage 2 (12/24 사내).** 105,368행, drop 2.4%, 남은 평균 96.19 → 사용. agentnet-success 는 메모리 부족이라 CURRENT 가 안 바뀜. resume 의 B9 사전이 작던 문제 고침. `DECISIONS.md` 12/24.

- **GUI 규칙 G1–G13 · GUI-360 adapter (12/23).** GUI 는 R 대신 G 규칙 (`gui_rules.py`). GUI-360 은 G1–G13 전부, Android 는 예전 G1–G4 를 G2–G7 로 옮김. 점수는 초안. `SCORE-RULES.md` 1-3절.

- **runs 폴더 구조 (12/23).** `runs/<실행>/stage2/<MMDD-HHMM>[-label]/stage3/…` + `runs/<실행>/CURRENT` (`--stage2 latest`). 예전 구조는 `runs_layout.py` 로 옮김. `stage1-2-run.md` 참고.

- **Stage 2 `--only` · `--resume` (12/23).** 사내 12/23 Stage 2 재실행에서 큰 두 데이터셋이 300초 시간 초과로 빠짐 → 같은 폴더에 두 데이터셋만 다시 돌려 합치는 옵션 (`stage1-2-run.md`).

- **review 등급 없앰, B9-f → −20 (12/23).** Stage 2 등급은 A/B/C/drop. 사내에서 Stage 2 를 다시 돌려야 반영된다. 다시 돌리면 trajectory 표본 (pick) 도 바뀌므로, 이미 받은 v4 답은 예전 Stage 2 기준 규칙 등급과 비교된다.

- **LLM step 점수 (12/23).** `report` 가 step 마다 `llm_score` (0–100) · `llm_score_grade` (A/B/C/drop, drop = q3 = 0 만 (12/23 q1 = 0 뺌)) · `llm_drop_reason` · `train_action` 을 적고, `stage3_traj.md` 0절에 규칙 등급 × LLM 점수 등급 표, `cross_rule_llm_steps.csv · cross_rule_llm_traj.csv` 에 같은 숫자. 사내 v4 실행(trajectory 118,037개, 12/22 응답 93,606개 시점 평균 입력 3,242 · 출력 453 token · 9.2초)이 끝나면 report 만 다시 돌리면 된다. 가짜 데이터로만 확인.

- **Stage 3 trajectory 판정 v4 (12/21).** 파트장 피드백으로 모든 등급을 trajectory 단위 5% 표본으로 판정한다 (`stage3_traj.py`, `stage3-llm-judge.md` 11절). 가짜 데이터 + 가짜 API 로만 확인, 사내 실행 전. 12/18 사내에서 v3 step 판정을 후보 171,743행에 돌렸다 (약 17시간 예상, `--workers 16`).
- **B3-d 치명 → −20 (12/21).** go-browse 실패 run 이 drop 대신 B. 사내에서 Stage 2 를 다시 돌려야 반영된다.

- **Stage 2 viewer 규칙별 표 (12/17).** 상세 페이지가 데이터셋마다 모든 규칙(B1–B13, GUI 면 G1–G4, generic 이면 N1–N5)을 통과 · 걸림 · 0건 케이스 · 판단 안 한 행 · 안 돈 이유와 함께 보인다. 이유는 `stage2_summary.jsonl` 의 `rules_not_run` (이제 모든 데이터셋에 채워짐). 예전 결과는 "이유 기록 없음" 으로 보인다.

- **Stage 3 설계 갱신 (12/16).** 판정 모델은 GPT-6 API, 후보 행만 판정, classifier 는 보류. `stage3-llm-judge.md` 0절에 흐름 그림을 넣고 review · 확신도에 맞췄다. Stage 3 코드: 후보 고르기(`stage3_pick.py`), 후보 보기(`stage3_viewer.html`), step 판정(`stage3_judge.py`, 12/17, 실제 GPT-6 로는 아직 안 돌림). 고침(4절) · episode 판정은 아직 없다.
- **12/15 사내 전체 실행 (1차 릴리즈 기준).** `s2-20261215-122528` 가 약 15분에 끝났고 시간 초과 · ADAPT-ERR 는 없었다.
  - **사내 코드와 맞춤 끝 (12/16).** 사내 commit `d505212` 이후 코드(N1–N5 generic, 병렬 `--workers`, `count_tokens.py`, `viewer_server.py`, 22개 더 늘어난 `adapters.json` 등)를 하영님이 붙여 넣은 파일로 반영했다. 사내는 업로드·push 가 막혀 있어 앞으로도 붙여 넣기로 맞춘다. 고치기 전에 사내 파일이 더 새로운지 먼저 묻는다.
  - 사내 diff 기준: 사내 `main` = `63cda9d` (태그 `stage2-v1`) 를 `upstream` (= 이 저장소) 과 비교했고, 사내가 본 `upstream/HEAD` 는 `ceb01e3` 였다.
  - 로그에서 찾은 문제(B9-f 오탐, B2-d 파싱, 중복 데이터셋, 집계 버그)는 하영님 결정으로 다음 릴리즈에 고친다. 목록은 `TODO.md`.

- **12/15 확신도 · review 등급.** `row_rules_sim.REVIEW_CASES` (지금 B9-f) 는 규칙 함수가 여전히 CRIT 를 돌려주지만 Stage 2 `case_record` 가
  `critical=False, review=True, points=0` 으로 바꾸고 행 등급을 `review` (가중치 0) 로 둔다. 확정 치명이 같이 걸리면 drop 이 이긴다.
  schema `stage2.v2`. 워크플로우 그림은 `docs/flow-diagram.md` (Stage 2 ↔ 3 반복). 가짜 폴더 시험: nnetnav-live A 264 · review 23 · drop 13.

- 코드는 이 저장소(`main`). 하영님이 사내 서버에서 `git pull` 해서 돌린다. 마지막으로 확인한 사내 실행(12/11): Stage 1 은
  120개 중 통과 17 · 보류 95 · 제외 8 (오래된 코드 기준, 그 뒤 license · csv · 다른 형식 파일 확인을 고침 → 다시 돌린 결과는 못 봤다).
  Stage 2 `--draft` 는 돌았고 adapter 없는 데이터셋이 약 100개였다 (그 뒤 자동 추정을 넣었다).
- **파일 지도 변경 (12/11, 아래 2절 표 이후):** `stage2_adapters.py`(설정 기반 일반 adapter), `adapters.json`(데이터셋별 설정),
  `stage2_autoconfig.py`(adapter 자동 추정), `stage1_viewer.html` · `stage2_viewer.html`(결과 보기), `data_loader.py` 에 csv/tsv · 큰 json 앞부분 ·
  다른 형식 파일 읽기(`alt_files`) 추가. Stage 2 는 `score` · `check` · `autoconfig` · `precision` 명령.
- **12/13 사내 `--draft` 가 B9 사전 만드는 단계에서 48분 넘게 멈췄다** (로그가 "adapter 없음 88개" 줄에서 끝). 수정: 사전 읽기가 `--draft`/`--limit` 를 따르고,
  데이터셋별 시간 제한 `--dataset-timeout`(기본 300초) · 진행 로그 · `--nice` 10 을 넣었다. **수정판 draft 는 8분 만에 끝났다** (24개 점수, 88개는 adapter 없음).
  그 로그에서 나온 의심 사항은 TODO.md 맨 위.
- 자동 시험은 없다. 아래 5절의 가짜 폴더 실행으로 확인한다.

---

- **파일 지도 변경 (12/16):** 추가 `count_tokens.py`(유효 토큰 수), `text_fields.py`(텍스트 열 고르기), `stage2_generic.py`(N1–N5), `viewer_server.py`(viewer 가 서버 파일을 읽음). 12/17 추가 `stage3_judge.py`(GPT-6 판정), `stage3_viewer.html`(후보 보기, `viewer_server.py` 에 원본 행 읽는 `/row` 추가), `token_table.py`(이미 만든 token_counts · stage2_summary jsonl 로 종류별 토큰 표, 데이터셋은 안 읽음).
- **사내 ↔ 저장소 맞추는 법 (12/17 하영님과 정함).** 이 저장소가 기준이다. 사내는 merge 하지 않는다: `git status --short` 로 바뀐 파일을 붙여 넣어 받아 이 저장소에 커밋 → 사내는 `git fetch upstream && git reset --hard upstream/main`. enterprise GitHub 는 복사본으로만 (`git push enterprise upstream/main:main --force`). 사내 로그(`*.log`)는 `.gitignore`.

## 4. 다음에 할 일

`TODO.md` 를 본다 (우선순위 · 하영님 결정 대기 · 사내 로그가 필요한 것 구분). 작업을 끝내면 `TODO.md` 와 이 문서 3절을 갱신한다.

---

## 5. 이 세션에서 시험하는 법

12/30 리팩터링으로 `tests/` 와 시험용 가짜 폴더 도구 (`make_test_root.py`) 를 지웠다. run_pipeline 을 만들 때는 f3ebeca 의 tests 를 scratchpad 로 꺼내 지운 모듈과 함께 돌렸다 (109 + 파이프라인 = 따로 돌린 결과와 같은지 3개, 112 passed). 조각 읽기 (12/30) 는 조각 1 · 3 · 5 행 · 글자 수 상한 · 흩어진 episode 시험을 더해 114 passed. 지금은 `python -m py_compile scripts/*.py` 와
각 CLI `--help` 로만 확인하고, 동작 확인은 사내 로그로 한다. 지우기 직전 tests 는 git 기록 (커밋 f3ebeca) 에 있다
(지운 뒤 코드에 그대로 돌리면 95 passed, 실패 2 는 지운 파일을 참조하는 것).

---

## 6. 지켜야 할 것

- **커밋 · 푸시:** PR 만들지 않는다. 기본 브랜치 `main` 에 바로 푸시한다 (`git pull --no-edit origin main` 후). 하영님이 사내 서버에서 이 저장소를 pull 해서 쓴다.
  커밋 메시지는 `moe: …` 한국어 한 줄 + 세션이 주는 trailer.
- **보안:** 비밀번호 · 토큰을 붙여 넣거나 커밋하지 않는다(마스킹 `***`). Cloudflare 토큰은 환경 secret 에만.
  데이터셋 조사 사이트는 pages.dev 링크만 공유하고 개인 도메인은 노출하지 않는다. 재배포는 요청할 때만.
- **워크로그와 섞지 않기:** 데이터 로그의 서버 경로 등은 월간 워크로그(worklog_agent 저장소)에 넣지 않는다.
- **응답 스타일:** 하영님이 영어로 쓰면 영어로 답하고, 실제 오류가 있으면 먼저 `✏️ Better English:` 로 고쳐 준 뒤
  짧은 문장(caveman 스타일)으로 답한다. 한국어로 쓰면 한국어로. 하영님이 "stop caveman" 하면 끈다.
- 사내 실행은 **CPU · 공유 서버**다. 메모리 · CPU 를 많이 쓰는 방식(전체 로드, 병렬 다수)을 기본값으로 두지 않는다.
- 하영님이 규칙 · 임계값을 정한 것(B10–B12 보류, 점수 임계값, WebArena 평가 안 함)은 묻지 않고 바꾸지 않는다.

## 7. 관련 문서

- **`SCORE-RULES.md`** — 점수 규칙 기준
- `RULE_V2.md` · `JUDGE_V2.md` — v2 설계 원문
- `DECISIONS.md` · `TODO.md`
- 옛 문서 (row-filter-rules · stage3-llm-judge · score-sheet 등) 는 12/30 에 지웠다. git 기록에 있다.

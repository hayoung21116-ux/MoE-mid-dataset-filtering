# Stage 1 · 2 스크립트 실행과 출력 형식 (2026-12-10)

이미 받아 둔 데이터셋(사내 환경)에 Stage 1 gate 와 Stage 2 행 점수를 차례로 돌리고, 로그와 표본으로 규칙을 검증한다.
네트워크는 쓰지 않는다. 규칙 설명은 `row-filter-rules.md`, 케이스 점수는 `rule-case-scoring.md`.

| 파일 | 하는 일 |
|---|---|
| `scripts/data_loader.py` | 받아 둔 폴더 읽기 (save_to_disk · parquet · arrow · jsonl · json). 목록 파일 형식 |
| `scripts/stage1_dataset_gates.py` | 데이터셋 gate 5개 → 통과 · 보류 · 제외 |
| `scripts/stage2_row_scores.py` | `score`: 모든 행에 케이스 점수 · `precision`: 사람이 채운 표본으로 규칙 precision |
| `scripts/row_rules_sim.py` | 규칙 · 케이스 · adapter 본체 (Stage 2 가 가져다 씀) |

## 실행

```bash
# 0. 목록 파일 (한 줄에 하나. path 가 없으면 --data-root/<owner>/<name> 을 찾는다)
cat datasets.txt
# stanfordnlp/nnetnav-live        path=/data/hf/stanfordnlp/nnetnav-live
# ckg/AndroidControlParsed-20k    path=/data/hf/ckg__AndroidControlParsed-20k   family=androidcontrol
```

```bash
# 기본: 사내 폴더를 훑는다 (<root>/browser-use/<owner>__<name>, <root>/gui-agent/<owner>__<name>)
python scripts/stage1_dataset_gates.py --data-root /group-volume/lit/data/MoE_mid-training
# → runs/<MMDD-HHMM>/stage1/ (예: runs/1211-1105/stage1). 실행한 폴더 기준. 같은 분이면 runs/1211-1105-2/
# 죽으면 같은 명령에 --resume → 가장 최근 runs/*/stage1 을 이어 감
```

- 폴더 이름 `owner__name` 을 HF id `owner/name` 으로 읽는다. 폴더(browser-use / gui-agent)는 결과의 `category` 로 남고, Stage 2 의 `domain`(browser / gui)이 된다.
- 아직 받는 중인 폴더(`.cache/huggingface/download` 아래 `*.incomplete`)는 건너뛰고 로그에 남긴다 (`--include-downloading` 으로 검사).
- **CPU 서버에서 가볍게:** 데이터셋을 하나씩 읽고 첫 행(`--rows`, 기본 50)만 본 뒤 버린다. 긴 문자열은 5만 자까지만 남긴다.
  `--nice 10`(기본)으로 CPU 우선순위를 낮춘다. 1GB 넘는 `.json`(통째로 읽어야 함)은 건너뛰고, 2GB 넘는 `.jsonl` 은 줄 수를 앞 64MB 로 추정한다.
  parquet 은 이미지 · binary 열(HF Image 포함)을 **읽지 않고** `<bytes skipped>` 로 표시한다 (스크린샷 1GB 파일도 메모리 수십 MB). pyarrow 가 없으면 `datasets` streaming 으로 읽는다 (전체 arrow 변환 없음).
  데이터셋마다 끝나면 `stage1_partial.jsonl` 에 적으므로, 중간에 죽으면 같은 명령에 `--resume` 을 붙여 이어 간다. 로그에 데이터셋마다 걸린 시간 · 최대 메모리가 찍힌다.
- 훑은 목록은 `datasets_scanned.txt` 로 남는다. 일부만 다시 돌릴 때 `--only <id 일부>` 또는 `--list datasets_scanned.txt`.
- 읽을 수 있는 형식(parquet · arrow · jsonl · json · save_to_disk)이 없으면 보류로 두고, 폴더에 있는 파일 종류를 이유에 적는다 (예: `.h5 2`, `.zip 12`).

```bash
# 시험: 데이터셋마다 앞 2,000행만
python scripts/stage2_row_scores.py score --stage1 latest --limit 2000
# → 같은 실행 폴더의 runs/1211-1105/stage2/ (이미 있으면 stage2-HHMMSS/)
```

```bash
# 본 실행: 전체 행. Stage 1 통과 + 보류 데이터셋을 점수 매김 (제외는 뺌). 통과만 하려면 --only-passed
# 큰 데이터셋(agentnet-success-v1 · GUI-360 등)은 기본 300초에 못 끝나므로 --dataset-timeout 10800
python scripts/stage2_row_scores.py score --stage1 latest --workers 4 --dataset-timeout 10800
```

### runs 폴더 구조 (12/23)

```
runs/<Stage 1 실행>/
  stage1/
  stage2/<MMDD-HHMM>[-label]/        Stage 2 실행마다 하나 (--label r9f → 1223-1443-r9f, --draft → …-draft)
    stage3/traj-v4-<MMDD-HHMMSS>/    trajectory 판정 — 표본을 뽑은 Stage 2 아래
    stage3/pick-v3-<MMDD-HHMMSS>/    step 판정 후보 + judge-*/
  CURRENT -> stage2/<…>              --stage2 latest 가 고르는 Stage 2
```

- Stage 2 가 **깨끗이 끝나면** (초안 · `--limit` 아님, 시간 초과 · 메모리 부족 · 오류인 데이터셋 없음) `CURRENT` 가 자동으로 그 폴더를 가리킨다. 아니면 그대로 두고 로그에 이유와 resume 명령을 적는다. resume 으로 빠진 데이터셋을 채우면 그때 바뀐다.
- 직접 정하기: `python scripts/stage2_row_scores.py set-current runs/<실행>/stage2/<폴더>`
- 예전 구조 옮기기: `python scripts/runs_layout.py plan --run runs/<실행>` 으로 보고 `apply` 로 옮김 (폴더만 rename, Stage 3 가 어느 Stage 2 에서 뽑혔는지는 그 로그에서 읽음).

```bash
# 일부 데이터셋만 다시 돌려 이미 있는 Stage 2 폴더에 합치기 (12/23: 시간 초과로 빠진 데이터셋)
python scripts/stage2_row_scores.py score --stage1 latest --dataset-timeout 10800 \
    --resume runs/<실행>/stage2/<MMDD-HHMM[-label]> --only "gui-wm/agentnet-success-v1,vyokky/GUI-360"
# → 그 폴더의 stage2_rows.jsonl · stage2_summary.jsonl · verify_samples.csv 에서 두 데이터셋만 바뀐다.
#   R9 사전은 전체 실행과 같은 데이터셋으로 만들어 점수가 같다. summary 에 type=resume 줄이 더해지고 로그는 이어 쓴다.
```

```bash
# verify_samples.csv 의 check 열을 o / x 로 채운 뒤
python scripts/stage2_row_scores.py precision runs/1211-1105/stage2/verify_samples.csv
```

- Stage 1 보류는 사람이 보고 `--overrides overrides.json` 으로 정한 뒤 Stage 1 을 다시 돌린다 (형식은 스크립트 맨 위).
- 데이터셋 하나가 크면 `--sample-episodes 2000 --seed 0` (episode 단위 무작위)로 먼저 본다.
- 필요한 것: Python 3.10+. parquet 은 `pyarrow`, save_to_disk · arrow 는 `datasets`. jsonl · json 은 표준 라이브러리만.
- adapter 가 없는 데이터셋은 점수를 매기지 않고 로그 · summary 에 `adapter 없음` 으로 남긴다 (지금 adapter 9개: `row_rules_sim.DATASETS`).

## 로그 (규칙 검증에 쓰는 것)

| 로그 | 줄 | 볼 것 |
|---|---|---|
| `stage1.log` | 데이터셋마다 읽은 경로 · split · 행 수 · 카드 길이, gate 5개 상태와 **걸린 이유 문자열** | 보류 · 제외 이유가 맞는지 (예: `카드에 학습 금지 문구: training_policy: blocked`) |
| `stage2.log` | 데이터셋마다 등급 개수 · 치명 비율 · 판정, 케이스마다 개수 · 비율 · 예시 한 줄 | 너무 많이 걸린 케이스 (예: `R13-d n=179 59.7%`) |
| `stage2.log` WARNING | `-ERR` (규칙 코드 오류), `ADAPT-ERR` (형식을 못 읽음), adapter 없음 | 오류는 멈추지 않고 0점으로 남긴다. 케이스마다 앞 3개만 로그에 찍고 개수는 summary 에 |
| `precision.md` | 케이스마다 확인 수 · 맞음 · precision · 조치 | precision < 80% → 규칙 고침, A-sample 놓친 비율 > 10% → 새 케이스 |

## 출력 1: `stage2_rows.jsonl` (행 하나에 한 줄, 자세히)

| 필드 | 예 | 뜻 |
|---|---|---|
| `uid` | `stanfordnlp/nnetnav-live:train:00000176` | **고유 id**. `<dataset>:<split>:<원본 행 번호 8자리>`. 사람이 읽을 수 있고 원본 행을 바로 찾는다. 같은 파일이면 실행마다 같다 |
| `dataset` · `split` · `row_idx` | | uid 를 나눈 값 (join · 필터용) |
| `source_id` | `openweb_4319` | 데이터셋 원래 id (있으면) |
| `episode_id` · `step` | `openweb_4319`, `3` | episode 단위로 묶거나 뽑을 때 |
| `row_sha1` | `eec86bbf097ff02d` | 행 내용 hash. 원본 파일이 바뀌었는지, 같은 행이 다른 데이터셋에도 있는지 확인 |
| `domain` | `browser` / `gui` | 점수표 종류 |
| `rules` | `[{"rule":"R1","case":"R1-d1","points":null,"critical":true,"review":false,"confidence":"확정","note":"추론이 끊김"}, ...]` | 걸린 케이스 **전부** (0점 `-a` 포함 → 규칙이 돌았다는 기록). 치명이면 `points: null`, `critical: true`. `confidence` = 확정 / 휴리스틱 / 의심. 의심 케이스는 `review: true`, `critical: false`, `points: 0` |
| `not_applied` | `["R2"]` | 이 데이터셋에 거는 규칙인데 이 행에는 해당 없음 (N/A) |
| `penalty` · `score` | `-20`, `80` | 감점 합, `100 + 감점` (최소 0) |
| `grade` | `A` / `B` / `C` / `review` / `drop` | 확정 치명 하나라도 → drop. 그다음 의심 케이스가 있으면 → review (Stage 3 확인 대기). 나머지 A ≥ 90, B ≥ 70, C < 70 |
| `critical_cases` | `["R1-d1"]` | drop 이유 |
| `weight` | `1.0` / `0.5` / `0` | 섞을 때 가중치 (review 는 확인 전까지 0) |
| `schema` · `run_id` | `stage2.v2`, `s2-20261210-115921` | 어느 실행 · 어느 형식인지 (다시 돌린 결과와 비교) |

## 출력 2: `stage2_summary.jsonl` (요약, `type` 으로 구분)

| `type` | 몇 줄 | 주요 필드 |
|---|---|---|
| `run` | 1 | `run_id`, `git_commit`, `argv`, `started` · `finished`, `eval_benchmarks`, `paused_rules`, `grade_thresholds`, `weights`, `datasets` — 어떤 설정으로 돌렸는지 |
| `dataset` | 데이터셋마다 | `rows_scored`, `rules_applied`, `grades` {A,B,C,review,drop}, `drop_rate`, `review_rate`, `review_cases`, `mean_score_kept`, `kept_rows_AB`, `top_critical`, `errors`, `g1_unnamed_rate`, `sample_mode`, **`decision`** (사용 / A · B 만 / LLM 검사 / 보류), `hold_reasons` |
| `case` | 데이터셋 × 케이스마다 | `rule`, `case`, `points`, `critical`, `confidence`, `review`, `n`, `rate_in_rule`, `rate_all`, `example_uids` (5개), `example_notes` |

jsonl 하나에 세 종류를 넣은 이유: 한 실행의 결과가 파일 하나로 끝나고, `type` 으로 걸러 pandas 에 바로 넣을 수 있다
(`pd.read_json(f, lines=True).query("type == 'case'")`).

## 출력 3: `verify_samples.csv` (사람이 확인)

케이스마다 무작위 20행(`--verify-k`)과, 어떤 규칙에도 안 걸린 A 행 40행(`A-sample`)을 뽑는다.
열: `uid, dataset, rule, case, points, note, instruction, action, obs_excerpt, check, memo`.
`check` 에 o (판정이 맞음) / x (틀림)를 적는다. A-sample 의 x 는 "규칙이 놓친 나쁜 행". Excel 에서 열 수 있게 UTF-8 BOM 으로 쓴다.

## 테스트 데이터에서 확인한 것 (2026-12-10)

HF 앞 300행 캐시를 폴더 형식으로 바꿔 돌렸다 (데이터셋 16개).
- Stage 1: 통과 4 · 보류 9 · 제외 3. WebLINX (NC 라이선스), rmems (`training_policy: blocked`), Mobile3M (이미지뿐)이 제외됐다.
  300행만 있어 대부분 `< 1M token` 으로 보류된다. 전체 데이터에서는 풀린다.
- Stage 2: 등급 개수가 `rule-case-scoring.md` 의 시뮬레이션 표와 같다 (예: nnetnav-live A 264 · drop 36. 12/15 부터는 그중 R9-f 23행이 review 로 → A 264 · review 23 · drop 13).
- parquet 읽기는 pyarrow 26 으로 시험했다 (이미지 struct 열 400MB 파일: 메모리 875MB → 74MB). save_to_disk 는 `datasets` 가 없어 **시험하지 못했다**. 사내 환경에서 `--limit 100` 으로 먼저 확인할 것.

## 새 데이터셋을 Stage 2 에 붙이기 (adapters.json)

코드를 고치지 않고 `scripts/adapters.json` 에 항목 하나를 추가한다. 필드 지정법은 `scripts/stage2_adapters.py` 머리말.
형식이 두 가지다: **chat**(`messages` · `conversations` 같은 메시지 목록) · **flat**(열마다 instruction · 관찰 · action 이 따로).

1. 붙이기 전에 열 이름을 본다: `python stage2_row_scores.py check <id> --stage1 runs/.../stage1/stage1_gates.json`
   (adapters.json 에 없으면 첫 행의 열 이름을 보여 준다)
2. `adapters.json` 에 항목 추가 (`instruction` · `obs` 는 필수, `action` · `history` 는 선택, `obs_kind` 는 `ax` 또는 `html`).
3. 같은 `check` 를 다시 돌려 instruction · obs · action 이 제대로 읽혔는지, 걸리는 규칙과 케이스가 나오는지 본다.
   비어 있는 필드가 있으면 ⚠ 로 알려 준다.
4. `score` 는 adapters.json 을 자동으로 읽는다 (`--adapters 파일` 로 바꿀 수 있음).

기본으로 거는 규칙: R2 · R4 · R6 · R7 · R8 · R9, 그리고 `action` 을 지정했을 때만 R1
(action 이 안 읽히면 R1-d2 치명, `loose_regex` 로만 읽히면 R1-b −10). `"rules": [...]` 로 바꿀 수 있다.
R3 · R5 · R13 · GUI(G1–G4) 는 데이터셋별 코드라 설정으로는 안 붙는다. 새 형식(예: DOM JSON, Android VH)은 먼저 알려 주세요.

## 결과 보는 html

- Stage 1: `scripts/stage1_viewer.html` ← `stage1_gates.json` 또는 `stage1_partial.jsonl`
- Stage 2: `scripts/stage2_viewer.html` ← `stage2_summary.jsonl` (필수) + 선택으로 `stage2_rows.jsonl` · `verify_samples.csv` · `adapter_todo.jsonl`.
  데이터셋 표 · 케이스 전체 · 행 찾기 · adapter 없음 탭. `stage2_rows.jsonl` 은 줄 단위로 훑어서 큰 파일도 열린다.
- 둘 다 브라우저 안에서만 읽는다 (업로드 없음). 서로의 파일은 열 수 없다.

## adapter 자동 추정 (autoconfig)

`score` 는 adapter 가 없는 데이터셋을 만나면 열 이름 · 값 모양으로 `adapters.json` 항목을 **스스로 추정**하고
(`stage2_autoconfig.py`), 그 항목을 앞 30행에 실제로 돌려 본 뒤에만 쓴다. 끄려면 `--no-auto`.

| 상태 | 조건 | 처리 |
|---|---|---|
| `ok` | instruction · obs 가 표본의 90% 이상에서 읽히고 obs 에 AXTree · HTML 표식이 있음 | 자동으로 점수에 씀 (summary 의 `adapter_source: "auto"`, viewer 에 "자동" 표시). action 이 안정적으로 읽히면 R1 도 걺 |
| `review` | 일부만 읽힘 | 항목은 만들지만 쓰지 않음. 확인 후 adapters.json 으로 옮김 |
| `skip` | 어느 열에도 AXTree · HTML 이 없음 | trajectory 데이터가 아닐 가능성 → Stage 1 제외 후보 |

결과는 실행 폴더의 `adapters.auto.json` (항목) 과 `adapters.auto.md` (표). 따로 돌리려면:
`python scripts/stage2_row_scores.py autoconfig --stage1 latest --out adapters.auto.json`

주의: 자동 추정은 **추정**이다. 형식이 맞게 읽혀도 world-model 처럼 목적이 다른 데이터(다음 상태 예측 등)는 action 규칙이 맞지 않는다.
`ok` 로 쓴 것도 viewer 의 케이스 예시로 한 번은 확인한다. 못 읽는 형식(DOM JSON, tool-call transcript 등)은 `skip` · `review` 로 남는다.

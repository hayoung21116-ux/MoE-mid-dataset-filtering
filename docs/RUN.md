# 실행 안내

사내 서버(CPU · 오프라인 · 공유)에서 돌린다. 저장소 맨 위 폴더에서 실행한다. 결과는 `runs/<이름>/` 에 새로 만든다 (예전 runs 는 건드리지 않음).
채점 방식은 `SCORING.md`.

```
Stage 1  stage1_dataset_gates.py   데이터셋 단위 gate          → stage1_gates.json
Stage 2  rules_v2.py score         Rule v2 (코드 검사)          → rule/
Stage 3  judge_v2.py prepare       Judge 요청 만들기            → judge/requests.jsonl
         stage3_judge.py call      LLM 에 보내기 (과금)         → judge/responses.jsonl
         judge_v2.py invalid       형식 오류 응답 다시 받기
         judge_v2.py score         Judge 점수                   → judge/judge_units · judge_episodes
점검     rule_check.py · judge_check.py · estimate_full.py
```

`run_pipeline.py` 는 Stage 2 와 Stage 3 를 한 명령으로 묶은 것이다 (데이터셋마다 원본을 한 번만 읽는다).

---

## 0. 준비 (한 번)

```bash
git fetch upstream && git reset --hard upstream/main
```

**Judge 를 사내 Azure gateway 로 부를 때**
- 키 · 모델 · 주소는 `~/.bashrc` 의 환경 변수: `AZURE_GPT4o_API_KEY` · `AZURE_API_MODEL` · `AZURE_API_VERSION` · `AZURE_GPT4o_API_BASE`. 인자 · 파일에 키를 쓰지 않는다.
- `portforward_gpt.sh` 로 local proxy (`127.0.0.1:9090`) 를 연다. Judge 는 이 proxy 를 **셸의 `https_proxy` 보다 먼저** 쓴다 (셸의 일반 proxy 로 나가면 403 "전체차단 정책"). 포트가 닫혀 있으면 시작할 때 멈춘다.
- 다른 proxy: `--proxy http://host:port`. proxy 없이: `--no-proxy`.

**Judge 를 OpenAI 호환 서버 (vLLM · SGLang 으로 띄운 DeepSeek 등) 로 부를 때**
- `--api-type openai --base-url http://<host>:<port>/v1 --model <served name> --no-proxy`
- 키가 필요 없는 서버면 키 환경 변수에 아무 값: `export JUDGE_KEY=x` 후 `--key-env JUDGE_KEY`.
- JSON 모드를 모르는 서버면 `--no-json-mode`. 추론 모델이 `<think>` 로 길어지면 `--max-tokens` 를 늘린다.

연결 확인 (과금 1회):

```bash
python scripts/stage3_judge.py ping --api-type azure
python scripts/stage3_judge.py ping --api-type openai --base-url http://<host>:<port>/v1 --model <name> --key-env JUDGE_KEY --no-proxy
```

---

## 1. 한 명령으로 전부

Stage 1 은 데이터셋 목록이 바뀔 때만 다시 돌린다. 그다음 `run_pipeline.py` 하나로 Stage 2 · 3 · 점검 보고서까지.

```bash
# Stage 1 (이미 있으면 건너뜀)
python scripts/stage1_dataset_gates.py --data-root <데이터 폴더> --out runs/<날짜>/stage1

# Stage 2 + 3 + 점검
python scripts/run_pipeline.py --stage1 runs/<날짜>/stage1/stage1_gates.json --out runs/<이름> \
    --candidates --workers 3 --chunk-rows 200 --heavy-gb 5 \
    --api-type azure --judge-workers 4 --max-tokens 8000 --max-requests 5000
```

- 데이터셋마다: 원본 읽기 → 단위 → Rule 점수 → Judge 요청 → **바로 API 로 보냄**. 한 데이터셋의 요청을 보내는 동안 다른 데이터셋의 Rule 이 돈다. 즉 **이 명령 자체가 Stage 2 · 3 병렬**이다.
- `--max-requests` 가 없으면 보내지 않는다 (예산 안전장치). 다 쓰면 보내기만 멈추고 Rule · 요청 만들기는 끝까지 간다. 남은 요청은 4절처럼 `call` 로 이어 보낸다.
- 끝나면 `<out>/rule_check.md` · `<out>/judge_check.md` · `<out>/pipeline.log`.

출력:

| 위치 | 내용 |
|---|---|
| `<out>/rule/` | `units.jsonl` · `rule_steps.jsonl` · `rule_episodes.jsonl` · `rule_summary.jsonl` · `rule_v2.log` |
| `<out>/judge/` | `requests.jsonl` · `targets.jsonl` · `responses.jsonl` · `prepare_coverage.json` · `judge_units.jsonl` · `judge_episodes.jsonl` · `call.log` |
| `<out>/` | `rule_check.md` · `judge_check.md` · `pipeline.log` |

자주 쓰는 변형:

| 하고 싶은 것 | 덧붙일 것 |
|---|---|
| 시험 (데이터셋마다 표본) | `--sample 10 --scan-cap 1000` |
| 몇 데이터셋만 | `--only a/b,c/d` |
| Rule 만 | `--no-judge` (API 인자 불필요) |
| 요청 수 · token 만 먼저 | `--no-call` (요청 **본문은 쓰지 않음**, 수 · 글자 수만. 보내려면 같은 `--out` 에 `--resume --max-requests N` 으로 다시) |
| 과금 없이 끝까지 시험 | `--mock good` |
| 끊긴 뒤 이어서 | 같은 `--out` 에 `--resume` (Rule 은 다시, 받은 Judge 답은 다시 안 보냄) |
| 예전 답 재사용 | `--reuse <예전 judge/responses.jsonl>` (요청 uid 가 같으면 안 보냄) |
| Judge 를 데이터셋마다 N trajectory 만 | `--judge-per-dataset N` |
| DeepSeek 등 | 0절의 `--api-type openai ...` 인자 |

메모리 · CPU (4 CPU · 28GiB 공유 컨테이너):
- `--workers` 는 Rule 프로세스 수. 3 이하 권장. 큰 원본은 `--heavy-gb 5` 이상이면 따로 하나씩.
- `--chunk-rows` · `--chunk-mb` 로 원본을 조각내 읽는다. 메모리가 부족하면 둘 다 줄인다.
- `--judge-workers` 는 동시 API 요청 수 (CPU 를 거의 안 씀). 서버 한도만큼 올려도 된다. `--rpm` 으로 분당 상한.

---

## 2. Stage 별로 따로

같은 결과를 단계마다 끊어서 낸다. 실패한 단계만 다시 돌리거나, 단계마다 다른 서버 · 시간에 돌릴 때.

```bash
# Stage 2: Rule
python scripts/rules_v2.py score --stage1 <stage1_gates.json> --out runs/<이름>/rule \
    --candidates --workers 3 --chunk-rows 200 --heavy-gb 5 [--sample 10 --scan-cap 1000] [--only ...]

# Stage 3-1: 요청 만들기 (Rule 의 units.jsonl 이 대상. Rule 등급으로 거르지 않는다. 원본을 다시 읽어 hash 를 맞춘다)
python scripts/judge_v2.py prepare --rule runs/<이름>/rule --stage1 <stage1_gates.json> --out runs/<이름>/judge \
    --candidates [--per-dataset 20] [--reuse <예전 responses.jsonl>]

# Stage 3-2: 보내기 (먼저 --dry-run 으로 body 확인, --limit 20 으로 시험)
python scripts/stage3_judge.py call --requests runs/<이름>/judge/requests.jsonl \
    --api-type azure --workers 4 --max-tokens 8000 [--limit 20 --shuffle] [--dry-run]

# Stage 3-3: 형식 오류 · 문항 누락 응답을 빼고 다시 받기 (최대 2번)
python scripts/judge_v2.py invalid --judge runs/<이름>/judge
python scripts/stage3_judge.py call --requests runs/<이름>/judge/requests.jsonl --api-type azure --workers 4 --max-tokens 8000

# Stage 3-4: 점수
python scripts/judge_v2.py score --judge runs/<이름>/judge

# 점검
python scripts/rule_check.py  --rule runs/<이름>/rule  --out runs/<이름>/rule_check.md
python scripts/judge_check.py --judge runs/<이름>/judge --rule runs/<이름>/rule --out runs/<이름>/judge_check.md
```

- `call` 은 이미 받은 uid 를 건너뛴다. 끊기면 같은 명령을 다시 돌리면 이어서 보낸다.
- `invalid` 는 parser_error (형식 오류 · 문항 누락) 응답을 `responses.jsonl` 에서 옆 파일로 옮긴다. 그래서 다음 `call` 이 그것만 다시 보낸다. 2번 넘게 실패한 것은 parser_error 로 남는다 (지어서 채우지 않는다).
- 점수 숫자 (`scripts/eval_config.json`) 만 바꿨으면 다시 보내지 않고 다시 집계만:
  `rules_v2.py rescore --run <rule> --config <새 config> --out <새 rule>` · `judge_v2.py score --judge <judge> --config <새 config> --out <새 폴더>`.

---

## 3. Stage 2 와 Stage 3 를 병렬로

Judge (API 대기) 는 CPU 를 거의 안 쓰고 Rule (원본 읽기) 은 CPU · 디스크를 쓴다. 둘을 겹치면 전체 시간 ≈ 둘 중 긴 쪽.

**A. `run_pipeline.py` (권장)** — 1절 명령 그대로. 데이터셋 하나의 Rule 이 끝나는 즉시 그 요청을 보내기 시작한다.

**B. Stage 별 명령으로 겹치기** — 데이터셋을 묶음으로 나눠, 앞 묶음의 Judge 를 보내는 동안 다음 묶음의 Rule 을 돌린다.
(`judge_v2 prepare` 는 Rule 폴더가 끝나야 읽으므로 한 묶음 안에서는 겹치지 않는다.)

```bash
# 창 1: 묶음 1 Rule → 끝나면 묶음 2 Rule
python scripts/rules_v2.py score --stage1 <stage1_gates.json> --out runs/<이름>-g1/rule --candidates --workers 3 --only <묶음 1>
python scripts/rules_v2.py score --stage1 <stage1_gates.json> --out runs/<이름>-g2/rule --candidates --workers 3 --only <묶음 2>

# 창 2: 묶음 1 Rule 이 끝나면 (창 1 은 묶음 2 Rule 을 도는 중)
python scripts/judge_v2.py prepare --rule runs/<이름>-g1/rule --stage1 <stage1_gates.json> --out runs/<이름>-g1/judge --candidates
python scripts/stage3_judge.py call --requests runs/<이름>-g1/judge/requests.jsonl --api-type azure --workers 4 --max-tokens 8000
# 묶음 2 도 같은 순서. 각 묶음마다 2절의 invalid → call → score → 점검.
```

`run_pipeline.py --no-call` 은 요청 본문을 쓰지 않으므로 (사내 컨테이너의 쓰기 부담 때문) 그 결과를 `call` 로 보낼 수 없다. 보내려면 `--resume --max-requests N`.

**C. 데이터셋을 나눠 여러 프로세스** — 서버 · 사람이 여럿일 때. `--only` 로 겹치지 않게 나누고 `--out` 을 다르게 준다.

```bash
python scripts/run_pipeline.py ... --only a/b,c/d --out runs/<이름>-1
python scripts/run_pipeline.py ... --only e/f,g/h --out runs/<이름>-2
```

주의: 한 `responses.jsonl` 에 `call` 프로세스 두 개를 동시에 붙이지 않는다 (같은 요청을 두 번 보내 과금된다). 여러 Judge 서버를 쓰려면 C 처럼 폴더를 나눈다.

---

## 4. 예산 다 쓴 뒤 · 끊긴 뒤 이어 보내기

```bash
python scripts/stage3_judge.py call --requests runs/<이름>/judge/requests.jsonl --api-type azure --workers 4 --max-tokens 8000
python scripts/judge_v2.py invalid --judge runs/<이름>/judge
python scripts/stage3_judge.py call --requests runs/<이름>/judge/requests.jsonl --api-type azure --workers 4 --max-tokens 8000
python scripts/judge_v2.py score --judge runs/<이름>/judge
python scripts/judge_check.py --judge runs/<이름>/judge --rule runs/<이름>/rule --out runs/<이름>/judge_check.md
```

보내는 실행 (`--max-requests` 를 준 실행) 은 상한 밖 요청도 본문까지 `requests.jsonl` 에 쓰므로 위 명령으로 이어 보낼 수 있다. `--no-call` 실행은 본문이 없으니 `run_pipeline.py --resume --max-requests N` 으로.
`run_pipeline.py --resume` 은 Rule 을 처음부터 다시 돌린다. Rule 이 이미 끝났으면 위 명령이 빠르다.

---

## 5. 새 데이터셋 붙이기

1. `scripts/dataset_types.csv` 에 T (trajectory) · E (환경 원문) · S (보류) · X (제외) 를 적는다.
2. T 면 `scripts/adapters.json` 에 필드 (목표 · 관찰 · 행동) 를, E 면 `scripts/e_fields.json` 에 열 역할을 적는다. 형식은 `stage2_adapters.py` 머리말.
3. `run_pipeline.py --only <id> --sample 10 --scan-cap 1000 --no-call --out runs/<시험>` → `rule_check.md` 의 hold · 대표 행을 본다.
4. Judge 에서 뺄 데이터셋은 `eval_config.json` 의 `judge.exclude_datasets` (하영님 결정).

---

## 6. 전체 규모 · 시간 추정

10행 시험 (`--sample 10 --scan-cap 1000`) 을 Judge 까지 돌린 폴더에서, 데이터셋마다 요청 수 · token · 초를 Stage 1 의 `num_rows` 로 곱한다.

```bash
python scripts/estimate_full.py --stage1 <stage1_gates.json> --run runs/<시험> \
    --judge-workers 4 8 16 --caps 1000 2000 5000 10000 --out runs/<시험>/estimate.md
```

- `--caps`: 데이터셋당 행 상한을 두면 요청 · 시간이 얼마인지.
- Stage 1 `num_rows` 가 0 인데 시험에서 단위가 나온 데이터셋은 경고로 따로 적는다 (실제 규모는 더 크다).
- Rule 시간은 참고만 (10행 시험의 읽기 시간은 파일 열기 비용이 커서 부풀려진다).

---

## 7. 문제가 생기면

| 증상 | 원인 · 할 일 |
|---|---|
| Judge 전부 HTTP 403, 본문에 "전체차단 정책" | 셸의 일반 proxy 로 나감. `portforward_gpt.sh` 를 열고 기본값 (`--proxy` 127.0.0.1:9090) 으로. |
| "proxy ... 에 연결할 수 없습니다" 로 시작 직후 멈춤 | local proxy 포트가 닫힘. `portforward_gpt.sh` 다시. 사내 망 서버면 `--no-proxy`. |
| "환경 변수 ... 에 API 키가 없습니다" | `source ~/.bashrc` 또는 `--key-env <이름>`. |
| `finish=length` 가 많음 | `--max-tokens` 를 올린다 (요청마다 상한은 `eval_config.json` `judge.max_tokens`). |
| parser_error 가 많음 | `judge_v2.py invalid` → `call` (2절). |
| `--reuse` 에서 FileNotFoundError | 예전 폴더가 없음. `--reuse` 를 빼고 돌린다. |
| 메모리 부족 · 컨테이너 죽음 | `--workers` · `--chunk-rows` · `--chunk-mb` 를 줄이고 `--heavy-gb` 를 낮춘다. |
| 데이터셋이 전부 hold | `rule_check.md` 의 hold 사유 → adapter (5절). |

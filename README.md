# MoE-mid-dataset-filtering

MoE mid-training 데이터 (browser-use · GUI agent trajectory) 필터링 코드. 12/30 리팩터링으로 전체 실행에 필요한 파일만 남겼다.

**한 번에 (12/30~, 권장):** Rule 과 Judge 를 데이터셋마다 이어서 돈다. 원본은 한 번만 읽고, Rule 이 끝난 데이터셋의 Judge 요청은 바로 API 로 간다.

```bash
python scripts/run_pipeline.py --stage1 <stage1_gates.json> --out runs/<이름> --candidates --workers 6 \
    --api-type azure --judge-workers 4 --max-tokens 8000 --max-requests <예산 상한> [--reuse <예전 responses.jsonl>]
```

- `--max-requests` 가 없으면 API 로 보내지 않는다 (예산 상한). 다 쓰면 보내기만 멈추고, 남은 요청은 `stage3_judge.py call` 로 이어서.
- `--no-call` 요청 수만 보기 · `--no-judge` Rule 만 · `--mock good` 과금 없는 시험 · `--resume` 같은 폴더로 다시 (받은 답은 다시 안 보냄)
- 큰 데이터셋 (12/30): 원본 파일 합 `--heavy-gb 5` 이상은 따로 하나씩 (입출력 겹침 방지).
- 메모리 (12/30): 데이터셋을 통째로 올리지 않고 조각 (`--chunk-rows 1000` 행 또는 `--chunk-mb 100` 백만 자, 먼저 닿는 쪽) 씩 읽어 바로 파일에 쓴다. 프로세스 하나의 메모리 ≈ 조각 크기의 2–3배. 공유 서버면 `--workers 3` 부터, 모자라면 `--chunk-mb` 를 줄인다. 로그의 "메모리 최대 …MB" 로 확인
- 출력: `<out>/rule/` · `<out>/judge/` · `rule_check.md` · `judge_check.md` · `pipeline.log`

**단계별로 (예전 방식, 그대로 쓸 수 있음):**

| 단계 | 명령 | 출력 |
|---|---|---|
| Stage 1 데이터셋 gate | `python scripts/stage1_dataset_gates.py --data-root <데이터 폴더>` | `runs/<실행>/stage1/stage1_gates.json` |
| Stage 2 Rule v2 | `python scripts/rules_v2.py score --stage1 <stage1_gates.json> --out runs/<이름> --candidates --workers 6` | `rule_summary.jsonl` 등 |
| Rule 점검 | `python scripts/rule_check.py --rule runs/<rule> --out <md>` | md |
| Stage 3 Judge 요청 | `python scripts/judge_v2.py prepare --rule runs/<rule> --stage1 <…> --out runs/<judge> --candidates [--reuse <responses.jsonl>]` | `requests.jsonl` |
| Judge 호출 | `python scripts/stage3_judge.py call --requests runs/<judge>/requests.jsonl --api-type azure` | `responses.jsonl` |
| 형식 오류 재시도 · 점수 | `python scripts/judge_v2.py invalid` · `score --judge runs/<judge>` | 등급 |
| Judge 점검 | `python scripts/judge_check.py --judge runs/<judge> --rule runs/<rule> --out <md>` | md |
| 전체 예상 | `python scripts/estimate_full.py --stage1 <stage1_gates.json> --run runs/<10행 시험> --out <md>` | md |

- 설정: `scripts/adapters.json` (T adapter) · `scripts/e_fields.json` (E 근거 열) · `scripts/eval_config.json` (숫자 · Judge 제외 목록) · `scripts/dataset_types.csv` (유형 T/E/S/X)
- 문서: `docs/HANDOFF-stage1-2.md` → `docs/DECISIONS.md` → `docs/TODO.md`. 설계: `docs/RULE_V2.md` · `docs/JUDGE_V2.md` · `docs/SCORE-RULES.md`
- API 키 · 게이트웨이 주소는 환경 변수로만. 결과 (`runs/`) 는 커밋하지 않는다.

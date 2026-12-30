# MoE-mid-dataset-filtering

MoE mid-training 데이터 (browser-use · GUI agent trajectory) 필터링 코드. 12/30 리팩터링으로 전체 실행에 필요한 파일만 남겼다.

| 단계 | 명령 | 출력 |
|---|---|---|
| Stage 1 데이터셋 gate | `python scripts/stage1_dataset_gates.py --data-root <데이터 폴더>` | `runs/<실행>/stage1/stage1_gates.json` |
| Stage 2 Rule v2 | `python scripts/rules_v2.py score --stage1 <stage1_gates.json> --out runs/<이름> --candidates --workers 6` | `rule_summary.jsonl` 등 |
| Rule 점검 | `python scripts/rule_check.py --rule runs/<rule> --out <md>` | md |
| Stage 3 Judge 요청 | `python scripts/judge_v2.py prepare --rule runs/<rule> --stage1 <…> --out runs/<judge> --candidates [--reuse <responses.jsonl>]` | `requests.jsonl` |
| Judge 호출 | `python scripts/stage3_judge.py call --requests runs/<judge>/requests.jsonl --api-type azure` | `responses.jsonl` |
| 형식 오류 재시도 · 점수 | `python scripts/judge_v2.py invalid` · `score --judge runs/<judge>` | 등급 |
| Judge 점검 | `python scripts/judge_check.py --judge runs/<judge> --rule runs/<rule> --out <md>` | md |

- 설정: `scripts/adapters.json` (T adapter) · `scripts/e_fields.json` (E 근거 열) · `scripts/eval_config.json` (숫자 · Judge 제외 목록) · `scripts/dataset_types.csv` (유형 T/E/S/X)
- 문서: `docs/HANDOFF-stage1-2.md` → `docs/DECISIONS.md` → `docs/TODO.md`. 설계: `docs/RULE_V2.md` · `docs/JUDGE_V2.md` · `docs/SCORE-RULES.md`
- API 키 · 게이트웨이 주소는 환경 변수로만. 결과 (`runs/`) 는 커밋하지 않는다.

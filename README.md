# MoE-mid-dataset-filtering

MoE mid-training 데이터 (browser-use · GUI agent trajectory · 환경 원문) 를 고르는 필터.

- Stage 1 — 데이터셋 gate (`stage1_dataset_gates.py`)
- Stage 2 — Rule v2: 코드로 구조 결함 채점 (`rules_v2.py`)
- Stage 3 — Judge v2: LLM 으로 의미 채점 (`judge_v2.py` · `stage3_judge.py`)
- Stage 2 + 3 한 명령 (병렬): `run_pipeline.py`

```bash
python scripts/run_pipeline.py --stage1 <stage1_gates.json> --out runs/<이름> --candidates --workers 3 --heavy-gb 5 \
    --api-type azure --judge-workers 4 --max-tokens 8000 --max-requests <예산 상한>
```

| 문서 | 내용 |
|---|---|
| `docs/RUN.md` | 실행법: 한 명령 · 단계별 · Stage 2 · 3 병렬 · Azure / DeepSeek · 이어 보내기 · 전체 추정 · 문제 해결 |
| `docs/SCORING.md` | Rule · Judge 채점 방식 (검사 · 문항 · 가중치 · 상한 · 등급) |
| `docs/HANDOFF-stage1-2.md` | 새 세션 안내 · 파일 지도 · 지금 상태 |
| `docs/DECISIONS.md` · `docs/TODO.md` | 왜 그렇게 정했나 · 할 일 |

- 설정: `scripts/eval_config.json` (점수 숫자 · Judge 제외 목록) · `scripts/dataset_types.csv` (유형 T/E/S/X) · `scripts/adapters.json` (T adapter) · `scripts/e_fields.json` (E 근거 열).
- API 키 · gateway 주소는 환경 변수로만. 결과 (`runs/`) 는 커밋하지 않는다.

# MoE-mid-dataset-filtering

MoE mid-training 데이터(browser-use · GUI agent trajectory) 필터링 코드.

- **Stage 1** `scripts/stage1_dataset_gates.py` — 데이터셋 단위 gate 5개 (권리 · 벤치마크 · 텍스트 관찰 · 출처 · 중복) → 통과 / 보류 / 제외
- **Stage 2** `scripts/stage2_row_scores.py` — 행 단위 규칙(R1–R13, G1–G4) 점수 → 등급 A / B / C / drop.
  새 데이터셋은 `scripts/adapters.json` 에 항목을 추가해 붙인다 (`check` 명령으로 확인)
- 결과 보기: `scripts/stage1_viewer.html` 에 `stage1_gates.json` (또는 `stage1_partial.jsonl`) 을, `scripts/stage2_viewer.html` 에 `stage2_summary.jsonl` (+ `stage2_rows.jsonl` · `verify_samples.csv` · `adapter_todo.jsonl`) 을 끌어 놓는다. 둘은 형식이 달라 서로 바꿔 쓸 수 없다
- 문서: `docs/HANDOFF-stage1-2.md` (먼저) → `docs/DECISIONS.md` (왜 · 목적) → `docs/TODO.md` (할 일) → `docs/stage1-2-run.md` (실행법) → `docs/row-filter-rules.md` (규칙)

```bash
python scripts/stage1_dataset_gates.py --data-root /group-volume/lit/data/MoE_mid-training
python scripts/stage2_row_scores.py score --stage1 latest --draft     # 앞 300행 초안
python scripts/stage2_row_scores.py score --stage1 latest             # 전체
```

사내 서버에서는 `git pull` 로 갱신한다. 결과(`runs/`)는 커밋하지 않는다.

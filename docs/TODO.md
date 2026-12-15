# 할 일 (마지막 갱신: 2026-12-15)

끝낸 일은 지우지 말고 맨 아래 "끝남" 으로 옮기고 날짜를 적는다. 우선순위 순.

## 하영님 결정을 기다리는 것
- [ ] **Stage 1 규칙이 너무 엄격한가?** 12/11 로그에서 보류가 93~95/120. 제안 3가지 중 하영님이 고르지 않았다:
  (1) 그대로 + Stage 2 가 보류도 점수 (지금 이 상태), (2) 라이선스 없음을 hold → note, (3) text_obs "형식 못 찾음"을 hold → note.
  **묻지 않고 바꾸지 말 것.**
- [ ] **N1–N5 임계값 확인** (`score-sheet-browser-use.md` 3-2절): 20자 · 100자 · 100만 자 · 깨진 글자 1% / 5%. Claude 가 정한 시작값.
- [ ] **의심으로 더 내릴 케이스?** 후보: R2-c/R2-d (관찰이 잘리거나 pruned 면 오탐, 12/13 Mind2Web-cleaned-lite 84%), R3-g. precision 결과를 보고 결정.
- [ ] flow-diagram 3절의 멈추는 조건(precision ≥ 80%, A 놓친 비율 ≤ 10%, 판정 두 번 연속 같음)은 시작값.
- [ ] `EVAL_BENCHMARKS` (R10 평가 벤치 목록): 하영님이 정해 주면 넣는다. 지금은 비어 있음.

## 사내 실행 결과를 받아야 하는 것 (로그가 들어오면)
- [ ] **12/13 draft 로그에서 나온 의심 3건** (수정판 다시 돌린 뒤 확인): (a) `johannhartmann/nnetnav-exploration-browseruse` 사내 열 이름이 built-in adapter 와 다름 (`observation` 없음) → `check` 출력 필요. (b) `vulture/miniwob-sft-data` 절반 행에 `messages` 없음 → 열 구조 확인. (c) `R2-d` 가 `Mind2Web-cleaned-lite-reward/value-model` 84% · `TIGER-Lab/BrowserAgent-Data` 50% · `webagent_policy_rationale_formatted` 41% — obs 가 잘렸거나 pruned 라서 요소 id 가 없는지, 규칙이 맞는지 사례로 판단. (d) `R9-f` 100% (`webagent_policy_rationale_formatted`) · 9~11% (`Workarena_SFT`, `thuml/webarena-world-model-cot`) 의 instruction 이 맞게 읽혔는지.
- [ ] **Stage 2 `--draft` 멈춤 수정판 확인 (12/13)**: 로그에 `R9 사전용으로 N개` · `[k/N]` 줄이 나오는지, `시간 초과` 가 뜬 데이터셋이 어디인지. 느린 데이터셋 원인(큰 파일 · 형식)은 그걸로 판단.
- [ ] **Stage 2 초안(`--draft`) 결과 확인**: `stage2_summary.jsonl` · `adapters.auto.md`. built-in 9개의 `ADAPT-ERR` 비율이 높으면 열 이름 차이 (`check` 로 확인).
- [ ] **자동 추정 `ok` 로 점수 매겨진 데이터셋의 케이스 예시를 사람이 확인** (viewer 의 "자동" 표시). 맞게 읽혔으면 항목을 `adapters.json` 으로 옮긴다.
- [ ] `adapters.auto.md` 의 **`review`** 데이터셋: 항목을 보고 고치거나 새 형식이 필요한지 판단.
- [ ] `skip` 데이터셋 중 trajectory 가 아닌 것 (RICO, html-to-json, QA, RAG, WCAG 등): Stage 1 에서 제외하자고 하영님께 제안 (자동으로 제외하지는 않는다).
- [ ] 정밀도 확인: `verify_samples.csv` 의 `check` 열을 사람이 채우면 `stage2_row_scores.py precision` 이 `precision.md` 를 쓴다 (precision < 80% → 규칙 고침).

## 코드 일
- [ ] **Stage 3 후보 고르기** (`flow-diagram.md` PICK: review 전부 · B/C · drop 케이스별 50 · A 무작위 200, episode 단위) → `stage3_candidates.jsonl`. 그다음 LLM judge, review 행 최종 판정 반영.
- [ ] **`scripts/stage2_generic.py` (N1–N5) 가 이 저장소에 없다.** 문서(3-2절)는 12/14 사내에서 고쳐 12/15 올렸지만 코드는 아직 안 올라옴.
  사내에서 만든 것이 있으면 받아서 올리고, 없으면 문서대로 구현한다.
- [ ] **Stage 2 가 text_obs note 데이터셋(주 파일 말고 다른 파일에 관찰이 있는 경우, 예: enigmalabs)을 읽도록** adapter 확장.
- [ ] **새 형식 adapter**: DOM JSON (`isaiahbjork/webagent-dom`), Android view hierarchy · GUI 계열(AndroidControl-style, `adapters.json` 로는 아직 불가), tool-call transcript.
- [ ] 자동 추정 개선: `stanfordnlp/nnetnav-wa` 가 `skip` 이 됨 (HF 표본이 잘려서일 수 있음 → 사내 데이터로 다시 확인).
- [ ] 자동 시험 없음. 최소한 `make_test_root.py` 로 가짜 폴더를 만들어 Stage 1 → Stage 2 가 도는지 확인하는 스크립트/테스트.
- [ ] Stage 3 (LLM judge) 코드: 하영님이 요청하면. 설계는 `docs/stage3-llm-judge.md`.
- [ ] 큰 다운로드(gui-wm 계열 `--max-gb 120` 등): 하영님이 진행.

## 끝남
- 2026-12-15 케이스 확신도 + 등급 `review` (R9-f 치명 → 의심), schema `stage2.v2`, viewer 에 review 표시, `docs/flow-diagram.md` 새로 작성
- 2026-12-15 하영님이 사내에서 고친 `score-sheet-browser-use.md` 반영 (3-2절 N1–N5, 3-3절 읽기 오류)
- 2026-12-15 같은 내용을 `score-sheet-gui-agent.md` 에도 반영 (3-3절 N1–N5, 3-4절 읽기 오류)
- 2026-12-13 사내 draft 가 끝까지 돎 (약 8분, 24개 점수). ADAPT-ERR 행을 치명으로 · R3/R5/GUI 규칙 오류가 데이터셋을 죽이지 않게 · R9-f 근거 표시
- 2026-12-13 Stage 2 멈춤 방지: 사전 읽기가 `--draft` 를 따름, 데이터셋별 시간 제한(`--dataset-timeout`), 진행 로그, `--nice` 10
- 2026-12-11 Stage 1 사내 첫 실행 크래시 수정 (parquet 이미지 열, 문자열 행, 큰 json), license YAML list 읽기, csv/tsv reader
- 2026-12-11 Stage 1 gate 근거(evidence) · 첫 행 표본 저장, Stage 1 viewer
- 2026-12-11 text_obs 가 다른 형식 파일도 확인 (enigmalabs 오제외 수정)
- 2026-12-11 Stage 2: 보류 포함이 기본, `--draft`, 설정 기반 adapter(`adapters.json`) + `check`, 자동 추정(`autoconfig`), Stage 2 viewer
- 2026-12-11 코드를 이 저장소로 분리

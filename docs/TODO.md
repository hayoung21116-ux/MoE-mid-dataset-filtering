# 할 일 (마지막 갱신: 2026-12-30)

끝낸 일은 맨 아래 "끝남" 으로 옮기고 날짜를 적는다. 12/30 이전 (v1 규칙 · Stage 3 v4 시절) 항목은 v1 코드와 함께 정리했다 (git 기록의 예전 TODO).

## 지금

- [ ] **DeepSeek 여러 대로 Judge 시간 추정 (12/30, 하영님 진행 중).** 결과를 보고 같이 정한다.
  - `stage3_judge call` 은 지금 서버 주소 하나만 받는다. 여러 서버면 ① 서버마다 데이터셋 묶음 (`--only`) 을 나눠 `run_pipeline` 여러 개, ② 한 `requests.jsonl` 을 서버 수로 나눠 `call` 여러 개, ③ `--base-url` 여러 개를 돌려 쓰는 기능 추가 — 중 결정.
  - DeepSeek 은 Azure GPT 와 답 형식 · 엄격함이 다를 수 있다 → 같은 10행 요청으로 parser_error · 등급 분포를 먼저 비교.
- [ ] **하영님 결정: Judge 전체 범위 · 예산.** 전체면 요청 약 147만 (Stage 1 행 수 0 인 데이터셋 제외 기준). 데이터셋당 행 상한 (`--judge-per-dataset` 또는 `--sample`) · Rule C 인 단위를 Judge 에서 뺄지 · 동시 요청 수.
- [ ] **사내: `estimate_full.py --caps 1000 2000 5000 10000`** 로 상한별 요청 · 시간 보기.
- [ ] **사내: 10행 Rule 다시** — webagent-dom 의 B2 (JSON DOM id) 가 pass 로 바뀌는지. 표본의 대상 id (1 · 223 · 1743 · 69476) 가 DOM id 범위 (24792~) 밖이라 진짜 없는 대상일 수도 있다.
- [ ] **Stage 1 `num_rows` 가 0 인 데이터셋** (MT-Mind2Web · Synatra · osunlp/Mind2Web · AutoSurfer · cloot2 · agent-eto …) 의 실제 행 수 확인 → 추정에 반영.

## 하영님 결정 대기

- [ ] q4 (학습 가치) 를 sampling weight 에 쓸지.
- [ ] B10 (평가 오염) 벤치마크 목록 · B11 · B12 처리 단계 (지금은 eligibility 기록만).
- [ ] evaluation 데이터셋의 `value_scale`, `obs_complete` 를 줄 데이터셋.
- [ ] 이미지 GUI 데이터 (survey 5절): 받을지 · 크기 상한.
- [ ] Stage 1 보류가 많은 것 (12/11 로그 93~95/120) — 규칙을 완화할지. **묻지 않고 바꾸지 말 것.**

## 끝남

- [x] **2차 정리 · RUN.md · SCORING.md (12/30).** 실행 경로 밖 코드 약 2,000줄 · `stage3_traj` · `stage3_pick` · 옛 설계 문서 3개 삭제.
- [x] **estimate_full.py (12/30).** 10행 시험 × Stage 1 행 수, `--caps` 시나리오.
- [x] **Judge 10행 시험 (12/30).** proxy 9090 기본 · parser_error "누락" 재요청 (24 → 3) · 대상 주변 창 자르기 (JSON id 포함).
- [x] **run_pipeline (12/30).** Rule · Judge 한 명령, 조각 읽기, `--heavy-gb`, `--no-call` 본문 안 씀.

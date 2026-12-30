# 인수인계: MoE mid-training 데이터 필터 (마지막 갱신 2026-12-30)

새 세션이 이 문서 하나로 코드를 이해하고 다음 일을 정할 수 있게 쓴 안내서.
**먼저 읽을 것:** 이 문서 → `DECISIONS.md` (**왜**, 하영님이 정한 것) → `TODO.md` → `RUN.md` (실행법) → `SCORING.md` (채점 방식).
커밋 메시지는 "무엇" 위주이므로 이유는 `DECISIONS.md` 에서 찾는다. 12/30 이전의 자세한 경과는 git 기록 (이 문서 · TODO 의 예전 판) 에 있다.

---

## 0. 새 세션에 붙여 넣을 첫 메시지 (예시)

```
docs/HANDOFF-stage1-2.md 를 읽고 MoE 데이터 필터 작업을 이어 가 줘. 사내 로그를 받으면 붙여 넣을게.
```

---

## 1. 무슨 일인가

하영님 (AI 엔지니어, MoE mid-training 파트) 은 HF 의 browser-use · GUI agent 데이터셋 100여 개에서 mid-training 데이터를 고른다.

| 단계 | 단위 | 하는 일 | 코드 |
|---|---|---|---|
| Stage 1 | 데이터셋 | gate 5개 (rights · benchmark · text_obs · provenance · duplicate) → 통과 / 보류 / 제외 | `stage1_dataset_gates.py` |
| Stage 2 | step · episode · record | Rule v2: 코드로 구조 결함 → A/B/C/drop/hold | `rules_v2.py` |
| Stage 3 | 같은 단위 | Judge v2: LLM (사내 Azure GPT) 으로 의미 → A/B/C/drop/hold | `judge_v2.py` · `stage3_judge.py` |

- 코드는 이 클라우드 세션에서 쓰고, 실행은 하영님이 사내 서버 (CPU 4 · 28GiB 컨테이너, 오프라인, 공유) 에서 한다. **로그가 결과 확인 수단**이다.
- 사내 동기화: `git fetch upstream && git reset --hard upstream/main` (이 저장소가 기준).
- 사내 데이터는 HF snapshot 그대로 (`<data-root>/{browser-use,gui-agent}/<owner>__<name>/`).
- Stage 2 는 **점수만** 매긴다. 데이터를 지우거나 고쳐 쓰지 않는다. 채택 · sampling weight 는 따로 정한다.

---

## 2. 파일 지도 (`scripts/`)

전부 실행 경로에서 쓰는 것만 있다 (12/30 정리 두 번).

| 파일 | 역할 |
|---|---|
| `run_pipeline.py` | Stage 2 + 3 한 명령. 데이터셋마다 원본 한 번 읽기 → Rule → Judge 요청 → 바로 API. `--max-requests` · `--no-call` · `--mock` · `--resume` · `--reuse` · 조각 읽기 · `--heavy-gb` |
| `stage1_dataset_gates.py` | Stage 1 CLI → `stage1_gates.json` |
| `rules_v2.py` | Rule v2 (`score` · `rescore`) |
| `judge_v2.py` | Judge v2 (`prepare` · `mock` · `invalid` · `score`). 프롬프트 · 응답 검증 · 점수 |
| `stage3_judge.py` | API 호출 (`ping` · `call`). Azure gateway · OpenAI 호환 서버. proxy 기본 127.0.0.1:9090 |
| `rule_check.py` · `judge_check.py` | 결과 점검 md (사내에서 붙여 넣는 것) |
| `estimate_full.py` | 10행 시험 × Stage 1 행 수 → 전체 Judge 요청 · token · 시간 |
| `eval_units.py` | Rule · Judge 공통 단위 (step · episode · record, input_hash) |
| `row_rules_sim.py` | adapter 등록 · step 만들기 · 관찰 id 읽기 · 공통 정규식 (이름은 예전 그대로) |
| `stage2_adapters.py` · `step_readers.py` · `gui_rules.py` | adapter spec 해석 · 공통 reader · GUI-360 읽기 |
| `action_parse.py` | 형식 중립 action parser |
| `data_loader.py` · `text_fields.py` · `dataset_types.py` | 파일 읽기 · 텍스트 뽑기 · 유형 설정 읽기 |
| `eval_config.json` | 점수 숫자 · Judge 설정 · 제외 목록 (하영님이 정함) |
| `dataset_types.csv` · `adapters.json` · `e_fields.json` | 유형 T/E/S/X · T adapter · E 근거 열 |

`tests/` 는 저장소에 없다 (12/30 정리 1차에서 지움, git 기록 f3ebeca). 이 세션에서는 그 tests 를 scratchpad 로 꺼내 돌린다 (5절).

---

## 3. 지금 상태 (2026-12-30)

- **정리 2차 (12/30):** 실행 경로에서 닿지 않는 함수 약 2,000줄 · `stage3_traj` · `stage3_pick` 삭제, 문서를 `RUN.md` · `SCORING.md` 로 바꿈. 점수 · 출력 형식은 그대로.
- **10행 시험 (`--sample 10 --scan-cap 1000`, 113개 데이터셋)** Rule · Judge 모두 끝까지 돎.
  - Judge: 요청 701 · API 오류 0. 요청당 입력 3.3k · 출력 0.5k token · 9.6초. 단위 1,120: A 704 · C 163 · B 138 · hold 108 · drop 4 · parser_error 3 (재요청 뒤).
  - Judge 가 Rule 보다 훨씬 엄격하다 (Rule A 인 단위 중 Judge B 129 · C 157).
  - webagent-dom hold 10/10 → Rule 이 JSON DOM id 를 읽게 고침 (다음 10행 Rule 에서 확인 필요).
- **전체 추정 1차 (estimate_full):** Stage 1 행 2,231,475 → Judge 요청 약 147만 · 입력 3,509M · 출력 509M token. 동시 4 = 797시간, 16 = 199시간. Stage 1 `num_rows` 가 0 인 데이터셋이 많아 실제는 더 크다. → Judge 범위 · 예산 · 데이터셋당 상한 결정 필요.
- **사내 네트워크:** Judge 는 local proxy 9090 (`portforward_gpt.sh`) 로만 Azure 에 닿는다. 셸의 일반 proxy 로 나가면 403.
- **사내 컨테이너:** 입출력이 크면 내려간다. `--no-call` 은 요청 본문을 쓰지 않는다. `tmux` + `nice -n 19 ionice -c3` + `--workers 2~3` 권장.
- **다음:** 하영님이 다른 서버에 DeepSeek 여러 대를 띄워 Judge 시간을 추정 중 → 결과를 보고 여러 서버 분배 방식을 정한다 (`TODO.md`).

---

## 4. 다음에 할 일

`TODO.md`. 작업을 끝내면 `TODO.md` 와 이 문서 3절을 갱신한다.

---

## 5. 이 세션에서 시험하는 법

- 실제 데이터 · API 는 없다. 유료 API 를 부르지 않는다.
- tests: `git show f3ebeca:tests/<파일>` 로 scratchpad 에 꺼내 `scripts/` 복사본과 함께 `pytest` (12/30 기준 98 passed, 실패 9 는 지운 v1 함수를 부르는 시험).
- `run_pipeline.py --mock good` 으로 과금 없이 끝까지 (가짜 데이터 폴더가 필요).
- 각 CLI `-h` · `pyflakes scripts/*.py`.

---

## 6. 지켜야 할 것

- **커밋 · 푸시:** PR 을 만들지 않는다. `main` 에 바로 푸시. 커밋 메시지는 `moe: …` 한 줄 + 본문에 **왜**.
- **보안:** 비밀번호 · 토큰 · API 키 · gateway 주소 · 사내 서버 경로 · IP 를 커밋하지 않는다. 환경 변수 이름만 문서에.
- **규칙 · 숫자는 하영님이 정한다.** 묻지 않고 바꾸지 않는다 (B10–B12 보류, WebArena 평가 안 함, `eval_config.json` 의 숫자 · 제외 목록).
- 원본 데이터 · 예전 `runs/` 결과는 건드리지 않는다. 새 결과는 새 폴더에.
- Judge 점수를 지어내지 않는다 (빠진 문항은 재요청, 관대 채움 금지).
- 모르는 데이터 형식은 나쁜 데이터가 아니다 (parser_error = 보류, 감점 아님). 데이터셋 예외는 config · adapter 에 먼저.
- 응답: 하영님이 영어로 쓰면 영어 (실제 오류는 먼저 `✏️ Better English:`, caveman 스타일), 한국어면 한국어.

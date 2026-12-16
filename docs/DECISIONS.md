# 결정 기록 (왜 이렇게 했나)

커밋 메시지는 "무엇"만 짧게 적는다. **왜**는 여기에 남긴다. 새 결정이나 방향 전환이 있으면 맨 위에 한 항목을 추가한다
(날짜 · 결정 · 이유 · 누가 정했나 · 되돌리려면). 하영님이 정한 규칙은 하영님이 바꾸기 전에는 바꾸지 않는다.

## 목적

MoE 차기 모델의 mid-training 에 쓸 **browser-use · GUI agent trajectory 데이터**를 Hugging Face 의 공개 데이터셋 100여 개에서 고른다.
사람이 다 볼 수 없어서 세 단계로 거른다: Stage 1 (데이터셋 단위 gate) → Stage 2 (행 단위 규칙 점수) → Stage 3 (LLM judge, 설계만).
목표는 "쓸 수 있는 데이터를 많이 남기는 것"이 아니라 **나쁜 데이터(권리 문제, 평가 벤치 오염, 깨진 행, 반복 · 무의미 action)가
학습에 섞이지 않게 하는 것**이다. 그래서 의심스러우면 버리지 않고 **보류 + 이유**를 남겨 사람이 판단한다.

## 하영님이 정한 것 (묻지 않고 바꾸지 않는다)

| 결정 | 이유 · 맥락 |
|---|---|
| Stage 2 는 **점수만** 매긴다. 재작성 · 변환 · 저장을 덧붙이지 않는다 | 하영님 지시 "do not add other processes without scoring". 규칙을 먼저 검증한 뒤 고침은 따로 한다 |
| R10 · R11 · R12 는 보류 (점수에 안 들어감) | 12/10 하영님 결정. 코드는 남아 있고 `PLAN` 에서 주석 처리 |
| `EVAL_BENCHMARKS` 는 빈 set (WebArena 로 평가하지 않음) | 12/10. 나중에 쓰게 되면 `"webarena"` 를 넣으면 R10-b −20 · R10-c 치명이 돌아온다 |
| 점수: 행 = 100 + 감점 합. A ≥ 90 (가중치 1.0), B ≥ 70 (0.5), C (0), 치명 하나라도 있으면 drop | `rule-case-scoring.md` 의 시뮬레이션과 같은 기준 |
| **Stage 2 는 Stage 1 통과 + 보류를 점수 매긴다** (제외만 뺌, `--only-passed` 로 통과만) | 12/11 요청. 보류가 90여 개라 통과만 돌리면 볼 게 없다 |
| **zip · tar 읽기는 만들지 않는다** | 12/11. 해당 데이터셋이 5개 안팎이고 대부분 trajectory 가 아님(에뮬레이터 이미지, 웹사이트 환경). 필요하면 사람이 풀어서 다시 돌린다 |
| 설정 파일은 **json** (yaml 아님) | 12/11. 사내 서버가 오프라인이라 pyyaml 을 설치할 수 없다 |
| 코드는 **별도 저장소**(이 저장소)에서 관리, 사내 서버는 `git pull` | 12/11. worklog_agent 의 `worklogs/moe/scripts` 에 있던 것을 옮김 |
| **케이스 확신도 (확정 / 휴리스틱 / 의심)와 등급 `review`.** 휴리스틱인데 치명인 케이스는 drop 하지 않고 review (가중치 0) 로 두어 Stage 3 확인을 받는다. 지금 의심은 **R9-f 하나** | 12/15. 하영님 판단: R9-f 같은 사전 · 임계값 판정은 타당한지 모르는데 drop 이면 좋은 행이 조용히 사라진다 (12/13 `webagent_policy_rationale_formatted` 300/300 오탐 의심). R1-d1 · R1-d3 은 이름표일 뿐 근거가 "action 못 뽑음" 이라 확정. 다른 케이스를 의심으로 올릴지는 precision 결과를 보고 하영님이 정한다 |
| **Stage 2 ↔ Stage 3 은 여러 번 오간다** (`docs/flow-diagram.md`) | 12/15. Stage 3 후보는 규칙에 걸린 행(review · B · C · drop 표본)과 **A 무작위**(규칙이 놓친 불량) 두 갈래. 결과로 규칙을 고쳐 Stage 2 를 다시 돌린다 |
| **Stage 3 판정은 GPT-6 API, 후보 행만.** classifier 확장은 보류 (선택 사항) | 12/16 하영님 결정. 판정 안 받은 행은 Stage 2 등급을 그대로 쓴다. 흐름은 `stage3-llm-judge.md` 0절 |

## 기술 결정 (왜 이렇게 만들었나)

- **Stage 1 은 데이터셋마다 앞 50행 + 카드만 본다.** 행 전체를 읽으면 사내 공유 CPU · 메모리가 모자란다. 읽은 행은 바로 버리고
  결과만 `stage1_partial.jsonl` 에 적는다 (죽으면 `--resume`).
- **parquet 은 이미지 · binary 열을 아예 읽지 않는다** (`<bytes skipped>` 로 채움). 12/11 사내 첫 실행이 스크린샷 1GB parquet
  (`anaisleila/computer-use-data-psai`) 에서 메모리로 죽었다.
- **큰 `.json` (1GB 초과)은 앞 64MB 에서 원소만 읽는다.** 통째로 읽으면 메모리가 터진다 (`xlangai/AgentTrek` 1.8GB).
- **라이선스 읽기가 YAML list 를 처리한다** (`license:\n- apache-2.0`). 예전 정규식은 한 줄 형식만 읽어 "라이선스 없음" 보류가 부풀었다 (12/11 로그 49개).
- **text_obs 가 주 파일이 이미지뿐이면 같은 폴더의 다른 형식 파일(jsonl · xml 등)도 본다.** `enigmalabshq/android13-…` 가
  `episodes.parquet`(screenshot 경로뿐)만 보고 제외됐는데, 같은 repo 의 jsonl · xml 에 텍스트 UI 목록이 있었다 → 제외 대신 note.
  **Stage 2 는 아직 그 다른 파일을 읽지 않는다** (TODO).
- **gate 근거(evidence)와 첫 행 표본을 결과에 저장한다.** 하영님이 "왜 보류 · 제외인지 정확한 사례를 보고 싶다"고 해서. viewer 가 보여 준다.
- **Stage 2 adapter 는 설정(`adapters.json`)으로 붙인다.** 9개 데이터셋은 코드 안 `if ds == ...` 로 이미 검증돼 있어서 건드리지 않고(회귀 방지),
  새 데이터셋만 설정 기반 일반 adapter(`stage2_adapters.py`)로 읽는다. 하영님이 "새 데이터셋마다 코드를 고쳐야 하나?"라고 물어서 만들었다.
- **R1 · R2 같은 규칙이 데이터셋 이름으로 분기한다.** 설정 기반 데이터셋에는 R2 · R4 · R6 · R7 · R8 · R9 를 기본으로 걸고,
  `action` 설정이 있을 때만 R1 을 건다. R3 · R5 · R13 · GUI(G1–G4) 는 데이터셋별 코드라 설정으로는 안 붙는다.
- **R2 가 BrowserGym `click('37')` 형식도 읽는다** (saital 데이터셋이 씀). 기존 데이터셋의 형식과는 겹치지 않는다.
- **adapter 자동 추정(`stage2_autoconfig.py`)은 "표본에 돌려 확인한 것만" 자동 사용한다.** 추정이 틀린 채 점수를 매기면 잘못된 결과가
  조용히 나온다. 그래서 instruction · obs 가 표본 90% 이상 읽히고 obs 에 AXTree · HTML 표식이 있어야 `ok`, 아니면 `review`(쓰지 않음),
  표식이 없으면 `skip`(trajectory 가 아닐 가능성). 하영님이 "자동으로 config 를 만들어 달라"고 해서 만들었고, 정확도는 사내 데이터로 확인해야 한다.
- **`stage2_rows.jsonl` 은 viewer 가 줄 단위로 훑는다.** 수백 MB 여도 브라우저가 통째로 올리지 않게.
- **`--draft`**: 데이터셋마다 앞 300행만 (전체 돌리기 전 점검용). 앞 300행은 무작위가 아니다 (episode 순서대로면 앞 몇 개 episode 만 봄 → `--sample-episodes`).
- **Stage 2 는 데이터셋 하나가 전체를 막지 못하게 한다 (2026-12-13, 사내 로그로 알게 됨).** `--draft` 실행이 "adapter 없음 N개" 줄 뒤에서
  48분 넘게 멈췄다. 원인 추정: R9 사전 만들기가 `--draft` 를 무시하고 데이터셋마다 3000행을 읽으며, 로그 · 시간 제한이 없었다.
  그래서 (1) 사전도 `min(--limit, 3000)` 행만 읽고 (2) 데이터셋마다 읽기 · 점수 매기기에 `--dataset-timeout`(기본 300초, `signal.alarm`)을 걸어
  넘으면 그 데이터셋만 건너뛰고 로그에 남기며 (3) 진행 로그 `[k/N]` 를 찍고 (4) 공유 서버라서 `--nice` 기본 10 으로 CPU 우선순위를 낮췄다.
  사내 서버에서 실제로 어느 데이터셋이 느렸는지는 아직 모른다 (다음 로그의 `시간 초과` 줄로 확인).
- **adapter 가 못 읽은 행(ADAPT-ERR)은 치명(drop)으로 센다 (2026-12-13).** 사내 `--draft` 로그에서 `vulture/miniwob-sft-data` 가 48/96행을 못 읽었는데도
  `A 96 · drop 0` 으로 나왔다 (0점 = A 로 셈). 읽지도 못한 행이 통과하면 안 되므로 치명으로 바꿨다. R3 · R5 · GUI 전용 규칙도 열 이름 차이로 터져도
  데이터셋 전체가 죽지 않고 `R5-ERR` 등 치명으로 남긴다 (`johannhartmann/nnetnav-exploration-browseruse` 가 R13 `KeyError: 'episode'` 로 죽었음).
- **R9-f 메시지에 근거를 더했다.** `webagent_policy_rationale_formatted` 가 300/300 "깨진 문장 (모르는 단어 0%, 이상한 기호 0)" 이었다. 단어 120개 초과 조건이
  걸린 것으로 보이며 instruction 열을 잘못 읽었을 가능성이 크다. 메시지에 단어 수와 앞 80자를 넣었다 (원인 확인은 다음 로그에서).

- **trajectory 가 아닌 데이터셋에 일반 텍스트 규칙 N1–N5 (2026-12-14, 하영님이 사내에서 문서 수정 → 12/15 반영).**
  Stage 1 을 통과했지만 action · 관찰이 없는 데이터셋(HTML 변환 · 추출 · QA 등)은 `보류 (trajectory 아님 후보)` 로 두고 빈 텍스트 · 길이 · 깨진 글자 ·
  중복만 본다 (`docs/score-sheet-browser-use.md` 3-2절, `score-sheet-gui-agent.md` 3-3절). 임계값(20자 · 100자 · 100만 자 · 1% · 5%)은 Claude 가 정한 시작값이며 하영님 확인 대기.
  같은 문서에 3-3절 읽기 오류(`ADAPT-ERR` 치명, `<규칙>-ERR` 0점)도 정리됐다.

- **1차 릴리즈 먼저, 로그에서 찾은 수정은 다음 릴리즈로 (2026-12-15, 하영님).** 1차 릴리즈는 사내 실행 `s2-20261215-122528`
  (사내 commit `d505212`, 이 저장소에 없음) 결과를 쓴다. 그 로그에서 찾은 문제는 `TODO.md` "다음 릴리즈" 로 미뤘다.
  - R9-f 오탐 (기호 2개 기준)
  - R2-d 대량 drop (id 형식 파싱 문제로 보임)
  - 중복 데이터셋
  - MT-Mind2Web turn 단위 집계
  - generic 열 선택이 실패하면 전부 drop

  R9-f 는 이미 `의심` 이라 1차 릴리즈에서 행이 버려지지 않는다 (등급 review, 가중치 0, 학습 제외 · Stage 3 대기).
  반대로 R2-d 는 확정 치명이라, 1차 릴리즈에서 해당 행은 drop 이고 해당 데이터셋 몇 개는 `보류` 다.

## 알려진 한계 · 주의

- Stage 2 의 built-in adapter 9개는 HF datasets-server 앞 300행으로 만들었다. **사내 로컬 파일과 열 이름이 다를 수 있다**
  (예: `johannhartmann/nnetnav-exploration-browseruse` 에서 `observation` 열이 없어 KeyError → 12/11 R9 사전 만들기가 멈춤. 사전 만들기는 고쳤지만
  점수 매길 때 `ADAPT-ERR` 가 많으면 같은 문제다).
- 이 클라우드 세션에서는 HF 의 앞 몇 행으로만 시험할 수 있다 (긴 문자열은 잘려 옴). 진짜 결과는 사내 로그로 확인한다.
- `save_to_disk` · `.arrow` 읽기는 `datasets` 가 없어 시험하지 못했다.
- 자동 추정이 `ok` 여도 목적이 다른 데이터(world-model 등 "다음 상태 예측")는 action 규칙이 맞지 않는다.

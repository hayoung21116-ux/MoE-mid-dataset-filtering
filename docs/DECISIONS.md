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
| **사내 ↔ 저장소: 이 저장소가 기준, 사내는 merge 대신 덮어쓰기** (`reset --hard upstream/main`) | 12/17. 사내에서 rebase 하자 여러 파일이 충돌함. 사내는 push 가 막혀 바뀐 파일을 붙여 넣어 받는다. enterprise GitHub 는 복사본 |
| **Stage 3 GPT-6 는 사내 API gateway 로 부른다** | 12/17 하영님 결정. 사내 서버에서 prepare → call → report 를 차례로 돌린다. gateway 의 주소 · 헤더 · 인증서가 OpenAI 와 다를 수 있어 `stage3_judge.py` 에 `--url` · `--auth-header` · `--api-version` · `--ca-bundle` · `--no-proxy` · `--header` 와 `ping` 을 두었다 |
| **사내 gateway 는 Azure OpenAI, 설정은 `~/.bashrc` 의 환경 변수** | 12/17 하영님이 변수 이름을 알려 줌. `API_TYPE=azure` 면 `stage3_judge.py` 가 `AZURE_*` 를 읽어 `<BASE>/openai/deployments/<MODEL>/chat/completions?api-version=…` 로, 헤더 `api-key` 로 보낸다. 모델은 deployment `gpt-6.1-sol`. 주소 · 키는 저장소에 쓰지 않는다 |
| **사내에서 GPT 는 포트 포워딩 proxy 로 나간다** | 12/17 확인. 기본 사내 proxy 로는 CERTIFICATE_VERIFY_FAILED (self-signed in chain). `portforward_gpt.sh` 로 9090 을 연 뒤 `https_proxy=http://127.0.0.1:9090` 을 앞에 붙여 `ping` 성공 (CA 는 하영님 bundle). `call` 도 같은 방식으로 돌린다 |

## 기술 결정 (왜 이렇게 만들었나)

- **이미지 GUI 데이터를 `download_datasets.py` 에 넣음 (12/28, 하영님 결정: trajectory + grounding).** 새 카테고리 `gui-image-traj` (19개) · `gui-image-ground` (24개), 저장 폴더도 같은 이름. 이 두 카테고리는 `IMAGE_IGNORE` 를 쓰지 않고, `--category` 나 `--only` 로 이름을 댔을 때만 받는다 (예전처럼 옵션 없이 돌려도 이미지 데이터가 딸려 오지 않게). 영상 (VideoCUA · computer-use-large) 은 주석으로 남김 (결정 대기). bench split 은 뺌: CMGUI `*test*` · LearnGUI `online/*` · Multimodal-Mind2Web `data/test_*`. GUI-Odyssey 는 `zips/` 가 `screenshots/` 와 같아서 뺌. 전체 계획 8,540GB (12/28 dry-run, 43개 모두 조회됨). 알게 된 한계: HF `dataset_info().siblings` 는 100,000개에서 잘린다 → 그때는 `list_repo_tree` 로 다시 읽게 고침 (계획 · `--big head` 용). huggingface_hub 2.8 의 `snapshot_download` 는 tree 를 다 읽어서 괜찮지만, 사내 버전이 오래되면 확인 필요. CMGUI · LearnGUI · ProCUA 는 이미지가 zip · tar 안에 있다 (Stage 2 는 zip · tar 를 안 읽는다는 12/11 결정 그대로).

- **이미지 있는 GUI 데이터도 모으기로 (12/24, 하영님 요청).** 지금까지는 텍스트만 (`IMAGE_IGNORE`). 방향이 바뀌어 스크린샷 있는 GUI agent 데이터가 필요하다. 조사 결과는 `docs/gui-image-datasets-survey.md` (지금 목록과 겹치지 않는 것만). 12/10 "스크린샷뿐" 이유로 뺀 `OpenGVLab/GUI-Odyssey` 는 이제 후보. 아직 아무것도 받지 않았고, 범위 (grounding · 영상 포함 여부, 크기 상한) 는 하영님 결정 대기.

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

- **같은 split 파일이 폴더 여러 곳에 있으면 한 폴더만 읽는다 (2026-12-13, 사내 `check` 로그).** `johannhartmann/nnetnav-exploration-browseruse` 가
  `data/` · `browsergym_decisions/` · `browsergym_states/` 의 `train.parquet` 를 한 split 으로 섞어 읽어 `KeyError: 'observation'`. `data/` 우선.
  `vulture/miniwob-sft-data` 는 같은 48개가 `*.chat.jsonl` 과 `*.prompt_completion.jsonl` 로 두 번 저장돼 96행 (절반 `messages` 없음) → `chat` 우선, `*.stats.json` 은 행으로 안 읽음.
  이 수정은 같은 구조의 다른 데이터셋의 Stage 1 · 2 결과도 바꿀 수 있다 (다시 돌려 확인 필요). 정한 사람: Claude (하영님이 원인 조사를 요청).
- **자동 추정이 행마다 같은 값인 열을 instruction 으로 쓰지 않는다 (2026-12-13).** `LangAGI-Lab/webagent_policy_rationale_formatted` 의 `instruction` 열은
  시스템 프롬프트(2,400자, 모든 행 동일)였다 → R9-f 100% 의 원인. 그런 열은 뒤로 미루고 다른 열의 `OBJECTIVE:` 같은 라벨에서 먼저 찾는다. **라벨이 없으면 그 열을 다시 쓴다** (12/14: 표본이 앞쪽 연속 행이라 한 episode 의 goal 도 같아서, 처음엔 `Workarena_SFT` · Mind2Web 3개가 `review` 로 떨어졌다 → 되돌림).
  `Workarena_SFT_version_1` 은 `goal` 열이 맞게 읽혔다 (R9-f 9~11% 는 긴 goal 때문일 수 있고, R9-f 의 120단어 조건은 하영님이 정한 규칙이라 안 바꿈).
- **Stage 2 viewer 가 안 도는 규칙과 이유를 보여 준다 (2026-12-14, 하영님 요청).** 설정 · 자동 adapter 는 일부 규칙만 돌아 "R이 일부만 있다" 가 오해를 낳았다 → 데이터셋 상세에 `R1 - - - - action 설정 없음` 처럼 표시 (`rules_not_run` 필드). 이유는 R1(action 없음) · 보류(R10–R12) · 데이터셋 전용(R3 · R5 · R13 · G) · rules 에서 뺌 · 돌았지만 한 행도 판단 못 함(예: R2 는 action 에 노드 id 없음) 로 구분.
- **Stage 2 viewer 우측 상단에 "R 평가표" · "G 평가표" 팝업 버튼 (2026-12-14, 하영님 요청).** 규칙별 케이스 · 채점하는 경우 · 예시 · 점수를 보여 준다. 내용은 `docs/rule-case-scoring.md` 전체 점수표를 `stage2_viewer.html` 의 `SHEETS` 에 옮긴 것이라 규칙을 바꾸면 `CASE_DESC` 와 같이 고쳐야 한다. R10–R12 는 "보류" 로 표시.
 데이터셋도 자동 추정으로 읽어서 보여 준다.** 내장 adapter 는 target 대신 raw_output 으로 규칙을 건다 (경고 오탐 수정).

- **viewer 는 서버 경로로 연다 (12/14, 하영님 요청: 파일 업로드가 귀찮음).** 브라우저는 임의 경로를 읽을 수 없어 `scripts/viewer_server.py`
  (표준 라이브러리만)를 같이 둔다. viewer 에 경로 입력칸이 생겼고 끌어 놓기 · 파일 고르기도 그대로 된다. `/file?path=` 는 서버를 띄운 사용자가
  읽을 수 있는 모든 파일을 내보내므로 기본은 127.0.0.1 만 받는다 (원격 PC 는 `ssh -L 8765:localhost:8765`).
- **데이터 읽기 · 가공은 CPU 를 아끼게 만든다 (12/14, 하영님 요청: 돌릴 때마다 CPU 부하로 서버가 내려감).** 서버는 공유라서 부하가 크면 내려간다.
  기본은 스트리밍 · 청크 · 단일 프로세스, 병렬은 낮은 상한을 두고 옵션으로만, 실행 안내에는 `nice -n 19` + 작은 표본 먼저. 새 코드도 이 기준을 지킨다.
- **adapter 없음 데이터셋은 한 행씩만 읽어 붙인다 (12/14).** 12/13 에 여러 데이터셋을 한꺼번에 읽다가 서버가 내려가 세션이 중단됐다.
  trajectory 가 아닌 것(관찰 열 없음)은 제외가 아니라 보류 (`HOLD_NOT_TRAJ`)로 이미 처리됨. 새 형식은 `check --rows 3` 으로 확인한 것만 `adapters.json` 에 넣는다. 정한 사람: 하영님 요청, Claude 가 구현.
- **adapters.json 에 `expand` 추가 (12/14).** `magicgh/MT-Mind2Web` 은 한 행에 turns[] · actions[] 가 중첩돼 있어 "행=step" 구조로 못 읽었다.
  `"expand": {"outer": "turns", "inner": "actions"}` 가 있는 데이터셋만 읽을 때 turn × action 마다 한 행으로 펼친다 (읽기만, 저장 없음 — Stage 2 는 점수만). 주의: `--limit N` 은 펼치기 전 행 N개라 step 은 훨씬 많고, 행 하나가 HTML 수백 KB 라 메모리 · CPU 를 쓴다 (작은 limit + nice).
- **토큰 수 재는 스크립트 `count_tokens.py` 추가 (12/14).** 하영님 요청: (1) 폴더 안 모든 데이터셋 (`all`), (2) Stage 2 에서 '사용' 판정된 데이터셋의 A · B 행 (`used`).
  Stage 2 처럼 읽기만 한다 (점수 · 변환 · 저장 없음). tokenizer 는 `--tokenizer` 로 받는다 (기본값 없음). 하영님이 알려 준 `Muse-Glimmer-30B` 폴더(사내 `meta-models` 아래)의 `tokenizer.json` 으로 로드 · 계수 확인함 (`tokenizer.json` 이 있으면 transformers 없이 `tokenizers` 로 읽음 — 이 세션 환경은 transformers 가 `regex` 부재로 import 실패). `add_special_tokens=False`.
  **샘플 기준 (하영님이 정정, 12/14):** 데이터셋 판정(사용 · 보류 · …)과 상관없이 Stage 2 에서 점수가 매겨진 모든 데이터셋의 `drop` 이 아닌 행(A · B · C)을 센다. `--decisions` · `--grades` 로 좁힐 수 있음.
  **어떤 필드를 셌나**는 결과 폴더 `token_fields.json/.md` 에 데이터셋마다 기록 (순서: `--fields` 수동 > `adapters.json` > 앞 20행 자동 추정). 메시지 형식은 system · user · assistant 별로 따로 기록 (system 이 반복돼 부풀릴 수 있어 `--exclude-roles system` 으로 뺄 수 있음, 기본은 포함).
  `--limit N`(기본 200) 이면 앞 N행 평균 × 전체 행 수로 추정(`is_estimate`), 전체는 `--limit 0`. 이유: CPU 공유 서버 → 작게 시작.
- **download_datasets.py: `.complete` 없는 빈 껍데기 폴더는 다시 받는다 (12/14, 하영님 요청).** 12/14 토큰 수 실행에서 9개 폴더(lukakuma 6 · WebExplorer-QA · OS-Genesis-web-data · st-webagentbench)가 README · `.lock` 뿐인데도
  `ALREADY_DOWNLOADED`(12/10 `ls` 기준 목록) 때문에 건너뛰어져 있었다. 이제 폴더에 `.complete` 가 없고 README · LICENSE · `.cache` 를 뺀 데이터가 1MB 미만이면 (`is_empty_shell`) 그 목록에 있어도 다시 받는다.
  데이터가 있는데 `.complete` 가 없는 폴더(손으로 받은 것 등 약 19개)는 예전처럼 건너뛴다 (`--resume` 이면 이어 받기) — 통째로 다시 받는 일을 막기 위함. 위 9개는 목록에 `gated` 로 표시돼 있어 HF 접근 승인이 없으면 다시 실패할 수 있다.
- **count_tokens: 압축 · hdf5 데이터셋 3개는 세고 2개는 안 센다 (12/14, 하영님 결정).** 안 셈: `Lemaqwq/AndroidWorldAvd`(에뮬레이터 디스크 이미지, 텍스트 없음) · `leosltl/Android-in-the-Zoo-mirror`(PNG 19,097 + JSON 2,505, 스크린샷 중심) — 이유는 `SKIP_REASONS` 에 있고 `token_counts.jsonl/.md` 에 그대로 기록된다.
  셈: `X-LANCE/WebSRC_v1.0`(zip 안 `.html` · `.csv` 만 — `.json` 은 요소 위치 · 글꼴 메타데이터, `.txt` 는 제목 · URL 이라 뺌), `hyungjoochae/webagent-gym-sites`(tar.gz 안 텍스트 · 코드 파일. **trajectory 가 아니라 웹사이트 소스 코드**라 토큰 대부분이 `.py` · `.json`), `farama-minari/webagents`(WebLINX hdf5, step 마다 actions · action_history · candidates · clean_html · utterances, viewport 는 뺌).
  압축은 디스크에 풀지 않고 안의 파일을 하나씩 메모리로 읽는다 (행 1개 = 파일 1개, 필드 = 확장자). zip 은 `--limit` 이면 전체에서 고르게 뽑고, tar.gz 는 앞에서부터라 **전체 행 수를 몰라 추정 총 토큰이 비어 있다** (`--limit 0` 이면 3GB 를 끝까지 읽음). hdf5 는 `h5py` 필요. 이 3개는 Stage 2 adapter 가 없어 `used` 에는 안 들어간다.
- **'받는 중' 판정에서 `.complete` 가 있으면 받는 중이 아니다 (12/14, 하영님 요청).** `WebEvolver` 는 `.complete` 가 있는데 12/08 에 남은 0바이트 `*.incomplete` 때문에 토큰 수 · Stage 1 · 2 에서 "받는 중" 으로 건너뛰어졌다 (`data_loader.downloading`). 또 `download_datasets.py --resume` 은 `ALREADY_DOWNLOADED` 목록에 있어도 `.complete` 없는 폴더를 이어 받는다 (`Android-World-Eval` 용).
- **토큰 수 기록을 데이터 폴더에도 남긴다 (12/14, 하영님 요청).** `count_tokens.py all` 이 끝나면 `<data-root>/browser-use/` · `gui-agent/` 에 `token_amounts_<YYYYMMDD-HHMMSS>.jsonl` (데이터셋 하나 = 한 줄, `token_counts.jsonl` 과 같은 필드) 을 쓴다. `jsonl` 로 정한 이유: 데이터셋마다 필드 구성이 달라 표보다 줄 단위 JSON 이 맞음. `--only` 로 일부만 돌리면 그 데이터셋만 들어간다. 시험 실행은 `--no-data-dir-file`.
- **count_tokens 진행률 · 남은 시간 표시 (12/14, 하영님 요청).** 터미널에서 직접 돌리면 tqdm 막대(전체 + 데이터셋별), `nohup … > log` 처럼 터미널이 아니면 `--heartbeat`(기본 60초)마다 로그에 `행 n/전체 (%) · 전체 % (경과, 남은 약 …)` 한 줄. 전체 진행률은 `--limit 0` 이면 **데이터 파일 크기(바이트) 기준** — 데이터셋 개수로 세면 크기 차이 때문에 남은 시간이 안 맞는다. 남은 시간은 지금까지 속도로 낸 추정이라 큰 데이터셋(압축 · 긴 HTML)이 뒤에 있으면 어긋난다. expand 데이터셋은 step 수를 몰라 데이터셋 안 % 가 없다.
- **자동 추정 `review` 8개를 "보류 (trajectory 아님 후보)" 로 옮김 (12/14, 하영님 확인).** 12/13 draft 에서 `adapter 없음` 19개 중 8개(crawlerlm-html-to-json · html-to-markdown-10000-pairs · Jiraya/html_to_json · kgmyh/html_to_content · selenium-finetuning-dataset · HtmlRAG-train · Mozilla smart-form-fill field-detection 2종)는
  HTML 변환 · 추출 · 정리 · 폼 필드 분류라 에이전트 trajectory 가 아닌데, 자동 추정이 `skip` 이 아니라 `review` 로 끝나 보류 칸으로 못 갔다. 이름으로 지정(`NOT_TRAJECTORY_REVIEWED`, `stage2_row_scores.py`)한다 — 제외가 아니라 보류. 새로 추가할 때는 하영님 확인 뒤에.
  남은 `adapter 없음` 11개 = 읽을 파일 없음 10개(README 만 7 · 압축 3) + `BlitherBoom/AutoDroid-V2-Dataset`(진짜 후보, 새 GUI 형식 adapter 필요).
- **trajectory 아닌 데이터셋도 건너뛰지 않고 샘플별로 점수를 매긴다: 일반 텍스트 규칙 N1–N5 (12/14, 하영님 방향 · Claude 가 규칙 설계).** 하영님: raw HTML 같은 것도 mid-training 에 도움이 될 수 있으니 통째로 건너뛰지 말고 샘플별로 판단해야 한다.
  "도움이 된다"의 기준을 아직 못 정해, 일단 형식과 무관한 최소 규칙만 건다 (`scripts/stage2_generic.py`): N1 비어 있음(<20자, 치명) · N2 너무 짧음(<100자, -10) · N3 너무 김(>100만 자, -20) · N4 깨진 글자/제어문자(≥1% -20, ≥5% 치명) · N5 같은 데이터셋 안 중복(치명).
  **임계값은 Claude 가 정한 시작값이다 — 하영님 확인 · 조정 대기.** 데이터셋 판정은 계속 `보류 (trajectory 아님 후보)` 로 두고(점수가 아니라 의미 판정이 필요하므로), grades · 행별 점수만 남긴다. 의미 판정("mid-training 에 도움이 되나")은 Stage 3 몫이며 아직 기준 · 코드 없음.
  센 텍스트는 `text_fields.plan_auto` 가 고른 열(`count_tokens.py` 와 같은 도구, `text_fields.py` 로 분리). 압축 · hdf5 데이터셋(WebSRC · farama-minari 등)은 못 읽어 점수 없이 보류로 남는다. `--no-generic` 으로 끌 수 있음.
  자동 추정 `review` 였던 8개(HTML 변환 등)도 같은 방식으로 점수가 매겨진다 (위 항목).
- **count_tokens: 시간 제한에 걸려도 센 만큼은 남긴다 (12/14).** 사내 전체 실행에서 `apurvaga/go-browse-wa`(16만 행, 약 13억 토큰 추정)가 `--dataset-timeout 1800` 에 걸려 72% 까지 센 결과가 통째로 버려졌다.
  이제 시간 초과 시 `status = "시간 초과 (부분 집계)"` 로 그때까지 센 행 · 토큰을 남기고, 총량은 평균 × 전체 행 수로 추정(`is_estimate`) 한다 (expand 데이터셋은 추정 못 함). 정확한 값이 필요하면 해당 줄을 `token_counts.jsonl` 에서 지우고 `--resume --only <id> --dataset-timeout 7200` 으로 다시.
- **count_tokens `all --sample N`: 균등 표본으로 추정 (12/14, 하영님: 전체가 너무 오래 걸려 추정으로).** 전체를 다 세면 60시간대라(큰 데이터셋 하나가 30분 이상) 데이터셋마다 N행만 균등 간격(stride = 전체 행 수 ÷ N)으로 골라 tokenizer 에 넣고, 총량 = 표본 평균 × 전체 행 수, 95% 오차 범위(`tokens_est_ci95`)를 같이 적는다. 읽기는 전부 하지만 비싼 tokenizer 는 표본에만 쓴다.
  검증: 실제 전체 값이 있는 두 데이터셋에서 (web-value-sft 64.8M → 추정 65.6M ±5.6M, WM-webarena-sft 72.2M → 70.1M ±3.4M) 오차 범위 안에 들었고 시간은 약 1/12. 한계: 전체 행 수를 모르거나(expand · tar.gz) 행 길이가 극단적으로 치우친 데이터셋은 오차가 크다. 앞 N행만 보는 `--limit` 보다 편향이 적다.
- **count_tokens 메모리 상한 `--max-mem-gb` (기본 24) (12/14, 하영님: 전체 세기 실행에서 서버가 내려간 적이 있음).** 원인은 로그에 없어 **확인하지 못했다** (두 로그 모두 traceback · MemoryError 없이 끊김). 그래서 원인을 가정하지 않고 서버 대신 이 프로세스가 먼저 죽게 하는 안전장치만 넣었다:
  RSS 가 상한을 넘으면 그 데이터셋을 `메모리 부족` 으로 건너뛰고(소프트), 가상 메모리는 상한의 4배에서 하드 제한(`RLIMIT_AS`). 한계: 1GB 이하 `.json` 을 통째로 읽는 순간(`data_loader.iter_rows`)은 소프트 검사가 못 잡고 하드 제한만 막는다. 동시에 여러 무거운 작업(다운로드 · `used` · `all`)을 돌린 것이 원인일 수 있어, 한 번에 하나씩 돌린다.
  작은 가짜 데이터로만 시험했다 (큰 실제 데이터로는 안 돌림).
- **`.json` 인데 실제로는 jsonl 인 파일 읽기 + 스키마가 다른 파일이 한 split 에 섞인 경우 (12/14, 사내 전체 세기 로그).** `CognitiveKernel/WebAggregatorQA` 의 `train/` 에 `QAs.json`(들여쓴 list) · `trajs.json`(878MB, **한 줄에 객체 하나 = jsonl**) · `urls.json` 이 있어 `json.loads` 가 `Extra data` 로 죽었다.
  `data_loader.iter_rows` 가 첫 줄만 따로 JSON 객체로 읽히고 뒤에 줄이 더 있으면 jsonl 로 읽는다 (크기 제한 · 메모리 없음, Stage 1 · 2 도 같이 이득). 또 한 split 에 열 구조가 다른 파일이 섞이면(위 3개처럼) `count_tokens` 가 앞 행의 계획에 맞는 열이 없는 행은 행 구조별로 따로 센 열을 고른다 (`token_fields.md` 에 "열 구조가 다른 행" 으로 표시).
  Stage 2 는 아직 같은 split 의 다른 스키마 파일을 한 adapter 로 읽는다 — WebAggregatorQA 가 Stage 2 에 붙을 때 주의.
- **count_tokens `used --sample N` (12/14, 하영님 요청: 많으면 추정으로).** 선택된 행(A·B·C)에서 균등 간격으로 N개만 세고 나머지는 평균 × 선택된 행 수로 추정, 95% 오차 범위를 같이 적는다 (`--limit` 은 앞 N개라 편향이 커서 sample 이 있으면 무시). 새 draft(`stage2-draft-205645`)는 점수 매겨진 100개 데이터셋에 drop 아닌 행이 23,575개 (58개는 일반 규칙 N1–N5).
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

- **사내 코드가 기준이다 (2026-12-16, 하영님; 12/17 에 바뀜 — 위 표 "사내 ↔ 저장소").** 사내 환경은 업로드·push 가 막혀 있다. 사내에서 코드를 고치면 하영님이 파일을 붙여 넣고,
  이 저장소는 diff 를 확인해 그대로 반영한다. 이유: 사내 코드가 저장소보다 앞서 있었다 (d505212). 이 저장소에서 사내 파일을 고칠 때는 사내 최신본을 먼저 받는다.
  사내 diff 기준 (하영님 전달, 12/16): 하영님이 사내 환경에서 사내 `main` 과 `upstream` (= 이 GitHub 저장소) 을 비교했다.
  사내 `main` 은 `63cda9d` (태그 `stage2-v1`), 사내가 본 `upstream/HEAD` 는 `ceb01e3` (이 저장소의 "flow-diagram 에 Stage 레벨 한눈에 보기 추가" 커밋)였다.
  `63cda9d` 는 이 저장소에 없는 사내 커밋이다. `ceb01e3` 는 사내가 마지막으로 fetch 한 시점의 이 저장소 HEAD 라서, 이후 이 저장소에 쌓인 커밋은 사내 diff 에 안 보인다.

- **`latest` 가 `stage2-MMDD-HHMMSS` 폴더도 찾는다 (2026-12-17).** 같은 실행 폴더에서 Stage 2 를 다시 돌리면 `stage2` 가 이미 있어 `stage2-1216-173127` 처럼 시각이 붙는다. 예전 `latest_run_dir` 는 `*/stage2/` 만 봐서 사내 `stage3_pick.py --stage2 latest` 가 "없습니다" 로 멈췄다. `stage2-draft*` 는 계속 제외한다 (draft 는 판정 후보로 쓰지 않음).

- **Stage 3 후보 viewer 는 원본 행을 서버에서 한 행씩 읽는다 (2026-12-17, 하영님 요청).** `stage3_candidates.jsonl` 에는 내용이 없다 (Stage 2 rows 처럼 id · 케이스만). 후보마다 내용을 미리 뽑아 두면 파일이 커지고 "Stage 2 는 점수만" 처럼 Stage 3 pick 도 고르기만 하게 두려고, viewer 에서 누를 때 `viewer_server.py` `/row` 가 Stage 2 와 같은 split 파일 순서로 row_idx 번째 행을 읽어 adapter 로 푼다. 앞에서부터 읽으므로 큰 데이터셋 뒤쪽 행은 느리다. go-browse · GUI 데이터셋은 adapt 가 아닌 다른 길로 규칙을 걸어 step 이 비므로 원본 레코드만 보여 준다.

- **Stage 3 판정은 prepare · call · report 세 단계 (2026-12-17).** 사내 서버는 오프라인이고 GPT-6 는 밖에 있다. 데이터를 읽는 일(prepare, report)과 API 를 부르는 일(call)을 파일로 나눠, call 은 데이터 없이 `requests.jsonl` 만 들고 어디서든 돌 수 있게 했다. call 은 OpenAI 호환 `/chat/completions` 를 urllib 로 부른다 (SDK 설치 불필요, `--base-url` 로 gateway). 키는 환경 변수로만 받는다. 끊겨도 다시 돌리면 이어서 보낸다 (JSON 이 깨진 답도 다시 보냄).
  - 프롬프트는 `stage3-llm-judge.md` 3-2절 그대로 (Q1–Q4 · problem · why). 원래 라벨(reward · verdict · outcome · `candidate_origin` 등)은 지운다 — 가짜 데이터에서 agentnet 의 `candidate_origin: uniform-element`(R3-g 근거)가 새는 것을 보고 더했다.
  - adapter 로 못 푸는 데이터셋(go-browse · GUI · 일반 텍스트)은 원본 레코드를 잘라 보낸다 (`mode=raw`). report 는 raw 행 수를 따로 적는다.
  - 펼쳐지는(expand) 데이터셋은 행 하나가 여러 step 이라 마지막 step 을 판정한다.
  - report 의 최종 등급은 7절대로 하되, 행 살리기(review · fix) 행은 고침(4절) 뒤에 정하므로 비워 둔다. R9-f 의 "깨짐" Q3 기준은 하영님 결정 대기라 분포만 적는다. precision 80% · 놓침 10% 는 ⚠ 표시만 하고 규칙은 고치지 않는다.

- **Stage 3 판정 프롬프트 v2 (2026-12-17, 하영님 요청).** v1(3-2절 그대로)은 역할 · 척도만 있어 판정 기준이 모델마다 · 행마다 흔들릴 수 있다. v2 는 정답 기준(과제 기준, 다른 길도 인정) · action 별 확인 · 0–5 전부의 기준 · problem 정의를 system 에 넣고 `why` 를 먼저 쓰게 했다. 하영님이 길이 · 비용을 걱정해 system 을 ≈575 token 으로 줄였고 출력 필드는 늘리지 않았다 (행당 입력 +11%). Azure 의 prompt caching 은 1,024 token 이상 같은 앞부분에만 걸려 이 길이로는 기대하지 않는다. v1 은 `--prompt v1` 로 남겨 같은 행에서 `compare` 로 비교한다. 예시(few-shot)는 8절 사람 확인 뒤에 넣는다.

- **판정 폴더는 덮어쓰지 않는다 · call 은 남은 시간을 보여 준다 (2026-12-17, 하영님 요청).** 새 프롬프트 판정을 이전 것과 비교하려고, `prepare` 는 `<stage3>/judge` 가 있으면 `judge-<프롬프트>-MMDD-HHMMSS/` 를 새로 만들고 끝에 다음 명령(call · report · 가장 최근 판정과의 compare)을 출력한다. `call` 은 처음 5행 뒤 한 번, 그 뒤 `--progress` 초(기본 30)마다 진행률 · 행/분 · 남은 시간 · 끝 예상 시각을 쓰고, `--limit` 시험이 끝나면 "이 속도면 남은 N행은 약 h:mm:ss · 입력 token 약 …" 을 쓴다. 끝난 순서대로 받도록 바꿔 느린 요청 하나가 진행 표시를 막지 않는다.

- **AndroidControlParsed 에도 R 규칙을 건다 (2026-12-17, 하영님 결정 A).** 설계(`score-sheet-gui-agent.md`)는 GUI 데이터셋에 R1–R13 + G1–G4 인데, 코드는 이 데이터셋을 `PLAN` 의 어느 R 목록에도 넣지 않아 G1–G4 만 걸렸다 (사내 viewer 에 R 표가 없어서 발견, 사내 Claude 가 원인 추정). 내장 데이터셋은 `rules_not_run` 도 비워 두어 viewer 에 "안 돈 이유" 도 없었다.
  - `adapt` 에 이 데이터셋 branch: instruction · previous_actions · assistant(`!FUNCTIONCALL{json}`) · 관찰 = view hierarchy 를 G3 처럼 줄인 AX 형식 텍스트(`vh_text`: `[k] role 'label' clickable class=… bounds=[l,t][r,b]`). R8 이 요소를 세고 Stage 3 판정이 좌표 ↔ 요소를 볼 수 있게 bounds 를 넣었다. 판정용 메모리 표현이고 학습 형식은 G3 에서 정한다.
  - 건 규칙: R1(FUNCTIONCALL 형식) · R4 · R6(Android 이동 · 멈춤 동사 추가) · R8(Android 함수 이름을 이동 · 멈춤으로 인식: wait · navigate_back · navigate_home · open_app · status) · R9 · R13. 안 건 것: R2(좌표라 G1 이 대신) · R3 · R5(라벨 · 다음 화면 연결 코드 없음) · R7.
  - 내장 데이터셋도 `rules_not_run` 에 안 건 R 규칙과 이유를 쓴다 (viewer 에 "R2 좌표 action 이라 G1 이 대신" 처럼 보임).
  - 가짜 데이터(앞 300행): A 263 · B 35 · C 2 · drop 0 → **A 255 · B 43 · C 2 · drop 0**. 바뀐 것: R4-b 10 · R4-d 7 · R9-c 4 · R9-d 3 · R13-b 2 · R8-c 1. 다른 데이터셋 점수는 그대로.
  - 처음엔 `wait` 행 2개가 R8-d(치명)로 drop 됐다 → R8 이 Android 함수 이름을 못 읽은 탓이라 고쳤다 (로딩 화면에서 wait 는 정상, R8-e 0점).

## 알려진 한계 · 주의

- Stage 2 의 built-in adapter 9개는 HF datasets-server 앞 300행으로 만들었다. **사내 로컬 파일과 열 이름이 다를 수 있다**
  (예: `johannhartmann/nnetnav-exploration-browseruse` 에서 `observation` 열이 없어 KeyError → 12/11 R9 사전 만들기가 멈춤. 사전 만들기는 고쳤지만
  점수 매길 때 `ADAPT-ERR` 가 많으면 같은 문제다).
- 이 클라우드 세션에서는 HF 의 앞 몇 행으로만 시험할 수 있다 (긴 문자열은 잘려 옴). 진짜 결과는 사내 로그로 확인한다.
- `save_to_disk` · `.arrow` 읽기는 `datasets` 가 없어 시험하지 못했다.
- 자동 추정이 `ok` 여도 목적이 다른 데이터(world-model 등 "다음 상태 예측")는 action 규칙이 맞지 않는다.

- **토큰 수 md 에 종류별(browser-use / gui-agent) 합계를 넣는다 (12/15, 하영님 요청).** `token_counts.md` 가 합계만 있어서 `token_counts.jsonl` 의 `category` 로 나눠 더했다 (`count_tokens.py` 가 md 를 쓸 때 같이 씀). 12/14 전체 실행 기준: gui-agent 15개 20.89B (±0.32B, 62%) · browser-use 93개 12.64B (±0.07B, 38%). gui-agent 는 `gui-wm/agentnet-success-v1` 하나가 11.96B 로 절반 넘음.

- **`count_tokens.py --resume --only X` 는 기록이 있어도 X 를 다시 센다 (12/15, 하영님 요청).** 12/14 전체 실행에서 오류로 남은 `CognitiveKernel/WebAggregatorQA` · `xlangai/AgentTrek` 을 토큰 기록에 채우려고. 이전에는 `--resume` 이 기록된 데이터셋(오류 포함)을 무조건 건너뛰었다. 다시 세기 전에 `token_counts.jsonl.bak-<시각>` 으로 백업한다. WebAggregatorQA 의 `JSONDecodeError` 는 jsonl 모양 `.json` 읽기(df08b60, 20:58)가 들어가기 전(20:57)에 난 것이라 코드 수정 없이 다시 돌리면 풀릴 것 (미확인). AgentTrek(1.8GB `.json` 한 덩이 list)은 `data_loader._json_stream` 으로 32MB 씩 흘려 읽고, 행 수는 `_json_est_count` 가 앞 64MB 의 평균 원소 크기로 추정해서 `--sample` 이 먹는다 (`rows_total` 은 추정치). 가짜 데이터로만 시험함.

- **압축으로만 있는 데이터셋도 일반 규칙(N1–N5)으로 점수를 매긴다 (12/15, 하영님 요청: "trajectory 가 아니어도 최소 규칙으로 재본다").** `X-LANCE/WebSRC_v1.0`(zip) · `hyungjoochae/webagent-gym-sites`(tar.gz)는 draft 에서 점수를 못 받았다 (WebSRC 는 폴더의 `*_test_answers.json` 을 데이터로 잘못 집어 "행이 dict 가 아님", gym-sites 는 tar.gz 를 못 열어 "읽을 데이터 파일이 없음"). 압축을 디스크에 풀지 않고 `data_loader.iter_archive_rows` 가 안의 텍스트 파일을 앞에서부터 하나씩 읽는다 (행 1개 = 파일 1개, 열 = 확장자; WebSRC 는 `.html` · `.csv`, gym-sites 는 텍스트 확장자, `node_modules/` · `.git/` 제외). `ARCHIVE_ROWS` 표(폴더 이름 기준)에 있는 데이터셋만 이렇게 읽는다. 알게 된 한계: 앞에서부터라 무작위가 아니다 (WebSRC 앞 300행은 html 290 · csv 10). 이 두 데이터셋은 trajectory 가 아니라 `보류` 로 남고 일반 규칙 점수만 받는다. `count_tokens used` 는 이 데이터셋을 Stage 2 와 같은 순서로 읽는다 (`open_rows(ordered=True)`). 가짜가 아닌 실제 폴더로 읽기만 시험했고 Stage 2 전체 실행은 아직.
- **`BlitherBoom/AutoDroid-V2-Dataset` adapter 추가 (12/15, 하영님 요청).** `conversations`(from/value) 한 턴: instruction = `Your ultimate task is: …`, 관찰(`obs_kind: text`) = `Current screen elements:` 아래 id 목록, action = assistant 의 `{plan, script}` 통째. step 별 trajectory 가 아니라 과제 하나를 스크립트 한 번으로 푸는 형식이라는 점은 쓸지 정할 때 고려 (하영님 판단).
- **원격 c64a861(케이스 확신도 · review 등급)을 사내 변경과 병합 (12/15, 하영님 요청).** 사내 로컬 46개 커밋과 원격 3개 커밋이 12/13 `eb3e66d` 에서 갈라져 있었다. 사내에서 `git rebase` 를 시작했으나 46개를 하나씩 다시 얹으면 문서 충돌이 반복돼 중단(`rebase --abort`)하고 **병합 커밋 하나**로 합쳤다 (중단 전 상태는 브랜치 `backup-main-before-merge-1215`). 충돌 처리: `stage2_row_scores.score_generic` 의 N1–N5 도 `case_record` 를 거치게 해 confidence "확정" 을 붙이고(결정적 판정이라 `HEURISTIC_CASES` 에 안 넣음), summary 의 `grades` 는 `GRADES`(review 포함) 로 두되 로컬의 `rules_not_run` 은 유지, viewer 는 종류 열 + 등급 헤더 "A B C review drop", `docs/flow-diagram.md` 는 원격의 Stage 2 ↔ 3 반복 구조에 사내 ASCII 단계도를 5절로 붙임(③④ 에 review 반영). 규칙 · 임계값은 바꾸지 않음.
- **`verify_samples.csv` 에 viewer 예시 행을 항상 넣는다 (12/15, 하영님: viewer 에서 "내용은 verify_samples.csv 에 없음" 이 많이 뜸).** 원인: 케이스 레코드의 `example_uids`(처음 5개)와 CSV 표본(케이스마다 무작위 `--verify-k` 개)이 따로 뽑혀 겹치지 않았고, 정상(`-a`) 케이스는 아예 CSV 에서 뺐다. 이제 예시 5개를 먼저 넣고 나머지를 무작위로 채우며(trajectory · 일반 규칙 둘 다), 정상 케이스도 예시 5개만 넣는다. 한계: 행 찾기 탭에서 임의의 행을 열면 여전히 CSV 에 없을 수 있다 (CSV 는 표본). 가짜 폴더로 예시 45개가 모두 CSV 에 있는 것을 확인.
- **Stage 2 `score` 에 `--workers N`(데이터셋 단위 병렬, 최대 16, 기본 1) 와 `--max-mem-gb`(프로세스당, 기본 8) 추가 (12/16, 하영님 요청: 전체 데이터셋에 CPU 16개로 분산 실행).** 데이터셋마다 프로세스 하나를 fork 해 최대 N 개를 동시에 돌린다 (끝나면 프로세스가 사라져 메모리 반환, 죽어도 그 데이터셋만 `오류`). 행 기록은 `parts/` 에 따로 쓰고 끝에 순서대로 합쳐 `stage2_rows.jsonl` 을 만든다. R9 사전 · 자동 추정은 직렬로 남음. 한계: 데이터셋 하나는 통째로 메모리에 올라가므로 아주 큰 데이터셋(`go-browse-wa` 등)은 `메모리 부족` 으로 기록될 수 있다. 확인용 표본의 난수를 데이터셋별(`seed:데이터셋`)로 바꿔 예전 실행과 표본 행이 다르다 (점수 · 요약은 같음, 가짜 20행 시험으로 workers 1 · 4 가 동일함을 확인).
- **`--workers` 상한 16 → 4, 스레드 · 메모리 · I/O 안전장치 추가 (12/16, 하영님 요청: `--workers 16` 전체 실행 중 서버가 내려감).** `run_full.log` 는 14:54:35 에 오류 없이 끊김(서버가 통째로 멈춤, OOM 로그는 못 봄). 정황: 데이터셋 전체를 `list(iter_rows)` 로 적재 × 16 프로세스, pyarrow 스레드 풀이 코어 수(128) 기준, 공유 스토리지 동시 읽기(읽기 시간 3~7초 → 19~86초), `ionice` 없음, cpu-safe 상한(4) 위반. 조치: `MAX_WORKERS=4`, import 전 스레드 환경변수 + `pyarrow.set_cpu_count(1)` · `set_io_thread_count(2)`, `ionice -c3`, `--min-avail-gb`(기본 200, MemAvailable 가 모자라면 새 데이터셋 시작을 미룸). 원인 확정은 아님 — 관리자의 14:54 전후 서버 모니터링 확인 필요. `monitor_resources.py`(상위 폴더)에 호스트 CPU · 프로세스별 RSS 기록 추가. 결정: Claude + 하영님.
- **모든 데이터셋에 `rules_not_run` 이유를 적고, Stage 2 viewer 가 모든 규칙을 보여 준다 (12/17, 하영님 요청: 사내 Claude 가 "rules_not_run 은 adapter 데이터셋에만 있고, viewer 케이스 표는 관찰된 케이스만 보인다" 고 함).** `row_rules_sim.rules_not_run(ds, planned, judged, domain, generic)` 이 내장(DATASETS) · adapter · generic 세 경우 모두 R1–R13 (GUI 면 G1–G4) 의 안 돈 이유를 돌려준다. 이유 문구: R10–12 "보류 (12/10 하영님 결정)", GUI 의 R2 "좌표 action 이라 G1 이 대신 본다", R3 · R5 "이 데이터셋용 코드 없음", generic 은 "일반 텍스트 데이터셋 → N1–N5 만 건다". viewer 상세 페이지는 케이스 표 대신 **규칙별 표**(R1–R13 → G1–G4 → N1–N5 고정 순서)를 보인다: 돈 규칙은 "✓ 전부 통과 / 걸림 있음 · 판단 X/N행" + 케이스 + "0건: 안 나온 케이스" + "판단 안 한 행 N−X: 흔한 이유", 안 돈 규칙은 "안 돎 — 이유" (이유가 같으면 한 줄로 묶음). N 규칙은 걸린 행만 기록되므로 나머지 행을 통과로 센다. 이유가 없는 예전 결과는 "이유 기록 없음 (Stage 2 를 다시 돌리면 나옴)". 점수 · 등급은 바뀌지 않는다 (가짜 데이터로 재실행해 확인).
- **Stage 3 판정 프롬프트 v3 를 기본으로 (12/18, 하영님 결정: "revert 대신 v1 · v2 장점을 합친 v3").** 사내 go-browse `00062983` 1행 비교에서 v2 가 틀린 action 에 q4 = 5 를 줬고 (q4 정의가 단계 종류만 봄), why 에 "의도는 맞음" 이 빠졌다. v1 은 rubric 이 없어 되돌리지 않고, v2 에 q4 = "맞는 예시로서의 가치, q1 0–1 이면 1" 과 why = "맞은 것 · 틀린 것 + 근거" 두 줄만 바꿨다. v1 · v2 는 `--prompt` 로 그대로 쓸 수 있다. 1행 근거라 20행 v1 · v2 · v3 비교로 확인한다.
- **Stage 3 를 trajectory 판정(프롬프트 v4, `stage3_traj.py`)으로 넓힌다 (12/21, 하영님 · 파트장 피드백).** review 만이 아니라 모든 등급을 데이터셋마다 trajectory 5% (최소 30 · 최대 2,000, 하영님 결정)로 고르게 뽑아 trajectory 하나를 한 번에 판정한다. 이유: 규칙 점수 × LLM 점수 표로 어긋난 행(규칙 A · LLM 나쁨)을 사람이 보고 프롬프트 신뢰도를 재려고. 추론의 질 q5, 뒤 step 이 고친 실수 recovered_at (go-browse 00062983: `fill('ue60c')` → 다음 step `fill('840')`), trajectory 결과 e1, 낭비 step wasted, q 마다 이유를 더했다. 데이터셋 성공 라벨은 판정에 숨기고 맞춰 본다 (하영님 결정). 마지막 step 만 전체 페이지, 나머지는 요소 줄 + action 주변 (하영님 결정, 빠진 요소 비율을 prepare.md 에 적음). step 판정(v1–v3)은 그대로 둔다.
- **R3-d 를 치명에서 −20 으로 (12/21, 하영님 결정).** 파트장 피드백 "실패 trajectory 도 버리지 말고 점수를 낮춰라". go-browse `traj_reward 0` 행이 drop 에서 B (80점)로 바뀐다 (가짜 데이터 216행). relabel 하면 −10 은 그대로.
- **trajectory 판정(v4)의 LLM step 점수와 규칙 × LLM 점수 표 (12/23, 하영님과 정함).** q1 · q2 만 쓰는 LLM 등급으로는 q5 · e1 · wasted 가 등급에 안 들어가서, 하영님이 "다른 q 도 반영하자, 최종 등급 대신 규칙 × LLM 점수 cross table 을 그리겠다" 고 함. 점수 = 값이 있는 q1 · q2 · q5 가중 평균 (0.5 · 0.25 · 0.25) × 20. 감점 합 대신 가중 평균인 이유 (하영님 지적): 추론이 없는 step 이 q5 감점을 피해 가면 "q1 −10 + q5 −10" 보다 "추론 없이 q1 −20" 이 같은 점수가 되지만 후자가 더 나쁘다 → 추론이 없으면 q1 만으로 매겨 40점. trajectory 점수는 step 위치로 반영: fail 이면 first_wrong_step 과 그 뒤 −20 (앞 step 은 좋은 수라 0), partial 은 앞 −10 · 뒤 −20, 성공 run 의 wasted −20 (12/21), q3 ≤ 1 이면 ×0. A ≥ 90 · B ≥ 70 · C (Stage 2 와 같은 선). 고쳐진 step · q1 0–1 은 점수와 별개로 `train_action=False`. q4 는 아직 안 씀. 숫자는 모두 Claude 제안값, `scripts/stage3_llm_score.json` 에서 하영님이 바꾼다. LLM 점수는 LLM 판정만으로 만들어 규칙 축과 독립 (같은 문제 이중 감점 없음). 기존 llm_grade (Q1 · Q2) 는 그대로 둔다. 이미 받은 답에 report 만 다시 돌리면 된다.
- **LLM 점수에 drop 을 둔다 (12/23, 하영님 결정).** 사내 첫 report 의 step cross table (규칙 A 106,728 중 LLM C 75,285, 규칙 drop 42,301 중 LLM A 4,405) 을 보고, LLM 쪽에도 치명이 있어야 한다고 함. drop = q3_task_clear ≤ 1 (과제가 아님: 깨진 글 · 키워드만) 이면 그 trajectory 의 모든 step, q1 = 0 (분명히 틀림 · 올바른 action 없음) 이면 그 step. 뒤 step 이 고친 q1 = 0 step 은 drop 하지 않고 train_action=False 로만 둔다 (Claude 제안, `stage3_llm_score.json` 의 `q1_zero_only_unrecovered` 로 바꿈). 예전 "q3 ≤ 1 → 점수 ×0" 은 이것으로 대체. cross table 에 drop 열이 생김.
- **LLM drop 의 q3 기준을 ≤ 1 → = 0 으로 (12/23, 하영님 결정).** q3 = 1 ("Explore the website" 처럼 겨우 과제) 은 drop 하지 않고 점수로 둔다. drop 은 q3 = 0 (키워드만 · 잘린 글 · 채워지지 않은 template · 깨진 글) 과 q1 = 0 (안 고쳐짐).
- **R9-f 를 −20 감점으로, 등급 review 를 없앰 (12/23, 하영님 결정).** review 는 의심 케이스(R9-f 깨진 instruction 하나뿐)를 drop 대신 Stage 3 확인에 보내는 등급이었는데, 이제 Stage 3 LLM 이 모든 데이터셋을 판정해서 역할이 없어졌다. 사내 v4 cross table (step 93,047개) 에서 규칙 review 672 step 중 LLM drop (q3 = 0 또는 q1 = 0) 은 14 (2.1%) 뿐이라 R9-f 는 대부분 정상 instruction 을 잡는 것으로 보인다 (12/13 오탐 의심과 같은 방향). 그래서 치명이 아니라 −20 (B 로 내려감). 코드: `REVIEW_CASES` 를 비우고 (다시 넣으면 review 가 살아남), `GRADES` 에서 review 를 뺐다. 예전 결과의 review 는 viewer · report 가 있을 때만 보인다. 가짜 데이터: nnetnav-live review 23 → B 23, 다른 데이터셋은 그대로. Stage 2 재실행 필요.
- **실패 trajectory 의 틀리기 전 step 도 −10 (12/23, 하영님 결정).** 예전 fail 보정은 첫 실수 앞 0 · 뒤 −20 이었는데, 하영님이 "실패한 trajectory 면 모든 step 에 감점" 을 제안. 앞 step 은 좋은 수라 같은 수가 성공 run 에 있을 때보다만 낮추는 안(앞 −10 · 뒤 −20, partial 과 같음)을 골랐다 (모두 −20 안은 좋은 앞 step 이 B 로 떨어져서 고르지 않음). 남은 문제: 실수 뒤에 이어 간 step (빨간 셔츠 과제에서 파란 셔츠를 장바구니에 담기) 이 자기 q 점수가 높으면 −20 으로도 B (80) 가 된다 → 뒤 step 을 C 로 묶을지(cap) · −40 으로 할지 하영님 결정 대기.
- **실패 run 의 첫 실수 뒤 step 은 C 로 묶고 학습하지 않는다 (12/23, 하영님 결정: −40 대신 cap).** 실수 뒤에 이어 간 step 은 자기 q 점수가 높아도(파란 셔츠를 장바구니에 담기) 틀린 길을 가르친다. −40 은 100점 step 이 겨우 60 이 되는 정도라 cap 이 확실하다. `stage3_llm_score.json` `cap_after.fail = 60`, 그 step 은 `train_action=False`. partial 에 같은 cap 을 둘지는 미정.
- **partial run 의 첫 실수 뒤 step 도 최대 60 (C) · 학습 안 함 (12/23, 하영님 결정).** fail 과 같은 이유 (실수 뒤 이어 간 step 이 B 로 남지 않게). `cap_after.partial = 60`.
- **partial run 의 cap 은 되돌림 (12/23, 하영님 결정).** partial 의 실수 뒤 step 은 과제의 다른 부분을 맞게 한 것일 수 있다 ("빨간 셔츠와 검은 양말" 과제: 회색 양말 클릭이 첫 실수여도 그 뒤 빨간 셔츠 담기는 맞는 수). 그래서 partial 은 −20 만, 정말 틀린 step 은 그 step 의 q1 이 낮게 잡는다. fail 은 cap 유지.
- **q1 = 0 을 LLM drop 에서 뺌 (12/23, 하영님 결정).** 이유: (1) trajectory 중간 step 하나를 버리면 뒤 step 의 history 가 실제와 어긋난다 — 문맥에 두고 action loss 만 빼는 게 맞다. (2) q1 = 0 이면 기본 점수가 최대 50 (C) 이고 train_action=False 라 drop 이 학습에 더하는 게 없다. (3) 사내 cross table 에서 규칙 A → LLM drop 45.6% 로 과하게 걸리는 것으로 보였다. LLM drop 은 이제 q3 = 0 (과제가 아님) 하나뿐. `drop.q1_zero=false` 로 끔.
- **Stage 2 `--only` · `--resume` (12/23, 하영님 요청).** 12/23 Stage 2 재실행에서 `gui-wm/agentnet-success-v1` · `vyokky/GUI-360` 이 `--dataset-timeout` 을 빼먹어 기본 300초에 걸려 건너뛰어졌다 (12/16 에는 10800). 전체를 다시 돌리지 않고 두 데이터셋만 같은 폴더에 합치려고 추가. 합칠 때 예전 rows · summary · verify 에서 그 데이터셋만 빼고 새 결과를 붙인다. R9 '아는 단어' 사전은 `--only` 여도 전체 데이터셋으로 만든다 (아니면 R9 점수가 전체 실행과 달라짐). 가짜 데이터로 '전체 실행' 과 '전체 실행 → 두 데이터셋 resume' 의 rows · summary · verify 가 같음을 확인.
- **runs 폴더 구조를 바꿈 (12/23, 하영님 결정).** 예전에는 `runs/<실행>/stage2`, `stage2-MMDD-HHMMSS`, `stage3`, `stage3/traj-…` 가 섞여 어느 것이 지금 쓰는 Stage 2 인지, Stage 3 가 어느 Stage 2 에서 뽑혔는지 알기 어려웠고, `--stage2 latest` 가 두 데이터셋이 빠진 실행(12/23)을 골랐다. 새 구조: Stage 2 는 `stage2/<MMDD-HHMM>[-label]/`, Stage 3 는 그 Stage 2 아래 `stage3/traj-v4-…` · `stage3/pick-v3-…`, `runs/<실행>/CURRENT` symlink 가 `--stage2 latest` 의 대상. CURRENT 는 깨끗이 끝난 실행만 자동으로 가리킨다 (초안 · limit · 시간 초과 · 메모리 부족 · 오류 데이터셋이 있으면 안 바뀜, resume 으로 채우면 바뀜). 예전 구조는 계속 읽고, `runs_layout.py` 로 옮긴다 (rename 만, 내용은 안 바꿈). 가짜 데이터로 옮기기 · 자동 CURRENT · 초안 · 시간 초과 → resume 을 확인.
- **resume 버그 2개 고침 (12/23, 사내 로그).** (1) `--only` 에 adapter 없는 데이터셋(자동 추정 '제외 후보')이 있으면 adapter_todo 를 없는 하위 폴더에 쓰다 `FileNotFoundError` → 이제 같은 폴더의 adapter_todo.jsonl 에 그 데이터셋만 바꿔 합침. (2) CURRENT 자동 판단이 summary 의 case 줄(여기에도 dataset 이 있음)까지 읽어 시간 초과를 놓칠 수 있었음 → dataset 줄만 봄. 그리고 CURRENT 자동 설정은 `runs/<실행>/stage2/<폴더>` 구조 안에서만. 가짜 데이터: adapter 없는 · 일반 규칙 · GUI 데이터셋 3개를 resume 해도 rows · dataset 요약 · case 줄 (run_id 제외) · adapter_todo 가 전체 실행과 같음.
- **GUI 규칙을 G1–G13 으로 따로 정리, GUI-360 adapter (12/23, 하영님 요청).** 계기: GUI 토큰의 83.6% 가 데스크톱 (agentnet-success 11.97B · GUI-360 5.48B) 인데 예전 G1–G4 는 Android view tree (AndroidControlParsed, 0.67B ≈ 3%) 에만 돌았고, GUI-360 은 adapter 가 없어 자동 추정이 "trajectory 아님" 으로 보고 N1–N5 만 걸었다 (화면 · action 이 모두 `step` dict 안에 있어 문자열 열 표식 검사에 안 걸림). 하영님이 "R 과 겹쳐도 G 를 따로" 를 골라 GUI 는 G 만 보게 했다. 겹치는 규칙은 R 코드를 빌린다 (G1←R1, G8←R3, G9←R4, G10←R5, G11←R6, G12←R9, G13←R13). 점수는 채팅 제안값 = 초안. GUI-360 은 행이 커서 (컨트롤 460개 · ui_tree) 읽는 즉시 판정에 필요한 값만 남긴다 (`slim_row`). Stage 3 는 원본을 다시 읽어 컨트롤 목록 `[label] Type 'text'` 을 페이지로 쓴다. Android 는 예전 G 를 새 이름으로 옮겼고 점수는 같다 (가짜 데이터 A 255 · B 43 · C 2 · drop 0 그대로). 가짜 GUI-360 23행으로 모든 감점 케이스가 의도대로 걸리는 것과 Stage 3 pick · prepare 를 확인. 학습용 관찰 형식 (컨트롤 목록 · ui_tree · LLM 이 쓴 `observation` 글) 은 아직 안 정함.
- **G1-d 오탐 고침 (12/23, 사내 GUI-360 앞 3000행).** GUI-360 의 끝 step 은 status `OVERALL_FINISH` 인데 `FINISH` 만 끝으로 봐서 action 없는 끝 step 428행 (14.3%) 이 G1-d 치명으로 버려졌다. 이제 status 에 FINISH · DONE · FAIL · COMPLETE 가 들어가면 끝 step (G1-e 0점). G10 · G11 의 끝 판단도 같은 함수. 같은 실행에서 G8 감점이 0건 → 앞 3000행은 모두 complete = yes (성공 데이터로 보임).
- **GUI-360 G 규칙 세부 (12/23, 하영님 결정, 사내 앞 3000행 표본을 보고).**
  - G10-c (화면 그대로 −10, 19%): Name Box click · 입력처럼 목록이 안 바뀌어도 정상인 step 이 걸림 → **버튼 · 메뉴 · 탭** 대상만 −10, 나머지는 G10-d 0점.
  - G9: 앞에 반복이 있었다고 뒤의 정상 step 을 −20 하던 것 (G9-d) → **반복된 step 만 감점**, G9-d 는 0점 기록. G9-b · G9-f 도 이 step 이 반복에 들어갈 때만. `Page right` ×3 같은 넘기기는 그대로 G9-e 치명 (scroll 취급 안 함).
  - G3-e (이름 다름, 4.5%): **좌표로 실제 누른 컨트롤을 본다** — action 의 desktop_rectangle (또는 데스크톱 좌표) 이 action 이 말한 이름의 컨트롤이면 label 번호만 틀린 것 → G3-g 0점, label 의 컨트롤이면 G3-e −20, 확인 못 하면 −20 (메모에 적음).
  - scroll 대상은 이름이 없어도 G3-d 아님 (0점). click 인데 좌표도 대상도 없음 → G1-c **치명**. 대상 상자 0×0 → G4-f **치명** (1–7px 은 G4-b −20 그대로).
  - 같이 고친 오탐: G12-d (웹 동사 목록에 turn · insert 등이 없음 → GUI 동사 목록), G2-b (`summary [H5]` 의 셀 이름을 label 로 찾음).
- **GUI-360 앞 3000행 시험 결과 (12/23 사내, 3번째).** A 2731 · B 194 · C 7 · drop 68 (2.3%). 1번째 (A 2138 · drop 494) 에서 고친 것: 끝 step OVERALL_FINISH (G1-d 428), G12-d 웹 동사 (83 → 0), G2-b summary 셀 이름, 하영님 결정 (G10-c 568 → 186, G3-d 120 → 33 등). G3-g (label 번호만 틀림) 은 5건뿐이고 G3-e 101건은 대부분 '누른 곳이 label 의 컨트롤' → 컨트롤 목록 상자와 desktop_rectangle 의 좌표계가 같다는 것이 확인됨. G8 감점 0 → 앞 3000행은 모두 성공 라벨.
- **GUI-360 전체 Stage 2 결과 (12/24 사내, c31fedb).** 105,368행 (예상 85,000보다 많음), 읽기 346초 · 점수 49초. A 95,958 · B 6,565 · C 303 · drop 2,542 (2.4%), 남은 평균 96.19 → 사용. 앞 3000행 시험 (2.3%) 과 같은 수준. drop 은 대부분 G9-e (2,226, 정답 action 이 3번째 반복). B 를 많이 만드는 것은 G7-c (21,806행, 20.7%, history 에 이름 없는 좌표 action → −10) · G10-c (5,570) · G3-e (3,719). G1-e · G10-b (끝 step 0점) 15,679 · 17,275 → 끝 step 이 trajectory 수만큼 있음. 
- **resume 의 R9 사전이 전체 실행보다 작았다 → 고침 (12/24, 사내 로그).** 전체 실행은 사전용 40개 (단어 862,141) 인데 `--only` resume 은 28개 (단어 246,228). 자동 추정을 이번 데이터셋에만 해서 전체 실행이 자동 adapter 로 쓴 12개 (Dheeraj · jadeleiyu · LangAGI 4개 · Solaris · thuml · vulture · williambrach · WPRM 등) 가 사전에서 빠졌다. 이제 resume 이면 summary 의 `adapter_source=auto` 데이터셋을 `adapters.auto.json` 에서 다시 등록한다. 영향: 12/24 GUI-360 결과의 G12-f (30건) · G12 판정이 전체 실행과 약간 다를 수 있음 (작은 사전 → 모르는 단어가 많아 보임).
- **agentnet-success-v1 은 메모리 부족 (12/23 사내).** resume 에서 29초 만에 8 GB 상한에 걸림 (11.97B token, 전체를 메모리에 올림). 아직 G adapter 도 없어 R 규칙으로 돈다. 그래서 1218-0900/stage2/1223-1443 의 CURRENT 가 안 바뀜.
- **AndroidControlParsed 행은 예전 G 이름 (12/23 사내).** 1223-1443 의 Android 결과는 G 이름을 바꾸기 전 커밋 (c8001aa) 으로 매겨져 G1-b · G2-b 같은 예전 이름이다 (점수는 같음). 새 이름 viewer · 문서와 맞추려면 resume 으로 다시 돌려야 한다.
- **G 평가표 예시를 실제 action 모양으로 (12/24, 하영님 요청).** "click args 가 문자열" 같은 설명 대신 `click('search')` 처럼 구체적인 예. 대부분 12/24 사내 GUI-360 전체 결과의 케이스 예에서 가져왔고, 표본에 없던 것은 (가상). `gui_rules.SHEET` → viewer `SHEETS.G` · `score-sheet-gui-agent.md` 3-2 에 같이 반영. viewer G 평가표 제목도 GUI-360 포함으로 고침.
- **G3-f 에 GUI-360 의 `type` 도 넣음 (12/24, 하영님 결정).** 사내 GUI-360 전체에서 function 을 세어 보니 입력은 `type` (16,641행) 인데 G3-f 는 `set_edit_text · input_text · type_text` 만 봐서 한 번도 안 돌았다. 이제 `type` 도 본다. 단축키 입력 (`{ENTER}` · `^s` · `%f` · `+{TAB}` 꼴) 은 Button · 창에 쳐도 정상이라 G3-f 에서 뺀다. 같은 확인에서 G1-d (action 없음) 는 0건, `wait` 같은 대기 function 도 없었다 (하영님이 로딩 대기가 G1-d 에 걸릴 수 있는지 물음). 앞 3000행 시험으로 표본을 보고 점수를 확정한다.
- **G3-f 에서 TabItem 을 뺌 (12/24, 사내 앞 3000행).** `type` 을 넣은 뒤 G3-f 4건이 모두 `type 'Performance Review{ENTER}' → TabItem 'Sheet1'` 꼴 = Excel 시트 탭 이름 바꾸기 (정상 조작). TabItem 을 입력 불가 목록에서 뺐다. 이제 앞 3000행 G3-f 는 0건이 된다. 전체 실행에서 다른 대상 (Button · MenuItem 등) 에 걸리는 것은 다시 본다.
- **G 평가표에 규칙 설명 칸 (12/24, 하영님 요청).** G2 · G3 차이가 이해되지 않는다고 함. G2 = "누른 대상이 화면에 있나" (존재, 없으면 치명), G3 = "있는 그 대상이 action 과 같은 것인가" (일치, 감점, G2 를 통과한 행만). viewer 평가표가 규칙마다 질문 · 판정 순서 · 예를 보이고 (`gui_rules.ABOUT`), G3 케이스는 코드가 보는 순서 (① 입력 가능 G3-f → ② 이름 있음 G3-d → ③ 이름 일치 · 좌표 확인 G3-g / G3-e → ④ 정상 G3-a, Android 전용 G3-b · G3-c 는 끝) 로 다시 씀. 점수는 그대로.
- **G6-b (화면 정보 32K token 초과) 는 기록만, 감점 안 함 (12/24, 하영님 결정).** 긴 trajectory 도 학습에 필요해서. G6-b 점수 −10 → 0 (기록만). Android 의 예전 G3-b (−10, 새 이름 G6-b) 도 `RECORD_ONLY` 로 0. browser 의 R8-b (32K 초과 −10) 는 그대로 (따로 정하지 않음). 가짜 데이터 점수 차이 0 (G6-b 걸린 행 없음), Android 이름 바꾸기는 단위 확인.
- **R8-b (browser 관찰 32K token 초과) 도 기록만, 감점 0 (12/24, 하영님 결정).** G6-b 와 같은 이유 (긴 trajectory 도 필요). 12/23 실행 기준 영향: Mind2Web-HTML 3,473행 (99.9%) · MT-Mind2Web 4,146 · AgentTrek 554 · williambrach 512 · osunlp/Mind2Web 465 · Mind2Web-axtree 371 · web-value-sft 123 등이 −10 을 덜 받는다. Stage 2 재실행 필요. 가짜 데이터 점수 차이 0 (R8-b 행 없음), `r8()` 단위 확인.
- **cross table viewer (12/24, 하영님 요청).** report 의 규칙 등급 × LLM 점수 등급 표 (cross_rule_llm_*.csv) 는 개수만 있어서 칸마다 어떤 표본인지 볼 수 없었다. `cross_viewer.html`: traj 폴더의 `judgments_steps.jsonl` · `judgments_traj.jsonl` 을 읽어 같은 표를 그리고 (step / trajectory 단위, 데이터셋별, 사람 확인 칸 강조), 칸 → 표본 목록 → 표본 상세 (규칙 케이스와 설명, q1 · q2 · q5 · q4 점수와 이유, 점수 계산, e1 · q3 · 첫 실수, 같은 trajectory 의 step, LLM 이 본 원문). 원문은 `requests.jsonl` 이 커서 (사내 ≈1.5 GB 추정) 브라우저에 올리지 않고 `viewer_server.py` 의 `/traj` 가 uid → 위치 색인으로 한 줄만 읽는다 (처음 한 번 색인에 몇십 초). 케이스 설명은 `stage2_viewer.html` 의 CASE_DESC 를 읽어 쓴다 (한 곳만 고치게).
- **Stage 3 prepare 가 adapters.json · 자동 adapter 를 안 읽던 버그 (12/24, 사내 A × C 칸 확인으로 찾음).** 하영님이 cross viewer 의 규칙 A × LLM C 칸 (step 68,279) 이 "action 없는 웹 파일" 같다고 해서 `stage3_cell_check.py` 로 셈: trajectory 의 97% (53,629 / 55,444) 가 raw 모드 (원본 레코드 그대로, step 구분 없음). 나누면
  1. **N1–N5 일반 규칙 데이터셋 (adapter 없음) ≈ 54K step**: webchain 12.7K · webgym_tasks 12.5K · insta-150k 12.4K · WebAggregatorQA 5.6K · lclan webshop 3K · RICO · molmoweb2 · CUA-Gym · html 변환 (HtmlRAG · html-to-json/markdown) · Mozilla form-fill 등. 상당수는 trajectory 가 아님 (과제 목록 · QA · HTML 변환: q1 ≤ 1 100%, "Only task metadata"). Stage 2 규칙 A 는 길이 · 중복만 본 결과라 LLM C 와 비교할 뜻이 적다. 하영님 추측이 맞는 부분.
  2. **adapter 가 있는 trajectory 데이터셋 ≈ 10.5K step (15%)**: Synatra 2,172 · nnetnav-wa 1,255 · WebCoT 1,049 · WPRM 758 · WM-webarena 637 · AutoDroid 617 · AutoSurfer 407 · srr-webshop 4개 ≈1,245 · AgentBank · web-value-sft · Dheeraj · osunlp/Mind2Web · thuml · TIGER 등. **버그**: Stage 3 prepare 가 `rr.load_adapters()` 와 Stage 2 폴더의 `adapters.auto.json` 등록을 안 해서, 내장 adapter 가 아닌 데이터셋 (adapters.json 23개 + 자동 12개) 이 전부 raw 모드로 갔고, 긴 필드가 잘려 LLM 이 "page omitted · cut record" 라며 q1 3 → C. 고침: `stage3_judge.load_stage2_adapters` 를 두 prepare (v3 · v4) 가 부르고, viewer_server `/row` 도 adapters.json 을 읽음. Synatra 행으로 raw → steps 를 확인, 가짜 데이터 요청은 그대로.
  3. **steps 모드 (내장 adapter) ≈ 3.7K step**: nnetnav-live · matbee · go-browse · AndroidControl · nnetnav-exploration · WebArena-Lite · WebEvolver. 진짜로 규칙과 LLM 이 어긋난 칸 — 사람 확인 대상.
- **데이터셋을 종류별로 나눠 따로 채점하는 방향 (12/24, 하영님 제안).** A × C 칸이 trajectory 가 아닌 데이터 (과제 목록 · QA · HTML 변환) 로 차 헷갈림 → 종류마다 규칙과 LLM 판정 기준을 따로. Claude 는 2개 대신 4개 (traj · page · task · other) 를 제안 (과제만 있는 데이터를 page 규칙으로 재면 안 맞아서). 초안 `docs/dataset-kinds-draft.md`, 하영님 검토 대기. 코드에는 아직 안 씀.
  - **같은 날 다시: 두 종류로 (하영님).** "대략 나누고 싶었다" — 종류는 `traj` (화면 위의 action 이 있음) 와 `action 없음` 둘만. page · task · other 는 action 없음으로 합치고, other 중 action 이 있는 것 (world model · reward/value 라벨 · 이름이 agent) 은 traj. WebAggregatorQA 는 파일별로 나누지 않음 (하영님) → Stage 2 · 3 가 읽은 쪽이 QA 라 action 없음. 1-step grounding · insta-150k 는 하영님이 정하지 않아 Claude 가 "화면 위 action" 기준으로 붙임 (RICO-SCA · Mind2Web 1-step → traj, insta → action 없음).
- **R · G · N = browser-use · GUI agent · action 없는 데이터, N6–N11 추가 (12/24, 하영님 결정).** 종류 목록을 손으로 붙이는 대신 (초안 `dataset-kinds-draft.md` 는 참고로만 남김) 규칙 묶음으로 나눔. action 없는 데이터도 web · browser · GUI 환경 형식을 익히는 데 도움이 되어 학습에 넣는 것을 검토 → 점수가 의미 있어야 해서 N1–N5 (비어 있음 · 길이 · 깨진 글자 · 똑같은 행) 에 N6 환경 내용 없음 −20 (하영님: 버리지 않고 감점) · N7 잘림 −20 · N8 boilerplate −10 · N9 거의 중복 −10 · N10 쌍 불일치 −20 · N11 32K 초과 0 (기록만) 을 더함 (점수는 하영님 OK, 감지 기준은 Claude 시작값: HTML 태그 3개 · AX 줄 2개, boilerplate 50%, 쌍 단어 50%). N 이 걸리는 대상은 지금과 같다: adapter 가 없고 자동 추정이 "관찰 표식 없음" 으로 본 데이터셋 (HOLD_NOT_TRAJ). 가짜 데이터: R · G 행 diff 0, insta-150k (과제 + 단계 글) 300행이 N6-b 로 A → B.
  - **한 행씩 바꾸지는 않음 (Claude 판단).** adapter 가 있는 trajectory 데이터셋 안에서 action 이 없는 행은 대개 파싱이 깨진 행이라 R1-d2 · G1-d (치명) 로 둔다. 데이터셋 단위로 R/G 와 N 을 나눈다.
  - **N 으로 잘못 가는 trajectory**: `lclan/webshop_expert_trajectories` · `webagentlab/webchain` 은 실제 trajectory 인데 adapter 가 없어 N 으로 채점됨 → adapter 를 만든다 (하영님 OK). 행 구조를 사내에서 받아야 함.
- **action 없는 데이터용 LLM 판정 프롬프트 초안 n1 (12/24, 하영님 요청).** 하영님: Stage 2 보다 LLM 판정 규칙이 더 중요하다 — v4 프롬프트는 q1 (action) 이 중심이라 action 없는 표본은 늘 C · drop. LLM 은 모든 데이터셋을 판정한다는 결정 (12/23) 은 그대로 두고, N 데이터셋 표본만 `SYSTEM_N` (p1 환경이 진짜인가 · p2 구조 온전 · p3 쌍 충실 · p4 과제 분명, 각각 해당 없으면 null) 으로 보낸다. 가짜 데이터에서 `Trelis/qwen-web-agent` 가 실은 tool call trajectory 인데 adapter 가 없어 N 으로 온 것을 보고 `kind: trajectory` 를 더함 (lclan · webchain 과 같은 경우를 LLM 이 찾아 준다). `--noaction` 을 줄 때만, report 는 아직 안 읽음. 하영님 검토 대기.
  - **같은 날: 점수 계산 · report · viewer 를 붙이고 기본으로 켬 (하영님: equal weights draft).** 값이 있는 p 평균 × 20, drop = p1 = 0 · 환경 없고 p4 = 0 · 모두 null (drop 기준은 Claude 초안, 하영님이 고칠 수 있게 `stage3_llm_score.json` `noaction`). 가짜 답으로 report 5절 · `human_check_noaction.csv` · cross viewer "판정" 선택 확인. trajectory 판정 결과는 그대로 (judgments diff 없음). 고친 김에 report cross table 머리줄에 빠졌던 drop 열을 넣음 (값은 원래 있었고 머리줄만 없었음).
  - **같은 날: no-action LLM 점수에 환경 없음 −20 (하영님).** 과제 · QA 글만 있는 행 (p1 null) 이 p4 하나로 A 가 되던 것을 막음. Stage 2 N6 −20 과 같은 크기. p4 5 → 80 (B), p4 3 → 40 (C). `stage3_llm_score.json` `noaction.no_env_penalty`, 설정 버전 s10.
- **규칙 이름 R → B (browser-use), 12/28 하영님.** R · G · N 을 B · G · N 으로 (B = 'b'rowser-use). 코드 · viewer · 지금 쓰는 문서 (SCORE-RULES · score sheet · rule-case-scoring 등) 의 R1–R13 (케이스 R1-a … 포함) 을 B1–B13 으로 바꿈. **이 DECISIONS.md 의 12/27 까지 기록은 R 그대로 둔다 (그때 이름).** 예전 결과 파일 (stage2_rows · summary · judgments) 은 다시 돌리지 않아도 읽힌다: viewer 3개와 Stage 3 (`stage3_pick` · `stage3_judge.read_jsonl`) 가 읽을 때 `"R1-a"` 꼴을 `"B1-a"` 로 바꾼다. 가짜 데이터 Stage 2 재실행: 점수 · 등급 diff 0 (한 행 안 케이스 순서만 B 가 G 앞으로). summary 에 `rule_set` (B · G · B+G · N) 을 더함. 데이터셋 이름 안의 R1 (예: DeepSeek-R1 계열) 은 안 바꿈 (download_datasets.py 는 그대로).
- **N 데이터셋도 B · G 와 같은 데이터셋 판정 (12/28, 하영님 결정).** 하영님: summary 에 "보류 (trajectory 아님 후보)" 가 남아 있다 — N 규칙으로 걸러야 하지 않나. 확인: 그 데이터셋들은 이미 N 규칙 (12/24 실행은 N1–N5) 으로 행마다 채점됐지만 데이터셋 판정만 점수와 상관없이 늘 "보류 (trajectory 아님 후보)" 로 적혔다. 이제 `decision()` (A+B 30% · drop 률 · 남은 평균) 으로 사용 / 사용 (A · B 만) / LLM 검사 뒤 결정 / 보류. "보류 (trajectory 아님 후보)" 는 N 채점을 못 한 데이터셋 (압축 · 읽기 실패 등) 에만 남는다. 가짜 데이터: insta-150k · Trelis 가 "사용 (A · B 만, 비중 상한)".
- **Stage 2 viewer 데이터셋 표에 trajectory 칸 (12/28, 하영님 요청).** 종류 (browser-use · gui-agent) 옆에 trajectory / 아님 (추정) / 모름, 필터 선택도. trajectory = adapter (수작업 · 내장 · 자동) 로 B · G 채점, 아님 (추정) = 자동 추정이 관찰 열을 못 찾아 N 채점 (실제 trajectory 면 adapter 필요), 모름 = adapter 없음 (자동 추정 "확인 필요") 이라 채점 안 됨. `rule_set` 이 없는 예전 summary 는 adapter_source · decision 으로 본다.
- **Phase 1: 데이터셋 유형 · 원본 파일 선택 · adapter · step 매핑 (12/28, 하영님 요청 `docs/dataset-review-1228/PHASE1_PROMPT.md`).** 보고서 `docs/phase1-types-adapters.md`.
  - 공식 유형은 `scripts/dataset_types.csv` (TESX 113개). T → B · G (adapter), T 인데 adapter 없음 → N + "adapter 필요", E → N, S → N (N6 뺌), X · 분류 보류 → 점수 없음 (품질 drop 아님), 미분류 → 예전 경로. 도메인 (browser-use · gui-agent) 과 유형은 따로.
  - 이유: 형식 편향 없이 recall 위주로 거르려면 "trajectory 인가" 를 adapter 유무로 추정하지 않고 사람이 정한 유형으로 경로를 고른다.
  - MT-Mind2Web 매핑 버그 수정: step 위치를 원본 행 번호로 쓰던 것을 step 레코드 (원본 행 · turn · action · source_uid · step_uid) 로. Stage 3 는 같은 파일 · 위치에서 원본을 다시 읽고 `src_sub` 로 step 을 고른다.
  - adapter 오류 · 근거 없음 · 빈 확장 = **평가 보류** (grade None, 분모 밖). drop 이 아니다. 예전엔 adapter 오류 = CRIT, 근거 없음 = 100점.
  - action 설정이 없으면 target 을 비운다 (출력 마지막 줄 fallback 제거). target_type 이 action 이 아니면 B1 · B2 · B4 와 Stage 3 v4 판정을 뺀다 — 가치 점수 · 다음 화면을 action 으로 보지 않기 위해.
  - 후보 adapter (`status: candidate`) 는 Stage 2 · 3 에서 쓰지 않고 `adapter_validate.py` 로 확인한 뒤 올린다. 자동 adapter 도 같은 절차.
  - 규칙 점수 · 임계값 · Q/P 기준 · 가중치 · cross table 정책은 바꾸지 않았다 (범위 밖).
- **Phase 2–4: Rule v2 · Judge v2 · 교차표 (12/28, 하영님 요청 "Phase 2~4 구현 요청" + `docs/RULE_V2.md` · `docs/JUDGE_V2.md`).** 보고서 `docs/phase2-4-eval-v2.md`.
  - 정책은 두 설계 문서를 따랐다 (하영님 결정): 근거 부족 · 미지원 형식 = hold (등급 null), issue 별 최대 감점 한 번 (minor 5 · moderate 15 · major 35), critical 만 drop, 출처 라벨 · 개인정보 · 중복 · 오염은 점수 밖, E 일괄 환경 감점 (N6) 폐지, Judge 0–5 또는 null, 등급은 코드가 계산, T .6/.2/.2 · 상한 · episode 70/20/10.
  - 새 파일 · 새 버전으로만 (기존 runs · CURRENT · Stage 2/3 규칙 · 점수 안 바꿈). 숫자는 `eval_config.json` 에만 → `rescore` · `score --config` 로 재집계.
  - T 인데 adapter 없음은 기존 Stage 2 · 3 에서도 `hold_adapter` (예전엔 N 규칙 · no-action Judge). 요청 5-1 "N 규칙 · no-action Judge 로 떨어지지 않게".
  - **Claude 가 정한 구현 세부 (하영님 확인 필요하면 바꿈):** 대상 ID 가 관찰에 없고 완전성 미확인이면 moderate (`obs_complete` 선언 때만 major) · 반복은 같은 행동 key + 같은 관찰 hash 3번 이상에서 3번째부터 · 종료 뒤 행동은 episode 결함 moderate (step 감점 아님) · history 불일치는 절반 넘을 때만 minor · 근처 중복 후보 = 숫자를 # 로 바꾼 목표+출력이 같은 것 (표시만) · episode 완전성 = 한 행 안 여러 step, 또는 step 번호가 0/1 부터 빠짐없이 이어질 때 (표본 실행에선 행 사이 episode 는 excerpt) · Judge 창 12 step · 겹침 2, 창으로 나뉜 episode 는 episode 판단 없이 steps_only.
  - 가짜 데이터에서 찾은 것: validator 가 출력 마지막 줄만 parser 에 줘서 WebEvolver · nnetnav-live 를 "action 아님" 으로 봄 (= 요청 5-2 의 형식 편향), matbee/web_policy_sft obs 0% 는 llama3 템플릿 끝 머리를 관찰로 읽은 adapter 문제, Android `!FUNCTIONCALL` 의 `parameters` 를 못 읽음.
  - 실제 데이터 없이 확정하지 않음: 후보 adapter 16개 열 이름, LangAGI value 척도, thuml 출력 열, lamshiu.
- **사내 adapter-check-v2 결과 (12/29, 하영님 붙여 넣음, `--candidates -k 200`, pytest 62 통과).** T valid 35 / partial 17 / failed 6, E 9 / 2 / 9, S 18 / 1 / 0.
  - 바로 고친 것 (validator · parser 형식 편향): browser-use 라이브러리 action 목록 (`[{"click_element": {"index": 12}}]`) 을 parser 가 못 읽어 cloot2/browser-use-text action 꼴 0% → `browser_use` 형식 추가. 화면 이미지만 있는 step 을 validator 가 "관찰 없음" 으로 셈 → 이미지 참조도 관찰로 (Rule v2 B7 과 같게).
  - 원본 형식을 봐야 하는 것은 `scripts/peek_rows.py --preset v2-check` 로 열 구조 · 추출 결과를 받아 고친다 (추측으로 adapter 를 고치지 않음): E 9개 output 열 0% (Mozilla smart-form-fill 5 · WebSRC · Rico · kgmyh · Screen2AX), T adapter 없음 5개 (LangAGI 2 · WM-webarena · web-value · lamshiu), WPRM checklist 0%, AutoDroid-V2 · Workarena · webagent-dom · RICO-SCA · **oumi (정식인데 action 꼴 0% → Rule v2 에선 전부 parser_error 보류가 됨)** 출력 형식 미인식, Skyler215 · Reduced-A11y · mind2web-utg · webchain instruction 0%, thuml · isaiahbjork mind2web obs 0%, eto obs 48%, WebCoT 79%, neulab 보류 132/516.
  - 추정 (peek 로 확인): WebEvolver 의 long 107 은 world model (다음 화면) 행이 섞인 것 → 단위 분리 필요. computer-use-psai 는 200행 → 281,849 step (행당 ~1,400 event, 화면 수 ≠ event 수) → 저수준 event 를 행동 단위로 묶어야 할 수 있음.
  - 잘 된 것: AitZ (mirror) valid · 이미지 400/400, MT-Mind2Web 200행 → 2,364 step, oumi · Trelis · betterwright · rmems · AgentBank · miniwob · LangAGI reward/value 추출 100%.
- **peek-1229 로 adapter 고침 (12/29, 하영님이 `peek_rows.py --preset v2-check` 결과를 붙여 넣음).**
  - 공통 parser (형식 편향, 데이터셋 이름 예외 아님): 태그로 나뉜 action `<action>TYPE</action><selector>textbox=…</selector><value>…</value>` (oumi: 정식인데 action 꼴 0% 였던 원인), `<action>click('a1')</action>` (Workarena), `<tool_call>[…]</tool_call>` (webagent-dom), OpenHands `<function=…><parameter=…>` (neulab), 객체 메서드 script `$button.tap()` · `{"plan", "script"}` (AutoDroid-V2), 좌표 dict `{"x", "y"}`, `[Rationale] … [Action]` 설명 분리, `keywords` 인자.
  - adapter 공통 기능: 열 값이 JSON 글이면 경로가 그 안으로 (`pos_candidates[0].backend_node_id`), `as_json` (bbox 목록을 좌표로, RICO-SCA), E 설정은 `scripts/e_fields.json` 에 따로 (adapters.json 에 넣으면 기존 Stage 2 가 T adapter 로 볼 수 있음), 출력 열 이름 추정에 `expected`, events reader 의 `skip_actions` (마우스 move) · `obs_from_event` (event 안 accessibility_tree).
  - 설정 고침: WebCoT (목표 정규식, 21% 는 웹 관찰 없는 상위 planner 차례 → 보류가 맞음), Skyler215 (Instruction 뒤 [SEP] 없음), eto (Observation: 없는 user 글 절반), RICO-SCA, thuml (prompt 는 목록 → prompt[0].content), isaiahbjork mind2web (관찰 = conversation[1] 추정), psai, neulab (full_sft_openhands 는 `content` 가 아니라 `conversations`). 새 후보: LangAGI HTML-with-tao · policy_rationale · WM-webarena-sft · web-value-sft (척도 [0, 1] 은 system 지시문 근거). E: Mozilla field-detection · e2e, kgmyh (prompt/completion), Screen2AX (이미지 → tree), wcag pair.
  - **Claude 판단, 하영님 확인 필요:** creative-graphic-design/Rico 는 주석 열 없이 view hierarchy 뿐 → e_role raw 로 둠 (CSV 는 annotation). 유형 재검토 후보: WPRM checklist (정답 action 없음, prompt + checklist), mind2web-utg (크롤러 탐색 기록, 과제 없음), Reduced-A11y-CUA (과제 열 없음), MHkhan50/a11ybridge (모델 선택 실험 로그), lamshiu (states.json 은 상태 색인뿐).
  - 아직 못 본 것 (`--preset v2-check2 --all-files`): WM-webarena · web-value 의 user 글, webchain 과제 글 파일, WebEvolver 두 번째 파일 (world model 추정), Mozilla 나머지 3개, WebSRC 질문 파일 (zip 안 csv).
- **peek-1229b · adapter-check (12/29 오후, 사내 `--candidates -k 200`).** 전 커밋 뒤 T valid 35 → 49, E 9 → 16. 남은 것 고침:
  - **다른 파일 열 붙이기 (`join`):** webchain 과제 글은 `traces.parquet` 의 `user_query` (actions.trace_uid = traces.uid). adapter 설정 `join` 을 data_files 가 row_filter 에 실어 모든 읽기 경로 (Rule v2 · validator · judge · peek) 가 같은 행을 본다. 붙인 열은 `join.<열>`. 원본 열은 그대로.
  - **E 설정의 `files`:** a11ybridge 는 `pages.jsonl` 만 (agent_choices.csv 는 모델 실험 기록).
  - **같은 내용 중복 파일 제외 (Claude 판단, CSV input_exclude):** neulab 의 `full_sft_openhands` · `full_sft_sweagent` 는 `full_std` 와 같은 episode (id webshop_0 …) 를 다른 형식으로 담음 → 세 번 세지 않게 `full_std` 만. WebEvolver 의 `webevolver_world_model_sft.jsonl` 은 다음 화면 예측 (target 이 다름) → policy 파일만. world model 파일을 next_state 로 따로 볼지는 하영님 결정.
  - parser: script 열 (`{"plan", "script"}`) 은 대입 · 조건 줄이 섞여도 행동 호출만 모음, OpenHands `execute_ipython_cell` 의 code 안 행동, long_tap.
  - 설정: web-value `Score: 0.29` 변형, WM-webarena (`User objective:` · `Current action:`), isaiahbjork mind2web 은 conversation[1] 이 'Task:' 한 줄뿐이라 관찰 없음 (보류가 맞음, S 재분류 후보), webagent-dom 과제 정규식은 추정, Reduced-A11y 는 event 파일만, Mozilla 3개 (forms_en-GB · non-standard · relevant-tabs) E 설정.
  - 아직: AutoDroid (action 꼴 4% — 못 읽은 출력 확인 필요), wcag pair 33%, WebSRC (zip 안 질문 파일), Reduced-A11y 과제 (metadata_N.json), lamshiu (숫자 상태 · 전이뿐 → T 로 읽을 글 없음).
- **peek-1229c · adapter-check (12/29 저녁, 사내).** T valid 49 · partial 6 · failed 3, E 18 · 1 · 1. 고침:
  - **webchain 읽을 파일 없음:** `files: ["actions.parquet"]` 이 하위 폴더 안 파일과 안 맞았음 → 폴더 없는 glob 은 파일 이름에도 맞춘다 (`dataset_types.match`).
  - **AutoDroid action 꼴 4%:** 출력 JSON 문자열 안에 실제 줄바꿈 (엄격한 JSON 아님) → `strict=False`. script 의 `$x.match('Camera').tap()` (호출이 이어진 대상), 줄 끝 `# 주석`.
  - WebCoT · WebEvolver 의 인자 없는 한 단어 `goback` · `restart` (새 verb restart, 대상 검사 없음), neulab `<finish> </finish>` → stop.
  - **neulab full_std (Claude 판단):** 첫 user 글은 역할 소개라 과제는 WebShop 화면의 `Instruction: [SEP] … [SEP]` 로. 역할 소개에 답한 `Ok.` 는 step 으로 만들지 않음 (원본은 그대로).
  - wcag: 파일 3개 중 `pairs.jsonl` 만 (다른 2개는 열이 달라 0% — 이름 미확인).
  - webagent-dom 과제 글 = DOM 뒤 `Task:` 줄 (확인됨), 뒤에 `Previous actions:` JSON.
  - peek `--fail-only` 는 action target 만 (평가값 · 다음 화면은 action 꼴이 아니어도 정상).
- **Reduced-A11y 과제 글 (12/29, 하영님이 metadata_1.json head 를 붙여 넣음).** 과제 폴더 (`<조건>/<번호>/`) 마다 앱별 event 파일 · 시점별 a11y tree 파일 · `metadata_N.json`. metadata 의 `task` = task_id · task_title · instruction · context · task_group · difficulty · success, `session.applications` = 앱별 event 파일 · a11y tree 파일 · 웹 탭 (url · dom · a11y 경로). → 같은 폴더 json 을 붙이는 `join: {"sibling": "metadata_*.json", "cols": ["task"]}` 추가, 과제 = `join.task.instruction`, 성공 여부 meta. a11y tree 를 시점에 맞춰 관찰로 잇는 것은 아직 (event timestamp ↔ 파일 이름 시각).
- **WebSRC 구조 확인 (12/29, 하영님이 zip 목록 · dataset.csv · json · txt 를 붙여 넣음).** zip = `release/<분야>/<사이트>/dataset.csv` (question · id · element_id · answer_start · answer) + `processed_data/<페이지 7자리>.{html, json, png, txt}`. id `sp0400001` + 질문 번호 5자리 → 페이지 `0400001`. json = 요소 tid → 위치 · 글꼴, txt = 제목 · URL, html 은 요소마다 tid. 예전엔 html 만 행으로 읽어 output 0% 였음.
  - → E/qa: 압축 안 csv 를 줄마다 한 행으로 (`row_filter: archive:.csv`, CSV 에 없으면 E 설정에서), 같은 압축 안 페이지 html · txt 를 붙이는 member join (`{dir}/processed_data/{m}`). source = 페이지 html, question · answer = csv. 정답 위치 (element_id = tid, answer_start) 는 원본 열 그대로.
  - CSV (dataset_types.csv) 의 target_type 은 transformation 인데 실제는 qa — e_fields.json 의 e_role 로 qa. CSV 고칠지는 하영님.
- **Judge 시험 판정 표본 (12/29, 하영님 요청).** "units.jsonl 기준으로 데이터셋마다 20 trajectory 정도씩 모든 데이터셋을 Judge 로 돌려 보기" → `judge_v2.py prepare --per-dataset N --seed S` 추가. episode 단위로 통째 뽑고 (episode 없는 데이터셋은 원본 행 = 1 trajectory), 안 뽑힌 단위는 targets 에 `not_sampled` 로 남겨 cross 에서 빠진 이유가 보이게. Rule 은 전체 표본 그대로라 비교는 뽑힌 단위에서만. S 는 여전히 판정하지 않음 (deferred_S).
- **Judge 시험 응답 "괜찮은지" 보는 법 (12/29, 하영님 질문).** `scripts/judge_check.py` 로 여섯 가지를 한 장에: 통신 (API 오류 · finish=length 잘림 · 요청당 token · 남은 요청 예상 token), 형식 (parser_error 비율 · 사유), 문항별 0–5 분포와 null 사유 (한 값만 나오면 변별 없음 표시), 점수를 줬는데 관찰 메모 · 근거 id 가 빈 비율, Rule 과 같은 단위 등급 교차표 (입력 hash 불일치 0 확인), 사람이 읽을 표본 (입력 앞뒤 · 답 원문 · 점수). 통과 기준은 제안일 뿐 (오류 · 잘림 0, parser_error < 5%, 변별 있음, 표본이 입력과 맞음) — 정하는 것은 하영님.
- **실제 Judge 20건 시험 (12/29, 하영님 실행 · judge_check 붙여 넣음).** 905 요청 중 20 응답: API 오류 0 · 잘림 0, 요청당 입력 3,000 · 출력 922 token, 15s. 단위 76개: hold 66% · graded 29% · parser_error 5%. 근거 빈 비율 0%, 입력 hash 불일치 0. 사람이 읽은 표본 (cloot2): 점수 · 메모가 입력과 맞고 explanation 의 근거 없는 주장 (unsupported_claim) 을 잡음.
  - **hold 66% 의 원인 = psai (단위 60/76):** event 의 accessibility_tree 가 tree 내용이 아니라 녹화 PC 의 파일 경로뿐. Judge 는 올바르게 insufficient_evidence, Rule 은 경로를 관찰로 보고 A 를 줌 (Rule A → Judge hold 19 의 대부분). → reader 가 경로만 있는 값은 관찰로 쓰지 않고 meta.obs_ref 로 (Claude 판단, 형식 문제), app_opened (배경 프로세스 시작) 도 행동에서 뺌. 실제 a11y 스냅숏이 데이터에 있는지 확인 전까지 psai 는 Judge 에서 빼기를 권함 (`prepare --exclude`).
  - **parser_error 4:** 근거 id 를 목록이 아니라 펼쳐서 씀 (`[5,"scored","…","goal","s1.obs"]`), E 문항에 status 'ok'. 설계대로 엄격 유지하고 (형식 오류 = parser_error), `judge_v2.py invalid` 로 형식 오류 응답만 옮겨 다음 call 이 한 번 다시 보내게 함 (--max-tries 2, 무한 재과금 없음). 관대하게 고쳐 읽을지는 하영님 결정.
- **Judge 시험 2차 p20b (12/29, psai 제외, 51 응답).** 오류 0, 잘림 1 (출력 4,000 = `call --max-tokens` 기본값에서 끊김; 추론 token 포함). 요청당 입력 2,326 · 출력 496 token. 단위 53: graded 60% · hold 28% · parser_error 11%. 근거 빈 비율 0%, hash 불일치 0. 표본 읽기: Mind2Web · WebEvolver · html-to-markdown 점수 · 메모가 입력과 맞음, web-value-sft 는 0.5 value 판단이 Apr 5 클릭을 놓친 것을 wrong_value 로 잡음.
  - parser_error 형식이 반복됨: 근거 id 를 공백 문자열 (`"s1.hist s1.obs s1.out"`) · 펼친 목록으로, E 문항 status 'ok'. 재요청만으로는 11% 가 계속 과금됨 → 관대하게 읽을지 하영님 결정 대기.
  - hold 남은 것: Anish13 은 데이터의 current_state.obs 자체가 짧게 끊김 ([179 에서 끝, 우리 truncated 표시 없음) → 클릭 대상 751 이 안 보여 근거 부족. isaiahbjork/web-agent-mind2web 은 관찰 없음 (S 후보). 원본 확인 필요.
  - q4 (학습 가치) 가 31/46 이 3 ("routine") 에 몰림 → 변별 약함. 앵커 조정은 하영님 결정.
  - Rule A → Judge C 6 · hold 7: Rule 이 놓친 것 (wrong_target · unsupported_claim) 을 Judge 가 잡음.
- **Rule v2 가 느렸던 진짜 원인 (12/29, 하영님 · 사내 Claude 보고 → 합성 데이터로 재현).** MT-Mind2Web 하나에 약 4시간. 사내 Claude 는 slim_row 를 의심했지만 slim_row 는 desktop 데이터셋에만 동작해 무관. 원인은 `rules_v2.obs_ids`: backend_node_id 마다 관찰 앞부분 전체에 `<(\w+)[^<>]*$` 정규식을 다시 돌려 O(n²) 이상. 합성 MT 꼴 (3행 × 4 step, 1,500 노드) 이 100초 넘게 안 끝남 → 마지막 '<' 만 보도록 고친 뒤 20행 × 18 step × 3,000 노드가 12.6초. 결과는 같음 (테스트). Claude 판단 (성능 버그, 규칙 변경 아님).
- **`rules_v2.py score --workers N` (12/29, 하영님 요청 "16개 코어 쓰게").** 데이터셋 단위로 프로세스 병렬, 출력 순서 · 내용은 직렬과 같음 (테스트). 공유 서버라 코어 절반 이하 권장. 한 데이터셋 안은 나누지 않음 → 전체 시간 ≥ 가장 느린 데이터셋. summary 에 읽기 · 단위 · 규칙 초를 남겨 다음에 어디가 느린지 바로 보이게 함.
- **Judge 표본 전체 p20b (12/29, 하영님 실행).** 요청 498 전부 성공 (call.log), 입력 약 125만 · 출력 약 25만 token, 22분. judge_check 에는 응답 382 만 잡힘 → 116 은 `invalid` 가 형식 오류로 옮긴 것으로 추정 (확인 대기). 맞다면 첫 응답 형식 오류 ≈ 23%, 그리고 한 번 다시 보낸 6개도 같은 형식으로 또 틀림 → 다시 보내기로는 안 줄어듦.
  - 단위 390: graded 58% · hold 41% · parser_error 2%. 근거 빈 비율 0%, hash 불일치 0.
  - hold 는 데이터셋에 몰림: Anish13 19/19 (관찰이 약 500자에서 끊김, 두 표본 모두), Mind2Web reward-model 20/20 · value-model 18/20, isaiahbjork/web-agent-mind2web 19/20 (관찰 없음), nnetnav 14/19, webagent-dom 12/19, webagent_policy_rationale 11/20, WM-webarena 10/20. 원인 확인용으로 judge_check `--dataset` · `--status` 표본 필터 추가.
  - 표본 읽기: webagent_policy_rationale 에서 날짜 · 시간이 기본값 (Today 1:00 AM) 인 채 제출하는 것을 잡아 C, webagent-dom 은 4성 근거 없음을 unsupported_claim, isaiahbjork 은 관찰 없음으로 맞게 보류.
  - Rule A → Judge C 56 · hold 72. q4 는 394 중 267 이 3 (변별 없음), E p1 은 28 중 27 이 5.
- **Judge 형식 오류 원인 (12/29, invalid 사유 131개).** status 'ok' 62 · 'supported' 9 (모두 E p1) → **프롬프트 버그 (Claude)**: SCHEMA_E 가 status 값을 나열하지 않고 `status` 라고만 씀. T 와 같이 `"scored"|"not_applicable"|"insufficient_evidence"` 를 적도록 고침 (E 요청 uid 만 바뀜, T 는 그대로; prompt_version 은 두지 않음). 나머지 근거 id 표기 (4-item 아님 30 · 목록 아님 24) 는 `judge.lenient_format` (기본 false, 하영님 결정) 로 고쳐 읽을 수 있게 함 — 펼친 id · 문자열 id · 정수 점수의 'ok'/'supported' 만, 경고 `lenient:*` 로 남김. 켜면 `invalid --restore` 로 옮겨 둔 응답을 되돌려 다시 과금 없이 읽음.
- **Mind2Web reward-model hold 원인 (12/29, 표본 2).** q1 근거 부족 사유가 "numeric judgment has no supplied scale" — web-value-sft 처럼 `value_scale` 이 adapter 에 없어 Judge 가 점수 범위를 모름. reward_score · value_score 실제 범위를 사내에서 확인한 뒤 value_scale 추가 예정 (데이터 없이 범위를 정하지 않음). 같은 표본에서 explanation 이 관찰에 없는 "변경" 을 사실처럼 쓰는 것을 unsupported_claim (q2=1) 으로 잡음.
- **lenient_format 켬 · Mind2Web reward/value value_scale (12/29, 하영님 결정 · 사내 확인).** `judge.lenient_format: true`. reward_score · value_score 는 6,125개 모두 문자열 0.0–0.967, 값이 1/30 · 1/28 · 1/26 … 꼴 → `value_scale [0,1]`. 값 모양이 품질 판단이라기보다 step 비율로 보여, Judge 가 "판단이 맞나" 를 물을 대상인지 (target_type evaluation 유지 여부) 는 하영님 판단 대기.
- **버그: call 이 Judge v2 답을 '받음' 으로 못 봄 (12/29, 하영님 발견 "재사용이 안 되는 것 같아").** `stage3_judge.done_uids` → `any_answer_ok` 가 v1–v4 형식만 알아봐, v2 답 (`{"units": …}`) 이 있어도 전부 다시 보냄. 그래서 (1) prepare --reuse 로 넣은 352 개가 무시되고, (2) p20b 전체 실행 때도 이미 받은 51 개를 한 번 더 과금한 것으로 보임. v2 답을 알아보도록 고침 (테스트). score 는 같은 uid 중 먼저 성공한 답을 쓰므로 중복 응답이 결과를 바꾸지는 않음.
- **Judge 시험 p20c (12/29, lenient 켬 · E 스키마 수정 · reward/value value_scale 후).** 498 요청 모두 응답, 오류 0, 요청당 입력 2,505 · 출력 416 token. 단위 506: graded 65% · hold 31% · parser_error 4% (q4 not a 4-item list 18 · q2 3 — lenient 로 못 고친 새 모양, 표본 확인 대기). lenient 로 고쳐 읽은 것: ids_spread 39 · ids_string 33. 근거 빈 비율 0%, hash 불일치 0.
  - Mind2Web reward/value-model: 범위를 주자 hold 20 → 12 · 13, 나머지는 C/B (explanation 이 관찰에 없는 변화를 사실처럼 씀 → q2 낮음). E 데이터셋도 대부분 graded (selenium A 18, html-to-markdown A 15, crawlerlm B 12).
  - 변별 약한 문항: q4 296/485 가 3, E p1 98/100 이 5, p4 는 5 만 (20). E issue code 는 목록이 없어 Judge 가 새 이름을 지어냄 (location_detail_omitted 등) → 집계가 흩어짐. SCHEMA_E 에 code 목록을 줄지 하영님 결정.
  - hold 가 남은 곳: Anish13 19/20, isaiahbjork/web-agent-mind2web 19/20, nnetnav 14/21, webagent-dom 12, webagent_policy_rationale 11, WM-webarena 10, cloot2 8 — 데이터 쪽 원인 (관찰 끊김 · 없음) 확인 대기.
- **p20c 표본으로 본 남은 원인 (12/29).**
  - parser_error "q4 not a 4-item list": tcod-webshop 답이 q1 근거 id 를 펼쳐 쓴 뒤 `scores` 를 일찍 닫아 q2 · q4 · q5 가 unit 바로 아래로 나옴 (JSON 은 유효, 끝에 "issues Berg," 같은 깨진 문자열). 점수 내용은 정상 → lenient_format 이 켜져 있을 때 scores 로 옮겨 읽게 함 (`lenient:scores_hoisted` 경고). Claude 판단 — 하영님이 켠 관대 읽기의 같은 종류로 봄. 원치 않으면 되돌림.
  - nnetnav hold: action 은 `click('225')` 인데 관찰의 id 는 9320 대 (다른 id 체계) → 관찰과 action 이 같은 화면 id 로 이어지지 않음. 데이터 특성, 처리는 하영님 결정.
  - Anish13 hold: current_state.obs 가 약 500자에서 단어 중간 ("StaticT") 에 끊김, 우리 쪽 잘림 표시 없음 → 원본 필드 자체가 짧은 것으로 추정 (확인 대기). past_actions 가 줄바꿈 문자열 하나라 history 가 한 항목으로 보이던 것은 줄마다 나누도록 adapter 수정.
- **p20c 다시 읽기 · Anish13 원본 (12/29, 사내).** scores 옮겨 읽기로 parser_error 21 → 14 (3%), graded 67%. 남은 14 는 다른 모양 (q4 12 · q2 2), 3% 라 그대로 parser_error 로 둠 (Claude 제안).
  - Anish13: 원본 `current_state.obs` 가 **딱 500자** (state_id · screenshot 경로 · url 과 함께) → 데이터셋 자체가 관찰을 500자로 잘라 저장. 클릭 대상 id 가 관찰에 거의 안 나와 Judge 는 구조적으로 보류할 수밖에 없음. psai 처럼 Judge 에서 뺄지 하영님 결정.
- **Judge 전체 실행 전 결정 (12/29, 하영님).**
  1. Judge 에서 뺌 (`eval_config judge.exclude_datasets`, 데이터 삭제 아님): psai (관찰 = 파일 경로), Anish13 (원본 관찰 500자), isaiahbjork/web-agent-mind2web (관찰 없음), nnetnav (action id ≠ 관찰 id 체계). prepare 가 매번 자동으로 뺌.
  2. q4 (학습 가치) 가 3 에 몰리는 것은 그대로 둠 — 등급 점수 (T 가중치 q1 · q2 · q5) 에 들어가지 않으므로.
  3. E 도 issue code 목록을 줌: source_unreadable · source_truncated · structure_lost · missing_content · wrong_value · unsupported_claim · wrong_region · broken_pair · empty_conversion · label_conflict · unclear_request · missing_context (목록은 Claude 가 E 문항 p1–p4 와 p20c 에서 나온 이름으로 짬). E 요청 uid 가 바뀌어 E 만 다시 과금됨. issue code 는 등급에 안 들어감 (drop 판정은 code 종류와 무관).
  4. Mind2Web reward/value-model 을 evaluation 으로 볼지는 설명 다시 드림 (하영님 "무슨 말인지 모르겠어").
- **Mind2Web reward/value-model: 점수 무시, 일반 action 데이터셋처럼 판정 (12/29, 하영님 "숫자를 무시하도록").** adapter: target_type action, target = `target_action_reprs`, explanation = `rationale` (새 adapter 키 `explanation`), value_scale · 점수 필드 뺌. dataset_types.csv 도 action 으로. 예전 메모 "후보를 정답 행동으로 간주 금지" 는 이 결정으로 대체 — 후보 행동이 관찰 · 목표에 맞는지를 q1 으로 본다. Rule 단위 input_hash 가 바뀌므로 Rule 을 다시 돌려야 Judge 와 이어짐.
- **`rule_check.py` (12/29, 하영님 "rule 다 돌았는데 뭘 확인해야 하지?").** rule_summary.jsonl 한 파일로: 끝까지 돌았나, 느린 데이터셋 (읽기 · 단위 · 규칙 초), 평가 못 한 데이터셋과 이유, 데이터셋별 등급 · 보류 · 주된 실패 aspect, 보류 50% 이상 · 전부 A (Rule 변별 없음) 표시. 같은 프로세스에서 score 를 두 번 부르면 로그 파일이 안 생기던 것 (logging.basicConfig) 은 force=True 로.
- **rule-v2-1229b 결과가 비어 있던 이유 (12/29, 사내).** 17:41 에 96 데이터셋이 끝났지만 (로그), 21:00 에 같은 `--out` 으로 다시 시작한 실행이 결과 파일을 "w" 로 열어 비움 (rule_summary 의 at = 21:00). → `rules_v2.py score` 는 결과가 있는 폴더를 거부, 덮으려면 `--overwrite`. 끝난 실행 로그에서 본 속도: 데이터셋당 대부분 수 초, 느린 곳은 GUI-360 304s · agentnet 50s 로 거의 읽기 시간 (규칙 계산 0s).
- **Rule v2 1229c 점검 (12/29, 사내 rule_check).** 113 데이터셋 중 96 에서 단위, 데이터셋 시간 합 18.7분 — MT-Mind2Web 은 약 4시간 → 89초 (읽기 41 · 단위 4 · 규칙 44). 가장 느린 곳은 GUI-360 (읽기 322초). 단위 51,421: hold 55% 지만 psai 하나가 26,922 (행 200 이 step 수만 개로 펼쳐짐, 관찰 = 경로라 전부 보류); psai 를 빼면 hold 약 5%. graded 는 A 89% · B 11% · C 3 → Rule 은 형식 · 근거 위주라 품질 변별은 Judge 몫 (전부 A 인 데이터셋 49개).
  - **Rule 버그 2개 (Claude):** (1) AX id 정규식이 숫자만 읽어 BrowserGym bid (a180) 를 못 찾음 → Workarena Grounding 182 · webagent-r1-distill 178 이 B. `[A-Za-z]{0,3}\d+` 로. (2) Mind2Web reward-model 의 fields.target_id = action_uid (uid 문자열) 를 화면 id 로 찾아 Grounding 198 실패 → 필드 뺌.
  - 아직 원인 모름 (표본 필요): TIGER-Lab/BrowserAgent Grounding 84, webagent_policy_rationale Grounding 78, neulab Validity 742, AgentBank Validity 157 · action_parse "Selection" 43, BlitherBoom action_parse (여러 줄 method script) 53.
- **Judge 시험 p20d (12/29–30, 사내).** 이번엔 Rule 1229d (96 데이터셋) 위라 판정 데이터셋이 25 → 73, 요청 1,454 (입력 평균 3,126 · 최대 35,089 token, 출력 528). Claude 가 "새 과금 140 정도" 라고 한 것은 틀림 — 예전 Rule 1229 가 데이터셋 일부만 있었던 것을 놓침. 오류 0, 잘림 7 (출력 8,000 에서; 단위가 많은 큰 요청). 단위 2,250: graded 83% · hold 15% · parser_error 2%. 근거 빈 비율 0%, hash 불일치 0. MT-Mind2Web Rule 87초 확인.
  - Rule A → Judge C 305 · hold 289: Rule 이 못 보는 품질 문제를 Judge 가 잡음. 표본 (rmems episode 복구 쌍 · nnetnav-wa 빈 관찰 보류 · crawlerlm datetime 누락 missing_content) 모두 입력과 맞음. E issue code 가 목록 안에서 나옴 (missing_content 50 · source_truncated 86).
  - hold 몰린 곳: RICO-ScreenAnnotation 20/20, Mozilla field-detection 19/20, mind2web-utg 18/18 (목표 없음), RICO-SCA 16, Reduced-A11y 14, Mozilla e2e 12, HtmlRAG 12, webagent-dom 12, GUI-360 11, agentnet 11, webagent_policy_rationale 11, WM-webarena 10. 원인 표본 확인 대기 (judge_check --dataset 에 쉼표로 여러 개 · 데이터셋마다 k 개).
- **Judge p20d 보류 표본 → 입력 수정 (12/30, 하영님 결정).** 표본 6개 모두 Judge 판단은 맞았고 원인은 입력.
  - RICO-ScreenAnnotation: 원문이 화면 번호뿐 (화면은 이미지) → Judge 제외 (eval_config exclude_datasets). 데이터 삭제 아님.
  - GUI-360: 원본 control_rect 를 버리고 이름만 넘겨 좌표 클릭을 확인 못 함 → 컨트롤 줄 끝에 `@[l,t,r,b]` (gui_rules.compact_screen). Rule 관찰도 바뀜.
  - Reduced-A11y: 원본에 화면 트리 없음 (창 · 포커스 · 커서 아래 요소뿐) → mouse_move 행은 단위로 만들지 않음 (adapter skip_actions + skip_path, ⓐ안). click 은 커서 아래 요소로 확인.
  - HtmlRAG: user 글 = HTML (최대 19만 자) 뒤에 `**Question**` · 과제 설명 → 앞에서 잘려 질문이 사라짐. e_fields.json 으로 HTML 은 r1.src, 질문 · 과제는 r1.q, 답은 assistant.
  - Mozilla field-detection (12/30 하영님 확인): HTML 을 고치는 대신 원문 순서만 바꿈 — fields (입력칸 목록) 를 html 앞으로 (e_fields.json). html 이 최대 25만 자라 뒤의 fields 가 잘렸음.
  - RICO-SCA (12/30 하영님 확인): 화면 구조 JSON 을 요소당 한 줄로 압축 (class 끝 이름 · text · resource-id · content-desc · bounds · clickable · hidden). 요소는 지우지 않고 반복 키 (ancestors · pressed · draw …) 만 뺌. adapter obs spec `"compact": "android_vh"`.
- **Judge 시험 p20e (12/30, 사내).** 12/30 입력 수정 반영. 단위 2,225: graded 86% (p20d 83%) · hold 12% (15%) · parser_error 2%. hash 불일치 0, 근거 빈 비율 0%.
  - 고쳐짐: Mozilla field-detection hold 19 → 0 (A15 B5), RICO-SCA hold 16 → 1 (A16 C3), ScreenAnnotation 제외.
  - HtmlRAG: hold 12 → C 12 (질문이 보이자 답을 낮게 봄) — 진짜 품질인지 표본 확인 필요.
  - 안 고쳐짐: GUI-360 hold 12 (좌표를 붙였는데도), Reduced-A11y hold 11/15 (mouse_move 를 빼도). 표본 확인 대기.
  - p20e 표본 (12/30): **HtmlRAG C 는 진짜 품질** — 답이 제목 한 줄 (과제의 20단어 이상 조건 위반) · 300단어 초과 발췌를 Judge 가 짚음. 원본 `score` 열 (예 0.545) 이 자동 생성 라벨 점수로 보임 (미확인). **GUI-360** 은 좌표가 이제 Judge 에 감 (`@[l,t,r,b]` 확인) — 남은 보류는 컨트롤 목록에 없는 것 (PowerPoint 슬라이드 안 그림 · 파일 대화상자의 선택 파일) 이라 화면 이미지 없이는 판정 불가. **Reduced-A11y** 는 click 도 이전 행동 · 화면 트리 없이 커서 아래 요소 하나뿐이라 보류 (mouse_up 같은 쪼개진 event 도 있음).
- **12/30 하영님 결정:** Reduced-A11y 를 Judge 에서 뺌 (eval_config exclude_datasets, 데이터 · Rule 결과는 그대로). GUI-360 보류는 그대로 둠 — "화면 이미지가 있어야 판정 가능" 이라는 결과로 남기고, 이미지를 보는 Judge 가 생기면 그때 판정.
- **코드 리팩터링 — 실행에 필요한 파일만 (12/30, 하영님 요청).** 전체 실행 경로 (stage1 → rules_v2 → judge_v2 → stage3_judge call → rule_check · judge_check) 의 import 를 따라 남길 파일 17개 + 설정 4개를 정하고 나머지를 지움. 하영님 선택: 진단 도구 (peek_rows · adapter_validate · download_datasets) · Phase 4 (cross_v2 · viewer) · tests · 옛 문서 모두 삭제, v1 의존 (stage3_judge 가 import 하는 stage3_pick · stage3_traj) 은 파일만 남기고 코드는 안 고침. 지우기 직전 tests 를 지운 뒤 코드에 돌려 95 passed (실패 2 = 지운 파일 참조) 확인. 이제 이 세션에는 회귀 시험이 없다 — 동작 확인은 사내 로그로. 모두 git 기록 (f3ebeca) 에서 되살릴 수 있음.
- **run_pipeline.py — Rule · Judge 한 명령 (12/30, 하영님 요청).** 이유: Rule 이 다 끝나야 Judge prepare 를 할 수 있어 비효율적이고 남에게 설명하기 어려움. 게다가 prepare 는 Rule 이 읽은 원본을 다시 읽었다 (GUI-360 읽기만 300초+).
  - 구조: rules_v2 의 데이터셋 worker 가 단위를 만든 직후 (규칙 전) 같은 단위로 Judge 요청을 만든다 (`judge_v2.dataset_requests`, prepare 와 같은 함수). 부모는 Rule 파일을 쓰고 요청을 API 스레드로 바로 보낸다 (`stage3_judge.make_one`, call 과 같은 함수). 끝나면 judge score · rule_check · judge_check.
  - 예산 (하영님: 요청 수 상한): `--max-requests` 없이는 보내지 않음. 상한에 닿으면 보내기만 멈추고 요청은 계속 만든다 → 남은 것은 `stage3_judge.py call`.
  - 확인: 따로 돌린 결과 (rules_v2 score → prepare → mock → score) 와 rule_steps · rule_episodes · units · requests uid · targets · judge_units 가 같음. 상한 · resume · reuse · 결과 있는 폴더 거부도 시험. 예전 tests 109 도 바뀐 코드에서 통과. (tests 는 저장소에 다시 넣지 않음 — 12/30 하영님이 지움.)
  - 주의: Rule worker 는 fork 이고 부모에 API 스레드가 있다. rules_v2 --workers 도 원래 Pool 스레드가 있는 부모에서 fork 했으므로 같은 종류 (자식은 로그 · API 를 쓰지 않음).
- **전체 실행 메모리: 조각 읽기 (12/30, 하영님 승인).** 첫 `run_pipeline --workers 6` 전체 실행 (표본 없이) 에서 사내 CPU 서버가 멈춤 (메모리 부족으로 추정 — 로그 확인 전). 원인: rules_v2 가 데이터셋 전체 행을 메모리에 올린 뒤 단위 · 규칙 결과 · Judge 요청을 모두 만들어 부모 프로세스로 넘겼다. 지금까지는 `--sample 200` 시험만 해서 드러나지 않음. 그때까지 안내한 `--workers 6` 도 원인 (Claude 의 안내 잘못).
  - 고침: 원본을 `--chunk-rows` (기본 1000 행) 또는 `--chunk-mb` (기본 100 백만 자) 씩 읽는다. 조각마다 단위 → (파이프라인이면) Judge 요청 → 규칙 → worker 가 part 파일에 바로 쓰고 버린다. 부모는 데이터셋 순서대로 이어 붙인다 (프로세스 사이로 결과를 복사하지 않음). 요약은 조각마다 더하고, 중복 (input_hash · near-duplicate) 기록은 데이터셋 안에서 이어받는다.
  - episode: 조각은 episode 경계에서 자른다 (마지막 행의 episode 를 다음 조각으로 넘김). 한 episode 가 조각보다 길면 8배까지 더 읽고, 그래도 길면 나눈다 → 요약 `episodes_split_by_chunk`. 원본 행이 episode 순서가 아니면 (같은 episode 가 뒤 조각에 또 나옴) `episodes_not_contiguous` 와 경고. 이 둘은 episode 판정이 나뉘므로 0 이 아니면 그 데이터셋만 `--chunk-rows` 를 키워 다시 본다.
  - Judge 쪽: 요청을 메모리 목록 · 큐에 쌓지 않고 requests.jsonl 에 쓰고, 보내는 스레드가 그 파일을 따라 읽는다 (동시에 들고 있는 요청 = workers × 2). 재사용 답은 위치만 기억했다가 쓸 때 읽는다.
  - 확인 (scratchpad): 조각 1 · 3 · 5 행 · 글자 수 상한으로 돌린 결과가 한 번에 돌린 것과 같음 (한 행 여러 episode: MT-Mind2Web 꼴 · 여러 행 한 episode: go-browse 꼴). 289MB 가짜 MT 데이터 × 3 · workers 3: 프로세스 최대 메모리 예전 603MB → 321MB (기본) · 103MB (`--chunk-mb 50`), 출력 같음. 예전 tests 포함 114 passed.
  - 남은 한계: 1GB 보다 작은 `.json` (jsonl 아님) 파일은 loader 가 통째로 읽는다 (예전과 같음). 파일 하나가 수백 MB 면 그 데이터셋은 조각과 무관하게 메모리를 많이 쓴다. `--judge-per-dataset` 는 전체 실행에서 조각마다 적용된다 (경고) — 표본 시험은 `--sample` 과 함께.
- **사내 확인 (12/30 오후): 멈춘 원인은 아직 모름. 메모리 부족 가능성은 낮아짐.** 서버 메모리 1TB (가용 929GB, swap 없음). dmesg 에 OOM 기록 안 보임 (권한이 없어 안 보였을 수도). 멈춘 실행 (`--workers 6 --no-call`, 조각 읽기 전 코드) 의 로그는 13분째 "데이터셋 63 · 요청 454,121" 이 마지막 줄 — 그 뒤 남은 데이터셋 (대부분 큰 것) 을 읽다 멈춤. 다음 후보는 디스크 (requests.jsonl 에 obs 본문이 다 들어가 수십 GB 가 될 수 있음) · 특정 큰 데이터셋. 하영님께 `df -h` · 출력 폴더 크기 · 남은 데이터셋을 요청.
  - 조각 읽기 코드로 MT-Mind2Web 만 (`--workers 1 --no-call`): 원본 600행 → 단위 8,540 · 조각 50 (행이 커서 글자 수 상한으로 잘림, 조각당 약 12행) · 최대 메모리 1,262MB · 181초 (읽기 39 · 단위 12 · 규칙 + Judge 요청 129) · 요청 999.
  - **Judge 전체 규모:** 63개 데이터셋만으로 요청 454,121 (멈출 때까지). p20e 시험 (1,429) 의 300배 이상 → 전체 Judge 는 예산 결정 필요 (하영님).
  - 디스크는 원인 아님 (12/30): 작업 볼륨 남은 35T · 로컬 3.1T. 멈춘 실행의 출력은 13분 동안 rule 6.8G · judge 6.2G. 남은 프로세스 없음.
  - 다음 후보: 컨테이너 메모리 상한 (cgroup). `free` 는 호스트 메모리 (1TB) 를 보여 주고 컨테이너 상한은 따로일 수 있다. dmesg 도 컨테이너 안에서는 안 보일 수 있다. → `memory.max` · `memory.events` 의 oom_kill 확인 요청.
  - cgroup (12/30): 컨테이너 메모리 상한 **28GiB** (`memory.max` 30064771072). `memory.events` oom_kill 0 — 다만 컨테이너가 다시 떴다면 숫자가 0 부터 다시 센다 (uptime 100일은 호스트). Rule 로그 마지막은 12:09:43 `vulture/miniwob-sft-data` 이고 "끝" 줄이 없음 → 그다음 데이터셋 처리 중 멈춤. 컨테이너 시작 시각 · 남은 데이터셋 확인 요청.
  - 28GiB 기준으로 다시 보니 Judge 쪽도 큰 파일을 통째로 읽었다 → 고침 (12/30): `judge_v2 score` · `invalid` 는 requests 에서 messages 본문을 빼고 읽는다 (`read_requests_light`). `judge_check` 는 requests · judge_units · rule_steps 를 흘려 읽고 필요한 것만 (표본의 본문은 표본만 다시 읽음). `stage3_judge call` 은 줄 위치만 모아 두고 보낼 때 읽으며, 동시에 들고 있는 요청은 workers × 2. 예전 코드와 보낸 요청 · 결과가 같음 (skip · --limit · --shuffle 시험), tests 115 passed.
  - 남은 메모리 한계: `judge_v2 score` 는 본문 없는 요청 목록 (단위 메타) 을 다 올린다 — 요청 수십만이면 수 GB.
- **멈춘 원인: 입출력 (12/30, 하영님 설명).** 사내 CPU 서버는 CPU 몇 개를 잡아 띄우는 컨테이너이고, 데이터 입출력이 아주 크면 컨테이너가 내려간다. 멈춘 컨테이너의 로그는 볼 수 없음 (지금은 CPU 4개짜리 새 컨테이너, 메모리 상한 28GiB). 멈춘 실행은 13분 동안 출력만 13GB (rule 6.8G · judge 6.2G) 를 썼고 worker 6개가 원본을 동시에 읽었다.
  - 줄임 (12/30): ① `--no-call` 은 Judge 요청 본문 (messages) 을 쓰지 않는다 (수 · 글자 수 · uid 만, `body_dropped`). 가짜 데이터에서 judge 폴더 64MB → 4.2MB. 보내려면 같은 명령을 `--resume --max-requests` 로 다시. ② Rule 의 데이터셋별 임시 조각을 출력 폴더 (공유 볼륨) 가 아니라 로컬 임시 폴더 (`TMPDIR`, `--tmp-dir`) 에 둔다 — 조각 쓰기 · 다시 읽기가 공유 볼륨에 두 번 가지 않게. ③ 데이터셋마다 읽기 · 쓰기 바이트를 로그와 요약 (`io_gb`) 에 남긴다 (/proc/self/io rchar · wchar, mmap 읽기는 안 잡힘) → 어떤 데이터셋이 입출력을 많이 쓰는지 본다.
  - 실행 권장: `tmux` 안에서 `nice -n 19 ionice -c3`, `--workers 2` (CPU 4개).
  - 남은 것: 실제 보내는 실행에서 상한 밖 요청도 본문을 다 쓴다 (전체면 수십 GB). 본문을 보낼 것만 쓸지는 하영님 결정 대기.
- **psai 는 Rule 에서도 뺀다 (12/30, 하영님).** 이유: 전체 실행에서 원본 3,267행 → 단위 448,336 이 전부 보류, 쓰기 2.1GB · 3분 (Judge 는 이미 제외). `eval_config.json` 의 `rule.exclude_datasets` (새 키) 에 넣으면 원본을 읽지 않고 요약에 `excluded_rule` 로만 남긴다 (rule_check 2절에 보임). config hash 가 바뀐다.
  - 사내 전체 실행 (CPU 4 컨테이너, `--workers 2 --no-call`) 첫 로그: 작은 데이터셋은 1–3초, 입출력 거의 0. 그 뒤 로그가 한동안 안 나옴 — 로그는 Stage 1 순서대로 찍혀 큰 데이터셋 뒤에서 기다리는 것으로 봄 (확인 중).
- **10행 시험 (12/30, `--sample 10 --scan-cap 1000 --no-call`, 113개).** 끝까지 돎 · 단위가 나온 데이터셋 95 · 데이터셋 시간 합 0.1분. not_scored 16 (X · 분류 보류) · excluded_rule 1 (psai) · hold_adapter 1 (lamshiu/gui-world-model-data). 단위 1,382: graded 82% (A 1,061 · B 71 · C 0) · deferred (S) 14% · hold 4%.
  - 전부 보류: Anish13 (B2.target_link) · isaiahbjork/web-agent-mind2web (B7.observation_present) — 둘 다 Judge 제외 중. mlfoundations-utg-dev/mind2web-utg-crawl-outputs (B9.goal_present) · WPRM/checklist_dataset_sharegpt_for_offline_ppo_axtree (B7.adapter = adapter 오류) 는 확인 필요.
  - B 가 많은 곳: neulab/agent-data-collection (Validity 37/47) · Solaris99/AgentBank (B 8, 전체 실행에서도 A 0) · LangAGI-Lab/webagent_policy_rationale_formatted (Grounding 4).
  - 고침: 보류 사유에 줄바꿈이 든 것 (예: `G1.action_parse\n<action 원문>`) 이 rule_check 표를 깨뜨렸다 → 요약에서 사유 이름을 첫 `:` · 공백 · 줄바꿈 앞까지만 센다.
- **큰 데이터셋은 하나씩 (12/30, 하영님).** 10행 시험 (`--scan-cap 1000`) 에서 osunlp/Mind2Web · MT-Mind2Web 이 각각 11.9GB 를 40초에 읽었다 (행 하나 ≈ 12MB, 1,000행 훑음). 그다음 Mind2Web-HTML-cleaned-lite-with-tao 1.4GB · Synatra 1.1GB. 쓰기는 모두 0 근처. 느린 것: WootzappLab/browser-agent-tasks 62초 (S 인데 이유 모름) · MT 42초 · Mind2Web 40초.
  - 바꿈: 원본 파일 합이 `--heavy-gb` (기본 5GB) 이상인 데이터셋은 worker 하나짜리 따로 된 pool 에서 하나씩, 나머지는 `--workers - 1` 개로 병렬. 결과는 원래 데이터셋 순서대로 쓴다. 시작할 때 "큰 데이터셋 … 하나씩" 로그에 목록 · 크기. 처음에는 10행 시험의 읽기 양으로 정하려 했으나, 실행 전에 알 수 있고 전체 실행의 읽기 양과 비례하는 원본 파일 크기로 정했다 (Claude).
  - 확인: 큰 데이터셋 3개 · workers 3 에서 결과가 직렬과 같고, 셋의 실행 시간이 겹치지 않음. tests 117 passed.
- **10행 시험 표본 확인 (12/30).**
  - neulab/agent-data-collection (B 37/47): `search({"keywords": "…"})` · `click({"element": "…"})` 처럼 인자를 dict 하나로 넘기는 형식을 parser 가 못 읽어 인자 없음 → B1 moderate. 고침: 함수 인자가 dict 하나면 키워드 인자로 펼친다. 또 함수 형식의 type · stop 에서 `text` 가 없으면 JSON 형식과 같은 키 (`keywords` · `query` · `answer` …) 에서 입력값을 찾는다 → `search(query=…)` 를 쓰는 다른 데이터셋도 B1 이 통과로 바뀔 수 있다.
  - mlfoundations-utg-dev/mind2web-utg-crawl-outputs: obs 가 `state_…` id 뿐 · action `unknown` · 과제 글 없음. 12/29 peek 에서 이미 "크롤러 탐색 기록, 과제 trajectory 아님 → 유형 재검토 (하영님)" 로 남긴 것과 같음.
  - WPRM/checklist_…_axtree: adapter 가 아무것도 못 읽음. 12/29 peek 에서 "messages 가 system + user 뿐, 정답 action 없음 → 유형 재검토 (하영님)" 로 남긴 것과 같음.
  - Solaris99/AgentBank: instruction 자리에 HTML 이 들어가고 출력은 `Thought: …` 로 시작 (표본 출력이 300자에서 잘려 action 부분을 못 봄) → 전체 출력 확인 요청.
- **WPRM checklist · mlfoundations-utg-crawl 은 X (12/30, 하영님 확정).** 둘 다 평가할 출력이 없다 (정답 action 없음 · 크롤러 기록). `dataset_types.csv` 에서 type X · status confirmed · target_type none. Rule · Judge 에서 빠지고 요약에 not_scored 로 남는다. 원본은 그대로.
  - AgentBank: B1 근거 = `…Selection: E\nAction: CLICK` — MindAct 식 객관식 (보기 글자로 대상을 고름) 으로 보임. 대상이 보기 글자라 parser 가 "대상 없음" 으로 감점. 원본 대화 한 행을 보고 보기 → 요소 연결 · 과제 글 위치를 정한다.
- **AgentBank 객관식 형식 (12/30).** 원본 확인: mind2web 행은 user 발화 = HTML + `Task: …` + 이전 행동 + 보기 목록 (`A. None of the above` · `E. <a id=3> …`), 답 = `Thought: … Selection: E / Action: CLICK` (+ `Value: …`). 전체 실행에서 A 0 이던 이유 = 대상이 보기 글자라 "대상 없음" 감점.
  - parser: `Selection|Answer: X` + `Action: VERB` (+ `Value:`) → 형식 `choice`, target.choice. Rule: 관찰의 보기 목록에서 그 글자 줄을 찾아 요소 (id · 글) 로 바꾼다. `None of the above` = 대상 없는 답 (통과), 목록에 없는 글자 = B1 moderate.
  - adapter: instruction = 첫 user 발화의 `Task:` 줄. 못 찾으면 첫 user 발화 (chat_steps 공통 — 설정으로 못 찾을 때 빈 글 대신).
- **10행 재시험 (12/30, 고친 뒤).** 끝까지 돎 · 113개 · not_scored 18 (WPRM · mlfoundations 포함) · 단위 1,362: graded 83% (A 1,096 · B 36) · S 14% · hold 3%. neulab A 10 → 37 (B 37 → 10) · AgentBank A 0 → 8 (보류 2 = B1.action_parse, 형식 미확인) · 4절 표 깨짐 없음. 남은 B · 보류는 데이터셋마다 소수 → 하영님과 Judge 10행 / 전체 실행으로 넘어가기로.
- **Judge 10행 시험 1차 (12/30): 701 요청 전부 HTTP 403 (사내 네트워크 차단 정책 페이지).** 새 CPU 컨테이너에서 Azure gateway 로 가는 길이 막혀 있다 (차단 정책 · 미등록 사용자로 응답). 코드 문제 아님, 과금 없음으로 봄. 요청 701 · 단위 1,120 · 입력 hash 불일치 0 · 요청 본문 (AgentBank 보기 목록 · Task 줄 포함) 은 정상으로 보임. 네트워크가 열리면 같은 명령에 `--resume` → 오류 난 요청만 다시 보낸다.
  - 표본에서 찾음: AgentBank 보류 2 = `Selection: A` 만 있고 `Action:` 줄이 없는 답 (None of the above). parser 가 이 경우도 객관식 A 로 읽도록 고침.
- **사내 proxy 를 기본값으로 (12/30, 하영님).** 사내에서는 늘 `https_proxy=http://127.0.0.1:9090` (portforward_gpt.sh 가 연 포트) 를 붙여 Judge 를 불렀다 — 403 은 이것 없이 부른 탓으로 봄. `stage3_judge` Gateway (run_pipeline · call · ping 공통) 가 환경에 https_proxy 가 없으면 `--proxy` (기본 127.0.0.1:9090) 를 쓴다. 환경 변수가 있으면 그것이 먼저, `--no-proxy` 로 끔. proxy 가 이 컴퓨터인데 포트가 닫혀 있으면 시작할 때 바로 멈춘다 ("portforward_gpt.sh 로 먼저 연다"). ping 이 쓰는 proxy 를 보여 준다.
  - 사내 확인 (12/30): 셸에 일반 https_proxy (사내 웹 필터) 가 이미 있어 그것이 먼저 쓰였고, 그 proxy 가 Azure 주소를 "전체차단 정책 · 미등록" 으로 막아 403. 셸 proxy 를 지우고 (`env -u https_proxy …`) 9090 으로 부르니 ping 성공. → 순서를 바꿈: `--proxy` (기본 127.0.0.1:9090) 가 셸의 https_proxy 보다 언제나 먼저. 셸 proxy 를 쓰려면 `--proxy "$https_proxy"`, 끄려면 `--no-proxy`.
- **Judge 10행 시험 성공 (12/30, `--resume`, proxy 9090).** 요청 701 · API 오류 0 · finish length 6 (max_tokens 8000 에서 잘림 → parser_error 6). token/요청 입력 평균 3,268 (최대 29,395) · 출력 평균 543 · 10.2s. 단위 1,120: graded 88% · hold 10% · parser_error 2% (q4 4-item 아님 17 · JSON 아님 6 · q2 1). 등급 A 689 · C 160 · B 136 · hold 107 · drop 4. 근거 빈 메모 0 · 입력 hash 불일치 0.
  - Rule A 인 단위의 Judge 결과: A 657 · B 129 · C 154 · hold 102 → Judge 가 Rule 보다 훨씬 엄격하다 (Rule 이 변별 못한 MT-Mind2Web 은 A 75 · C 31 · B 9, betterwright A 146 · B 38 · C 24).
  - 눈여겨볼 곳: isaiahbjork/webagent-dom hold 10/10 (Rule 은 전부 A) · Jiraya drop 4 · LangAGI Mind2Web-cleaned-lite 2종은 A 0 · p4 는 5 아니면 not_applicable (변별 없음).
  - 표본 점검: AgentBank 객관식 · neulab 등 입력이 제대로 전달됨. AgentBank 표본은 데이터의 정답 (A = None of the above) 을 Judge 가 "검색 아이콘 C 가 있다" 며 C 등급 — 데이터 라벨 자체를 평가하는 것으로 보임.
  - parser_error 17 원인 (12/30 원문 확인): 모델이 근거 리스트의 `[` 를 빠뜨려 `"q1":[4,"scored","note","goal","s1.out"]}` 처럼 q1 에서 scores 를 닫고 **q4 · q5 를 아예 쓰지 않음** (task 까지 빠진 답도 있음). 형식 차이가 아니라 답이 빠진 것이라 lenient 로 채우지 않는다 (점수를 지어내게 됨) → 오류 문구를 "q4 누락" 으로 바꾸고, 기존 `judge_v2.py invalid` → `call` 재요청 (최대 2번) 으로 처리.
  - webagent-dom hold 10/10: Judge 메모가 모두 "클릭한 element id 가 잘린 DOM 에 없다" (9/10 truncated). 데이터 · 자르기 문제로 봄, 처리 방향은 하영님 결정 대기.
  - 재요청 후 (12/30, invalid → call → score): parser_error 24 → 3 (모두 "q4 누락", 2번째 시도에도 빠짐 → 확정) · finish 전부 stop (잘렸던 6개도 다시 받으니 출력 최대 2,898 token, --max-tokens 8000 그대로로 충분) · graded 90% (A 704 · C 163 · B 138) · hold 108 · drop 4. 10행 시험으로 Rule · Judge 전 과정이 끝까지 도는 것을 확인함.
- **webagent-dom: JSON DOM id 를 읽게 함 (12/30, 하영님 "주변을 남기는 게 낫다").** DOM 이 `[{"id": 24792, "type": "combobox", ...}]` JSON 목록인데 Rule `obs_ids` 가 이 표기를 몰라 B2 를 "같은 ID 체계 없음 → Judge" 로 넘겨 전부 A 였다. `JSON_ID` 패턴 추가 (`{"id": N, "type|role|tag": ...}`) → 대상이 있으면 B2 pass, 없으면 기존 규칙대로 (잘림이면 근거 부족, 아니면 target_absent_unverified). Judge `trim` 은 이미 대상 주변 창을 남기는데 `"id": N,` 표기를 먼저 찾게 함 (맨 숫자 검색이 다른 숫자 안에 걸리지 않게). 규칙 · 임계값은 그대로. 대상이 실제로 DOM 에 있는지는 다음 10행 Rule 에서 B2 로 확인.
- **전체 실행 예상 스크립트 (12/30, 하영님 요청).** `estimate_full.py`: 10행 시험의 데이터셋별 행당 요청 · token · 응답 초 × Stage 1 num_rows. Judge 시간 = 요청 × 평균 초 ÷ 동시 요청 수. Rule 시간은 거친 순차 합. 정확한 요청 수는 `--no-call` 전체 실행.
- **전체 예상 1차 (12/30 사내 estimate_full).** Stage 1 행 2,231,475 → Judge 요청 약 147만 · 입력 3,509M · 출력 509M token · 응답 9.6s 기준 4개 동시 797h / 16개 동시 199h. 상위 4개 (webchain 26% · go-browse-wa 11% · Rico 8% · GUI-360 7%) 가 절반. 단, Stage 1 행 수가 0 인 데이터셋 (MT-Mind2Web · Synatra · osunlp/Mind2Web · AutoSurfer 등) 은 빠져 실제는 더 큼. Rule 시간 추정 (18m) 은 10행 초가 너무 작아 믿기 어려움 → 참고만. 전체 Judge 는 비현실적 → 데이터셋당 행 상한 시나리오 (`--caps`) 를 추가해 하영님이 범위를 정하기로.
- **2차 정리 · 문서 둘로 (12/30, 하영님 요청 "실행에 필요하지 않은 코드 · outdated 문서 다 지워줘").**
  - 코드: 실행 경로 (stage1 → run_pipeline / rules_v2 → judge_v2 → stage3_judge → 점검 · estimate_full) 에서 닿지 않는 함수 · 상수를 지움 (약 2,000줄). `stage3_traj.py` · `stage3_pick.py` 삭제. `stage3_judge.py` 는 `ping` · `call` 만 (v1 prepare · report · 프롬프트 삭제, 이미 받은 uid 판단은 `judge_v2.parse_json` 으로). `row_rules_sim` 은 v1 규칙 (B1–B13 함수 · run · summarize) 을 지우고 adapter · step 만들기 · 정규식만. `gui_rules` 는 GUI-360 읽기 · 컨트롤 목록만 (g1–g9 삭제). `eval_config.json` 의 `selection_preview` 는 쓰는 코드가 없어 지움.
  - 확인: pyflakes 깨끗 · 지우기 전 tests (scratchpad) 98 passed, 실패 9 는 지운 v1 함수를 부르는 시험. 모든 CLI `-h` 정상. 점수 · 출력 형식은 바뀌지 않음.
  - 문서: `RULE_V2.md` · `JUDGE_V2.md` (설계 원문) · `SCORE-RULES.md` (v1 점수표) 를 지우고 `docs/SCORING.md` (지금 코드의 채점) · `docs/RUN.md` (실행: 한 명령 · 단계별 · 병렬 · DeepSeek 등) 로 바꿈. HANDOFF · TODO 는 v2 기준으로 새로 씀 (예전 내용은 git 기록).
  - 코드 설명문 · 문서에 남아 있던 사내 데이터 경로를 지움.
  - 알게 된 것: `run_pipeline --no-call` 은 요청 본문을 쓰지 않아 (12/30 입출력 줄이기) 그 결과를 `call` 로 보낼 수 없다. Stage 2 · 3 병렬은 `run_pipeline` (보내는 실행) 이 기본이고, 단계별로 하려면 데이터셋 묶음을 엇갈려 돌린다 (RUN.md 3절).

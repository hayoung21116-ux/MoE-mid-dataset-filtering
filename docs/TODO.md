# 할 일 (마지막 갱신: 2026-12-28)

끝낸 일은 지우지 말고 맨 아래 "끝남" 으로 옮기고 날짜를 적는다. 우선순위 순.

> **지금은 1차 릴리즈가 먼저다 (12/15 하영님 결정).** 1차 릴리즈는 사내 실행 `s2-20261215-122528` (사내 commit `d505212`) 결과를 그대로 쓴다.
> 아래 "다음 릴리즈" 항목은 그 실행 로그에서 찾은 문제이며, 1차 릴리즈 뒤에 고친다.

## 먼저 할 일: 사내 코드 받아 오기
- [x] **사내 코드와 이 저장소 맞추기 — 끝 (12/16).** 하영님이 파일을 한 개씩 붙여 넣어 반영했다.
  - 반영: `count_tokens.py`, `text_fields.py`, `data_loader.py`, `stage2_adapters.py`, `row_rules_sim.py`, `stage2_viewer.html`, `stage2_row_scores.py`, `stage2_generic.py`, `viewer_server.py`, `adapters.json`
  - `stage1_dataset_gates.py` 는 사내와 같다 (하영님 확인, 변경 없음).
  - 사내 d505212 의 N1–N5 generic · `보류 (trajectory 아님 후보)` · 12/14 확인 메모도 이 반영에 들어 있다.
  - `adapters.json` 에 키가 두 번 나오는 항목이 있다 (`magicgh/MT-Mind2Web`, `xlangai/AgentTrek`). JSON 은 뒤의 것이 이겨서 MT-Mind2Web 은 `expand` 버전이 쓰인다. 사내 파일 그대로 두었다. 정리는 하영님 확인 뒤에.
  - 아직 실제 데이터로는 이 저장소 코드를 돌려 보지 못했다. 사내에서 `git pull` 이 아니라 사내 파일이 기준이다.
  - 사내 diff 기준: 사내 `main` = `63cda9d` (태그 `stage2-v1`) 를 `upstream` (= 이 저장소) 과 비교했고, 사내가 본 `upstream/HEAD` 는 `ceb01e3` 였다. `63cda9d` 는 이 저장소에 없다.
  - 이후 사내에서 코드를 고치면 같은 방법(파일을 붙여 넣기)으로 맞춘다.

## 다음 릴리즈: 12/15 사내 로그에서 찾은 문제

### 규칙 (하영님 결정 필요)
- [ ] **B9-f 오탐.**
  - **원인:** `row_rules_sim.r9` 는 이상한 기호(`*{};`)가 2개만 있어도 B9-f 를 건다.
  - **오탐 예:**
    - `40*40*43cm` (eto-sft)
    - WorkArena 과제 `order 9 "Laptop" with configuration {...}`: Workarena_SFT 32 · webagent-r1-distill 28
    - 고유명사가 많은 instruction (MT-Mind2Web, 모르는 단어 18%)
  - **진짜 문제로 보이는 것:**
    - cloot2: instruction 자리에 200단어짜리 system prompt
    - nnetnav-live: 모르는 단어 15%, 210단어
  - **안:** 따옴표 안 · 숫자 사이(`40*40`) · `{...}` 묶음 안의 기호는 세지 않는다. 기호 기준만으로는 B9-f 를 걸지 않는다.
  - **영향:** 지금은 B9-f 가 `의심` 이라 행이 버려지지 않는다. 등급은 `review`, 가중치 0 이다. 고칠 때까지 이 행들은 학습에 안 들어가고 Stage 3 확인을 기다린다.
- [ ] **B2-d (확정 치명) 대량 drop 은 파싱 문제로 보인다.**
  - **비율:**
    - Anish13/web-agent-graph 99%
    - webagent-r1-distill 88%
    - Mind2Web-cleaned-lite reward · value 84%
    - webagent_policy 41%
    - TIGER-Lab/BrowserAgent 35%
  - **근거:** webagent-r1-distill 예시가 `[a252] 없음` 이다. action 의 id 앞에 `a` 가 붙어 관찰 트리의 id 와 형식이 다르다.
  - **안:**
    - (1) 확정 치명 한 케이스가 한 데이터셋의 30% 넘게 걸리면 drop 대신 `보류 (adapter 확인)` 로 둔다.
    - (2) B2-c/B2-d 를 `의심` 으로 내린다. 12/13 부터 후보였다.
  - **할 일:** 데이터셋마다 id 형식(`a252` · 잘린 관찰 · pruned tree)을 확인한다.
- [ ] **다중 turn 데이터는 turn 단위로 점수 매기기 (12/15).** WebEvolver 처럼 한 행에 episode 전체가 들어 있는 데이터가 대상이다.
  - **지금:** 점수가 행 단위라, 반복 turn 하나(B4-e −20) 때문에 episode 전체가 B 가 된다. 멀쩡한 turn 도 가중치가 0.5 로 떨어진다.
  - **안:** 나쁜 turn 만 loss mask 하고, 나머지 turn 은 원래 가중치를 유지한다.
  - 행을 step 별로 쪼개는 방법은 Stage 2 원칙(점수만 매김)에 어긋나고 token 이 제곱으로 늘어서 택하지 않는다.
  - **영향:** 12/15 로그에서 WebEvolver 의 B4-e 는 2/300 이다.
- [ ] **B4-e 오탐 가능성 확인.** 문자열만 비교하고 화면 변화는 안 본다. 그래서 정상적인 반복도 잡힐 수 있다.
  - 예: 페이지 넘기기 `click[next >]` 3번째 (srr-webshop 4개 데이터셋에서 각 6행 drop), 수량 `+` 버튼
- [ ] **B2-b 를 나눌지 결정 (12/15).** 지금 B2-b 는 확정 −20 인데, 성격이 다른 두 경우가 섞여 있다.
  - **`type` → 입력창이 아닌 요소** (`type → [114] ListMarker`, `type → [6] link`): 대체로 진짜 오류다. 확정 −20 을 유지한다.
  - **`click` → StaticText** (Mind2Web-axtree 92/300 = 31%, `click → [1034] StaticText`): 오탐 가능성이 크다.
    실제 브라우저에서는 링크 · 버튼 안의 글자를 눌러도 클릭이 전달된다. Mind2Web 은 사람이 클릭한 기록이라 가장 안쪽 StaticText 가 잡히기 쉽다.
  - **안:**
    - (1) `click` → StaticText 를 별도 케이스로 떼어 휴리스틱 0점 또는 −10 으로 둔다.
    - (2) AXTree 들여쓰기로 부모를 찾고, 부모가 link · button 이면 정상으로 본다 (코드가 조금 늘어남).
  - **B5-d 도 같이 정한다.** "누를 수 없는 요소를 클릭했고 화면 변화 없음" (지금 확정 −20). 원인이 B2-b 의 `click` → StaticText 와 같다.
    확정 치명으로 올리지 않고, 올린다면 의심(review)까지만. 안 (2) 의 부모 확인이 두 규칙 모두에 쓰인다.
    영향: B5 는 nnetnav-exploration 에서만 돌고 B5-d 는 2/300. 발표용 `rules-explained.md` 에서는 정해질 때까지 B5-d 를 뺐다.
  - 정해지면 `rules-explained.md` · `rule-case-scoring.md` · 점수표도 고친다.
- [ ] **B8 길이 기준 다시 정하기 (12/15, 하영님 결정 대기).** 50 · 32K 는 가운데 쪽은 맞지만 양 끝이 안 맞는다.
  - **32K 위:** 3만~6만 token 은 잘라도 대부분 남아 −10 이 맞다. 그런데 Mind2Web-HTML-cleaned-lite-with-tao 는 300/300 이 ≈65만~85만 token 이라 32K 로 자르면 5% 만 남는데도 −10 (B) 이다. 더 세게 봐야 한다.
    32K 자체는 mid-training context 길이에 맞춘다. token 은 글자 ÷ 4 어림이라 HTML 은 실제보다 짧게 잡힌다.
  - **B8-c 를 둘로 나눈다.** 코드에는 B8-c 로 가는 길이 둘이다.
    - (1) AXTree · HTML 로 읽었고 누를 요소가 있는데 50 token 미만: 로그인 화면처럼 짧아도 정상이다. 0 점으로 바꾸자는 쪽 (하영님 의견).
    - (2) 관찰 형식을 못 읽었고 50 token 미만: 12/15 B8-c 대부분이 여기로 보인다 (G-Skill_WebShop 164/300, srr-webshop 51/300, saital 86/300, tcod-webshop 32/300).
      ≈2~6 token 은 관찰이 사실상 없다 (adapter 가 다른 칸을 읽었을 수도). ≈43~49 token 은 WebShop 검색 화면 같은 정상일 수 있다.
  - 먼저 사내에서 G-Skill_WebShop · saital 의 짧은 관찰 샘플을 직접 본다.
  - **B8-d · B8-e 를 어디에 둘지 정한다.** "누를 요소가 하나도 없는데 click · type" (치명) / "누를 요소 없음, 이동 · 멈춤" (0).
    - 길이 규칙(B8) 안에 있어 개념이 헷갈린다 (하영님 12/15). B2 쪽으로 옮기거나 따로 이름을 붙이는 안.
    - 빼면 안 되는 이유: 12/15 B8-d 는 WM-webarena-sft 10 · html-boilerplate 10 · Synatra 3 · AutoSurfer · web-value-sft · WPRM 1씩이 B2 가 안 도는 데이터셋(action 에서 id 를 못 읽음)이다. B8-d 가 없으면 이 행들은 A 로 남는다.
      B2 가 돌아도 StaticText 만 있는 화면의 click 은 B2-b −20 이라 치명이 아니다.
  - 발표용 `rules-explained.md` 에서는 정해질 때까지 B8-c · B8-d · B8-e 를 뺐다.
- [ ] 의심으로 더 내릴 케이스: B3-g. precision 결과를 보고 결정한다.
- [ ] flow-diagram 3절의 멈추는 조건(precision ≥ 80%, A 놓친 비율 ≤ 10%, 판정 두 번 연속 같음)은 시작값이다.
- [ ] N1–N5 임계값 확인 (`score-sheet-browser-use.md` 3-2절): 20자 · 100자 · 100만 자 · 깨진 글자 1% / 5%. Claude 가 정한 시작값이다.

### 데이터
- [ ] **중복 데이터셋 의심.** 케이스 분포와 예시가 같은 묶음이 있다.
  - **묶음:**
    - Mind2Web-cleaned-lite reward ↔ value
    - srr-webshop 4개 (memo · memosim-invfix · srrel · train)
    - tcod-webshop action-only ↔ rollouts
    - saital action-only ↔ reasoning-action
    - webagent_policy ↔ Mind2Web reward (B2-b 예시 `type → [114] ListMarker` 가 같음)
    - matbee/web_policy_sft ↔ WebArena-Lite-SFT (B4-f 예시가 같음)
  - **할 일:** 앞 300행만 같은 것인지 전체가 같은 것인지 확인한다. Stage 1 duplicate 게이트가 왜 못 잡았는지도 본다.
- [ ] **데이터 파일 없음 9개.** 다운로드가 필요하다.
  - lukakuma 4개 (web-agent-rollouts · web-trajectories-dpo · -recovery-sft · -sft)
  - hkust-nlp/WebExplorer-QA
  - OS-Copilot/OS-Genesis-web-data
  - ST-WebAgentBench
  - Lemaqwq/AndroidWorldAvd
  - leosltl/Android-in-the-Zoo-mirror
- [ ] **B1 이 안 돈 A 등급.** action 을 못 읽어서 B1 이 돌지 않았다. 걸린 규칙이 적어서 A 가 나온 것이지 품질 근거는 아니다.
  - **대상:** isaiahbjork/webagent-dom, jadeleiyu 2개, Solaris99/AgentBank, thuml/webarena-world-model-cot, vulture/miniwob
  - **할 일:** 새 형식 adapter(아래)를 만들거나, Stage 3 A 무작위 표본에서 확인한다.

### 코드 버그
- [ ] **MT-Mind2Web 집계.** `rate_all` 이 10.92 처럼 1을 넘는다. 행이 아니라 turn 단위로 세고, `example_uids` 에 같은 행이 반복된다. 행 단위로 센다.
- [ ] **generic(N1–N5) 에서 열 선택이 실패하면 전부 drop 된다.** 텍스트가 짧은 게 아니라 열을 못 고른 것이므로 drop 대신 `읽기 실패` 로 표시한다. `stage2_generic.py` 는 저장소에 있으므로 이제 고칠 수 있다.
  - merve/browser-tasks: `text_fields: []` 인데 N1-d 300/300
  - lamshiu: `loc` 열만 봄
  - neulab/agent-data-collection, creative-graphic-design/Rico 도 비슷함
- [ ] 사소한 것 두 개.
  - B2 가 `rules_applied` 와 `rules_not_run` 에 동시에 들어간다 (eto 등). → 12/17 `rules_not_run` 을 새로 써서 돈 규칙은 빠지게 됨 (사내 재실행으로 확인 필요).
  - N 케이스 줄이 해당 dataset 줄보다 먼저 출력된다.

## 코드 일 (그 밖)
- [ ] **사내에서 trajectory 판정 시험 (12/21).** `stage3_traj.py pick` → `prepare` (prepare.md 의 token · 빠진 요소 % 확인) → `stage3_judge.py call --limit 20 --shuffle` → `report`. Stage 2 를 B3-d −20 으로 다시 돌린 뒤에 pick.
- [ ] stage3_viewer 에 trajectory 판정 결과 (step 마다 q · why) 보이기.
- [x] **끝남 (12/17).** 모든 데이터셋(내장 · adapter · generic)에 `rules_not_run` 이유. Stage 2 viewer 상세가 모든 규칙을 통과 · 걸림 · 안 돎 이유와 함께 보임. 사내에서 Stage 2 를 다시 돌려야 이유가 채워진다.
- [ ] **Stage 3 후보 고르기** → `stage3_candidates.jsonl`. 단위는 episode. 그다음 LLM judge 를 만들고 review 행의 최종 판정을 반영한다.
  - **12/16 `scripts/stage3_pick.py` 를 만들었다** (LLM 없이 후보만 고름). 가짜 데이터에서 2,613행 중 2,045행이 후보가 됐다. 사내 실행 결과는 아직 없다. 12/17 사내에서 처음 돌림 (`--stage2 latest` 가 `stage2-1216-173127` 폴더를 못 찾던 문제를 고침). 12/17 `stage3_viewer.html` 추가 — 하영님이 후보를 눈으로 보고 묶음 · 양을 정하는 데 쓴다.
  - 고칠 수 있는 행은 케이스 이름(`FIXABLE_CASES` = B3-d · B9-f)으로 찾는다. 다른 확정 치명이 같이 있으면 fix 묶음에서 뺀다.
  - B5-c · B2-b 판정 후보는 결정 대기라 기본으로는 안 뽑는다. `--judge-cases B5-c` 로 켤 수 있다.
  - **12/17 `scripts/stage3_judge.py` (step 판정 Q1–Q4) 를 만들었다.** `prepare`(오프라인) → `call`(API 에 닿는 곳) → `report`(오프라인). 가짜 데이터 + 가짜 API 로만 확인했다. 실제 GPT-6 로는 아직 안 돌렸다.
  - Stage 3 판정 남은 일:
    - [x] ~~GPT-6 를 어디서 부르나~~ → **사내 API gateway (12/17 하영님)**. `ping` 으로 먼저 확인.
    - [x] ~~사내 gateway 값 확인~~ → **Azure OpenAI (12/17).** 사내 `~/.bashrc` 의 `API_TYPE=azure` · `AZURE_GPT4o_API_KEY` · `AZURE_API_MODEL`(deployment, 지금 `gpt-6.1-sol`) · `AZURE_API_VERSION`(`2025-03-01-preview`) · `AZURE_GPT4o_API_BASE` 를 그대로 읽는다. 주소 · 키 값은 저장소에 쓰지 않는다.
    - [x] ~~사내에서 `ping`~~ → **12/17 성공.** 포트 포워딩한 proxy(`https_proxy=http://127.0.0.1:9090`, `portforward_gpt.sh` 의 tmux `gpt-api`)를 거치고, CA 는 하영님 bundle(`REQUESTS_CA_BUNDLE`). 응답 3.2초, 모델 `gpt-6.1-sol-2026-09-29`, reasoning token 0.
    - [ ] 20행 시험: 프롬프트 v1 · v2 · v3(12/18 추가, 기본) 를 같은 20행에 (`prepare --prompt v1`; 12/17 부터 `judge/` 가 있으면 `judge-<프롬프트>-MMDD-HHMMSS/` 로 새로 만든다) → `report` 둘 다 → `compare --a judge-v1 --b judge`. 분당 요청 한도(`--rpm`) 확인.
    - [ ] **하영님 결정: 프롬프트 v3 로 갈지** (12/18 하영님이 1행 비교로 v1 의 q4 · why 가 낫다고 봐서 v3 를 만듦), 그리고 v2 · v3 의 "페이지가 없거나 잘리면 Q1 = 3 (→ B)" 규칙이 맞는지.
    - [ ] **하영님 결정: 모델 이름 · 파라미터** (`--model` 기본 `gpt-6`, `--max-tokens 4000`, temperature 는 안 보냄).
    - [ ] **하영님 결정: B9-f "깨짐" 기준** (Q3 몇 점 이하). 지금 report 는 분포만 적는다.
    - [ ] 프롬프트 맞추기 (8절): 시험 20행 → `human_check.csv` 50행 사람 확인 → 일치율.
    - [ ] 고침 (4절): B9-f 다시 쓰기 · B3-d relabel. 두 번째 호출. review · fix 행의 최종 등급은 이 뒤에 정해진다.
    - [ ] episode 판정 E1–E3 (3-3절), 두 번 묻기 (8절), 길이 편향 표.
    - [ ] GUI 데이터셋(agentnet · AndroidControl)은 a11y 파일 · 스크린샷이 레코드 밖에 있어 raw 모드로 잘린 레코드만 보낸다. 판정이 약할 수 있다.
    - [ ] Stage 3 viewer 에 판정 결과(`judgments.jsonl`) 보이기.
  - **후보 묶음** (`flow-diagram.md` PICK):
    - review 전부
    - B · C 전부 (최대 1,000)
    - drop 케이스별 무작위 50
    - A 무작위 200
    - **LLM 고침 대상 전부** (12/15 추가)
  - **LLM 고침 대상:**
    - B3-d (실패 run, 이유 없음): relabel 하면 −10
    - B9-f (깨진 instruction): 다시 쓰면 −10
    - `stage3-llm-judge.md` 2절에 이미 "살리고 싶은 만큼 전부" 로 적혀 있다.
  - **B5-c 도 LLM 판정 후보로 넣을지 결정 (12/15, 하영님 결정 대기).** B5-c 는 "action 했는데 다음 관찰이 그대로" (−10). 고치는 게 아니라 정상인지 판정하는 쪽이다.
    - LLM 이 가릴 수 있는 것: 입력창을 누르고 다음에 `type` 한 경우(focus 를 준 정상 클릭)와, 아무 반응 없는 요소를 누른 헛클릭.
    - 가리기 어려운 것: 로딩 지연. 그 다음 걸음 관찰까지 함께 보여 줘야 한다.
    - 정상으로 판정되면 0 으로 돌린다. 영향은 작다 (nnetnav-exploration 만, 12/15 로그 5행).
    - 넣는다면 B5-c 는 −10 이라 버려지지 않으므로 "고침 대상" 이 아니라 "점수 확인 대상" 으로 따로 둔다.
  - `stage3-llm-judge.md` 는 12/16 에 review · B5-c · B2-b · 휴리스틱 우선 검증 · `fixable` 을 반영했다. 코드는 아직 없다.
  - **지금 빠진 것:**
    - PICK 은 B3-d 를 "drop 케이스별 50" 으로만 뽑는다. 12/15 go-browse-wa 는 216행 중 50행만 후보가 된다.
    - Stage 2 출력에 "고칠 수 있는 치명" 표시가 없다. 후보를 고를 때 case 이름으로 묶거나, `row_rules_sim` 에 `FIXABLE_CASES` 를 두고 rows 파일에 `fixable` 을 적는다.
- [ ] **새 형식 adapter:**
  - DOM JSON (`isaiahbjork/webagent-dom`)
  - Android view hierarchy · GUI 계열 (AndroidControl-style, `adapters.json` 로는 아직 불가)
  - tool-call transcript
- [ ] **Stage 2 가 text_obs note 데이터셋을 읽도록** adapter 를 확장한다. 주 파일이 아닌 다른 파일에 관찰이 있는 경우다 (예: enigmalabs).
- [ ] 자동 시험이 없다. 최소한 `make_test_root.py` 로 가짜 폴더를 만들어 Stage 1 → Stage 2 가 도는지 확인하는 스크립트나 테스트를 만든다.
- [ ] 큰 다운로드(gui-wm 계열 `--max-gb 120` 등)는 하영님이 진행한다.

## 12/24 GUI-360 전체 뒤 (하영님 결정 · 사내 실행)

- [ ] **Stage 3 v4 를 adapter 데이터셋만 다시 prepare · call (하영님 결정: API 비용).** prepare 가 adapters.json · 자동 adapter 를 안 읽어 그 데이터셋 (≈35개) 이 raw 모드로 판정됨 (DECISIONS 12/24). 고친 뒤 다시 하면 step 으로 풀린 페이지를 본다.
- [ ] cross table 에서 N1–N5 일반 규칙 데이터셋을 따로 볼지 (규칙 A 가 길이 · 중복만 본 것이라 LLM 과 비교 뜻이 적음) — 하영님 결정.
- [x] ~~데이터셋 종류 초안~~ → 끝남: 목록 대신 R · G · N 규칙 묶음으로 (12/24 하영님). N6–N11 추가.
- [ ] **12/28 R → B 이름 바꿈 · N 데이터셋 판정**: 예전 결과도 읽히지만 summary 의 판정 · `rule_set` 은 다시 돌려야 바뀐다.
- [ ] **사내 Stage 2 를 N 데이터셋만 다시 (`--resume --only`)** 돌려 N6–N11 이 얼마나 걸리는지 보기. 특히 N10 (QA 답이 바꿔 말한 것이면 잘못 걸릴 수 있음) · N9 (같은 template 페이지).
- [x] ~~no-action 판정 프롬프트 n1~~ → 끝남 (12/24): 답 읽기 · LLM 점수 (가중치 같게, 하영님) · report 5절 · cross viewer "판정" 선택 · prepare 기본. 가짜 답으로만 확인.
- [ ] **사내에서 no-action 프롬프트 시험 호출 (`--limit 20`)** — GPT-6 가 n1 답 형식을 지키는지, kind=trajectory 로 나온 데이터셋 (adapter 대상) 확인.
- [x] ~~과제만 있는 행이 LLM A 가 될 수 있음~~ → 끝남: 환경 없음 −20 (12/24 하영님).
- [ ] **lclan/webshop_expert_trajectories · webagentlab/webchain adapter** (하영님 OK). 사내에서 `check` 로 첫 행 구조를 받아야 함.
- [x] G3-f 에 `type` 추가 → 앞 3000행 4건 모두 시트 탭 이름 바꾸기 → TabItem 뺌 (12/24). 전체 실행에서 다시 확인.
- [ ] agentnet-success-v1: 메모리 부족. (a) 빼고 set-current 로 Stage 3 진행, G adapter 를 만든 뒤 합침 / (b) `--max-mem-gb` 를 늘려 R 규칙으로 지금 돌림 — 하영님 결정.
- [ ] AndroidControlParsed 를 새 G 이름으로 resume (`--only ckg/AndroidControlParsed-20k --dataset-timeout 10800`, 약 45분). 같은 실행에서 GUI-360 도 다시 돌리면 B9 사전 고침이 반영됨.
- [ ] G7-c (20.7%) 가 GUI-360 B 의 대부분. 점수 (초안 −10) 하영님 확인.
- [ ] agentnet structure dump 받아 G adapter 만들기 (행을 읽으며 줄여야 메모리에 들어감).

## 하영님 결정을 기다리는 것 (그 밖)
- [x] **이미지 GUI 데이터를 `download_datasets.py` 에 넣음 — 끝 (12/28).** 하영님 결정: trajectory + grounding. `gui-image-traj` 19개 · `gui-image-ground` 24개.
- [ ] **이미지 GUI 데이터 남은 결정 (survey 5절).** 영상 (VideoCUA · computer-use-large) 을 넣나, 크기 상한 (합계 8.5TB, 대부분 100GB 이상), re-pack (aguvis-stage1/2 · Multimodal-Mind2Web · GUI-Actor · agent-grounding-data) 을 받나, license 태그 없는 것 (ScaleCUA · MolmoWeb traj · GUI-Actor · GTA1 · ShowUI · wave-ui · agent-grounding) 카드 확인.
- [ ] **사내: 이미지 GUI 받기.** 먼저 `--category gui-image --list` 와 dry-run 으로 용량 확인. 작은 것부터 `--category gui-image-traj --max-gb 30 --run`. Stage 1 · 2 는 아직 이 데이터셋들을 모른다 (adapter 없음).
- [x] **끝남 (12/23): LLM step 점수 · 규칙 × LLM 점수 표** (`stage3_llm_score.json`, DECISIONS 12/23). 12/23 LLM drop (q3 = 0 · q1 = 0) 추가. 남은 것: 규칙 A → LLM C 가 71% 인 원인 확인 (q 점수 낮음 vs run 보정), 사내 118K 결과로 report 다시 돌려 점수 분포 확인 → 숫자 조정, q4 쓸지, human_check 로 q 마다 일치율.
- [ ] ~~**trajectory 판정(v4) 점수 넣는 법 (12/21).**~~ q5 추론 질 · e1 실패 · 성공 run 의 wasted step 을 등급에 어떻게 넣을지 (몇 점 감점, 어느 기준에서). 지금은 `stage3_traj.md` 표로만 보인다. trajectory 의 LLM 등급 = 고쳐지지 않은 step 중 가장 나쁜 등급 (잠정).
- [ ] 뒤 step 이 고친 틀린 step (recovered_at) 을 학습에 어떻게 쓸지: history 에는 두고 그 action 은 학습하지 않을지 (loss mask).
- [ ] **AndroidControlParsed 의 B9-d 오탐 (12/17).** "Solve the Linear equation 5x+8 in calculator app", "Repeat Yoga reminder for every year" 가 "과제가 아닌 검색어" 로 걸린다. B9-d 동사 목록에 Solve · Repeat 같은 앱 과제 동사가 없어서다. 휴리스틱 케이스라 Stage 3 에서 재고, 동사 목록을 늘릴지는 하영님이 정한다.
- [ ] **AndroidControlParsed 의 B8-c 와 G4-b 이중 감점 (12/17).** 이름 있는 노드가 없는 화면은 G4-b(−20)와 B8-c(−10, 50 token 미만)가 같이 걸린다 (가짜 데이터 1행). 위 "B8 길이 기준 다시 정하기" 와 같이 정한다.
- [ ] AndroidControlParsed 에 B7 · B3(전부 사람 시연 = 성공) 을 걸지.
- [ ] **Stage 1 규칙이 너무 엄격한가?** 12/11 로그에서 보류가 93~95/120 이었다. 제안 3가지 중 하영님이 아직 고르지 않았다. **묻지 않고 바꾸지 말 것.**
  - (1) 그대로 두고 Stage 2 가 보류도 점수 (지금 상태)
  - (2) 라이선스 없음을 hold → note
  - (3) text_obs "형식 못 찾음"을 hold → note
- [ ] `EVAL_BENCHMARKS` (B10 평가 벤치 목록): 하영님이 정해 주면 넣는다. 지금은 비어 있다.
- [ ] 정밀도 확인: 사람이 `verify_samples.csv` 의 `check` 열을 채우면 `stage2_row_scores.py precision` 이 `precision.md` 를 쓴다. precision < 80% 면 규칙을 고친다.
- [ ] 자동 추정 `ok` 로 점수 매겨진 데이터셋의 케이스 예시를 사람이 확인한다 (viewer 의 "자동" 표시). 맞게 읽혔으면 항목을 `adapters.json` 으로 옮긴다.

## Phase 2–4 뒤 (12/28, `docs/phase2-4-eval-v2.md`)
- [ ] **(12/29 밤) Judge 시험 다음:** 사내 동기화 → `prepare --exclude anaisleila/computer-use-data-psai --per-dataset 20 --reuse <이전 responses>` → `invalid` → `call --limit 40 --shuffle` → score → judge_check. psai 실제 a11y 스냅숏 위치 확인 (DuckTrack a11y_snaps json 이 데이터에 있나).
- [ ] **Rule v2 재실행 (빠른 버전):** 돌던 job 끝나면 (또는 중단하고) `--workers 6` 으로 다시. 로그의 (읽기 · 단위 · 규칙) 초로 느린 데이터셋 확인.
- [x] **(12/29) lenient_format 켬 · Mind2Web reward/value value_scale [0,1].**
- [x] **(12/29) Judge 전체 실행 전 결정 ①–③** (제외 4개 · q4 그대로 · E code 목록).
- [x] **(12/29) ④ Mind2Web reward/value:** 점수 무시, action 으로 판정.
- [ ] **Rule 원인 표본:** TIGER-Lab Grounding · webagent_policy_rationale Grounding · neulab Validity · AgentBank · BlitherBoom action_parse.
- [ ] **사내:** rule-v2-1229d (버그 2개 수정 반영) → (--workers) → judge prepare p20d (--reuse p20c) → call → score → judge_check. 그 뒤 ⑤ 전체 실행 범위 · 예산 하영님 결정.
- [x] **p20c 후속:** parser_error "q4 not a 4-item list" 모양 확인 (`judge_check --status parser_error`). hold 몰린 데이터셋 원인 표본. 하영님 결정: q4 앵커 · E issue code 목록 · 남은 hold 데이터셋 처리 · 전체 실행 여부.
- [x] **사내:** restore → prepare p20c --reuse → call (바뀐 E · reward/value 요청만) → score → judge_check. Mind2Web reward/value 점수가 step 비율이면 evaluation 대상인지 하영님 판단.
- [ ] **Judge p20b 전체 후속:** responses.invalid.jsonl 줄 수 · 사유 확인 (116 = 형식 오류?). hold 몰린 데이터셋 표본 (`judge_check --dataset X --status hold`) 으로 원인 (관찰 끊김 · 없음) 확인. 형식 관대 읽기 · q4 앵커는 하영님 결정.
- [ ] **Judge p20b 후속:** `invalid` → `call --max-tokens 8000` 으로 잘림 · 형식 오류 재요청. Anish13 current_state.obs 가 원본에서 끊겼는지 peek 로 확인. q4 앵커 변별 (3 몰림) 하영님 판단.
- [ ] **하영님 결정:** Judge 형식 오류를 관대하게 읽을지 (근거 id 펼침 · status 'ok') vs 다시 보내기만.
- [x] **(12/29 밤) 사내 실제 Judge 시험: `prepare --per-dataset 20` → `stage3_judge.py call --dry-run` → `--limit 20` → 전체 → score → cross_v2.** 비용 · 응답 형식 오류율 확인.
- [ ] **(12/29 밤) 사내 Rule v2 (--sample 200 --candidates) → judge_v2 prepare → mock random → score → cross_v2** 로그 받기.
- [x] **(12/29 저녁) 사내 adapter_validate 재실행** — T 52 · 4 · 2, E 20 valid. — WebSRC (csv + 페이지 html join) · Reduced-A11y (metadata sibling join) · webchain · AutoDroid · neulab 이 바뀌었는지.
- [ ] Reduced-A11y: a11y tree 파일을 event 시각에 맞춰 관찰로 잇기 (지금 관찰 = 창 · 포커스 요소).
- [x] **(12/29 오후) 사내 `peek_rows.py --preset v2-check3 --fail-only -k 50 --steps 4` + webagent-dom `--show conversation[1].content` + adapter_validate 재실행** → AutoDroid · wcag · webchain join · neulab · webagent-dom 과제 글 확인.
- [ ] **하영님 결정 (12/29 오후):** WebEvolver world model 파일 (next_state 로 따로?), isaiahbjork mind2web (관찰 없음 → S?), lamshiu (숫자뿐 → X/pending?), a11ybridge (E 유지?).
- [x] **(12/29) 사내 `peek_rows.py --preset v2-check2 --all-files` 결과 붙여 넣기** → WM-webarena · web-value 정규식, webchain 과제 파일, WebEvolver world model 파일, Mozilla 3, WebSRC csv.
- [ ] **하영님 결정 (12/29):** 유형 재검토 — WPRM checklist · mind2web-utg · Reduced-A11y-CUA · a11ybridge · lamshiu, Rico e_role (raw vs annotation).
- [x] **(12/29) peek-1229 로 adapter 고치기** (E output 열 · T adapter 없음 5 · 형식 미인식 · instruction/obs 0% 목록은 DECISIONS 12/29). oumi 는 정식이라 먼저.
- [x] (12/29) browser-use action 목록 parser · validator 이미지 관찰 편향 수정.
- [ ] **사내: `pytest -q` (62) → `adapter_validate.py --candidates -k 200` → `rules_v2.py score --sample 200` → `judge_v2.py prepare` + `mock` + `score` → `cross_v2.py`**, 로그 · `rule_summary.jsonl` · `prepare_coverage.jsonl` · `adapter_validation.md` 붙여 넣기.
- [ ] 후보 adapter 16개 (AitZ · webchain · mind2web-utg · computer-use-psai · betterwright · rmems · Skyler215 · Trelis · isaiahbjork 2 · Reduced-A11y-CUA · AgentBank · miniwob · checklist · Workarena · thuml · LangAGI 2) 표본 대조 → valid 면 정식으로.
- [ ] 5-2 남은 확인: WebEvolver obs 17% (원본에 관찰 없는 행?), webarena-world-model-cot 출력 열, neulab 보류 수, browser-use-text · Workarena `action_formats`.
- [ ] lamshiu: tar 안 이미지 + npy → reader 필요 (지금 adapter 없음 → hold_adapter).
- [ ] **하영님 결정:** evaluation 데이터셋 `value_scale` (LangAGI value 등, 없으면 Rule V1 hold). `obs_complete` 를 줄 데이터셋 (전체 화면이 보장되는 곳만 대상 부재 major).
- [ ] **하영님 결정:** 오염 검사 벤치마크 목록 (지금 `contamination: not_checked`). selection_preview 기본값 (Rule A/B · Judge A/B · 미평가 유지).
- [ ] **하영님 승인 뒤:** Judge v2 calibration (`stage3_judge.py call --limit 20`) → 사람 대조 → pilot → batch. 경계 세트 90/70 · 85/65 · 80/60, 가중치 .6/.2/.2 vs 50/25/25 비교.
- [ ] 사내 tokenizer 경로로 `cross_v2.py --tokenizer` (지금은 글자 수 / 4).

## Phase 1 뒤 (12/28, `docs/phase1-types-adapters.md`)
- [ ] **사내에서 `python -m pytest -q tests` 와 `adapter_validate.py --candidates --auto ...` 실행**, 결과 (`adapter_validation.md`) 를 붙여 넣기.
- [x] 후보 adapter 4개 → oumi 정식 (12/28, 사내 100% 추출 + 의미 확인), RICO-SCA 는 action 규칙 제거 · 메타만, AitZ 는 reader 후보로 (Phase 2–4 로 이어짐).
- [x] webchain · mind2web-utg adapter 후보 만듦 (12/28). 사내 검증은 Phase 2–4 뒤 항목.
- [ ] T 인데 adapter 없는 데이터셋 (보고서 10절 표) 의 자동 adapter 검증 후 `adapters.json` 으로 옮기기.
- [ ] **하영님 결정:** target_type 이 evaluation · next_state 인 T (web-value-sft · WM-webarena-sft · thuml · LangAGI reward/value) 를 무엇으로 평가할지.
- [ ] **하영님 결정:** `dataset_types.csv` 의 proposed 를 확인해 checked 로. 분류 보류 12개의 파일 확보 · 분리.
- [ ] **하영님 결정:** MT-Mind2Web Stage 3 재판정 (예전 판정은 잘못 매핑된 step 기준, 유료 호출).
- [ ] stage3_viewer · cross_viewer 에 평가 보류 (grade None) 표시.

## 끝남
- **Phase 2–4 (12/28):** Rule v2 (`rules_v2.py`), Judge v2 (`judge_v2.py`, mock), 교차표 · 다양성 · viewer (`cross_v2.py`), 공통 단위 · parser, 설정 `eval_config.json`, validator 형식 편향 수정, matbee 관찰 0% 수정, T adapter 없음 → hold_adapter, AitZ train 만, pytest 62.
- **Phase 1 (12/28):** 유형 설정 · 파일 선택 · step 매핑 수정 · 평가 보류 · 공통 reader · adapter 검증 도구 · pytest 18개. `adapters.json` 중복 키 (MT-Mind2Web · AgentTrek) 정리.
- 2026-12-15 발표용 규칙 설명 `docs/rules-explained.md` (B1–B9 · B13, 판별 방법 포함)
- 2026-12-15 사내 전체 실행 `s2-20261215-122528` 이 끝까지 돎 (약 15분, 느린 것은 Mind2Web-HTML-with-tao 106초). 12/13 의심 사항을 정리했다.
  - nnetnav-exploration: built-in 으로 300행 점수, ADAPT-ERR 없음
  - nnetnav-wa: config 로 점수
  - vulture/miniwob: 48행 점수
  - B2-d · B9-f: 위 "다음 릴리즈" 로 넘김
  - 시간 초과 · ADAPT-ERR: 없음
- 2026-12-15 trajectory 가 아닌 데이터셋(RICO, html-to-json, QA 등)은 사내 코드가 `보류 (trajectory 아님 후보)` 로 두고 N1–N5 만 적용 (하영님 12/14 확인)
- 2026-12-15 케이스 확신도 + 등급 `review` (B9-f 치명 → 의심), schema `stage2.v2`, viewer 에 review 표시, `docs/flow-diagram.md` 새로 작성
- 2026-12-15 하영님이 사내에서 고친 `score-sheet-browser-use.md` 반영 (3-2절 N1–N5, 3-3절 읽기 오류)
- 2026-12-15 같은 내용을 `score-sheet-gui-agent.md` 에도 반영 (3-3절 N1–N5, 3-4절 읽기 오류)
- 2026-12-13 사내 draft 가 끝까지 돎 (약 8분, 24개 점수). ADAPT-ERR 행을 치명으로 · B3/B5/GUI 규칙 오류가 데이터셋을 죽이지 않게 · B9-f 근거 표시
- 2026-12-13 Stage 2 멈춤 방지: 사전 읽기가 `--draft` 를 따름, 데이터셋별 시간 제한(`--dataset-timeout`), 진행 로그, `--nice` 10
- 2026-12-11 Stage 1 사내 첫 실행 크래시 수정 (parquet 이미지 열, 문자열 행, 큰 json), license YAML list 읽기, csv/tsv reader
- 2026-12-11 Stage 1 gate 근거(evidence) · 첫 행 표본 저장, Stage 1 viewer
- 2026-12-11 text_obs 가 다른 형식 파일도 확인 (enigmalabs 오제외 수정)
- 2026-12-11 Stage 2: 보류 포함이 기본, `--draft`, 설정 기반 adapter(`adapters.json`) + `check`, 자동 추정(`autoconfig`), Stage 2 viewer
- 2026-12-11 코드를 이 저장소로 분리
- [ ] **사내 Stage 2 재실행 (12/23).** B9-f −20 · review 없앰 반영. 그 뒤 v4 를 새 Stage 2 로 다시 pick → prepare → call → report (12/23 하영님 결정: 예전 답 재사용 안 함, 약 20시간).
- [x] **끝남 (12/23): 실패 run 의 첫 실수 뒤 step → 최대 60 (C) · 학습 안 함.** partial 은 cap 없음 (12/23 되돌림). 남은 결정: e1 = fail 인데 first_wrong_step 이 null 이면 지금은 모든 step 이 '앞' (−10) 으로만 감점됨 → 마지막 step 을 '뒤' 로 볼지.
- [ ] **사내: 빠진 두 데이터셋 resume (12/23).** `--resume runs/<실행>/stage2/<폴더> --only "gui-wm/agentnet-success-v1,vyokky/GUI-360" --dataset-timeout 10800` → 그다음 stage3_traj pick.
- [x] **끝남 (12/23): runs 폴더 구조** (`runs_layout.py`, `stage1-2-run.md`). 사내: `runs_layout.py plan` → `apply` → 빠진 두 데이터셋 resume (CURRENT 자동).
- [x] **끝남 (12/23): 사내 GUI-360 G 규칙 시험** (앞 3000행 3번). 마지막: A 2731 · B 194 · C 7 · drop 68 (2.3%), drop 의 대부분은 G9-e 반복 (58). 다음: 전체를 본 실행 폴더에 합침 (`--resume runs/1218-0900/stage2/1223-1443 --only vyokky/GUI-360 --dataset-timeout 10800`).
- [ ] **하영님 결정 대기: G 점수 (초안), GUI-360 학습용 관찰 형식** (컨트롤 목록 · ui_tree · LLM 이 쓴 `observation` 글 중 무엇), **GUI-360 에 fail 데이터도 있나** (스크린샷 폴더 `success/`).
- [ ] **agentnet-success (11.97B) G 규칙.** 구조 (`check` 의 열 출력) 를 받아 adapter → G1–G13.
- [ ] **Android 의 B1 · B4 · B6 · B8 · B9 · B13 → G 로 옮기기** (지금은 G2–G7 만 G).
- [ ] G12 (B9 사전) 가 데스크톱 과제 문장에서 오탐하는지 확인 (사전은 browser 관찰로 만듦).
- [x] Mozilla field-detection fields 순서 · RICO-SCA 화면 구조 압축 (12/30 끝남)
- [ ] **사내:** 12/30 수정 반영 Rule 1229e → Judge p20e (--reuse p20d, 바뀐 데이터셋만 새 요청).
- [ ] **하영님 결정 대기:** Judge 시험을 여기서 마칠지 (남은 보류: mind2web-utg · Mozilla e2e · webagent-dom · webagent_policy_rationale · agentnet · WM-webarena), 전체 Rule 실행 → Judge 전체 규모 · 예산 (⑤).
- [ ] 나중: GUI-360 보류 단위는 이미지를 보는 Judge 로.
- [x] 코드 리팩터링: 실행 경로 파일만 남김 (12/30 끝남)
- [ ] (선택) stage3_judge 의 v1 의존 (stage3_pick · stage3_traj) 정리 — 하영님이 12/30 에 보류
- [x] run_pipeline.py: Rule · Judge 한 명령 (12/30 끝남)
- [x] 전체 실행 메모리: 조각 읽기 (12/30 끝남 — 첫 전체 실행에서 서버가 멈춤)
- [ ] **사내:** 멈춘 실행의 원인 확인 — OOM 기록 안 보임 · 메모리 1TB (12/30). 디스크는 원인 아님. 컨테이너 상한 28GiB · oom_kill 0 (컨테이너 재시작 여부 미확인). 멈춘 데이터셋 확인 중
- [x] Judge 쪽 큰 파일 통째 읽기 고침 (score · invalid · judge_check · stage3_judge call, 12/30)
- [x] 멈춘 원인 = 입출력 (하영님 설명, 12/30). --no-call 본문 안 씀 · 임시 조각 로컬 · 데이터셋별 입출력 로그
- [x] psai 를 Rule 에서도 제외 (`rule.exclude_datasets`, 12/30)
- [x] 큰 데이터셋 (원본 5GB 이상) 하나씩 (`--heavy-gb`, 12/30)
- [x] neulab: dict 인자 함수 형식 parser (12/30)
- [x] WPRM · mlfoundations-utg → X (하영님 12/30)
- [x] AgentBank 객관식 형식 · Task: 줄 instruction (12/30) · `Selection: A` 만 있는 답
- [x] 사내 proxy 127.0.0.1:9090 기본값 (12/30)
- [x] Judge 10행 시험 (12/30): 701 요청 · 오류 0
- [x] parser_error 17건 원인 = 문항 누락 → "누락" 문구 · invalid 재요청 (12/30) → 24 → 3 · length 0
- [x] webagent-dom JSON DOM id 읽기 (12/30) → 10행 Rule 에서 B2 결과 확인
- [ ] 사내: `estimate_full.py` 로 전체 예상 → 범위 · 예산 · 동시 요청 수 정하기
- [ ] **하영님 결정:** 전체 Judge 범위 · 예산 (10행 기준 요청당 입력 3.3k · 출력 0.5k token)
- [ ] WootzappLab/browser-agent-tasks: S 인데 10행에 62초 — 이유 확인
- [ ] **사내:** 새 컨테이너 (CPU 4) 에서 `tmux` + `nice -n 19 ionice -c3` + `--workers 2 --no-call` 전체 → 데이터셋별 입출력 · 요청 수 확인
- [ ] **하영님 결정:** 보내는 실행에서 상한 밖 요청의 본문도 쓸지 (쓰면 `stage3_judge call` 로 이어 보내기 가능 · 안 쓰면 쓰기 수십 GB 절약, 이어 보낼 때 Rule 부터 다시)
- [x] 큰 데이터셋 메모리: MT-Mind2Web 최대 1,262MB (12/30)
- [ ] **하영님 결정:** Judge 전체 범위 — 63개 데이터셋만으로 요청 45만+ (데이터셋별 상한 · 표본 · 일부 데이터셋만 등)
- [ ] **사내:** 큰 데이터셋 하나로 `--workers 1` 메모리 확인 ("메모리 최대 …MB") → workers 수 결정
- [ ] **사내:** run_pipeline 전체 `--no-call` 로 요청 수 · 글자 수 확인 → 예산 정하고 `--max-requests` 로 다시 (`--resume`). `episodes_split_by_chunk` · `episodes_not_contiguous` 가 나온 데이터셋 확인

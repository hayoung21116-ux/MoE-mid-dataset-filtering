# 규칙별 케이스 분류와 점수 (Stage 2, 2026-12-10 시뮬레이션)

> 처음 보는 사람용 쉬운 설명(코드가 어떻게 판별하나)은 [`rules-explained.md`](rules-explained.md).

규칙 하나에도 여러 경우가 있다. 예를 들어 R1 에서 닫는 backtick 이 하나 빠진 action 은 고쳐서 쓸 수 있지만,
추론이 `In summary,` 에서 끊겨 action 이 아예 없는 행은 쓸 수 없다. 그래서 **규칙마다 케이스를 나누고 케이스마다 점수를 준다.**

- 점수: `0` (문제 없음 또는 고쳐서 문제 없음), `−10`, `−20`, `치명` (버림).
- 행 점수 = 100 + 걸린 케이스 점수의 합 (0 아래로 안 내려감). 치명이 하나라도 있으면 버린다.
- 등급: **A** 90 이상 (가중치 1.0) · **B** 70~89 (가중치 0.5) · **C** 70 미만 (기본은 뺌).
  감점 하나(−10)는 A 에 남고, −20 하나는 B, 두 개 이상 겹치면 C 가 된다.
- **점수만 매긴다.** "지움 · 가림 · 자름" 은 R7 · R11 · R12 등이 *고칠 수 있다* 는 판정이고, 실제로 고치는 단계는 규칙을 검증한 뒤 따로 만든다. R8 길이는 R7-c 로 지울 base64 를 뺀 값으로 잰다.
- 코드: [`scripts/row_rules_sim.py`](scripts/row_rules_sim.py). 아래 "판별" 열은 그 코드의 조건을 줄여 쓴 것이다.
- 시뮬레이션: 데이터셋마다 HF 원본 **앞 300행** (무작위 아님). 규칙마다 adapter 를 만들 수 있는 데이터셋에만 돌렸다.
  비율은 앞쪽 몇 episode 에 몰려 있을 수 있어 실제 값은 무작위 표본으로 다시 잰다.

```bash
python scripts/row_rules_sim.py --cache /tmp/rows --out /tmp/sim.json   # 케이스별 개수 + 데이터셋별 A/B/C
```

---

## 전체 점수표 (한눈에 보기)

`0` 문제 없음 또는 고쳐서 문제 없음 · `−10` · `−20` · **치명** 버림. 행 점수 = 100 + 합계 → A ≥ 90 · B 70~89 · C < 70.
G1~G4 는 GUI agent 에만 쓴다. R10 · R11 · R12 는 보류(표 아래 주석). 예시는 앞 300행에서 실제로 본 것이고, 못 찾은 경우만 `(가상)` 으로 표시했다.

| 규칙 | 케이스 | 경우 | 예시 | 점수 |
|---|---|---|---|---|
| R1 action 형식 | R1-a | 정상 파싱 | ```` ```click [297]``` ```` | 0 |
| | R1-b | 느슨한 파싱으로 고침 (backtick 빠짐 등) | ```` ```click [297]`` ```` (backtick 하나 빠짐) | −10 |
| | R1-d1 | action 없음: 추론이 끊김 | "…In summary," 로 끝남 | **치명** |
| | R1-d2 | action 없음: 깨진 문장 | "…all text carries the usณฑ" | **치명** |
| | R1-d3 | action 없음: 같은 단어 반복 붕괴 | `a4-black a4-black …` 115번 | **치명** |
| R2 관찰 근거 | R2-a | id 있음, 역할 맞음 | `type [89]` ↔ `[89] textbox` | 0 |
| | R2-b | id 있음, 역할 안 맞음 (`type` → link) | `type [12]` ↔ `[12] link` (가상) | −20 |
| | R2-c | id 없음, 관찰이 잘림 | `[27]` 가 잘린 뒤쪽에 있음 | **치명** |
| | R2-d | id 없음, 관찰 온전 (옛 요소 · 지어낸 id) | Access Denied 페이지에서 옛 검색창 `112` 를 `fill` | **치명** |
| R3 결과 라벨 | R3-a | 성공 라벨 | `judge_success: true` | 0 |
| | R3-b | 라벨 없음, 전부 성공인 데이터셋 | nnetnav (행동 뒤에 instruction 을 붙임) | 0 |
| | R3-c | 라벨 없음, 섞인 데이터셋, 실패 단서 없음 | reward 없는 raw rollout (가상) | −20 |
| | R3-d | 실패, 이유 텍스트 없음 | go-browse `traj_reward: 0` 만 있고, 어느 step 이 왜 틀렸는지는 없음 | **−20** (12/21 치명에서 바꿈 · LLM 으로 relabel 하면 −10) |
| | R3-e | 실패, critic 형식으로 바꿈 (과제는 두고 "틀림 + 이유" 를 붙임) | 과제 "빨간 티셔츠 담기" / action: 파란 티셔츠 클릭 / **❌ 틀림: 빨강이 아니라 파랑** (가상) | −20 |
| | R3-f | 실패, hindsight relabel (과제를 실제로 한 일에 맞게 바꿈) | 과제 "빨간 티셔츠 담기" → "**파란** 티셔츠 담기" 로 바꾸면 같은 step 이 정답 (가상) | −10 |
| | R3-g | 무작위 · 비합리 행동을 action 정답으로 | `element drawn uniformly at random` 으로 고른 클릭을 "정답" 으로 넣음 | **치명** |
| R4 반복 | R4-a | 반복 없음 | — | 0 |
| | R4-b | scroll 3연속 | `Scroll Down` ×3 | −10 |
| | R4-d | 같은 action 3연속이 history 안에 | 과거에 `Click 34` ×3, 정답은 다른 action | −20 |
| | R4-e | 정답 action 이 3번째 이상 반복 | `click [46]` ×3 (3번째가 정답) | **치명** (다중 turn 은 −20) |
| | R4-f | A⇄B 왕복 | `Click 9` ⇄ `Click 15` ⇄ … | −20 |
| R5 상태 변화 | R5-a | 바뀜 | 검색어 입력 → URL·트리 바뀜 | 0 |
| | R5-b | `stop` · `answer` · `note` | `stop [답]` | 0 |
| | R5-c | 트리는 같고 상태만 바뀜 | `click 'pdf'` 뒤 트리 그대로 | −10 |
| | R5-d | 누를 수 없는 요소를 클릭, 변화 없음 | `click heading 'STEP 1'` | −20 |
| | R5-e | scroll 뒤 변화 없음 | 맨 아래에서 `scroll down` (가상) | −10 |
| R6 오류 페이지 | R6-a | 오류 없음 | — | 0 |
| | R6-b | 오류 → 복구 action | Cloudflare 화면 → `restart` | 0 |
| | R6-c | 오류 → 멈추고 보고 | 차단 화면 → `stop [접속 불가]` (가상) | 0 |
| | R6-d | 오류 → 계속 조작 | CAPTCHA 화면에서 다른 버튼 `click` (가상) | −20 |
| R7 자리표시자 | R7-a | 없음 | — | 0 |
| | R7-b | 지난 관찰이 자리표시자 → 지움 | 지난 turn `** Simplified html **` 를 지움 | 0 |
| | R7-c | base64 이미지 → 지움 | `url='data:image/png;base64,iVBOR…'` 를 지움 | 0 |
| | R7-d | 현재 관찰이 자리표시자 | 현재 관찰이 `<\|im_omitted\|>` | **치명** |
| R8 길이 | R8-a | 50 ~ 32K token | 관찰 ≈3K token | 0 |
| | R8-b | 32K 초과 (기록만, 12/24 하영님) | 검색 결과가 쌓여 행당 13만 token | 0 (기록만) |
| | R8-c | 50 token 미만, 누를 요소 있음 | MiniWoB `[13] button 'Click Me!'` 하나 | −10 |
| | R8-d | 누를 요소 없음 + click · type | `DataDome CAPTCHA` 두 줄 + `click` | **치명** |
| | R8-e | 누를 요소 없음 + 이동 · 읽기 · 멈춤 | `about:blank` → `goto [url]` | 0 |
| R9 instruction | R9-a | 정상 | "Find the earliest train from Taipei to Kaohsiung on 2025.05.20" | 0 |
| | R9-b | 5단어 미만 | "Compare iPhone models." | −10 |
| | R9-c | 모호함 (구체적 대상 없음) | "Research travel destinations." | −10 |
| | R9-d | 과제가 아닌 검색어 | "Jinja2 date format" | −10 |
| | R9-f | 깨진 문장 | "…longBer wrestakes For Flood Moddy…" | **−20** (12/23 하영님: review 없앰. 12/15 의심 → review) |
| R13 중복 | R13-a | 묶음의 첫 episode | — | 0 |
| | R13-b | 묶음의 2~3번째 episode | 비슷한 과제 2~3번째 | 0 |
| | R13-c | 묶음의 4번째 이후 | 같은 템플릿 과제 4번째 이후 (가상) | −10 |
| | R13-d | 한 episode 의 3번째 이후 objective | 한 식당 검색 episode 에 objective 6개 | −20 |
| | R13-e | 완전히 같은 행 | 똑같은 행 2개 (가상) | **치명** (하나만 남김) |
| G1 좌표 → 요소 | G1-a | 노드에 이름 있음 | `(789,1523)` → `TextView 'DONE'` | 0 |
| | G1-b | 자식 노드 text 로 이름 | 자식 text `'Blinds'` | 0 |
| | G1-c | resource id 만 있음 | `btn_share` 만 (가상) | −10 |
| | G1-d | 이름 없음 (아이콘 등) | 이름 없는 `ImageView` 아이콘 | −20 |
| | G1-e | 8px 미만 노드에 걸림 | 폭 3px `View` (구분선) | −20 |
| | G1-f | 어느 노드에도 안 걸림 | 빈 곳 클릭 (가상) | **치명** |
| G2 이전 action 기록 | G2-a | 좌표 기록 없음 | — | 0 |
| | G2-b | 좌표를 이름으로 바꿈 | `click (789,1523)` → "DONE 클릭" | 0 |
| | G2-c | 못 바꿔서 기록 지움 | 이전 화면이 없어 기록 지움 | −10 |
| G3 트리 축소 | G3-a | 줄임 | 노드 143 → 61 | 0 |
| | G3-b | 줄여도 32K 초과 | 줄여도 32K 초과 (가상) | −10 |
| G4 VH 누락 | G4-a | 이름 있는 노드 있음 | `screen_description` 트리 있음 | 0 |
| | G4-b | 트리는 있는데 이름 있는 노드 0개 | 이름 없는 `FrameLayout` 뿐인 트리 (56번) | −20 |
| | G4-c | 트리 없음 | `image_base64` 만 (AITZ) | **치명** |

<!-- 보류: R10 · R11 · R12 (점수에서 뺌, 지우지 않음)
| R10 벤치 오염 | R10-a | 실제 사이트 | `railway.gov.tw` | 0 |
| | R10-b | WebArena sandbox 주소 | `localhost:7780/admin/…` | 0 (WebArena 로 평가하면 −20) |
| | R10-c | 평가 과제와 겹침 | "Like all submissions created by UniversityofBath in subreddit IAmA" (WebArena 과제) | 0 · 기록만 (**우리가 평가에 쓰는 벤치**와 겹치면 **치명**) |
| R11 형식 통일 | R11-a | 다른 계열 토큰 없음 | 평문 `prompt` / `response` | 0 |
| | R11-b | turn 경계 토큰 → role 로 | `<\|start_header_id\|>assistant…` 로 시작 | 0 |
| | R11-c | 텍스트 안 토큰 → turn 으로 나눔 | user turn 안에 `<\|eot_id\|><\|start_header_id\|>user…` | 0 |
| | R11-c2 | 텍스트 안 토큰, 나눌 수 없어 지움 | 짝이 안 맞는 `<\|eot_id\|>` 만 남음 (가상) | −10 |
| | R11-d · e | `<think>` · harmony → 우리 형식 | `<think>…</think>`, `<\|channel\|>analysis` | 0 |
| R12 개인정보 | R12-a | 없음 | — | 0 |
| | R12-b | 가짜 주소 (허용 목록) | `example@email.com` | 0 |
| | R12-b2 | 공개 대표 주소 (`info@` 등) | `info@…`, `copyright@github.com` | 0 |
| | R12-c | 개인 메일 → 가림 | `nhaija@…` → `***` | 0 |
| | R12-d | 비밀번호 → 가림 | `*** as the password` | 0 |
| | R12-e | 카드번호 → 가림 | Luhn 통과 16자리 → `***` | 0 |
| | R12-f | 가릴 수 없음 | 스크린샷 안 계정 정보 (가상) | **치명** |
-->

---

## R1. action 형식이 맞다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R1-a | 데이터셋 문법 그대로 파싱됨 (```` ```click [297]``` ````, `do(action="Click", element="17")`, `go_backward()`) | 0 | |
| R1-b | 느슨한 파싱으로 꺼냄: backtick 이 1~2개, 닫는 ```` ``` ```` 없음, "next action I will perform is click [x]" | −10 | 고쳐서 쓰지만 원래 출력이 망가졌던 행 |
| R1-d1 | action 없음 + 끝이 `In summary,` (추론이 끊김) | 치명 | 배울 action 이 없음 |
| R1-d2 | action 없음 + 그 밖 (깨진 문장 등) | 치명 | 〃 |
| R1-d3 | action 없음 + 같은 단어가 10번 넘게 반복 (생성 반복 붕괴) | 치명 | 〃 |

| 데이터셋 | a | b | d1 | d2 | d3 | 대표 행 |
|---|---|---|---|---|---|---|
| nnetnav-live | 288 | 3 | 2 | 7 | 0 | b `openweb_5747` ```` ```click [297]`` ````, `openweb_4241`, `openweb_3724` (닫는 ```` ``` ```` 없음) · d1 `openweb_4319` · d2 `openweb_1690` (`...the usณฑ`) |
| WebArena-Lite-SFT | 300 | 0 | 0 | 0 | 0 | |
| web_policy_sft | 300 | 0 | 0 | 0 | 0 | |
| WebEvolver | 278 | 22 | 0 | 0 | 0 | b 38번: ```` ```python\nCallWeb(query=...) ```` 의 닫는 ```` ``` ```` 없음 |

참고: 이전 표의 "nnetnav-live 12행 실패" 가 b 3행 + d1·d2 9행으로 갈렸다. b 의 `openweb_3724` 행은 action 은 살렸지만 instruction 이 깨져 R9-f 로 결국 버린다.

## R2. action 이 관찰에 근거한다 (id 가 있는 action 만)

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R2-a | id 가 관찰에 있고 역할이 맞음 (`type` → textbox · searchbox · combobox · input) | 0 | |
| R2-b | id 는 있는데 역할이 안 맞음 (`type` → link, `click` → StaticText) | −20 | 동작은 됐을 수 있지만 근거가 약함 |
| R2-c | id 가 없음 + 관찰이 잘림 (HTML 이 `</html>` 로 안 끝남) | 치명 | 정답 요소가 안 보이는 관찰. 원래 관찰을 되살릴 수 없음 |
| R2-d | id 가 없음 + 관찰은 온전함 (지난 페이지 요소 · 지어낸 id) | 치명 | 없는 요소를 누르는 법을 배움 |

| 데이터셋 | 검사 대상 | a | b | c | d | 대표 행 |
|---|---|---|---|---|---|---|
| nnetnav-live | 186 | 182 | 0 | 0 | 4 | d `openweb_1479` `[1053]` 없음 |
| WebArena-Lite-SFT | 228 | 226 | 0 | 2 | 0 | c 195번 `Type "Norman"` → `[27]`, 관찰이 `<option>` 목록에서 잘림 |

## R3. 정답 action 만 정답으로 학습한다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R3-a | 성공 라벨 (`verdict: success`, `judge_success: true`, `traj_reward == 1`) | 0 | |
| R3-b | 라벨 없음 + 전부 성공인 데이터셋 (사람 시연 · 성공만 남김 · 사후 라벨링) | 0 | 데이터셋 카드로 한 번 확인 |
| R3-c | 라벨 없음 + 섞인 데이터셋 + 실패 단서 없음 | −20 | 성공인지 모름 |
| R3-d | 실패 라벨 또는 실패 단서 + 이유 텍스트 없음 (`traj_reward == 0`) | −20 (12/21 치명에서 바꿈 · LLM 으로 relabel 하면 −10) | 그대로는 실패한 run 의 step 을 정답으로 배우고, 이유가 없어 critic 형식도 안 됨. 하지만 실패한 run 도 앞쪽 step 은 맞는 경우가 많다 (go-browse-wa 28번 step 0 "Find directions between two points" 로 가는 첫 action 은 맞음). LLM 이 run 을 읽고 "실제로 해낸 과제" 를 새로 쓰면 R3-f 처럼 성공 시연이 된다 |
| R3-e | 실패 + 이유 있음 → critic 형식 (`action → ❌ 결과 / 이유`) 으로 바꿈 | −20 | 바꾸면 쓸 수 있지만 action 데이터보다 가치가 낮음 |
| R3-f | 실패 + `human_actual_task` 있음 + 행동이 합리적 → hindsight relabel | −10 | 바뀐 목표의 성공 시연이 됨 |
| R3-g | `uniform-element` (무작위 클릭) 또는 `unreasonable` 를 action 정답으로 | 치명 | critic 형식으로 바꿀 때만 R3-e 로 남김 |

| 데이터셋 | a | b | d | f | g | 메모 |
|---|---|---|---|---|---|---|
| agentnet-partial-and-fail-v1 | 0 | 0 | 0 | 68 | 232 | g 를 critic 형식으로 바꾸면 232행이 치명 → −20 으로 바뀜 |
| agentnet-success-v1 | 213 | 0 | 0 | 0 | 0 | |
| go-browse-wa | 84 | 0 | 216 | 0 | 0 | `traj_reward` 0 이 72% |
| nnetnav-live | 0 | 300 | 0 | 0 | 0 | 사후 라벨링 |

**판정 라벨도 틀릴 수 있다.** agentnet-partial-and-fail 5번은 과제가 "find a topic related to cars that requires a rating of 2000 or above" 인데,
agent 가 2000개 넘는 평점의 자동차 테마를 찾고도 `partial` 이다. judge 가 과제 문장이 아니라 사람 녹화본(`human_actual_task`: "…click the 'Add to Chrome' button to install it")과 비교했기 때문이다.
또 `judged_why` 는 run 전체에 대한 글이라 같은 지점에서 갈라진 branch 행(0번, 5번)에 똑같이 붙는다 → critic 형식(R3-e)은 main 경로 행에만 쓰고, judge 라벨은 표본을 사람이 확인한 뒤 믿는다.

## R4. 반복·제자리걸음이 없다 (episode)

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R4-a | 같은 action 3연속 · A⇄B 왕복 없음 | 0 | |
| R4-b | scroll 만 3번 이상 연속 (상태 변화는 확인 못 함) | −10 | 긴 페이지에서는 정상일 수 있음. 상태 hash 가 있으면 R5 로 다시 판정 |
| R4-d | scroll 아닌 같은 action 3연속이 **history 안에** 있음 | −20 | 제자리걸음이 맥락에 남음 |
| R4-e | 정답 action 자체가 3번째 이상 반복 | 치명 (step 행) · −20 (다중 turn 행, 반복 turn 만 loss mask) | 반복을 정답으로 배움 |
| R4-f | A⇄B⇄A⇄B 왕복 | −20 | |

| 데이터셋 | a | b | d | e | f | 대표 행 |
|---|---|---|---|---|---|---|
| WebArena-Lite-SFT | 284 | 13 | 0 | 0 | 3 | f 104번 `Click 9 ⇄ Click 15` |
| web_policy_sft | 287 | 11 | 1 | 0 | 1 | d 220번 `Click 34` ×3 · f 74번 (Wawa 가 검색 결과에 두 번 나와 생긴 왕복 — 코드로는 걸리지만 실제로는 정상) |
| WebEvolver | 280 | 12 | 0 | 2 | 6 | e 167번 `click [46]` ×3 (모델이 "observation remains largely unchanged" 라고 쓰고도 반복) |

## R5. action 뒤에 상태가 바뀐다 (전·후 관찰이 있는 step)

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R5-a | `tree_hash` 가 바뀜 | 0 | |
| R5-b | `stop` · `answer` · `note` | 0 | 바뀔 필요 없음 |
| R5-c | 트리는 같고 `state_hash` · URL · focus 만 바뀜, 대상은 누를 수 있는 요소 | −10 | 작은 변화일 수 있음 |
| R5-d | 트리가 같음 + 대상이 누를 수 없는 요소 (heading · StaticText · paragraph · image) | −20 | 헛클릭 |
| R5-e | scroll 뒤 변화 없음 (이미 끝까지 내려감) | −10 | |

| 데이터셋 | 검사 대상 (연속 step 쌍) | a | c | d | 대표 행 |
|---|---|---|---|---|---|
| nnetnav-exploration-browseruse | 206 | 199 | 5 | 2 | d 195번 `click [2211] heading 'STEP 1'` · c 75번 `click [8037] link 'pdf'` (트리 그대로, 상태만 바뀜) |

## R6. 오류 페이지가 아니다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R6-a | 보이는 페이지에 오류 표시 없음 (`Just a moment`, `Access Denied`, `Verify you are human`, `DataDome CAPTCHA`, `Too Many Requests` …) | 0 | 시스템 지시문 · 속성값은 검사하지 않음 |
| R6-b | 오류 페이지 + 다음 action 이 복구 (`go_back`, `goto`, `restart`, `new_tab`, `tab_focus`) | 0 | 복구 예시 |
| R6-c | 오류 페이지 + 다음 action 이 멈추고 보고 (`stop`, `exit`) | 0 | |
| R6-d | 오류 페이지 + 계속 조작 | −20 | |

| 데이터셋 | a | b | d | 대표 행 |
|---|---|---|---|---|
| nnetnav-live | 299 | 1 | 0 | b `openweb_2956` `tab_focus [1]` |
| WebEvolver | 298 | 2 | 0 | b 121번 Cloudflare 화면 → `restart` |

**코드의 한계:** `openweb_2956` 은 action(`tab_focus`)만 보면 복구지만, 추론은 "loading Google, search bar hasn't been clicked" 로 페이지와 맞지 않는다.
action 은 코드로, 추론이 페이지와 맞는지는 3절 LLM 단계에서 본다.

## R7. 자리표시자·이미지 찌꺼기가 없다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R7-a | 없음 | 0 | |
| R7-b | **지난** turn 관찰이 자리표시자 (`** Simplified html **`, `<\|im_omitted\|>`) → 그 turn 을 지움 | 0 | 고쳐짐 |
| R7-c | 관찰 안 `data:image/...;base64,...` → 값만 지움 | 0 | 고쳐짐 |
| R7-d | **현재** 관찰(정답 action 의 근거)이 자리표시자 | 치명 | 근거가 없음 |

| 데이터셋 | a | b | c | d |
|---|---|---|---|---|
| nnetnav-live | 271 | 0 | 29 | 0 |
| WebArena-Lite-SFT | 24 | 276 | 0 | 0 |
| WebEvolver | 103 | 197 | 0 | 0 |

## R8. 길이가 적당하다

| 케이스 | 판별 (token ≈ 글자 수 ÷ 4) | 점수 | 이유 |
|---|---|---|---|
| R8-a | 50 ~ 32K token, 누를 요소 있음 | 0 | |
| R8-b | 32K 초과 → 정답 요소 주변을 남기고 자름 | 0 (기록만, 12/24 · 예전 −10) | 긴 trajectory 도 필요해서 감점 안 함 |
| R8-c | 50 token 미만인데 누를 요소가 있음 (작은 페이지) | −10 | |
| R8-d | 누를 요소가 없음 + action 이 click · type | 치명 | 근거가 없음 |
| R8-e | 누를 요소가 없지만 action 이 읽기 · 이동 · 멈춤 (`goto`, `scroll`, `stop`) | 0 | 빈 탭에서 주소로 가는 것은 정상 |

| 데이터셋 | 검사 대상 | a | c | e | 대표 행 |
|---|---|---|---|---|---|
| nnetnav-live | 300 | 298 | 0 | 2 | e `openweb_2956` `about:blank` 에서 이동 |
| WebEvolver | 243 (관찰 있는 행) | 239 | 1 | 3 | e 165번 NHS 글 페이지(링크 없음)에서 `stop [답]` |
| nnetnav-exploration-browseruse | 300 | 300 | 0 | 0 | |

참고: 앞 표에서 R8 ❌ 로 든 WebEvolver 278번(`DataDome CAPTCHA` 두 줄)은 다음 action 이 `restart` 라 지금 기준으로는 R8-e (0) 이다. 점수는 R6 에서 본다.

## R9. instruction 이 쓸 만하다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R9-a | 정상 | 0 | |
| R9-b | 5단어 미만 | −10 | |
| R9-c | 8단어 미만 + 숫자 · 따옴표 · 고유명사 없음 ("Research a data science with python course.") | −10 | 무엇을 하면 끝인지 모호 |
| R9-d | 동사로 시작하지 않고 `?` 도 없고 기능어(the, of, to …) 2개 이하 — 과제가 아닌 검색어 ("Jinja2 date format") | −10 | "Search for …" 를 붙이면 됨 |
| R9-f | 깨진 문장: 12단어 이상에 모르는 단어 40% 초과, 또는 코드 기호(`*{};`, `x(y`) 2개 이상 | **−20** (12/23: 의심 · review 없앰. 12/15 치명 → 의심) | 휴리스틱이라 자동 drop 하지 않고 Stage 3 확인. LLM 으로 instruction 을 다시 붙이면 −10 으로 살림 |

"모르는 단어" 는 내려받은 관찰 텍스트에 3번 이상 나온 단어를 아는 단어로 보고 센다 (따옴표 안 · 숫자 · 밑줄 섞인 이름은 뺌).

| 데이터셋 | a | b | c | d | f | 대표 행 |
|---|---|---|---|---|---|---|
| nnetnav-live | 217 | 22 | 32 | 0 | 29 | f `openweb_3724` (모르는 단어 37%, 기호 6) · b `openweb_3687` "Compare iPhone models." |
| WebArena-Lite-SFT | 292 | 1 | 5 | 2 | 0 | d 150번 "Enumerate issues marked as example in the kkroening/ffmpeg-python repository" (오탐에 가까움) |
| WebEvolver | 219 | 1 | 3 | 77 | 0 | d 0번 "Jinja2 date format", 3번 "NP-complete problems in computer science survey or academic article" |
| nnetnav-exploration-browseruse | 287 | 9 | 4 | 0 | 0 | |

⏸ **R10 · R11 · R12 는 보류** (2026-12-10): 지금은 거의 모든 케이스가 0점이라 점수에서 뺐다. 지우지 않고 HTML 주석(`<!-- -->`)으로 남겨 두었다 — 나중에 다시 쓸 때 주석만 풀면 된다.

<!-- 보류 시작: R10 · R11 · R12 상세

## R10. 행 단위 벤치 오염이 없다

**우리가 평가에 쓰는 벤치마크만 오염으로 본다.** 2026-12-10 기준 WebArena 로는 평가하지 않으므로 WebArena 관련 케이스(R10-b, WebArena 과제와 겹치는 R10-c)는 **0점, 기록만** 한다.
나중에 WebArena 를 평가에 넣으면 스크립트의 `EVAL_BENCHMARKS` 에 `"webarena"` 를 넣어 R10-b −20, R10-c 치명으로 되돌린다. 평가 벤치 목록이 정해지면 그 과제들로 R10-c 를 검사한다.

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R10-a | 실제 사이트, 평가 과제와 안 겹침 | 0 | |
| R10-b (현재 0) | 관찰에 WebArena sandbox 주소 (`localhost` · `ec2-…` + 포트 7770 · 7780 · 9999 · 8023 · 3000 · 8888 · 8083 …) + 과제는 안 겹침 | −20 | 평가와 같은 사이트라 점수가 부풀 수 있음 |
| R10-c (WebArena 는 현재 0) | instruction 이 평가 과제(지금은 WebArena 812개로 시험)와 단어 3-gram Jaccard 0.6 이상 | 치명 | 평가 점수를 믿을 수 없게 됨 |

| 데이터셋 | a | b | c | 대표 행 |
|---|---|---|---|---|
| nnetnav-live | 300 | 0 | 0 | |
| WebArena-Lite-SFT | 251 | 43 | 6 | c 77번 "Tell me the count of comments that have received more downvotes than upvotes for …" (0.84), 211번 "Like all submissions created by UniversityofBath in subreddit IAmA" |
| web_policy_sft | 245 | 47 | 8 | b 3번 `localhost:7780/admin/...` |

## R11. 형식을 하나로 통일한다 (special token)

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R11-a | 다른 계열 토큰 없음 | 0 | |
| R11-b | turn 경계에만 토큰 (`output` 이 `<\|start_header_id\|>assistant…` 로 시작) → role 로 바꿈 | 0 | 고쳐짐 |
| R11-c | 텍스트 **안에** 토큰, `<\|start_header_id\|>role<\|end_header_id\|>` 로 나눌 수 있음 → turn 으로 나눔 | 0 | 고쳐짐 |
| R11-c2 | 텍스트 안에 토큰, 나눌 수 없음 → 토큰만 지움 | −10 | 대화 구조를 잃음 |
| R11-d · e | `<think>` · harmony `<\|channel\|>` → 우리 reasoning 형식으로 | 0 | 정책대로 |

| 데이터셋 | 결과 |
|---|---|
| nnetnav-live | b 300 |
| web_policy_sft | c 300 (토큰 6개씩, 모두 turn 으로 나눌 수 있음) |
| WebEvolver | a 300 (`<\|im_omitted\|>` 는 R7 에서 처리) |

## R12. 개인정보·계정 정보가 없다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R12-a | 없음 | 0 | |
| R12-b | 가짜 주소 허용 목록 (`example.com`, `email.com`, `company.com`, `…personatest@`) | 0 | |
| R12-b2 | 공개 대표 주소 (`info@`, `copyright@`, `media.help@`, `…-core@`) | 0 | 그대로 둠 |
| R12-c | 개인으로 보이는 메일 → `***` 로 가림 | 0 | 고쳐짐 |
| R12-d | 비밀번호 값 (`password: X`, `X as the password`; "password is hidden" 같은 문구 제외) → 가림 | 0 | 고쳐짐 |
| R12-e | Luhn 검사를 통과한 카드번호 (URL 안 숫자 제외) → 가림 | 0 | 고쳐짐 |
| R12-f | 가릴 수 없음 (이미지 안, 인코딩됨) | 치명 | 텍스트 데이터에서는 아직 없음 |

| 데이터셋 | a | b2 | c | d | 대표 행 |
|---|---|---|---|---|---|
| nnetnav-live | 294 | 4 | 2 | 0 | b2 `openweb_2087` `info@…` |
| WebEvolver | 57 | 0 | 0 | 243 | d 시스템 지시문 `*** as the password` |
| WebArena-Lite-SFT | 295 | 0 | 5 | 0 | c 49번 (WebArena 가상 고객 메일) |

보류 끝 -->

## R13. 비슷한 행이 몰리지 않는다

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| R13-a | 묶음의 첫 episode | 0 | |
| R13-b | instruction 3-gram Jaccard 0.7 이상 묶음의 2~3번째 episode | 0 | 상한 안 |
| R13-c | 같은 묶음의 4번째 이후 episode | −10 | |
| R13-d | **한 episode** 에 사후 라벨로 붙은 objective 중 3번째 이후 | −20 | 같은 행동을 다른 말로 여러 번 배움 |
| R13-e | instruction · action · 관찰이 모두 같은 행 | 치명 (하나만 남김) | 완전 중복 |

step 행 데이터셋은 같은 episode 의 step 끼리 instruction 이 같으므로 **episode 단위로** 묶는다.

| 데이터셋 | a | b | d | 대표 행 |
|---|---|---|---|---|
| nnetnav-live | 300 | 0 | 0 | |
| WebArena-Lite-SFT | 298 | 2 | 0 | |
| nnetnav-exploration-browseruse | 121 | 0 | 179 | d: Google Maps 이탈리안 식당 episode 에 objective 6개 |

---

## GUI 추가 처리 (`ckg/AndroidControlParsed-20k` 앞 300행)

> **12/23: 이름이 바뀜.** GUI 규칙은 이제 G1–G13 (`SCORE-RULES.md` 1-3절, `scripts/gui_rules.py`). 아래 예전 G1 = 지금 G2 · G3 · G4, G2 = G7, G3 = G6, G4 = G5.

### G1. 좌표 → 요소

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| G1-a | 클릭 좌표를 담는 가장 작은 노드에 text · content_description 이 있음 | 0 | |
| G1-b | 그 노드 안쪽 자식에 text 가 있음 | 0 | 자식 이름을 씀 |
| G1-c | 이름은 없고 resource id 만 있음 (`btn_share`) | −10 | 뜻은 짐작됨 |
| G1-d | 이름 · id 없음 (아이콘 등) | −20 | 무엇을 눌렀는지 텍스트로 모름 |
| G1-e | 가장 작은 노드가 폭이나 높이 8px 미만 (구분선 등에 잘못 걸림) | −20 | 부모 노드로 다시 찾아볼 수 있음 |
| G1-f | 어느 노드에도 안 걸림 | 치명 | 빈 곳 클릭 |

결과 (click 154개): a 91 · b 27 · d 35 · e 1 · c 0 · f 0. 대표: b 2번 자식 text `'Blinds'`, d 17번 이름 없는 `View`, e 7번 폭 3px `View`.

### G2. 이전 action 기록을 요소 이름으로

| 케이스 | 판별 | 점수 | 이유 |
|---|---|---|---|
| G2-a | 좌표로 된 이전 action 이 없음 | 0 | |
| G2-b | 같은 episode 의 이전 step 행 화면으로 모든 좌표를 이름으로 바꿈 | 0 | 고쳐짐 |
| G2-c | 이전 step 행은 있는데 이름을 못 붙임 → 기록을 지움 | −10 | 맥락을 잃음 |
| G2-x | 이전 step 행이 표본 밖 | 판정 보류 | 전체 데이터로 다시 돌림 |

결과: a 118 · b 2 · x 180. 앞 300행이 episode 중간에서 시작해서 대부분 표본 밖이다 → 전체 데이터로 다시 재야 하는 항목.

### G3. 트리 축소 · G4. VH 누락

| 케이스 | 판별 | 점수 |
|---|---|---|
| G3-a | text · 설명 · clickable 노드만 남김 (300행 모두) | 0 |
| G3-b | 줄여도 32K token 초과 → R8-b | 0 (기록만, 12/24) |
| G4-a | 트리 있고 이름 있는 노드 있음 | 0 |
| G4-b | 트리는 있는데 이름 있는 노드가 0개 | −20 |
| G4-c | 트리 없음 | 치명 |

결과: G3-a 300 · G4-a 297 · G4-b 3 (56번 등).

---

## 데이터셋별 행 점수 (시뮬레이션한 규칙만 합침, R10~R12 보류)

| 데이터셋 | 합친 규칙 | A | B | C | 버림 (치명) | 가장 많은 치명 |
|---|---|---|---|---|---|---|
| nnetnav-live | R1 R2 R3 R6~R9 R13 | 264 | 0 | 0 | 36 | R9-f 23, R1-d2 7, R2-d 4, R1-d1 2 |
| WebArena-Lite-SFT | R1 R2 R4 R7 R9 R13 | 293 | 5 | 0 | 2 | R2-c 2 |
| web_policy_sft | R1 R4 | 298 | 2 | 0 | 0 | |
| WebEvolver | R1 R4 R6~R9 | 289 | 11 | 0 | 0 | |
| nnetnav-exploration-browseruse | R5 R8 R9 R13 | 121 | 177 | 2 | 0 | (B 는 대부분 R13-d) |
| agentnet-partial-and-fail-v1 | R3 | 68 | 0 | 0 | 232 | R3-g (critic 형식으로 바꾸면 B 로) |
| go-browse-wa | R3 | 84 | 0 | 0 | 216 | R3-d |
| AndroidControlParsed-20k | G1~G4 | 263 | 35 | 2 | 0 | (B 는 G1-d) |

- 같은 행이 여러 규칙에 걸리면 감점이 더해진다 (예: nnetnav-live 의 R9-f 29행 중 6행은 R1 에서도 치명 → 치명은 한 번만 셈).
- 데이터셋마다 돌린 규칙이 다르므로 이 표끼리 점수를 바로 비교하지 않는다. 13개 규칙을 다 돌린 뒤 비교한다.

## 시뮬레이션에서 드러난 오탐과 고친 점

| 규칙 | 처음 결과 | 원인 | 고친 조건 |
|---|---|---|---|
| R1 | WebArena-Lite 5행 치명 | `go_backward()` 를 문법에 안 넣음 | 허용 action 에 추가 |
| R8 | WebEvolver 32행 치명 | 첫 turn(과제만 있고 관찰 없음)을 관찰로 읽음 | 관찰이 없으면 N/A, 읽기·이동 action 은 R8-e |
| R9 | WebArena-Lite 37행 깨짐 | `iPhone` · `GetMotivated` 같은 camelCase 를 깨진 글자로 봄, 포럼 이름을 모르는 단어로 봄 | camelCase 제외, 따옴표·사용자 이름 제외, 기준 40% |
| R9 | WebArena-Lite 89행 검색어 형태 | "Gather …", "If I were …" 같은 동사를 목록에 없어서 | 기능어 2개 이하일 때만 검색어로 봄 |
| R12 | 카드번호 15행 | URL 안 긴 숫자가 Luhn 통과 | URL 을 빼고 검사 |
| R12 | 비밀번호 8행 | "Password" 링크 글자, "Your password is hidden" | 값이 있어야 하고 흔한 문구 제외 |
| R13 | nnetnav-live 174행 감점 | 같은 episode 의 step 들을 서로 중복으로 봄 | episode 단위로 묶음 |
| R11 · R10 | web_policy_sft 0건 | 지난 대화가 든 user turn 앞부분을 안 봄 | user turn 전체를 검사 |

남은 한계: R4-f 의 web_policy_sft 74번(검색 결과에 같은 가게가 두 번 나와 생긴 정상 왕복), R6 의 `openweb_2956`(action 은 복구지만 추론이 틀림),
R9-d 의 WebArena-Lite 150번("Enumerate …" 은 정상 과제)은 코드로 가리지 못한다 → 3절 LLM 표본 검사에서 규칙별 precision 을 잴 때 같이 본다.

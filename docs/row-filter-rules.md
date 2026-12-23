# Browser-use · GUI agent 데이터 rule-based 필터 (초안, 2026-12-10)

MoE mid-training 용 browser-use · GUI agent 데이터를 LLM 으로 전부 검사하기 전에, 싼 규칙으로 먼저 거르는 방안.
두 단계로 건다: **데이터셋 단위 gate** 로 데이터셋을 고르고, 남은 데이터셋 안에서 **행(row) 단위 규칙** 으로 행을 고른다.
LLM 은 규칙을 통과한 행의 표본에만 쓴다(맨 아래).
⏸ 표시한 R10 · R11 · R12 는 지금 점수에 쓰지 않는다 (보류, 설명은 남겨 둠).
치명적이지 않은 규칙은 행을 버리지 않고 **점수를 깎는다** — 어떤 규칙이 치명·감점·고침인지와 점수 계산은 `score-sheet-browser-use.md` · `score-sheet-gui-agent.md` 를 본다. 규칙마다 케이스를 나눠 점수를 다르게 주는 표와 시뮬레이션은 `rule-case-scoring.md`.

예시는 데이터셋 조사 artifact 의 `samples.json` (데이터셋마다 **첫 행 1개**)과, 1단계 gate 를 통과하는 데이터셋의 HF 원본 **앞 300행**을 스크립트로 훑어 찾았다 (2026-12-10).
best(✅)와 worst(❌)를 열로 나눠 나란히 비교할 수 있게 했다. "N행" 은 그 300행 중 개수다. 비밀번호 같은 값은 `***` 로 가렸다.

## 1. 데이터셋 단위 gate (먼저, 가장 쌈)

| Gate | 버리거나 보류하는 조건 | ✅ 통과 | ❌ 걸림 |
|---|---|---|---|
| 권리 | NC 라이선스, 카드에 "학습 금지", 생성 모델 약관상 학습 불가(법무 확인) | ✅ `ckg/AndroidControlParsed-20k` (MIT) | ❌ `McGill-NLP/WebLINX` (CC BY-NC-SA 4.0), `rmems/browser-tool-use-trajectories` (카드에 "model weight 학습 금지") |
| 벤치마크 | eval 실행 기록이거나 eval 태스크를 그대로 씀 (WebArena, WorkArena, Mind2Web test, OSWorld, AndroidWorld) | ✅ `data-for-agents/insta-150k-v3` (실제 사이트 15만 곳에서 새로 만든 태스크) | ❌ `OpenHandsCommunity/eval-output-webarena`: `"eval_output_dir": "evaluation/.../webarena/BrowsingAgent/gpt-4o-2024-05-13_maxiter_15..."` |
| 텍스트 관찰 | 텍스트 관찰이 없음(스크린샷뿐), 또는 VLM 이 스크린샷을 보고 쓴 텍스트 | ✅ `ckg/AndroidControlParsed-20k`: `screen_description` 에 실제 view hierarchy | ❌ `xwk123/Mobile3M` 첫 행이 `{"image": "[image/binary]"}` 뿐. `experimentalmachines/MobileAgent-SFT-FullMix` 도 화면이 이미지뿐이라 click 좌표(`point_2d: [844,84]`)를 텍스트로 확인할 수 없음 (조사 표에서는 계획 텍스트만 쓰는 조건부 포함) |
| 출처 | 카드·논문 없음, 개인 업로드, 1M token 미만 → 고유하지 않으면 보류 | ✅ `gui-wm/agentnet-success-v1` (필드마다 의미·판정 근거 명시) | ❌ `Trelis/qwen-web-agent` (≈60K token, id 가 `..._trunc_1` 인 잘린 궤적) |
| 중복 | 이미 고른 데이터셋의 재포맷본 (Mind2Web 계열, AndroidControl 계열) | ✅ `ckg/AndroidControlParsed-20k` 하나만 남김 | ❌ `HarrytheOrange/parsed_AndroidControl`, `leosltl/Android-Control` (같은 원본) |

## 2. 행 단위 규칙 (본 필터)

파서와 문자열 검사만으로 돌아간다.

| # | 규칙 | 검사 방법 | ✅ best (샘플에서 본 예) | ❌ worst (샘플에서 본 예) |
|---|---|---|---|---|
| R1 | **action 형식이 맞다** | 데이터셋의 action 문법으로 파싱된다 (`do(action=…)`, `click[id]`, `pyautogui.click(x,y)`, JSON tool call) | ✅ `weizhepei/WebArena-Lite-SFT`: `do(action="Click", element="17")`, 끝은 `exit(message="…")` — 정규식 하나로 파싱됨<br>✅ `saital/browser-agent-phase1-sft-reasoning-action` (MIT): `<think>...</think>` 다음 줄이 `click('37')` 한 줄 — 앞 300행 모두 파싱됨<br>✅ `ckg/AndroidControlParsed-20k`: `!FUNCTIONCALL{"name": "click", "parameters": {"x": 789, "y": 1523}}` — JSON 으로 바로 읽힘<br>참고: 같은 방식으로 WebArena-Lite-SFT · AgentTrek · webagent-r1-distill · saital · AndroidControlParsed-20k · WebShop 3종 · Synatra 는 앞 300행 모두 통과 | ❌ `stanfordnlp/nnetnav-live` (Apache-2.0, 1단계 통과): HF 원본 앞 300행 중 **12행**에서 action 을 꺼낼 수 없음 (2026-12-10 확인). ① `openweb_4319`: 추론 끝이 `In summary,\n<\|eot_id\|>` 로 끊겨 action 자체가 없음 ② `openweb_5747`: ```` ```click [297]`` ```` — 닫는 backtick 이 하나 모자라 코드 블록 파싱 실패 (**이건 느슨한 파싱으로 고칠 수 있음** → 버리지 않고 감점. 12행 중 3행이 이렇게 고쳐지고, 9행은 action 이 아예 없어 버림) ③ `openweb_1690`: 문장이 `...all text carries the usณฑ` 처럼 깨진 채 끝남. 같은 데이터셋이 R2 에서는 best 예시 — 데이터셋 단위가 아니라 **행 단위**로 걸러야 하는 이유.<br>❌ `explcre/tcod-webshop-rollouts` 300행 중 1행: `<action>\nsearch[loose fit women's tops ... a4-black a4-black ...` — `a4-black` 이 115번 반복되고 `]`·`</action>` 없이 끝남 (생성 반복 붕괴). |
| R2 | **action 이 관찰에 근거한다** | action 이 가리키는 요소가 관찰에 있다. 좌표면 어떤 노드의 bounds 안에 들어간다 | ✅ `stanfordnlp/nnetnav-live`: action `type [89] [water chemistry]` ↔ 같은 행의 관찰에 `[89] textbox 'WolframAlpha input field', clickable, visible, focused` — id 가 있고, 역할(textbox)도 `type` 과 맞음<br>✅ `xlangai/AgentTrek` 앞 300행 중 34번: `fill('230', 'John Doe')` ↔ 관찰에 `[230] textbox 'Your Name', ... editable='plaintext'` — 이름 칸에 이름을 씀 | ❌ `weizhepei/WebArena-Lite-SFT` 앞 300행 중 195번: 태스크는 주문 배송지를 `'182 Poplar Circle, Oklahoma, Norman, 28586'` 로 바꾸기, 정답 action 은 `do(action="Type", argument="Norman", element="27")` 인데 관찰의 id 는 `0`~`23` 까지뿐(`23` 은 국가 `select`). 관찰이 국가 목록 `<option>` 중간(`... Spain </option> <optio`)에서 잘려 City 칸(27)이 안 보임 → 관찰 잘림(R8)이 R2 실패로 이어진 경우.<br>❌ `xlangai/AgentTrek` 앞 300행 중 152번: 현재 페이지는 `RootWebArea 'Access Denied'` (`[4] heading 'Access Denied'`, `You don't have permission to access "http://www.carnival.com/"`)인데 action 은 `fill('112', 'Carnival Cruise Ships')` — `112` 는 이전 Google 페이지의 검색창이고 지금 페이지에는 없음. 오류 페이지(R6)에서 옛 요소를 조작함.<br>참고 (2026-12-10, HF 원본 앞 300행, id 가 있는 action 만): WebArena-Lite 2/228, nnetnav-live 1/186, AgentTrek 8/167, web_policy_sft 3/237 이 id 없음. Synatra · saital 은 0 |
| R3 | **정답 action 만 정답으로 학습한다** (결과 확인) | 학습은 "보고 따라 하기"라서 틀린 action 도 정답처럼 외운다. 그래서 행마다 **틀린 action 을 정답처럼 배울 위험**이 있는지 본다. 라벨 열이 없다고 버리는 규칙이 아니다. 세 경우로 나눠 처리한다 → 아래 "R3 자세히" | ✅ 라벨이 있고 성공: `gui-wm/agentnet-success-v1`: `"verdict": "success", "why": "The final screenshot displays the correct results in cells C11 and D11..."`, `ProCreations/betterwright-agent-traces`: `judge_success: true, judge_grounded: true, judge_fabricated: false`<br>✅ 라벨은 없지만 전부 성공인 경우: `stanfordnlp/nnetnav-live` 는 episode 를 먼저 돌리고 instruction 을 **나중에 실제 행동에 맞춰 붙인** 데이터(retroactive labeling)라 열이 없어도 성공 취급<br>✅ `apurvaga/go-browse-wa`: 행마다 `traj_reward` 가 있어 1.0 인 행(앞 300행 중 84행)만 고르면 됨<br>✅ `jdaddyalbs/playwright-mcp-toolcalling`: `llm_match` (답이 정답과 맞는지) 열이 있어 `true` 만 남김 (앞 300행은 모두 true) | ❌ `gui-wm/agentnet-partial-and-fail-v1` 을 그대로 쓰면 안 됨: HF 원본 앞 300행이 `judged_outcome` partial 155 · failure 145 (성공 0), `judged_behaviour: unreasonable` 192, `candidate_origin: uniform-element`(무작위 요소 클릭) 114. 예: `candidate_rationale: element drawn uniformly at random (heading)`. "instruction → action" 으로만 넣으면 무작위 클릭을 정답으로 배움 |
| R4 | **반복·제자리걸음이 없다** | 같은 action 3번 연속, A→B→A→B 왕복, scroll 만 하는 episode | ✅ `ProCreations/betterwright-agent-traces`: 같은 검색 URL 을 두 번 열었지만 `"Backing off 45s then retrying eBay search"` 로 의도된 재시도이고 결과는 judge 통과<br>✅ `gui-wm/agentnet-success-v1`: 213행(중앙값 9 step) 중 211행에 같은 action 3연속이 없음 | ❌ `CognitiveKernel/WebEvolver` (MIT) 앞 300행 중 167번: 과제 "Browse the top 100 hip hop tracks and set the 3rd one as current obsession on last.fm." 에서 `click [46]` (`[46] link 'Love this track'`)을 **3번 연속**. 모델 스스로 2·3번째에 "The observation remains largely unchanged from the previous step" 라고 쓰면서도 같은 click 을 반복함 → 제자리걸음을 정답으로 학습.<br>참고 (2026-12-10, 앞 300행, scroll 제외 같은 action 3연속): WebEvolver 2, WebCoT 2, web_policy_sft 1. `do(action="Scroll Down")` 3연속은 WebArena-Lite 16, web_policy_sft 12 로 더 흔하지만 긴 페이지에서는 정상일 수 있어 **scroll 은 R5(상태 변화)와 같이 판단** |
| R5 | **action 뒤에 상태가 바뀐다** | 관찰 전·후 hash 를 비교해 변화 없는 step 비율을 본다 | ✅ `johannhartmann/nnetnav-exploration-browseruse`: 행마다 `state_hash`, `tree_hash` 가 있어 바로 비교 가능<br>✅ `johannhartmann/nnetnav-exploration-browseruse` 26번: Hugging Face 에서 `type into [2637] searchbox 'Filter by name' and press Enter` ("image classification") → URL 이 `https://huggingface.co/models` 에서 `...?sort=trending&search=image+classification` 로 바뀌고 `tree_hash` 도 바뀜 | ❌ `johannhartmann/nnetnav-exploration-browseruse` 앞 300행 중 195→196번: 과제 "Find the annuity payment for a specific investment.", WolframAlpha 결과 페이지에서 `click [2211] heading 'STEP 1'` (제목 글자, 누를 수 있는 요소가 아님). 클릭 전·후 URL 같고 `tree_hash` 도 같음 → 아무 일도 안 일어난 step. 앞 300행의 연속 step 206쌍 중 7쌍이 이렇게 `tree_hash` 가 그대로 (2026-12-10 확인).<br>❌ R4 의 WebEvolver 167번도 같은 경우 (`click [46]` 뒤 관찰이 안 바뀜)<br>⚠️ 적용 불가: `weizhepei/WebArena-Lite-SFT` 는 과거 관찰이 `** Simplified html **` 자리표시자뿐이라 전·후를 비교할 수 없음. 이 경우 **버리지 않고 R5 를 건너뜀** (현재 step 관찰과 `remarks` 는 유효, R7 처럼 자리표시자만 지움) |
| R6 | **오류 페이지가 아니다** | 페이지 텍스트에 `404`, `Access Denied`, `captcha`, `Just a moment`, `rate limit`, 로그인 벽, 빈 페이지 | ✅ `ProCreations/betterwright-agent-traces`: eBay 차단을 만난 뒤 재시도해 정상 페이지에서 답함<br>✅ `CognitiveKernel/WebEvolver` 121번: Cloudflare 확인 화면(`RootWebArea 'Just a moment...'`)을 만나자 "as an autonomous agent, I don't have the capability to solve visual challenges ... find an alternative way" 라며 `restart` — 오류를 알아채고 빠져나오는 **복구 예시**라 남김 | ❌ `stanfordnlp/nnetnav-live` `openweb_2956`: 현재 페이지가 `RootWebArea 'Just a moment...'` + `StaticText 'Verify you are human by completing the action ...'` (ResearchGate 의 Cloudflare 확인 화면)인데, 정답 출력은 "our last action was simply loading Google, however the search bar hasn't been clicked on" 이라며 `tab_focus [1]` — 페이지와 안 맞는 추론을 정답으로 학습.<br>참고 (앞 300행, CAPTCHA·Cloudflare·차단 화면): WebCoT 5, betterwright 4, WebEvolver 2, nnetnav-live 1. 오류 페이지 **다음 action** 까지 보고 판단 (✅ 의 WebEvolver 121번 같은 복구는 남김).<br>검사 위치 주의: `osunlp/Mind2Web` 의 `backend_node_id="404"`, `WootzappLab/browser-agent-tasks` 시스템 지시문의 `CAPTCHAs` 처럼 오탐이 나므로 **보이는 페이지 텍스트에만** 검사 |
| R7 | **자리표시자·이미지 찌꺼기가 없다** | `** Simplified html **`, `[image]`, `<image>`, base64(`iVBORw0K…`) | ✅ `ckg/AndroidControlParsed-20k`: `screen_description` 이 실제 트리 (`class_name: "android.widget.FrameLayout"`, `bounds_in_screen`)<br>✅ `xlangai/AgentTrek`: 앞 300행에 자리표시자·base64 가 하나도 없음. 관찰이 모두 실제 AXTree | ❌ `CognitiveKernel/WebEvolver`: 지난 step 관찰이 모두 `{"role": "user", "content": "<\|im_omitted\|>"}` 로 지워져 있음 (앞 300행 중 197행, `CognitiveKernel/WebCoT` 는 211행). 현재 step 만 진짜 AXTree → 행은 두고 자리표시자 turn 만 지움 (WebArena-Lite 의 `** Simplified html **` 와 같은 처리).<br>❌ `stanfordnlp/nnetnav-live` 앞 300행 중 9행: AXTree 안에 `[881] image '', url='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABgAAAAY...'` 처럼 base64 이미지가 그대로 들어 있음 → `url='data:...'` 값만 지움 |
| R8 | **길이가 적당하다** | 관찰 ~50 token 미만(빈 트리)은 버리고, ~32K 초과는 잘라 쓴다. 1 step 짜리 "궤적" 은 버린다 | ✅ `oottyy/Synatra`: 행당 ≈756 token, AXTree `[58] link 'Features'` 처럼 짧고 온전함<br>✅ `johannhartmann/nnetnav-exploration-browseruse`: 행마다 `obs_tokens` (중앙값 약 3,140)와 `obs_truncated` (앞 300행 중 3행만 true) 가 있어 길이 규칙을 바로 걸 수 있음 | ❌ 너무 짧음: `CognitiveKernel/WebEvolver` 앞 300행 중 278번: 관찰 전체가 `[1] RootWebArea 'yelp.com'` + `[2] Iframe 'DataDome CAPTCHA'` 두 줄(≈40 token). 볼 것이 없는 화면 (R6 과 같이 걸림)<br>❌ 너무 김: `OpenResearcher/OpenResearcher-Dataset` (MIT): 앞 300행 중 **153행**이 행당 128K자 초과(≈32K token 이상), 가장 긴 행은 약 53만 자. 검색 결과 페이지 전문이 turn 마다 쌓임 → 잘라 쓰거나 오래된 turn 을 줄임 |
| R9 | **instruction 이 쓸 만하다** | 5단어 미만, 템플릿 중복, instruction 과 행동·답이 안 맞음 | ✅ `ProCreations/betterwright-agent-traces`: `task` 가 (a)(b)(c) 세 질문 + `answer_format` 까지 명시<br>✅ `data-for-agents/insta-150k-v3`: "Find the earliest train from Taipei to Kaohsiung on 2025.05.20 and state its departure time and fare for a standard adult ticket." — 사이트·날짜·답할 항목이 분명. 앞 300행 instruction 이 모두 다름 | ❌ `stanfordnlp/nnetnav-live` `openweb_3724`: instruction 이 "A completely exact one may be quite more difficult to guess ... names of weeks (like Tuesday, Wednesday "Saturday" longBer wrestakes For Flood Moddy HuSpates countries WHO choice*K(elem WILL.rank); foo premises lie elemen" — 사후 라벨링 모델이 만든 문장이 깨짐. 같은 episode 라 앞 300행 중 **29행**이 이 instruction 을 씀<br>❌ `saital/browser-agent-phase1-sft-reasoning-action`: `Click the button.` 같은 4단어 MiniWoB 템플릿이 앞 300행 중 29행 (다양성 낮음 → R13 상한과 같이 적용) |
| R10 ⏸ | **행 단위 벤치 오염이 없다** | 벤치 태스크 문장과 n-gram 겹침, 관찰에 벤치 sandbox 주소 (`127.0.0.1:9999`, `:7770` 등) | ✅ `data-for-agents/insta-150k-v3`: `website: railway.gov.tw` 같은 실제 사이트<br>✅ `ProCreations/betterwright-agent-traces`: `sites` 가 `https://apnews.com`, `https://www.census.gov`, `https://github.com` 같은 실제 사이트 | ❌ `apurvaga/go-browse-wa`: 앞 300행 **전부** `url='http://ec2-….amazonaws.com:3000/#map=7/42.896/-75.108'` 의 `RootWebArea 'OpenStreetMap'` — WebArena 의 map 사이트(포트 3000) sandbox 에서 수집됨<br>❌ `matbee/web_policy_sft` 앞 300행 중 50행: `<tr title="http://localhost:7780/admin/catalog/product/edit/id/29/"` — WebArena shopping admin(포트 7780). 과제 문장이 WebArena 평가 과제와 n-gram 이 겹치는지 함께 확인해야 함 |
| R11 ⏸ | **형식을 하나로 통일한다** (special token 변환) | 데이터셋을 버리는 규칙이 아니라 **바꾸는** 규칙. 다른 모델 계열의 special token(`<\|start_header_id\|>`, `<\|eot_id\|>`, `<\|im_start\|>`, `<\|channel\|>`)을 우리 chat template 의 role 로 바꾸고, 바꿀 수 없는 것은 지운다. 변환 뒤 원래 토큰 문자열이 남았는지 다시 검사 → 아래 "R11 자세히" | ✅ `ckg/AndroidControlParsed-20k`: role 이 `instruction` / `screen_description` 같은 평문 필드라 지울 토큰 없음<br>✅ `oottyy/Synatra`, `data-for-agents/insta-150k-v3`, `lclan/webshop_expert_trajectories`: 앞 300행에 special token 문자열이 하나도 없음 (평문 `prompt`/`response` 또는 표준 role 필드) | ❌ (변환 없이 그대로 넣으면) `matbee/web_policy_sft`: 사용자 turn **안에** 이전 대화가 `Round 1\n\n<\|eot_id\|><\|start_header_id\|>user<\|end_header_id\|>\n...` 처럼 Llama-3 토큰째 문자열로 들어 있음 (앞 300행 전부). role 만 바꾸는 변환으로는 안 잡힘<br>❌ `OpenResearcher/OpenResearcher-Dataset` 앞 300행 중 40행: `"recipient": "assistant<\|channel\|>analysis"` (harmony 태그)<br>❌ `Skyler215/webshop-agent-cot`: `response` 가 모두 `<think>I need to find colorful wall dividers ...` 로 시작 (앞 300행 전부) |
| R12 ⏸ | **개인정보·계정 정보가 없다** | 이메일, 전화번호, 카드번호, 로그인 값 → 가리거나 버린다. `example.com` 같은 가짜 주소는 허용 목록으로 통과 | ✅ `Simia-Agent/Simia-OfficeBench-SFT-30k`: `email it to finance@company.com` — 합성 태스크의 가짜 주소라 허용 목록에 넣고 통과<br>✅ `apurvaga/go-browse-wa`, `xlangai/AgentTrek`: 폼에 넣는 메일이 `example@email.com` — 가짜 주소라 허용 목록으로 통과 | ❌ `CognitiveKernel/WebEvolver`·`WebCoT` (MIT): 시스템 지시문에 `use cognitivekernel@… as the email and *** as the password. mafinder189@… is the recovery email` — 실제 Gmail 계정 값이 앞 300행 중 243행·259행에 그대로 있음<br>❌ `gui-wm/agentnet-success-v1` 61번: 과제 "create a hyperlink for the email address. The recipient is 17863…@qq.com" — QQ 번호로 된 개인 메일 주소 (주석자 계정 추정) |
| R13 | **비슷한 행이 몰리지 않는다** | instruction + action 열을 MinHash 로 묶고, 사이트·템플릿별 상한을 둔다 | ✅ `ProCreations/betterwright-agent-traces`: `category: shopping`, `task_kind: aggregation`, `sites` 필드로 묶어서 상한 적용 가능<br>✅ `data-for-agents/insta-150k-v3`: 앞 300행이 **300개의 서로 다른 사이트** (`railway.gov.tw` 등)·서로 다른 instruction | ❌ `johannhartmann/nnetnav-exploration-browseruse`: **한 episode**(`..._openended_1_0`, Google Maps 이탈리안 식당 검색)에 거의 같은 objective 6개가 붙어 앞 300행 중 **80행**을 차지 — "Find an Italian restaurant near my current location." / "Find highly-rated Italian restaurants that are open now near my location." / "Find Italian restaurants in the area that are open now with a 4.5-star rating or higher ..." 등<br>❌ `Skyler215/webshop-agent-cot`: 앞 300행에 instruction 고유값 252개, `i am looking for a grey sectional sofa for my living room` 같은 문장이 3번씩 |

### R3 자세히: 결과 라벨과 실패 데이터

**왜 필요한가.** mid-training 은 "질문 → 답"을 보고 그대로 따라 배운다. 답이 맞는지는 묻지 않는다.
`task → click` 한 줄에서 click 이 틀렸어도, 모델은 "이 task 에는 이 click" 이라고 배운다.
그래서 R3 가 보는 것은 "라벨 열이 있나"가 아니라 **"틀린 action 을 정답처럼 배울 수 있나"** 다.

**세 경우**

| 경우 | 무엇이 들어 있나 | 처리 |
|---|---|---|
| A. 전부 성공 | 사람 시연, 성공만 남긴 데이터, instruction 을 나중에 행동에 맞춰 붙인 데이터(nnetnav) | 라벨이 없어도 그대로 쓴다. 데이터셋 카드에서 한 번만 확인 |
| B. 성공·실패가 섞였는데 표시가 없음 | judge·reward 없는 raw agent rollout | 아래 2단계 단서로 실패를 거르고, 남은 것은 LLM 표본 검사. 확인이 안 되면 낮은 점수 |
| C. 실패가 있고 표시도 있음 | `agentnet-partial-and-fail-v1` 처럼 `judged_outcome` · `judged_why` 가 있음 | 표시를 **학습 텍스트 안에** 넣는 형식으로만 쓴다(아래). 표시가 다른 열에만 있으면 모델은 못 본다 |

**코드로 판별하는 순서**

1. **라벨 열을 읽는다 (확실).** `reward == 1`, `success is True`, `judge_success == true`, `verdict == "success"` 이면 통과, 실패 값이면 C 처리로 보낸다.
2. **라벨이 없으면 실패 단서를 본다 (싸지만 대략).** 하나라도 걸리면 실패로 본다.
   - 최대 step 수에 닿음 (끝내지 못하고 시간 초과)
   - 같은 action 3번 연속 (R4)
   - 마지막 action 이 `stop` · `answer` · `exit` 같은 종료 action 이 아님
   - 마지막 페이지가 오류 페이지 (R6)
   - 단서는 **눈에 띄는 실패만** 잡는다. 겉보기 멀쩡한 오답은 통과한다.
3. **그래도 모르면 LLM 표본 검사 (비쌈).** 섞인 데이터셋(B)에서 표본을 뽑아 성공 여부를 묻는다. 대부분 실패면 데이터셋 점수를 낮추고, 섞여 있으면 3절의 classifier 로 넘긴다.

**실패 데이터(C)를 쓰는 법** — world-model 용도로는 쓰지 않으므로 아래 두 가지만:

- **critic 형식:** `task → action → ❌ 결과: partial / 이유: …` 처럼 결과와 이유(`judged_why`)를 텍스트에 붙인다. 틀린 답에 빨간 펜 표시를 같이 주는 것.
- **hindsight relabel:** instruction 을 `human_actual_task`(실제로 한 일) 로 바꾸면 그 episode 는 바뀐 목표의 **성공** 시연이 된다.
  예: 원래 instruction "find a topic related to cars that requires a rating of 2000 or above" 는 partial 이지만,
  `human_actual_task` "Open Google Chrome and navigate to the Chrome Web Store, selecting the "Themes" tab…" 에는 맞는다.
  단, `judged_behaviour: unreasonable` 이나 `uniform-element` branch 는 행동 자체가 무작위라 relabel 해도 쓰지 않는다.

쓰지 않는 것: `uniform-element` · `unreasonable` 행을 "instruction → action" 정답으로 넣기.
실패 데이터는 agent 데이터 안에서 **몇 % 로 상한**을 둔다. `agentnet-partial-and-fail-v1` 은 앞 300행에 task 가 4개뿐이라 다양성도 낮다(전체 확인 필요).

### R11 자세히: special token 과 형식 통일

**왜 바꿔야 하나.** 우리 tokenizer 는 다른 계열의 special token 을 special 로 보지 않는다.
`<|eot_id|>` 를 그대로 두면 `<`, `|`, `eot` … 같은 일반 조각으로 쪼개지고, 모델은 **가짜 turn 끝 표시를 글자로 쓰는 법**을 배운다.
그래서 special token 이 있다고 데이터셋을 버리지는 않지만, 모든 데이터셋을 **우리 template 하나로** 바꾼 뒤에 넣는다 (데이터셋마다 adapter 하나).

| 경우 | 예 | 처리 |
|---|---|---|
| turn 경계에만 토큰 | `stanfordnlp/nnetnav-live`: `"output": "<\|start_header_id\|>assistant<\|end_header_id\|>\nLet's think step-by-step..."` | 쉬움. 토큰을 떼고 우리 role 로 옮김 |
| 텍스트 **안에** 토큰 | `matbee/web_policy_sft`: 지난 대화 전체가 한 user turn 안에 `<\|eot_id\|>` 가 섞인 문자열로 들어 있음 | 어려움. 문자열을 먼저 turn 으로 나눠야 함. role 매핑만으로는 안 됨 |
| 계열별 채널 태그 | `OpenResearcher/OpenResearcher-Dataset`: `assistant<\|channel\|>analysis` | analysis 채널을 우리 reasoning 형식으로, final 채널을 답으로 옮김 |
| `<think>` | `Skyler215/webshop-agent-cot`, `xlangai/AgentTrek` | 정책 선택: 우리 reasoning 형식으로 옮기거나 `Thought:` 평문으로 바꿈. **모든 데이터셋에 같은 방식**을 씀 |
| 토큰처럼 생겼지만 내용 누락 | `CognitiveKernel/WebEvolver`: `<\|im_omitted\|>` | 형식 문제가 아님. 관찰이 지워진 것이라 R7 처리(자리표시자 turn 삭제) |

변환 뒤 검사: `<\|[a-z_]+\|>`, `<think>`, `[INST]` 같은 문자열이 남은 행이 있으면 그 데이터셋 adapter 를 고친다.


### GUI 만의 추가 처리

> **12/23: 이름이 바뀜.** GUI 규칙은 이제 G1–G13 (`SCORE-RULES.md` 1-3절, `scripts/gui_rules.py`). 아래 예전 G1 = 지금 G2 · G3 · G4, G2 = G7, G3 = G6, G4 = G5.

데스크톱·모바일 GUI 데이터는 action 이 **좌표**인 경우가 많아, R1~R13 전에 좌표를 텍스트 관찰과 이어 주는 처리가 필요하다.
예시는 `ckg/AndroidControlParsed-20k` 앞 300행을 스크립트로 훑은 결과(2026-12-10)와 `samples.json` 에서 찾았다.

| 처리 | 방법 | ✅ best | ❌ worst |
|---|---|---|---|
| 좌표 → 요소 | 클릭 좌표를 담는 **가장 작은 노드**를 찾아 그 노드의 text · content_description · resource id 로 바꾼다. 노드에 이름이 없으면 안쪽 자식 노드의 text 를 쓴다. 그래도 이름이 없거나 아무 노드에도 안 걸리면 버린다 | ✅ `ckg/AndroidControlParsed-20k` 0번: `click (789, 1523)` → 그 자리의 노드가 `android.widget.TextView` `text: "DONE"` → "DONE 버튼 클릭" 으로 바꿀 수 있음<br>✅ `gui-wm/agentnet-partial-and-fail-v1`: `action_target: {"point": [896, 147], "role": "document-web", "name": "New Tab", ...}` 로 이미 노드가 붙어 있음<br>참고 (AndroidControl 앞 300행의 click 153개): 노드 자체에 이름 91개, 자식 노드 text 로 이름 27개 | ❌ AndroidControl 7번 ("set up a home workout program"): `click (288, 1100)` 을 담는 가장 작은 노드가 폭 3px 짜리 `android.view.View` (bounds 287~290 × 244~2337, 구분선으로 보임) — 이름이 없어 무엇을 눌렀는지 텍스트로 알 수 없음<br>❌ AndroidControl 28번 ("Share the event at …"): `click (1006, 201)` 이 text·설명 없는 `android.widget.ImageView` (아이콘) 에 걸림<br>참고: 이름을 못 붙인 click 이 153개 중 **35개(23%)** |
| 이전 action 기록을 요소 이름으로 | history 의 좌표 action 을, 그 step 의 관찰로 위 "좌표 → 요소" 를 돌려 요소 이름으로 바꾼다. 같은 episode 의 이전 step 행(`episode_id`, `step_id`)에 그때 화면이 있으면 바꿀 수 있다 | ✅ `gui-wm/agentnet-partial-and-fail-v1`: `action_nl: "Click on the \"Web Store\" link to open the Chrome Web Store."` — 지난 action 이 글로 남아 있음<br>✅ `weizhepei/WebArena-Lite-SFT` (browser): `history[].remarks` 에 `# Element: the 'Forums' link at the top center` 가 있음 | ❌ `ckg/AndroidControlParsed-20k`: `previous_actions` 가 `{"name": "click", "parameters": {"x": 945, "y": 2263}}` 처럼 **좌표뿐**. 지금 화면에는 그때 화면이 없어 무엇을 눌렀는지 알 수 없음 → 같은 episode 의 이전 행으로 바꾸거나, 바꿀 수 없으면 기록을 지움 |
| 트리 축소 (데스크톱·모바일) | 보이고 조작 가능하거나 text · 설명이 있는 노드(role/class, name, bounds)만 남긴 뒤 token 재측정 | ✅ `gui-wm/spine` 은 XML 과 함께 탭 구분 표(`tag  name  text  class ... position  size`)를 같이 줌 → 표 쪽이 짧음<br>✅ AndroidControl 은 text · content_description · clickable 이 있는 노드만 남기면 행당 노드 중앙값 **143 → 61** | ❌ `gui-wm/spine` 같은 행의 `before_a11y_xml` 은 namespace 가 붙은 전체 XML (`<desktop-frame xmlns:st=...>`)<br>❌ AndroidControl `screen_description` 은 행당 중앙값 약 **3만 자**이고, 맨 앞이 `class_name: "android.widget.FrameLayout"` 과 `bounds_in_screen` 만 있는 빈 껍데기 노드로 채워져 있음 |
| 모바일 VH 누락 | view hierarchy 가 없거나 빈 step 은 버림 | ✅ `ckg/AndroidControlParsed-20k`: 앞 300행 모두 `screen_description` 에 노드 트리가 있음 | ❌ `xwm/AITZ`: 화면은 `image_base64`, 요소는 `ui_positions` 좌표 상자(`[[0.1016, 0.0666, 0.025, 0.1148], ...]`)뿐이고 이름·텍스트가 없음. `xwk123/Mobile-GUI-Worldmodel-SFT` 첫 행은 `png` 이미지뿐 |

## 3. 그다음 LLM (필요한 곳에만)

자세한 계획(보낼 행, 판정 질문과 0~5 점수, 고침, 규칙 검증, classifier, 최종 등급)은 `stage3-llm-judge.md`.
Stage 1 · 2 스크립트 실행 방법과 출력 형식(uid, jsonl 필드, 로그)은 `stage1-2-run.md`.

1. 규칙을 돌리면서 **행마다 어느 규칙에 걸렸는지 기록**한다. 너무 많이 버리는 규칙이 바로 보인다.
2. 데이터셋마다 **층화 표본**(예: 200행)을 뽑아 LLM judge 로 점수를 매긴다.
3. 그 점수로 규칙마다 precision 을 잰다. 좋은 행을 버리는 규칙(R6 의 `404` 오탐 같은)은 고치거나 뺀다.
4. LLM 라벨로 **작은 classifier** 를 학습해 전체 행에 돌린다 (FineWeb-Edu 방식). LLM 비용은 데이터셋당 수백 행분만 든다.

우선순위: R1 · R2 · R3 · R7 이 browser-use · GUI 에서 가장 많이 걸러 내고 구현도 가장 쉽다.

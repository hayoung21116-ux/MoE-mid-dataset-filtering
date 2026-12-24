# 데이터셋 종류 초안 (12/24, 하영님 검토 대기)

하영님 (12/24): action · 목표가 없는 raw 웹 데이터는 trajectory 와 같은 규칙을 쓸 수 없으니 **대략** 나누자. 그래서 두 종류만 둔다. 아직 코드 어디에도 쓰지 않는다.

| 종류 | 뜻 | 채점 |
|---|---|---|
| `traj` | 화면 (페이지) 과 그 위의 action 이 있다. 1-step 이어도, 추론이 없어도 | 지금 규칙 (R · G) 과 LLM v4 |
| `action 없음` | action 이 없다: 페이지 · HTML · 화면 데이터, 과제 · QA 만 있는 것, 코드 생성 | 따로 정할 규칙 (하영님) |
| `제외` | Stage 1 에서 이미 뺐거나 텍스트가 없음 | — |

나누는 기준은 하나: **화면 위의 action 이 있나.** `insta-150k-v3` 는 "Click on the 'Flights' tab" 같은 단계 글은 있지만 화면이 없어 action 없음. `RICO-SCA` · Mind2Web 1-step 은 화면과 누를 요소가 있어 traj. 근거 칸의 [ ] 는 action 없음의 세부 (참고만).

근거: `adapters.json` · 내장 adapter 목록, `DECISIONS.md` 기록, 12/24 사내 A × C 칸 집계 (`stage3_cell_check.py`), 데이터셋 이름. 확신 낮음 · 중간은 표본을 보면 바뀔 수 있다.

개수: traj 76 · action 없음 40 · 제외 5 (총 121).

| 데이터셋 | 종류 (안) | 확신 | 근거 |
|---|---|---|---|
| `agent-eto/eto-sft-trajectory` | traj | 높음 | adapters.json |
| `ai2lumos/lumos_web_agent_ground_iterative` | traj | 낮음 | 계획 → action grounding. q2·q5 null 100% |
| `ai2lumos/lumos_web_agent_plan_iterative` | traj | 낮음 | subgoal 계획 단계. 화면 없이 계획만일 수 있음 (q2·q5 null 91%) |
| `anaisleila/computer-use-data-psai` | traj | 낮음 | 이름 (computer use) — A×C other 94 · none 58. 내용 확인 못 함 |
| `Anish13/web-agent-graph-dataset` | traj | 중간 | adapters.json 이 있음. 그러나 q2·q5 null 100% (action 만?) |
| `apurvaga/go-browse-wa` | traj | 높음 | 내장 adapter |
| `AutoSurfer/WebArenaSFT_V4_Refined` | traj | 높음 | adapters.json |
| `berkeley-hci/Reduced-A11y-CUA` | traj | 낮음 | A11y CUA trace 라고 봄. A×C unclear_task 3 |
| `bevaya/RICO-SCA` | traj | 낮음 | 지시문 → 화면의 요소 하나 (1-step grounding). 지시 · 화면 · bbox 가 다 있음 |
| `BlitherBoom/AutoDroid-V2-Dataset` | traj | 높음 | adapters.json |
| `ckg/AndroidControlParsed-20k` | traj | 높음 | 내장 adapter |
| `cloot2/browser-use-text` | traj | 높음 | adapters.json |
| `CognitiveKernel/WebCoT` | traj | 높음 | adapters.json |
| `CognitiveKernel/WebEvolver` | traj | 높음 | 내장 adapter |
| `DataCreatorAI/tool-calling-browser-agent-tasks` | traj | 낮음 | 이름은 tasks 인데 A×C wrong_value 25 (값 있는 tool call?) |
| `Dheeraj46329/Workarena_SFT_version_1` | traj | 높음 | 자동 adapter (goal 열) |
| `enigmalabshq/android13-mobile-gui-trajectories-v2-sample-100` | traj | 중간 | 이름. 관찰이 다른 파일에 있음 (TODO) |
| `explcre/tcod-webshop-action-only-sft` | traj | 높음 | adapters.json (action 만, 추론 없음) |
| `explcre/tcod-webshop-rollouts` | traj | 높음 | adapters.json |
| `farama-minari/webagents` | traj | 낮음 | 이름 (hdf5 라 못 읽음) — hdf5 라 못 읽음 (보류) |
| `gui-wm/agentnet-partial-and-fail-v1` | traj | 높음 | 내장 adapter |
| `gui-wm/agentnet-success-v1` | traj | 높음 | 내장 adapter |
| `HarrytheOrange/parsed_AndroidControl` | traj | 높음 | AndroidControl 파싱본 |
| `isaiahbjork/web-agent-mind2web` | traj | 높음 | A×C hallucinated_reasoning 176 (추론 있음) |
| `isaiahbjork/webagent-dom` | traj | 높음 | 자동 adapter 대상 |
| `jadeleiyu/web-value-sft` | traj | 중간 | 자동 adapter 대상. 이름이 value: 가치 예측 라벨이 섞였는지 확인 |
| `jadeleiyu/WM-webarena-sft` | traj | 높음 | 자동 adapter 대상 |
| `jdaddyalbs/playwright-mcp-toolcalling` | traj | 중간 | MCP tool call trace (A×C wrong_value 69) |
| `johannhartmann/nnetnav-exploration-browseruse` | traj | 높음 | 내장 adapter |
| `lamshiu/gui-world-model-data` | traj | 낮음 | 화면 · action · 다음 화면 — world model (화면 → 다음 화면) 이라고 봄 |
| `LangAGI-Lab/Mind2Web-axtree-cleaned` | traj | 높음 | adapters.json |
| `LangAGI-Lab/Mind2Web-cleaned-lite-reward-model` | traj | 낮음 | HTML · action + 점수 라벨 — reward model 학습용 (점수 라벨) |
| `LangAGI-Lab/Mind2Web-cleaned-lite-value-model` | traj | 낮음 | HTML · action + 점수 라벨 — value model 학습용 (점수 라벨) |
| `LangAGI-Lab/Mind2Web-HTML-cleaned-lite-with-tao` | traj | 낮음 | Mind2Web 1-step (HTML → action), q2·q5 null 100% |
| `LangAGI-Lab/webagent_policy_rationale_formatted` | traj | 중간 | policy + rationale 형식 (이름 · A×C 문제 분포) |
| `lclan/webshop_expert_trajectories` | traj | 높음 | ReAct conversations (gpt-4 · 3.5). adapter 없음 → raw 로 판정됨 |
| `lukakuma/web-agent-rollouts` | traj | 중간 | 이름 (rollout). 12/14 빈 껍데기였다 받음 |
| `lukakuma/web-trajectories (dpo · recovery-sft · sft)` | traj | 중간 | 이름. dpo 는 선호 쌍이라 따로 볼 수도 |
| `magicgh/MT-Mind2Web` | traj | 높음 | adapters.json |
| `Marquis03/G-Skill_WebShop_SFT_Data` | traj | 높음 | adapters.json |
| `matbee/web_policy_sft` | traj | 높음 | 내장 adapter |
| `MHkhan50/a11ybridge-web-agents` | traj | 낮음 | 이름 (web agents) — q2·q5 null 100%, none 8 |
| `Nanbeige/ToolMind-Web-QA` | traj | 중간 | A×C hallucinated_reasoning 131 (추론 · tool call 있음) |
| `neulab/agent-data-collection` | traj | 낮음 | agent 데이터 모음 — 여러 agent 데이터 모음. 확인 못 함 |
| `oottyy/Synatra` | traj | 높음 | adapters.json |
| `OpenHandsCommunity/eval-output-miniwob` | traj | 중간 | eval 실행 기록 (벤치마크 결과라 R2 에서 볼 것) |
| `OpenResearcher/OpenResearcher-Dataset` | traj | 중간 | analysis · final 채널이 있는 search agent trace (A×C stuck · wasted) |
| `OS-Copilot/OS-Genesis-web-data` | traj | 중간 | OS-Genesis 는 역합성 trajectory |
| `osanseviero/browser-actions` | traj | 낮음 | 이름 (actions) — q2·q5 null 100%, none 12. action 목록? |
| `osunlp/Mind2Web` | traj | 높음 | adapters.json |
| `patrickamadeus/srr-webshop-memo-train` | traj | 높음 | adapters.json |
| `patrickamadeus/srr-webshop-memosim-invfix-train` | traj | 높음 | adapters.json |
| `patrickamadeus/srr-webshop-srrel-train` | traj | 높음 | adapters.json |
| `patrickamadeus/srr-webshop-train` | traj | 높음 | adapters.json |
| `ProCreations/betterwright-agent-traces` | traj | 높음 | score sheet 예시: 검색 재시도가 있는 실제 trace |
| `ranjith035/mcp-browser-toolcall-dataset` | traj | 낮음 | 이름 (tool call). A×C 5개뿐, q2·q5 null 100% |
| `rmems/browser-tool-use-episodes` | traj | 중간 | episode (A×C wrong_element) |
| `saital/browser-agent-phase1-sft-action-only` | traj | 높음 | adapters.json |
| `saital/browser-agent-phase1-sft-reasoning-action` | traj | 높음 | adapters.json |
| `shanghong/oumi-web-agent` | traj | 낮음 | q2·q5 null 100%, q1≤1 13% → action 만 있는 step? |
| `Skyler215/webshop-agent-cot` | traj | 높음 | A×C 에 wrong_element · hallucinated_reasoning (action · 추론 있음) |
| `Solaris99/AgentBank` | traj | 높음 | A×C wrong_element 217 (action 있음) |
| `stanfordnlp/nnetnav-live` | traj | 높음 | 내장 adapter |
| `stanfordnlp/nnetnav-wa` | traj | 높음 | adapters.json |
| `thuml/webarena-world-model-cot` | traj | 중간 | 자동 adapter 대상. 이름이 world model: 다음 화면 예측이 섞였는지 확인 |
| `TIGER-Lab/BrowserAgent-Data` | traj | 높음 | adapters.json |
| `Trelis/qwen-web-agent` | traj | 높음 | 내장 adapter 계열 (fake root) |
| `vulture/miniwob-sft-data` | traj | 높음 | chat 형식 SFT |
| `vyokky/GUI-360` | traj | 높음 | 내장 adapter · G 규칙 |
| `webagentlab/webchain` | traj | 중간 | trace_uid · sft_turn_index · source_step 가 있는 step 레코드. adapter 없음 → raw 로 판정됨 |
| `weizhepei/WebArena-Lite-SFT` | traj | 높음 | 내장 adapter |
| `WPRM/checklist_dataset_sharegpt_for_offline_ppo_axtree` | traj | 중간 | axtree step + checklist (offline PPO 용) |
| `xlangai/AgentNet` | traj | 중간 | agentnet 원본 (Stage 2 결과 확인 못 함) |
| `xlangai/AgentTrek` | traj | 높음 | adapters.json |
| `yczhuang/webagent-r1-distill` | traj | 높음 | adapters.json |
| `zwright/hermes-flight-recorder-browser-tool-calling-trajectories` | traj | 중간 | 이름 (tool-calling trajectory) |
| `Alibaba-NLP/WebShaper` | action 없음 | 중간 | [과제·QA 만] QA 합성 (q2·q5 null 100%) |
| `allenai/molmoweb2-rl-tasks` | action 없음 | 높음 | [과제·QA 만] RL 과제 (q1≤1 100%, other 959) |
| `bevaya/RICO-Screen2Words` | action 없음 | 높음 | [페이지·HTML·화면] 화면 요약 캡션 |
| `bevaya/RICO-ScreenAnnotation` | action 없음 | 높음 | [페이지·HTML·화면] 화면 요소 주석 |
| `bevaya/RICO-WidgetCaptioning` | action 없음 | 높음 | [페이지·HTML·화면] 위젯 캡션 |
| `callanwu/WebWalkerQA` | action 없음 | 중간 | [과제·QA 만] QA (q2·q5 null 100%, none 550) |
| `CognitiveKernel/WebAggregatorQA` | action 없음 | 중간 | 한 데이터셋으로 둠 (하영님 12/24). Stage 2 · 3 가 실제로 읽은 쪽이 QA 라서. trajs.json 쪽은 trajectory — 한 split 에 QAs.json (QA) 과 trajs.json (trajectory) 이 섞임 → 파일별로 나눠야. A×C 는 "Only a Wikipedia result" (QA 쪽) |
| `convergence-ai/webgames` | action 없음 | 높음 | [과제·QA 만] q1≤1 100% |
| `cowWhySo/selenium-finetuning-dataset` | action 없음 | 중간 | [코드 생성 등] selenium 코드 (12/14 trajectory 아님 후보) |
| `creative-graphic-design/Rico` | action 없음 | 높음 | [페이지·HTML·화면] RICO 화면 원본 |
| `data-for-agents/insta-150k-v3` | action 없음 | 중간 | [과제·QA 만] 과제 + 자연어 단계 목록 ("Click on the 'Flights' tab"), 화면 없음 |
| `earakely-scale/CuaDriverBench-AgentEnv` | action 없음 | 낮음 | [과제·QA 만] 벤치마크 환경 |
| `espsluar/crawlerlm-html-to-json` | action 없음 | 높음 | [페이지·HTML·화면] 12/14 "trajectory 아님 후보" 보류 |
| `franktheglock/html-to-markdown-10000-pairs` | action 없음 | 높음 | [페이지·HTML·화면] 12/14 "trajectory 아님 후보" 보류 |
| `gui-wm/spine` | action 없음 | 낮음 | [페이지·HTML·화면] 화면 XML + 표. action 이 있는지 확인 못 함 |
| `hkust-nlp/WebExplorer-QA` | action 없음 | 중간 | [과제·QA 만] 이름 (QA) |
| `hqsandbox/webgym_task_3k` | action 없음 | 높음 | [과제·QA 만] webgym 과제 목록 |
| `hyungjoochae/webagent-gym-sites` | action 없음 | 높음 | [코드 생성 등] 웹사이트 소스 코드 (12/15 확인) |
| `iMeanAI/Mind2Web-Live` | action 없음 | 중간 | [과제·QA 만] q1≤1 96%, other (eval 과제) |
| `Jiraya/html_to_json_information_extraction_dataset` | action 없음 | 높음 | [페이지·HTML·화면] 12/14 "trajectory 아님 후보" 보류 |
| `kgmyh/html_to_content_1240_sft_trainset` | action 없음 | 높음 | [페이지·HTML·화면] 12/14 "trajectory 아님 후보" 보류 |
| `macpaw-research/Screen2AX-Tree` | action 없음 | 중간 | [페이지·HTML·화면] 화면 → AX tree |
| `merve/browser-tasks` | action 없음 | 중간 | [과제·QA 만] text_fields 없음 · N1-d 300/300 |
| `microsoft/webgym_tasks` | action 없음 | 높음 | [과제·QA 만] A×C "Only task metadata" (q1≤1 100%) |
| `mlfoundations-utg-dev/mind2web-utg-crawl-outputs` | action 없음 | 중간 | [페이지·HTML·화면] crawl 결과 (UI transition graph?) |
| `Mozilla/smart-form-fill-e2e` | action 없음 | 낮음 | [페이지·HTML·화면] e2e 라는 이름. 실제 채우기 기록이면 traj |
| `Mozilla/smart-form-fill-field-detection` | action 없음 | 중간 | [페이지·HTML·화면] 필드 분류 (q1≤1 100%, unclear_task) |
| `Mozilla/smart-form-fill-forms_en-GB` | action 없음 | 중간 | [페이지·HTML·화면] form 페이지 · 필드 (A×C q1≤1 0%, other) |
| `Mozilla/smart-form-fill-non-standard-field-detection` | action 없음 | 중간 | [페이지·HTML·화면] 필드 분류 |
| `Mozilla/smart-form-fill-relevant-tabs` | action 없음 | 중간 | [페이지·HTML·화면] 관련 탭 고르기 |
| `QuantumNGP/NL-E2E-Cypress-Playwright` | action 없음 | 중간 | [코드 생성 등] 자연어 → 테스트 코드 |
| `QuantumNGP/user-story-playwright` | action 없음 | 중간 | [코드 생성 등] user story → playwright 코드 |
| `ST-WebAgentBench/st-webagentbench` | action 없음 | 중간 | [과제·QA 만] 벤치마크 과제 (R2 대상) |
| `VeduisWeb/wcag-2-2-html-fail-pass-pairs` | action 없음 | 높음 | [페이지·HTML·화면] 접근성 통과/실패 HTML 쌍 |
| `WebArena-Pro/WebArena-Pro` | action 없음 | 중간 | [과제·QA 만] 벤치마크 과제 (R2 대상) |
| `williambrach/html-boilerplate-labeled` | action 없음 | 높음 | [페이지·HTML·화면] HTML boilerplate 라벨 |
| `WootzappLab/browser-agent-tasks` | action 없음 | 높음 | [과제·QA 만] q1≤1 100% |
| `X-LANCE/WebSRC_v1.0` | action 없음 | 높음 | [페이지·HTML·화면] 웹 페이지 독해 QA (zip 안 html · csv) |
| `xlangai/CUA-Gym` | action 없음 | 높음 | [과제·QA 만] q1≤1 98%, other 544 |
| `zstanjj/HtmlRAG-train` | action 없음 | 높음 | [페이지·HTML·화면] HTML 위 RAG (A×C unclear_task 364) |
| `Lemaqwq/AndroidWorldAvd` | 제외 | 높음 | 에뮬레이터 이미지, 텍스트 없음 |
| `leosltl/Android-in-the-Zoo-mirror` | 제외 | 중간 | 스크린샷 중심 (토큰 안 셈) |
| `McGill-NLP/WebLINX` | 제외 | 높음 | Stage 1 제외 (NC 라이선스) |
| `rmems/browser-tool-use-trajectories` | 제외 | 높음 | Stage 1 제외 (training_policy: blocked) |
| `xwk123/Mobile3M` | 제외 | 높음 | Stage 1 제외 (이미지뿐) |

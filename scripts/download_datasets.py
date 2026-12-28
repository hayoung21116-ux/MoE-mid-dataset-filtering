#!/usr/bin/env python3
"""mid-training-dataset-survey.html 의 Table 1(포함 후보) Hugging Face 데이터셋을 받는 스크립트.

- 지금은 browser-use · gui-agent 와 이미지 카테고리 gui-image-traj · gui-image-ground (12/28) 를 받는다. Search·Tool-use · Code · Math·Reasoning 은 주석 처리했다.
- 저장 위치: <root>/browser-use/<owner>__<name>, <root>/gui-agent/<owner>__<name>
- 이미 받은 데이터셋(ALREADY_DOWNLOADED, 2026-12-10 두 폴더의 ls 기준)은 목록에서 뺐다.
  저장 폴더에 같은 이름의 폴더가 이미 있어도(.complete 표시가 없어도) 건너뛴다. 이어 받으려면 --resume.
- 기본은 **계획만 출력(dry-run)** 한다. 실제로 받으려면 --run.
- 데이터셋 하나가 --max-gb(기본 20GB)를 넘으면 건너뛴다.
  건너뛴 큰 데이터셋은 --big head 로 앞쪽 파일만(--head-gb, 기본 5GB) 받을 수 있다(토큰 수 샘플링용).
- LLM(텍스트) 전용이라 이미지·영상·음성 파일(IMAGE_IGNORE)은 기본으로 받지 않는다. --with-media 로 해제.
- gui-image-traj · gui-image-ground 는 이미지가 목적이라 이미지를 받고, --category 나 --only 로 이름을 댔을 때만 받는다.
  크기가 커서 (대부분 100GB 이상) --max-gb 를 올리거나 --big head 를 쓴다.
- gated 데이터셋은 HF 에서 접근 신청이 승인되어야 받을 수 있다. 실패해도 다음으로 넘어가고 마지막에 목록을 보여 준다.
- 중단 후 --resume 으로 다시 실행하면 이어 받는다(완료된 것은 .complete 표시로 건너뜀).

사용 예
    export HF_TOKEN=hf_xxx                      # gated 접근 · 속도 제한 완화
    python download_datasets.py --root /group-volume/lit/data/MoE_mid-training            # 계획과 용량만 출력
    python download_datasets.py --root /group-volume/lit/data/MoE_mid-training --run
    python download_datasets.py --root ... --run --category gui-agent --max-gb 50
    python download_datasets.py --root ... --run --only spine --big head
    python download_datasets.py --list          # 목록만
    python download_datasets.py --root ... --category gui-image --list               # 이미지 GUI 목록 (traj + ground)
    python download_datasets.py --root ... --run --category gui-image-traj --max-gb 200
"""
import argparse, fnmatch, json, os, sys, time
from pathlib import Path

try:
    from huggingface_hub import HfApi, hf_hub_download, snapshot_download
    from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError
except ImportError:
    sys.exit("pip install -U huggingface_hub 가 필요합니다.")
from tqdm.auto import tqdm
import threading

OVERALL = None  # 전체 진행 막대(--run 일 때만). 저장 폴더 크기를 1초마다 재서 현재 속도를 보여 준다.


def dir_bytes(path):
    """폴더 아래 모든 파일(.incomplete 포함) 크기 합 — 다운로드 중에도 늘어난다."""
    tot = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try: tot += os.path.getsize(os.path.join(dp, f))
            except OSError: pass
    return tot


def watch(bar, root, stop):
    base = dir_bytes(root)  # 이미 받아 둔 양은 속도 계산에서 제외
    while not stop.wait(1.0):
        d = dir_bytes(root) - base
        if d > bar.total: bar.total = d  # .cache 메타데이터 등으로 약간 넘칠 때
        if d > bar.n: bar.update(d - bar.n)

# 이미 받은 것 (repo id, 소문자 비교).
# 2026-12-10 /group-volume/lit/data/MoE_mid-training/{browser-use,gui-agent} 의 ls 와 그 전 목록을 합쳤다.
# Reduced-A11y-CUA 를 받았으므로 원본 A11y-CUA 도 제외.
ALREADY_DOWNLOADED = {x.lower() for x in [
    # ---- browser-use (83개)
    "Alibaba-NLP/WebShaper", "Anish13/web-agent-graph-dataset", "CognitiveKernel/WebAggregatorQA",
    "CognitiveKernel/WebCoT", "CognitiveKernel/WebEvolver", "DataCreatorAI/tool-calling-browser-agent-tasks",
    "Dheeraj46329/Workarena_SFT_version_1", "Jiraya/html_to_json_information_extraction_dataset",
    "LangAGI-Lab/Mind2Web-axtree-cleaned", "MHkhan50/a11ybridge-web-agents", "Marquis03/G-Skill_WebShop_SFT_Data",
    "McGill-NLP/WebLINX", "Mozilla/smart-form-fill-forms_en-GB", "Nanbeige/ToolMind-Web-QA",
    "OS-Copilot/OS-Genesis-web-data", "OpenResearcher/OpenResearcher-Dataset", "ProCreations/betterwright-agent-traces",
    "QuantumNGP/NL-E2E-Cypress-Playwright", "QuantumNGP/user-story-playwright", "ST-WebAgentBench/st-webagentbench",
    "Skyler215/webshop-agent-cot", "Solaris99/AgentBank", "TIGER-Lab/BrowserAgent-Data", "Trelis/qwen-web-agent",
    "VeduisWeb/wcag-2-2-html-fail-pass-pairs", "WPRM/checklist_dataset_sharegpt_for_offline_ppo_axtree",
    "WebArena-Pro/WebArena-Pro", "WootzappLab/browser-agent-tasks", "X-LANCE/WebSRC_v1.0",
    "agent-eto/eto-sft-trajectory", "ai2lumos/lumos_web_agent_plan_iterative", "allenai/molmoweb2-rl-tasks",
    "apurvaga/go-browse-wa", "callanwu/WebWalkerQA", "cloot2/browser-use-text", "convergence-ai/webgames",
    "cowWhySo/selenium-finetuning-dataset", "data-for-agents/insta-150k-v3", "espsluar/crawlerlm-html-to-json",
    "explcre/tcod-webshop-rollouts", "farama-minari/webagents", "franktheglock/html-to-markdown-10000-pairs",
    "hkust-nlp/WebExplorer-QA", "hqsandbox/webgym_task_3k", "hyungjoochae/webagent-gym-sites",
    "iMeanAI/Mind2Web-Live", "isaiahbjork/web-agent-mind2web", "isaiahbjork/webagent-dom",
    "jadeleiyu/WM-webarena-sft", "jadeleiyu/web-value-sft", "jdaddyalbs/playwright-mcp-toolcalling",
    "johannhartmann/nnetnav-exploration-browseruse", "kgmyh/html_to_content_1240_sft_trainset",
    "lclan/webshop_expert_trajectories", "lukakuma/web-agent-rollouts", "lukakuma/web-trajectories",
    "magicgh/MT-Mind2Web", "matbee/web_policy_sft", "merve/browser-tasks", "microsoft/webgym_tasks",
    "mlfoundations-utg-dev/mind2web-utg-crawl-outputs", "neulab/agent-data-collection", "oottyy/Synatra",
    "osanseviero/browser-actions", "osunlp/Mind2Web", "patrickamadeus/srr-webshop-train",
    "ranjith035/mcp-browser-toolcall-dataset", "rmems/browser-tool-use-episodes", "rmems/browser-tool-use-trajectories",
    "saital/browser-agent-phase1-sft-reasoning-action", "shanghong/oumi-web-agent", "stanfordnlp/nnetnav-live",
    "stanfordnlp/nnetnav-wa", "thuml/webarena-world-model-cot", "vulture/miniwob-sft-data", "webagentlab/webchain",
    "weizhepei/WebArena-Lite-SFT", "williambrach/html-boilerplate-labeled", "xlangai/AgentTrek", "xlangai/CUA-Gym",
    "yczhuang/webagent-r1-distill", "zstanjj/HtmlRAG-train",
    "zwright/hermes-flight-recorder-browser-tool-calling-trajectories",
    "anaisleila/computer-use-data-psai",  # 12/10 gui-agent → browser-use 로 옮김
    # ---- gui-agent
    "BlitherBoom/AutoDroid-V2-Dataset", "HarrytheOrange/parsed_AndroidControl", "Lemaqwq/AndroidWorldAvd",
    "berkeley-hci/Reduced-A11y-CUA", "berkeley-hci/A11y-CUA", "bevaya/RICO-SCA", "bevaya/RICO-Screen2Words",
    "bevaya/RICO-ScreenAnnotation", "bevaya/RICO-WidgetCaptioning", "ckg/AndroidControlParsed-20k",
    "creative-graphic-design/Rico", "earakely-scale/CuaDriverBench-AgentEnv",
    "enigmalabshq/android13-mobile-gui-trajectories-v2-sample-100", "gui-wm/agentnet-success-v1",
    "lamshiu/gui-world-model-data", "leosltl/Android-in-the-Zoo-mirror", "macpaw-research/Screen2AX-Tree",
    "vyokky/GUI-360", "xlangai/AgentNet",
]}

# 받지 않는 파일: LLM(텍스트) 전용이라 이미지·영상·음성은 제외
IMAGE_IGNORE = ["*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp", "*.bmp", "*.mp4", "*.mov", "*.avi", "*.mkv", "*.mp3", "*.wav"]
# 이미지 데이터셋 카테고리 (12/28). 이 카테고리는 IMAGE_IGNORE 를 쓰지 않고 (이미지가 목적),
# --category 나 --only 로 이름을 댔을 때만 받는다 (예전처럼 옵션 없이 돌려도 큰 이미지 데이터가 딸려 오지 않게).
MEDIA_CATEGORIES = ("gui-image-traj", "gui-image-ground")
ALL_CATEGORIES = ("browser-use", "gui-agent") + MEDIA_CATEGORIES

# (이름, 카테고리(=저장 폴더), repo id, allow_patterns, ignore_patterns, 비고, 예상 GB(이미지·영상 제외))
# ALREADY_DOWNLOADED 에 있는 항목은 목록에 남아 있어도 건너뛴다.
DATASETS = [
    # ---- browser-use
    ('agentlabtraces', 'browser-use', 'agentlabtraces/agentlabtraces', ["*"], [], '', 207.03),
    ('lumos_web_agent_plan_iterative', 'browser-use', 'ai2lumos/lumos_web_agent_plan_iterative', ["*"], [], '', 0.0),
    ('lumos_web_agent_ground_iterative', 'browser-use', 'ai2lumos/lumos_web_agent_ground_iterative', ["*"], [], '12/10 추가 (조사표 변형)', 0.0),
    ('WebShaper', 'browser-use', 'Alibaba-NLP/WebShaper', ["*"], [], '', 0.0),
    ('molmoweb2-rl-tasks', 'browser-use', 'allenai/molmoweb2-rl-tasks', ["*"], [], '', 0.0),
    ('web-agent-graph-dataset', 'browser-use', 'Anish13/web-agent-graph-dataset', ["*"], [], '', 0.06),
    ('go-browse-wa-raw', 'browser-use', 'apurvaga/go-browse-wa-raw', ["*"], [], '', 28.74),
    ('webarena-qwen-trajectories', 'browser-use', 'ArtemVazhentsev21/webarena-qwen-trajectories', ["*"], [], '', 84.39),
    ('WebArenaSFT_V4_Refined', 'browser-use', 'AutoSurfer/WebArenaSFT_V4_Refined', ["*"], [], '12/10 추가', 1.06),
    ('WebWalkerQA', 'browser-use', 'callanwu/WebWalkerQA', ["*"], [], '', 0.01),
    ('browser-use-text', 'browser-use', 'cloot2/browser-use-text', ["*"], [], '', 0.0),
    ('WebAggregatorQA', 'browser-use', 'CognitiveKernel/WebAggregatorQA', ["*"], [], '', 1.0),
    ('WebCoT', 'browser-use', 'CognitiveKernel/WebCoT', ["*"], [], '', 0.1),
    ('WebEvolver', 'browser-use', 'CognitiveKernel/WebEvolver', ["*"], [], '', 0.1),
    ('webgames', 'browser-use', 'convergence-ai/webgames', ["*"], [], '', 0.0),
    ('selenium-finetuning-dataset', 'browser-use', 'cowWhySo/selenium-finetuning-dataset', ["*"], [], '', 0.0),
    ('insta-150k-v3', 'browser-use', 'data-for-agents/insta-150k-v3', ["*"], [], '', 0.06),
    ('tool-calling-browser-agent-tasks', 'browser-use', 'DataCreatorAI/tool-calling-browser-agent-tasks', ["*"], [], '', 0.0),
    ('Workarena_SFT_version_1', 'browser-use', 'Dheeraj46329/Workarena_SFT_version_1', ["*"], [], '', 0.79),
    ('crawlerlm-html-to-json', 'browser-use', 'espsluar/crawlerlm-html-to-json', ["*"], [], '', 0.0),
    ('tcod-webshop-rollouts', 'browser-use', 'explcre/tcod-webshop-rollouts', ["*"], [], '', 0.0),
    ('tcod-webshop-action-only-sft', 'browser-use', 'explcre/tcod-webshop-action-only-sft', ["*"], [], '12/10 추가 (조사표 변형)', 0.0),
    ('webagents', 'browser-use', 'farama-minari/webagents', ["*"], [], '', 0.14),
    ('html-to-markdown-10000-pairs', 'browser-use', 'franktheglock/html-to-markdown-10000-pairs', ["*"], [], '', 0.07),
    ('WebExplorer-QA', 'browser-use', 'hkust-nlp/WebExplorer-QA', ["*"], [], 'gated: 접근 신청 필요', 0.0),
    ('webgym_task_3k', 'browser-use', 'hqsandbox/webgym_task_3k', ["*"], [], '', 0.05),
    ('webagent-gym-sites', 'browser-use', 'hyungjoochae/webagent-gym-sites', ["*"], [], '', 3.05),
    ('Mind2Web-Live', 'browser-use', 'iMeanAI/Mind2Web-Live', ["*"], [], '', 0.0),
    ('web-agent-mind2web', 'browser-use', 'isaiahbjork/web-agent-mind2web', ["*"], [], '', 0.0),
    ('webagent-dom', 'browser-use', 'isaiahbjork/webagent-dom', ["*"], [], '', 0.04),
    ('web-value-sft', 'browser-use', 'jadeleiyu/web-value-sft', ["*"], [], '', 0.06),
    ('WM-webarena-sft', 'browser-use', 'jadeleiyu/WM-webarena-sft', ["*"], [], '', 0.05),
    ('playwright-mcp-toolcalling', 'browser-use', 'jdaddyalbs/playwright-mcp-toolcalling', ["*"], [], '', 0.6),
    ('html_to_json_information_extraction_dataset', 'browser-use', 'Jiraya/html_to_json_information_extraction_dataset', ["*"], [], '', 0.11),
    ('html_to_content_1240_sft_trainset', 'browser-use', 'kgmyh/html_to_content_1240_sft_trainset', ["*"], [], '', 0.05),
    ('Mind2Web-axtree-cleaned', 'browser-use', 'LangAGI-Lab/Mind2Web-axtree-cleaned', ["*"], [], '', 0.99),
    ('Mind2Web-HTML-cleaned-lite-with-tao', 'browser-use', 'LangAGI-Lab/Mind2Web-HTML-cleaned-lite-with-tao', ["*"], [], '12/10 추가 (조사표 변형)', 3.81),
    ('webagent_policy_rationale_formatted', 'browser-use', 'LangAGI-Lab/webagent_policy_rationale_formatted', ["*"], [], '12/10 추가 (조사표 변형)', 0.04),
    ('Mind2Web-cleaned-lite-value-model', 'browser-use', 'LangAGI-Lab/Mind2Web-cleaned-lite-value-model', ["*"], [], '12/10 추가 (조사표 "...value-model")', 0.27),
    ('Mind2Web-cleaned-lite-reward-model', 'browser-use', 'LangAGI-Lab/Mind2Web-cleaned-lite-reward-model', ["*"], [], '12/10 추가 (조사표 "...reward-model")', 0.27),
    ('webshop_expert_trajectories', 'browser-use', 'lclan/webshop_expert_trajectories', ["*"], [], '', 0.14),
    ('web-agent-rollouts', 'browser-use', 'lukakuma/web-agent-rollouts', ["*"], [], 'gated: 접근 신청 필요', 6.17),
    ('web-trajectories', 'browser-use', 'lukakuma/web-trajectories', ["*"], [], 'gated: 접근 신청 필요', 0.33),
    ('web-trajectories-sft', 'browser-use', 'lukakuma/web-trajectories-sft', ["*"], [], 'gated: 접근 신청 필요 (12/10 추가)', 0.43),
    ('web-trajectories-recovery-sft', 'browser-use', 'lukakuma/web-trajectories-recovery-sft', ["*"], [], 'gated: 접근 신청 필요 (12/10 추가)', 0.05),
    ('web-trajectories-fail', 'browser-use', 'lukakuma/web-trajectories-fail', ["*"], [], 'gated: 접근 신청 필요 (12/10 추가)', 0.26),
    ('web-trajectories-dpo', 'browser-use', 'lukakuma/web-trajectories-dpo', ["*"], [], 'gated: 접근 신청 필요 (12/10 추가)', 0.0),
    ('web-trajectories-preference-raw', 'browser-use', 'lukakuma/web-trajectories-preference-raw', ["*"], [], 'gated: 접근 신청 필요 (12/10 추가)', 49.06),
    ('G-Skill_WebShop_SFT_Data', 'browser-use', 'Marquis03/G-Skill_WebShop_SFT_Data', ["*"], [], '', 0.0),
    ('web_policy_sft', 'browser-use', 'matbee/web_policy_sft', ["*"], [], '', 0.19),
    ('agent-reward-bench', 'browser-use', 'McGill-NLP/agent-reward-bench', ["*"], [], '', 34.15),
    # 제외 (12/10): WebLINX 와 같은 CC BY-NC-SA 4.0 라이선스라 Stage 1 권리 gate 에서 빠진다
    # ('WebLINX-full', 'browser-use', 'McGill-NLP/WebLINX-full', ["*"], [], '', 49.02),
    ('browser-tasks', 'browser-use', 'merve/browser-tasks', ["*"], [], '', 0.0),
    ('a11ybridge-web-agents', 'browser-use', 'MHkhan50/a11ybridge-web-agents', ["*"], [], '', 0.0),
    ('webgym_tasks', 'browser-use', 'microsoft/webgym_tasks', ["*"], [], '', 0.2),
    ('mind2web-utg-crawl-outputs', 'browser-use', 'mlfoundations-utg-dev/mind2web-utg-crawl-outputs', ["*"], [], '', 12.59),
    ('smart-form-fill-forms_en-GB', 'browser-use', 'Mozilla/smart-form-fill-forms_en-GB', ["*"], [], '', 0.0),
    ('smart-form-fill-e2e', 'browser-use', 'Mozilla/smart-form-fill-e2e', ["*"], [], '12/10 추가 (조사표 변형)', 0.05),
    ('smart-form-fill-field-detection', 'browser-use', 'Mozilla/smart-form-fill-field-detection', ["*"], [], '12/10 추가 (조사표 변형)', 0.02),
    ('smart-form-fill-non-standard-field-detection', 'browser-use', 'Mozilla/smart-form-fill-non-standard-field-detection', ["*"], [], '12/10 추가 (조사표 변형)', 0.0),
    ('smart-form-fill-relevant-tabs', 'browser-use', 'Mozilla/smart-form-fill-relevant-tabs', ["*"], [], '12/10 추가 (조사표 변형)', 0.0),
    ('ToolMind-Web-QA', 'browser-use', 'Nanbeige/ToolMind-Web-QA', ["*"], [], '', 1.58),
    ('adp-v2', 'browser-use', 'neulab/adp-v2', ["*"], [], '', 1777.81),
    ('eval-output-webarena', 'browser-use', 'OpenHandsCommunity/eval-output-webarena', ["*"], [], '', 31.77),
    ('eval-output-miniwob', 'browser-use', 'OpenHandsCommunity/eval-output-miniwob', ["*"], [], '12/10 추가 (조사표 변형)', 0.29),
    ('OpenResearcher-Dataset', 'browser-use', 'OpenResearcher/OpenResearcher-Dataset', ["*"], [], '', 7.45),
    ('OS-Genesis-web-data', 'browser-use', 'OS-Copilot/OS-Genesis-web-data', ["*"], [], 'gated: 접근 신청 필요', 1.17),
    ('browser-actions', 'browser-use', 'osanseviero/browser-actions', ["*"], [], '', 0.0),
    ('srr-webshop-train', 'browser-use', 'patrickamadeus/srr-webshop-train', ["*"], [], '', 0.1),
    ('srr-webshop-srrel-train', 'browser-use', 'patrickamadeus/srr-webshop-srrel-train', ["*"], [], '12/10 추가 (조사표 변형)', 0.1),
    ('srr-webshop-memo-train', 'browser-use', 'patrickamadeus/srr-webshop-memo-train', ["*"], [], '12/10 추가 (조사표 변형)', 0.1),
    ('srr-webshop-memosim-invfix-train', 'browser-use', 'patrickamadeus/srr-webshop-memosim-invfix-train', ["*"], [], '12/10 추가 (조사표 변형)', 0.09),
    ('nnetnav-exploration-data', 'browser-use', 'ProKil/nnetnav-exploration-data', ["*"], [], '', 44.27),
    ('NL-E2E-Cypress-Playwright', 'browser-use', 'QuantumNGP/NL-E2E-Cypress-Playwright', ["*"], [], '', 0.0),
    ('user-story-playwright', 'browser-use', 'QuantumNGP/user-story-playwright', ["*"], [], '', 0.0),
    ('mcp-browser-toolcall-dataset', 'browser-use', 'ranjith035/mcp-browser-toolcall-dataset', ["*"], [], '', 0.01),
    ('browser-tool-use-episodes', 'browser-use', 'rmems/browser-tool-use-episodes', ["*"], [], '', 0.0),
    ('browser-tool-use-trajectories', 'browser-use', 'rmems/browser-tool-use-trajectories', ["*"], [], '', 0.02),
    ('browser-agent-phase1-sft-reasoning-action', 'browser-use', 'saital/browser-agent-phase1-sft-reasoning-action', ["*"], [], '', 0.02),
    ('browser-agent-phase1-sft-action-only', 'browser-use', 'saital/browser-agent-phase1-sft-action-only', ["*"], [], '12/10 추가 (조사표 변형)', 0.01),
    ('oumi-web-agent', 'browser-use', 'shanghong/oumi-web-agent', ["*"], [], '', 0.41),
    ('webshop-agent-cot', 'browser-use', 'Skyler215/webshop-agent-cot', ["*"], [], '', 0.02),
    ('st-webagentbench', 'browser-use', 'ST-WebAgentBench/st-webagentbench', ["*"], [], 'gated: 접근 신청 필요', 0.01),
    ('webarena-world-model-cot', 'browser-use', 'thuml/webarena-world-model-cot', ["*"], [], '', 0.03),
    ('qwen-web-agent', 'browser-use', 'Trelis/qwen-web-agent', ["*"], [], '', 0.0),
    ('wcag-2-2-html-fail-pass-pairs', 'browser-use', 'VeduisWeb/wcag-2-2-html-fail-pass-pairs', ["*"], [], '', 0.0),
    ('miniwob-sft-data', 'browser-use', 'vulture/miniwob-sft-data', ["*"], [], '', 0.0),
    ('webchain-legacy', 'browser-use', 'webagentlab/webchain-legacy', ["*"], [], '', 837.03),
    ('WebArena-Pro', 'browser-use', 'WebArena-Pro/WebArena-Pro', ["*"], [], '', 0.0),
    ('WebArena-Lite-SFT', 'browser-use', 'weizhepei/WebArena-Lite-SFT', ["*"], [], '', 0.19),
    ('html-boilerplate-labeled', 'browser-use', 'williambrach/html-boilerplate-labeled', ["*"], [], '', 0.26),
    ('browser-agent-tasks', 'browser-use', 'WootzappLab/browser-agent-tasks', ["*"], [], '', 2.58),
    ('checklist_dataset_sharegpt_for_offline_ppo_axtree', 'browser-use', 'WPRM/checklist_dataset_sharegpt_for_offline_ppo_axtree', ["*"], [], '', 0.03),
    ('WebSRC_v1.0', 'browser-use', 'X-LANCE/WebSRC_v1.0', ["*"], [], '', 0.65),
    ('CUA-Gym', 'browser-use', 'xlangai/CUA-Gym', ["*"], [], '', 0.06),
    ('webagent-r1-distill', 'browser-use', 'yczhuang/webagent-r1-distill', ["*"], [], '', 0.07),
    ('HtmlRAG-train', 'browser-use', 'zstanjj/HtmlRAG-train', ["*"], [], '', 1.7),
    ('hermes-flight-recorder-browser-tool-calling-trajectories', 'browser-use', 'zwright/hermes-flight-recorder-browser-tool-calling-trajectories', ["*"], [], '', 0.02),
    # ---- gui-agent
    ('RICO-SCA', 'gui-agent', 'bevaya/RICO-SCA', ["*"], [], '', 2.14),
    ('RICO-Screen2Words', 'gui-agent', 'bevaya/RICO-Screen2Words', ["*"], [], '', 2.47),
    ('RICO-ScreenAnnotation', 'gui-agent', 'bevaya/RICO-ScreenAnnotation', ["*"], [], '', 1.88),
    ('RICO-WidgetCaptioning', 'gui-agent', 'bevaya/RICO-WidgetCaptioning', ["*"], [], '', 2.95),
    ('AutoDroid-V2-Dataset', 'gui-agent', 'BlitherBoom/AutoDroid-V2-Dataset', ["*"], [], '', 0.26),
    ('AndroidControlParsed-20k', 'gui-agent', 'ckg/AndroidControlParsed-20k', ["*"], [], '', 0.38),
    ('Rico', 'gui-agent', 'creative-graphic-design/Rico', ["*"], [], '', 6.74),
    ('CuaDriverBench-AgentEnv', 'gui-agent', 'earakely-scale/CuaDriverBench-AgentEnv', ["*"], [], '', 13.01),
    ('android13-mobile-gui-trajectories-v2-sample-100', 'gui-agent', 'enigmalabshq/android13-mobile-gui-trajectories-v2-sample-100', ["*"], [], '', 0.01),
    ('agentnet-partial-and-fail-v1', 'gui-agent', 'gui-wm/agentnet-partial-and-fail-v1', ["*"], [], '', 29.4),
    ('agentnet-success-v1', 'gui-agent', 'gui-wm/agentnet-success-v1', ["*"], [], '', 13.1),
    ('gui-visual-delta', 'gui-agent', 'gui-wm/gui-visual-delta', ["*"], [], '', 21.11),
    ('spine', 'gui-agent', 'gui-wm/spine', ["*"], [], '', 113.15),
    ('transition_data_v1', 'gui-agent', 'gui-wm/transition_data_v1', ["*"], [], '', 31.8),
    ('WindowsWorld', 'gui-agent', 'HalfCooler/WindowsWorld', ["*"], [], '', 30.17),
    ('parsed_AndroidControl', 'gui-agent', 'HarrytheOrange/parsed_AndroidControl', ["*"], [], '', 0.47),
    # 제외 (12/10): 조사 Table 2 — 관찰이 스크린샷뿐 (텍스트 관찰 없음)
    # ('GUIOdyssey', 'gui-agent', 'hflqf88888/GUIOdyssey', ["*"], [], '', 92.83),
    ('gui-world-model-data', 'gui-agent', 'lamshiu/gui-world-model-data', ["*"], [], '', 6.09),
    ('AndroidWorldAvd', 'gui-agent', 'Lemaqwq/AndroidWorldAvd', ["*"], [], '', 5.91),
    ('Android-Control', 'gui-agent', 'leosltl/Android-Control', ["*"], [], '', 49.93),
    ('Android-in-the-Wild', 'gui-agent', 'leosltl/Android-in-the-Wild', ["*"], [], '', 493.59),
    ('Android-in-the-Zoo-mirror', 'gui-agent', 'leosltl/Android-in-the-Zoo-mirror', ["*"], [], '', 2.65),
    ('Screen2AX-Tree', 'gui-agent', 'macpaw-research/Screen2AX-Tree', ["*"], [], '', 0.62),
    ('MobileViews', 'gui-agent', 'mllmTeam/MobileViews', ["*"], [], '', 475.47),
    # 제외 (12/10): 조사 Table 2 — 관찰이 스크린샷뿐 (텍스트 관찰 없음). 받아 둔 폴더도 지웠다
    # ('GUI-Odyssey', 'gui-agent', 'OpenGVLab/GUI-Odyssey', ["*"], [], '', 0.09),
    ('Android-World-Eval', 'gui-agent', 'SeerRay-Lab/Android-World-Eval', ["*"], [], '', 2.71),
    ('Simia-OfficeBench-SFT-30k', 'gui-agent', 'Simia-Agent/Simia-OfficeBench-SFT-30k', ["*"], [], '', 0.05),
    ('androidworld-cleaned-v2', 'gui-agent', 'tmpstorage/androidworld-cleaned-v2', ["*"], [], '', 9.08),
    ('MobileWorld', 'gui-agent', 'Tongyi-MAI/MobileWorld', ["*"], [], '', 0.0),
    ('omniact', 'gui-agent', 'Writer/omniact', ["*"], [], '', 0.41),
    ('osworld_v2_tasks', 'gui-agent', 'xlangai/osworld_v2_tasks', ["*"], [], 'gated: 접근 신청 필요', 0.0),
    ('windows_osworld', 'gui-agent', 'xlangai/windows_osworld', ["*"], [], '', 152.34),
    ('Mobile-GUI-Worldmodel-SFT', 'gui-agent', 'xwk123/Mobile-GUI-Worldmodel-SFT', ["*"], [], '', 155.93),
    ('Mobile3M', 'gui-agent', 'xwk123/Mobile3M', ["*"], [], '', 337.97),
    ('MobileBench-v2', 'gui-agent', 'xwk123/MobileBench-v2', ["*"], [], '', 4.39),
    ('AITZ', 'gui-agent', 'xwm/AITZ', ["*"], [], '', 0.86),
    ('macosworld_intel', 'gui-agent', 'yangpei-comp/macosworld_intel', ["*"], [], '', 315.11),
    ('AMEX', 'gui-agent', 'Yuxiang007/AMEX', ["*"], [], '', 93.6),
    # ---- gui-image-traj (12/28 하영님 요청: 이미지 있는 trajectory, docs/gui-image-datasets-survey.md 1절)
    # 이미지를 기본으로 받는다 (MEDIA_CATEGORIES). 예상 GB 는 이미지 포함 (12/24 HF treesize, ignore 반영).
    ('GUI-Odyssey', 'gui-image-traj', 'OpenGVLab/GUI-Odyssey', ["*"], ['zips/screenshots_*'], '12/10 에 "스크린샷뿐" 으로 뺐던 것. zips/ 는 screenshots/ 와 같은 것이라 뺌. hflqf88888/GUIOdyssey 와 같은 데이터', 86.5),
    ('OS-Genesis-mobile-data', 'gui-image-traj', 'OS-Copilot/OS-Genesis-mobile-data', ["*"], [], 'MIT. web 부분은 이미 있음', 2.7),
    ('GUIAct', 'gui-image-traj', 'yiye2023/GUIAct', ["*"], [], 'apache-2.0. web + Android', 16.5),
    ('PC-Agent-E', 'gui-image-traj', 'henryhe0123/PC-Agent-E', ["*"], [], 'MIT. Windows 사람 trajectory 312개', 1.6),
    ('UI-Genie-Agent-16k', 'gui-image-traj', 'HanXiao1999/UI-Genie-Agent-16k', ["*"], [], 'MIT', 6.9),
    ('Uni-GUI-OpenMobile', 'gui-image-traj', 'UI-MOPD/Uni-GUI-OpenMobile', ["*"], [], 'apache-2.0', 9.4),
    ('Uni-GUI-Mobile', 'gui-image-traj', 'UI-MOPD/Uni-GUI-Mobile', ["*"], [], 'apache-2.0. AndroidControl 로 만든 것인지 확인', 6.9),
    ('CMGUI', 'gui-image-traj', 'alibabagroup/CMGUI', ["*"], ['*test*'], 'cc-by-4.0. test (bench) 는 뺌. 스크린샷은 분할 zip', 170.7),
    ('LearnGUI', 'gui-image-traj', 'lgy0404/LearnGUI', ["*"], ['online/*'], 'apache-2.0. online (bench) 은 뺌. 스크린샷은 분할 zip', 24.8),
    ('ScaleCUA-Data', 'gui-image-traj', 'OpenGVLab/ScaleCUA-Data', ["*"], [], 'license 태그 없음, 카드 확인', 1068.6),
    ('ProCUA-SFT', 'gui-image-traj', 'nvidia/ProCUA-SFT', ["*"], [], 'cc-by-4.0. tar 묶음', 916.1),
    ('MolmoWeb-HumanTrajs', 'gui-image-traj', 'allenai/MolmoWeb-HumanTrajs', ["*"], [], 'license 태그 없음', 183.1),
    ('MolmoWeb-SyntheticTrajs', 'gui-image-traj', 'allenai/MolmoWeb-SyntheticTrajs', ["*"], [], 'license 태그 없음', 283.8),
    ('MolmoWebMix2', 'gui-image-traj', 'allenai/MolmoWebMix2', ["*"], [], 'odc-by. 위 MolmoWeb 둘을 담고 있을 수 있음, 확인', 197.2),
    ('GUI-Net-1M', 'gui-image-traj', 'Bofeee5675/GUI-Net-1M', ["*"], [], 'apache-2.0. TongUI', 569.8),
    ('aguvis-stage2', 'gui-image-traj', 'xlangai/aguvis-stage2', ["*"], [], 'apache-2.0. re-pack (AitW · AndroidControl · Mind2Web · AMEX · AitZ · GUIAct · GUI-Odyssey)', 167.8),
    ('Multimodal-Mind2Web', 'gui-image-traj', 'osunlp/Multimodal-Mind2Web', ["*"], ['data/test_*'], 'openrail. osunlp/Mind2Web 과 같은 과제 + 스크린샷. test 뺌', 7.58),
    ('Hcompany-trajectories', 'gui-image-traj', 'Hcompany/trajectories', ["*"], [], 'apache-2.0. 1K 미만', 2.7),
    ('MobileAgent-SFT-FullMix', 'gui-image-traj', 'experimentalmachines/MobileAgent-SFT-FullMix', ["*"], [], 'license other. 공개 데이터 re-pack 인지 확인', 19.1),
    # 영상 데이터 (하영님 결정 대기, survey 5절)
    # ('VideoCUA', 'gui-image-traj', 'ServiceNow/VideoCUA', ["*"], [], 'MIT. 영상', 26.1),
    # ('computer-use-large', 'gui-image-traj', 'markov-ai/computer-use-large', ["*"], [], 'cc-by-4.0. 영상', 855.7),
    # ---- gui-image-ground (12/28 하영님 요청: 이미지 있는 grounding, survey 2절)
    ('OS-Atlas-data', 'gui-image-ground', 'OS-Copilot/OS-Atlas-data', ["*"], [], 'apache-2.0', 816.1),
    ('aguvis-stage1', 'gui-image-ground', 'xlangai/aguvis-stage1', ["*"], [], 'apache-2.0. re-pack', 180.3),
    ('Jedi', 'gui-image-ground', 'xlangai/Jedi', ["*"], [], 'apache-2.0. desktop', 99.2),
    ('Aria-UI_Data', 'gui-image-ground', 'Aria-UI/Aria-UI_Data', ["*"], [], 'apache-2.0', 174.3),
    ('GroundCUA', 'gui-image-ground', 'ServiceNow/GroundCUA', ["*"], [], 'MIT. desktop', 22.5),
    ('DeskForge-1M', 'gui-image-ground', 'docling-project/DeskForge-1M', ["*"], [], 'MIT. desktop', 1143.1),
    ('AutoGUI-v1-702k', 'gui-image-ground', 'AutoGUI/AutoGUI-v1-702k', ["*"], [], 'cc-by-4.0', 136.8),
    ('MultiUI', 'gui-image-ground', 'neulab/MultiUI', ["*"], [], 'odc-by. gated auto', 954.7),
    ('MolmoWeb-SyntheticGround', 'gui-image-ground', 'allenai/MolmoWeb-SyntheticGround', ["*"], [], 'odc-by', 87.8),
    ('MolmoWebMix2-Grounding', 'gui-image-ground', 'allenai/MolmoWebMix2-Grounding', ["*"], [], 'odc-by', 20.2),
    ('DragOn', 'gui-image-ground', 'Hcompany/DragOn', ["*"], [], 'apache-2.0. drag', 61.5),
    ('GUI-Drag-dataset', 'gui-image-ground', 'osunlp/GUI-Drag-dataset', ["*"], [], 'apache-2.0. drag', 26.8),
    ('breakpoint-grounding-5m', 'gui-image-ground', 'BreakpointAI/breakpoint-grounding-5m', ["*"], [], 'cc-by-4.0', 8.6),
    ('GUIEnv', 'gui-image-ground', 'yiye2023/GUIEnv', ["*"], [], 'apache-2.0', 22.6),
    ('GUIChat', 'gui-image-ground', 'yiye2023/GUIChat', ["*"], [], 'apache-2.0. 화면 QA 대화', 7.6),
    ('GUI-Actor-Data', 'gui-image-ground', 'cckevinn/GUI-Actor-Data', ["*"], [], 'license 태그 없음. re-pack', 437.6),
    ('GTA1-grounding', 'gui-image-ground', 'Salesforce/grounding_dataset', ["*"], [], 'license 태그 없음', 34.7),
    ('agent-grounding-data', 'gui-image-ground', 'mlfoundations-cua-dev/agent-grounding-data', ["*"], [], 'license 태그 없음. re-pack', 460.4),
    ('ShowUI-desktop', 'gui-image-ground', 'showlab/ShowUI-desktop', ["*"], [], 'license 태그 없음', 0.5),
    ('ShowUI-web', 'gui-image-ground', 'showlab/ShowUI-web', ["*"], [], 'license 태그 없음', 43.8),
    ('wave-ui', 'gui-image-ground', 'agentsea/wave-ui', ["*"], [], 'license 태그 없음', 3.4),
    ('wave-ui-25k', 'gui-image-ground', 'agentsea/wave-ui-25k', ["*"], [], 'license 태그 없음', 10.6),
    ('GUIMid', 'gui-image-ground', 'hkust-nlp/GUIMid', ["*"], [], 'MIT. GUI mid-training 묶음', 44.4),
    ('AndroidCode', 'gui-image-ground', 'GD-ML/AndroidCode', ["*"], [], 'MIT. world model 용 화면-action 쌍', 0.6),
    # ---- Search·Tool-use (12/10: 지금은 받지 않음)
    # ('Toucan-1.5M', 'Search·Tool-use', 'Agent-Ark/Toucan-1.5M', ["*"], [], '', 21.81),
    # ('Dolci-Instruct-SFT-Tool-Use', 'Search·Tool-use', 'allenai/Dolci-Instruct-SFT-Tool-Use', ["*"], [], '', 0.79),
    # ('dr-tulu2-web', 'Search·Tool-use', 'allenai/dr-tulu2-web', ["*"], [], '', 2.58),
    # ('function-calling-v0.2-with-r1-cot', 'Search·Tool-use', 'AymanTarig/function-calling-v0.2-with-r1-cot', ["*"], [], '', 0.14),
    # ('Agent-Reflex-SFT-54K', 'Search·Tool-use', 'dongguanting/Agent-Reflex-SFT-54K', ["*"], [], '', 2.76),
    # ('Tool-Star-SFT-54K', 'Search·Tool-use', 'dongguanting/Tool-Star-SFT-54K', ["*"], [], '', 0.35),
    # ('glaive-function-calling-v2', 'Search·Tool-use', 'glaiveai/glaive-function-calling-v2', ["*"], [], '', 0.27),
    # ('ASearcher-train-data', 'Search·Tool-use', 'inclusionAI/ASearcher-train-data', ["*"], [], '', 0.03),
    # ('Agent-FLAN', 'Search·Tool-use', 'internlm/Agent-FLAN', ["*"], [], '', 0.22),
    # ('ReTool-SFT', 'Search·Tool-use', 'JoeYing/ReTool-SFT', ["*"], [], '', 0.01),
    # ('hermes-function-calling-thinking-V1', 'Search·Tool-use', 'Jofthomas/hermes-function-calling-thinking-V1', ["*"], [], '', 0.0),
    # ('hermes-agent-reasoning-traces', 'Search·Tool-use', 'lambda/hermes-agent-reasoning-traces', ["*"], [], '', 1.62),
    # ('InfoSeek', 'Search·Tool-use', 'Lk123/InfoSeek', ["*"], [], '', 0.42),
    # ('ToolMind', 'Search·Tool-use', 'Nanbeige/ToolMind', ["*"], [], '', 3.96),
    # ('agent-sft', 'Search·Tool-use', 'nex-agi/agent-sft', ["*"], [], '', 10.08),
    # ('hermes-function-calling-v1', 'Search·Tool-use', 'NousResearch/hermes-function-calling-v1', ["*"], [], '', 0.07),
    # ('Nemotron-Agentic-v1', 'Search·Tool-use', 'nvidia/Nemotron-Agentic-v1', ["*"], [], '', 5.79),
    # ('Nemotron-SFT-Agentic-v2', 'Search·Tool-use', 'nvidia/Nemotron-SFT-Agentic-v2', ["*"], [], '', 21.86),
    # ('Nemotron-SFT-Agentic-v4', 'Search·Tool-use', 'nvidia/Nemotron-SFT-Agentic-v4', ["*"], [], '', 18.88),
    # ('DeepForge', 'Search·Tool-use', 'OffSeeker/DeepForge', ["*"], [], '', 4.51),
    # ('UltraData-SFT-Agent-2609', 'Search·Tool-use', 'openbmb/UltraData-SFT-Agent-2609', ["*"], [], '', 54.22),
    # ('AFM-MHQA-Agent-SFT-Dataset', 'Search·Tool-use', 'PersonalAILab/AFM-MHQA-Agent-SFT-Dataset', ["*"], [], '', 0.1),
    # ('AFM-WebAgent-SFT-Dataset', 'Search·Tool-use', 'PersonalAILab/AFM-WebAgent-SFT-Dataset', ["*"], [], '', 0.22),
    # ('TaskCraft', 'Search·Tool-use', 'PersonalAILab/TaskCraft', ["*"], [], '', 0.54),
    # ('search-data', 'Search·Tool-use', 'PrimeIntellect/search-data', ["*"], [], '', 0.01),
    # ('dr-tulu-sft-data', 'Search·Tool-use', 'rl-research/dr-tulu-sft-data', ["*"], [], '', 0.53),
    # ('APIGen-MT-5k', 'Search·Tool-use', 'Salesforce/APIGen-MT-5k', ["*"], [], '', 0.13),
    # ('xlam-function-calling-60k', 'Search·Tool-use', 'Salesforce/xlam-function-calling-60k', ["*"], [], 'gated: 접근 신청 필요', 0.1),
    # ('S1-DeepResearch-15k', 'Search·Tool-use', 'ScienceOne-AI/S1-DeepResearch-15k', ["*"], [], '', 1.41),
    # ('ToolACE', 'Search·Tool-use', 'Team-ACE/ToolACE', ["*"], [], '', 0.04),
    # ('toolbench-v1', 'Search·Tool-use', 'tuandunghcmut/toolbench-v1', ["*"], [], '', 0.54),
    # ('MCP-Flow', 'Search·Tool-use', 'wwh0411/MCP-Flow', ["*"], [], '', 1.64),
    # ('DeepDive', 'Search·Tool-use', 'zai-org/DeepDive', ["*"], [], '', 0.04),
    # ('Qwen4-Max-Agentic-Trajectories', 'Search·Tool-use', 'zake7749/Qwen4-Max-Agentic-Trajectories', ["*"], [], '', 0.02),
    # ---- Code (12/10: 지금은 받지 않음)
    # ('DeepCoder-Preview-Dataset', 'Code', 'agentica-org/DeepCoder-Preview-Dataset', ["*"], [], '', 7.81),
    # ('dolma3_dolmino_mix-100B-1125', 'Code', 'allenai/dolma3_dolmino_mix-100B-1125', ["*"], [], '', 212.56),
    # ('dolma3_dolmino_pool', 'Code', 'allenai/dolma3_dolmino_pool', ["*"], [], '', 4136.62),
    # ('starcoder2data-extras', 'Code', 'bigcode/starcoder2data-extras', ["*"], [], '', 150.88),
    # ('the-stack-v2', 'Code', 'bigcode/the-stack-v2', ["*"], [], 'gated: 접근 신청 필요', 426.98),
    # ('SWE-Dev', 'Code', 'Dorothydu/SWE-Dev', ["*"], [], '', 1.69),
    # ('code-execution-trace-training-pool', 'Code', 'Emulated-Inc/code-execution-trace-training-pool', ["*"], [], '', 2.62),
    # ('CodeIO-PyEdu-Reasoning', 'Code', 'hkust-nlp/CodeIO-PyEdu-Reasoning', ["*"], [], '', 11.23),
    # ('WebSight', 'Code', 'HuggingFaceM4/WebSight', ["*"], [], '', 317.18),
    # ('stack-edu', 'Code', 'HuggingFaceTB/stack-edu', ["*"], [], '', 17.47),
    # ('Ling-Coder-SFT', 'Code', 'inclusionAI/Ling-Coder-SFT', ["*"], [], '', 6.26),
    # ('Ling-Coder-SyntheticQA', 'Code', 'inclusionAI/Ling-Coder-SyntheticQA', ["*"], [], '', 24.07),
    # ('jupyter-agent-dataset', 'Code', 'jupyter-agent/jupyter-agent-dataset', ["*"], [], '', 71.78),
    # ('KodCode-V1-SFT-R1', 'Code', 'KodCode/KodCode-V1-SFT-R1', ["*"], [], '', 4.62),
    # ('SWE-smith-mini_swe_agent_plus-trajectories-66k', 'Code', 'Kwai-Klear/SWE-smith-mini_swe_agent_plus-trajectories-66k', ["*"], [], '', 1.58),
    # ('swe-rebench-v2-CodeWorldModeling', 'Code', 'marin-community/swe-rebench-v2-CodeWorldModeling', ["*"], [], '', 20.78),
    # ('rStar-Coder', 'Code', 'microsoft/rStar-Coder', ["*"], [], '', 472.76),
    # ('SWE-bench-extra', 'Code', 'nebius/SWE-bench-extra', ["*"], [], '', 0.02),
    # ('SWE-rebench-leaderboard-trajectories', 'Code', 'nebius/SWE-rebench-leaderboard-trajectories', ["*"], [], '', 0.67),
    # ('SWE-rebench-openhands-trajectories', 'Code', 'nebius/SWE-rebench-openhands-trajectories', ["*"], [], '', 2.08),
    # ('SWE-rebench-V2', 'Code', 'nebius/SWE-rebench-V2', ["*"], [], '', 0.43),
    # ('AceReason-1.1-SFT', 'Code', 'nvidia/AceReason-1.1-SFT', ["*"], [], '', 93.27),
    # ('Nemotron-CC-Code-v1', 'Code', 'nvidia/Nemotron-CC-Code-v1', ["*"], [], 'gated: 접근 신청 필요', 563.19),
    # ('Nemotron-Competitive-Programming-v1', 'Code', 'nvidia/Nemotron-Competitive-Programming-v1', ["*"], [], '', 189.77),
    # ('Nemotron-Pretraining-Code-v1', 'Code', 'nvidia/Nemotron-Pretraining-Code-v1', ["*"], [], 'gated: 접근 신청 필요', 246.19),
    # ('Nemotron-Pretraining-Code-v2', 'Code', 'nvidia/Nemotron-Pretraining-Code-v2', ["*"], [], 'gated: 접근 신청 필요', 907.12),
    # ('Nemotron-Pretraining-Code-v3', 'Code', 'nvidia/Nemotron-Pretraining-Code-v3', ["*"], [], '', 8.22),
    # ('Nemotron-Pretraining-SFT-v1', 'Code', 'nvidia/Nemotron-Pretraining-SFT-v1', ["*"], [], 'gated: 접근 신청 필요', 315.6),
    # ('Nemotron-Pretraining-Specialized-v1.1', 'Code', 'nvidia/Nemotron-Pretraining-Specialized-v1.1', ["*"], [], '', 34.88),
    # ('Nemotron-SFT-Competitive-Programming-v2', 'Code', 'nvidia/Nemotron-SFT-Competitive-Programming-v2', ["*"], [], '', 97.31),
    # ('Nemotron-SFT-SWE-v3', 'Code', 'nvidia/Nemotron-SFT-SWE-v3', ["*"], [], '', 11.68),
    # ('Nemotron-SWE-v1', 'Code', 'nvidia/Nemotron-SWE-v1', ["*"], [], '', 11.14),
    # ('Nemotron-Terminal-Corpus', 'Code', 'nvidia/Nemotron-Terminal-Corpus', ["*"], [], '', 8.2),
    # ('OpenCodeInstruct', 'Code', 'nvidia/OpenCodeInstruct', ["*"], [], '', 6.86),
    # ('OpenCodeReasoning', 'Code', 'nvidia/OpenCodeReasoning', ["*"], [], '', 9.73),
    # ('OpenCodeReasoning-2', 'Code', 'nvidia/OpenCodeReasoning-2', ["*"], [], '', 49.41),
    # ('SWE-Hero-openhands-trajectories', 'Code', 'nvidia/SWE-Hero-openhands-trajectories', ["*"], [], '', 2.4),
    # ('SWE-Zero-openhands-trajectories', 'Code', 'nvidia/SWE-Zero-openhands-trajectories', ["*"], [], '', 12.21),
    # ('codeforces-cots', 'Code', 'open-r1/codeforces-cots', ["*"], [], '', 9.69),
    # ('Mixture-of-Thoughts', 'Code', 'open-r1/Mixture-of-Thoughts', ["*"], [], '', 6.07),
    # ('AgentTrove', 'Code', 'open-thoughts/AgentTrove', ["*"], [], '', 19.55),
    # ('OpenThoughts3-1.2M', 'Code', 'open-thoughts/OpenThoughts3-1.2M', ["*"], [], '', 28.19),
    # ('opc-annealing-corpus', 'Code', 'OpenCoder-LLM/opc-annealing-corpus', ["*"], [], '', 26.81),
    # ('opc-fineweb-code-corpus', 'Code', 'OpenCoder-LLM/opc-fineweb-code-corpus', ["*"], [], '', 147.95),
    # ('R2E-Gym-V1', 'Code', 'R2E-Gym/R2E-Gym-V1', ["*"], [], '', 1.66),
    # ('R2EGym-SFT-Trajectories', 'Code', 'R2E-Gym/R2EGym-SFT-Trajectories', ["*"], [], '', 0.06),
    # ('PyX', 'Code', 'semcoder/PyX', ["*"], [], '', 0.22),
    # ('PyX-R', 'Code', 'semcoder/PyX-R', ["*"], [], '', 0.09),
    # ('SWE-smith-trajectories', 'Code', 'SWE-bench/SWE-smith-trajectories', ["*"], [], '', 4.22),
    # ('DeepSWE-Agent-Kimi-K2-Trajectories-2.8K', 'Code', 'SWE-Factory/DeepSWE-Agent-Kimi-K2-Trajectories-2.8K', ["*"], [], '', 0.24),
    # ('OpenHands-Sampled-Trajectories', 'Code', 'SWE-Gym/OpenHands-Sampled-Trajectories', ["*"], [], '', 0.3),
    # ('OpenHands-SFT-Trajectories', 'Code', 'SWE-Gym/OpenHands-SFT-Trajectories', ["*"], [], '', 0.01),
    # ('SWE-Gym', 'Code', 'SWE-Gym/SWE-Gym', ["*"], [], '', 0.04),
    # ('swallow-code-v2', 'Code', 'tokyotech-llm/swallow-code-v2', ["*"], [], '', 5186.42),
    # ('webarena-infinity-trajectories', 'Code', 'webarena-x/webarena-infinity-trajectories', ["*"], [], '', 0.11),
    # ('webcode2m', 'Code', 'xcodemind/webcode2m', ["*"], [], '', 1099.88),
    # ('webcode2m_purified', 'Code', 'xcodemind/webcode2m_purified', ["*"], [], '', 931.78),
    # ---- Math·Reasoning (12/10: 지금은 받지 않음)
    # ('AM-Qwen3-Distilled', 'Math·Reasoning', 'a-m-team/AM-Qwen3-Distilled', ["*"], [], '', 49.69),
    # ('AM-Thinking-v1-Distilled', 'Math·Reasoning', 'a-m-team/AM-Thinking-v1-Distilled', ["*"], [], '', 47.83),
    # ('Superior-Reasoning-SFT-gpt-oss-120b', 'Math·Reasoning', 'Alibaba-Apsara/Superior-Reasoning-SFT-gpt-oss-120b', ["*"], [], '', 24.77),
    # ('Dolci-Think-SFT-32B', 'Math·Reasoning', 'allenai/Dolci-Think-SFT-32B', ["*"], [], '', 35.99),
    # ('Dolci-Think-SFT-7B', 'Math·Reasoning', 'allenai/Dolci-Think-SFT-7B', ["*"], [], '', 36.14),
    # ('Dolci-Think-SFT-Clean-v2', 'Math·Reasoning', 'allenai/Dolci-Think-SFT-Clean-v2', ["*"], [], '', 22.0),
    # ('dolma3_dolmino_mix-100B-1025', 'Math·Reasoning', 'allenai/dolma3_dolmino_mix-100B-1025', ["*"], [], '', 179.57),
    # ('dolmino-mix-1124', 'Math·Reasoning', 'allenai/dolmino-mix-1124', ["*"], [], '', 1652.0),
    # ('proof-pile-2', 'Math·Reasoning', 'EleutherAI/proof-pile-2', ["*"], [], '', 51.08),
    # ('finemath', 'Math·Reasoning', 'HuggingFaceTB/finemath', ["*"], [], '', 149.45),
    # ('Math-Reasoning', 'Math·Reasoning', 'IFM/Math-Reasoning', ["*"], [], '', 4462.53),
    # ('MegaMath', 'Math·Reasoning', 'IFM/MegaMath', ["*"], [], '', 1118.16),
    # ('Pretrain-Behaviors', 'Math·Reasoning', 'IFM/Pretrain-Behaviors', ["*"], [], '', 8369.92),
    # ('TxT360-3efforts', 'Math·Reasoning', 'IFM/TxT360-3efforts', ["*"], [], '', 27.5),
    # ('TxT360-Midas', 'Math·Reasoning', 'IFM/TxT360-Midas', ["*"], [], '', 8818.93),
    # ('Ring-lite-sft-data', 'Math·Reasoning', 'inclusionAI/Ring-lite-sft-data', ["*"], [], '', 183.16),
    # ('AutoMathText', 'Math·Reasoning', 'math-ai/AutoMathText', ["*"], [], '', 159.99),
    # ('AutoMathText-2.5', 'Math·Reasoning', 'math-ai/AutoMathText-2.5', ["*"], [], '', 7098.4),
    # ('SynLogic', 'Math·Reasoning', 'MiniMaxAI/SynLogic', ["*"], [], '', 0.07),
    # ('Llama-Nemotron-Post-Training-Dataset', 'Math·Reasoning', 'nvidia/Llama-Nemotron-Post-Training-Dataset', ["*"], [], '', 130.29),
    # ('Nemotron-Cascade-SFT-Stage-1', 'Math·Reasoning', 'nvidia/Nemotron-Cascade-SFT-Stage-1', ["*"], [], '', 111.43),
    # ('Nemotron-Cascade-SFT-Stage-2', 'Math·Reasoning', 'nvidia/Nemotron-Cascade-SFT-Stage-2', ["*"], [], '', 184.76),
    # ('Nemotron-CC-Math-v1', 'Math·Reasoning', 'nvidia/Nemotron-CC-Math-v1', ["*"], [], 'gated: 접근 신청 필요', 259.94),
    # ('Nemotron-Math-Proofs-v1', 'Math·Reasoning', 'nvidia/Nemotron-Math-Proofs-v1', ["*"], [], '', 29.53),
    # ('Nemotron-Math-Proofs-v2', 'Math·Reasoning', 'nvidia/Nemotron-Math-Proofs-v2', ["*"], [], '', 17.13),
    # ('Nemotron-Math-Proofs-v3-SFT', 'Math·Reasoning', 'nvidia/Nemotron-Math-Proofs-v3-SFT', ["*"], [], '', 130.94),
    # ('Nemotron-Math-v2', 'Math·Reasoning', 'nvidia/Nemotron-Math-v2', ["*"], [], '', 204.57),
    # ('Nemotron-MIND', 'Math·Reasoning', 'nvidia/Nemotron-MIND', ["*"], [], '', 263.69),
    # ('Nemotron-Post-Training-Dataset-v1', 'Math·Reasoning', 'nvidia/Nemotron-Post-Training-Dataset-v1', ["*"], [], '', 203.39),
    # ('Nemotron-Pretraining-Specialized-v1', 'Math·Reasoning', 'nvidia/Nemotron-Pretraining-Specialized-v1', ["*"], [], '', 350.92),
    # ('Nemotron-RL-ReasoningGym-v1', 'Math·Reasoning', 'nvidia/Nemotron-RL-ReasoningGym-v1', ["*"], [], '', 0.03),
    # ('Nemotron-Science-v1', 'Math·Reasoning', 'nvidia/Nemotron-Science-v1', ["*"], [], '', 2.6),
    # ('Nemotron-SFT-Math-v3', 'Math·Reasoning', 'nvidia/Nemotron-SFT-Math-v3', ["*"], [], '', 154.14),
    # ('Nemotron-SFT-Math-v4', 'Math·Reasoning', 'nvidia/Nemotron-SFT-Math-v4', ["*"], [], '', 5.54),
    # ('Nemotron-SFT-Science-v2', 'Math·Reasoning', 'nvidia/Nemotron-SFT-Science-v2', ["*"], [], '', 52.69),
    # ('OpenMathInstruct-2', 'Math·Reasoning', 'nvidia/OpenMathInstruct-2', ["*"], [], '', 12.63),
    # ('OpenMathReasoning', 'Math·Reasoning', 'nvidia/OpenMathReasoning', ["*"], [], '', 49.53),
    # ('OpenScienceReasoning-2', 'Math·Reasoning', 'nvidia/OpenScienceReasoning-2', ["*"], [], '', 15.71),
    # ('MegaMath-Web-Pro-Max', 'Math·Reasoning', 'OctoThinker/MegaMath-Web-Pro-Max', ["*"], [], '', 340.79),
    # ('OpenR1-Math-220k', 'Math·Reasoning', 'open-r1/OpenR1-Math-220k', ["*"], [], '', 12.65),
    # ('OpenThoughts-114k', 'Math·Reasoning', 'open-thoughts/OpenThoughts-114k', ["*"], [], '', 3.55),
    # ('OpenThoughts2-1M', 'Math·Reasoning', 'open-thoughts/OpenThoughts2-1M', ["*"], [], '', 8.3),
    # ('open-web-math', 'Math·Reasoning', 'open-web-math/open-web-math', ["*"], [], '', 27.43),
    # ('UltraData-Math', 'Math·Reasoning', 'openbmb/UltraData-Math', ["*"], [], '', 552.41),
    # ('NuminaMath-1.5', 'Math·Reasoning', 'project-numina/NuminaMath-1.5', ["*"], [], '', 0.53),
    # ('NuminaMath-CoT', 'Math·Reasoning', 'project-numina/NuminaMath-CoT', ["*"], [], '', 1.23),
    # ('Light-R1-SFTData', 'Math·Reasoning', 'qihoo360/Light-R1-SFTData', ["*"], [], '', 1.53),
    # ('swallow-math-v2', 'Math·Reasoning', 'tokyotech-llm/swallow-math-v2', ["*"], [], '', 1034.42),
    # ('DeepMath-103K', 'Math·Reasoning', 'zwhe99/DeepMath-103K', ["*"], [], '', 2.14),
]


def match(path, allow, ignore):
    ok = any(fnmatch.fnmatch(path, p) for p in allow)
    return ok and not any(fnmatch.fnmatch(path, p) for p in ignore)


def plan_files(api, repo, allow, ignore, token):
    info = api.dataset_info(repo, files_metadata=True, token=token)
    files = [(s.rfilename, s.size or 0) for s in (info.siblings or [])]
    if len(files) >= 100_000:
        # siblings 는 100,000개에서 잘린다 (12/28 GUI-Odyssey 에서 확인). 그때는 tree 를 다 읽는다 (느림).
        from huggingface_hub.hf_api import RepoFile
        files = [(f.path, f.size or 0) for f in api.list_repo_tree(repo, recursive=True, repo_type="dataset", token=token)
                 if isinstance(f, RepoFile)]
    return [(f, n) for f, n in sorted(files) if match(f, allow, ignore)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default="./mid_training_datasets", help="저장 폴더 (아래에 카테고리별 폴더)")
    ap.add_argument("--run", action="store_true", help="실제로 받기 (없으면 계획만 출력)")
    ap.add_argument("--list", action="store_true", help="목록만 출력하고 끝")
    ap.add_argument("--max-gb", type=float, default=20, help="데이터셋 하나의 상한 GB (기본 20)")
    ap.add_argument("--big", choices=["skip", "head"], default="skip", help="상한을 넘는 것: 건너뜀 / 앞쪽 파일만")
    ap.add_argument("--head-gb", type=float, default=5, help="--big head 일 때 받을 GB (기본 5)")
    ap.add_argument("--category", action="append", help="카테고리 이름 일부: browser-use / gui-agent / gui-image-traj / gui-image-ground (여러 번 가능)")
    ap.add_argument("--only", action="append", help="이름·repo id 일부 (여러 번 가능)")
    ap.add_argument("--with-media", action="store_true", help="이미지·영상·음성도 받기")
    ap.add_argument("--include-gated", action="store_true", help="gated 로 표시된 것도 시도(기본: 시도함, 실패 시 기록)")
    ap.add_argument("--resume", action="store_true", help=".complete 가 없는 기존 폴더를 이어 받기 (기본: 폴더가 있으면 건너뜀)")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    token = os.environ.get("HF_TOKEN")
    api = HfApi()
    root = Path(a.root)
    sel, skipped = [], []
    for name, cat, repo, allow, ignore, note, est in DATASETS:
        if repo.lower() in ALREADY_DOWNLOADED:
            skipped.append((repo, "ALREADY_DOWNLOADED")); continue
        if a.category and not any(c.lower() in cat.lower() for c in a.category):
            continue
        if a.only and not any(o.lower() in (name + " " + repo).lower() for o in a.only):
            continue
        media = cat in MEDIA_CATEGORIES
        if media and not (a.category or a.only):
            continue  # 이미지 카테고리는 이름을 댔을 때만
        # 두 카테고리 어느 폴더에든 이미 있으면 건너뜀 (손으로 받았거나 폴더를 옮긴 경우)
        folder = repo.replace("/", "__")
        found = [c for c in ALL_CATEGORIES if (root / c / folder).exists()]
        if found and not a.resume and not (root / cat / folder / ".complete").exists():
            skipped.append((repo, f"폴더 있음: {found[0]}/{folder}")); continue
        sel.append((name, cat, repo, allow, ignore + ([] if (a.with_media or media) else IMAGE_IGNORE), note, est))

    if a.list:
        for name, cat, repo, _, _, note, est in sel:
            print(f"{cat:12s} {repo:60s} {est:9.2f} GB  {note}")
        print(f"\n{len(sel)}개, 예상 합계 {sum(s[6] for s in sel):.0f} GB (gui-image-* 는 이미지 포함, 나머지는 제외). 이미 받아서 뺀 것 {len(skipped)}개")
        return

    global OVERALL
    results, total_plan = [], 0.0
    t0 = time.time()
    if a.run:
        root.mkdir(parents=True, exist_ok=True)
        OVERALL = tqdm(total=0, unit="B", unit_scale=True, unit_divisor=1000, desc="전체", position=0,
                       bar_format="{desc}: {percentage:3.0f}%|{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}]")
        stop = threading.Event()
        threading.Thread(target=watch, args=(OVERALL, root, stop), daemon=True).start()
    say = tqdm.write  # 막대와 로그가 섞이지 않게 (print 를 다시 대입하면 --list 에서 UnboundLocalError)
    for repo, why in skipped:
        if a.only is None or any(o.lower() in repo.lower() for o in a.only):
            results.append((repo, "skip-have", 0))
    for i, (name, cat, repo, allow, ignore, note, est) in enumerate(sel, 1):
        dest = root / cat / repo.replace("/", "__")
        tag = f"[{i}/{len(sel)}] {repo}"
        if (dest / ".complete").exists():
            say(f"{tag}: 이미 완료, 건너뜀"); results.append((repo, "done-before", 0)); continue
        try:
            files = plan_files(api, repo, allow, ignore, token)
        except GatedRepoError:
            say(f"{tag}: gated — HF 에서 접근 신청 필요"); results.append((repo, "gated", 0)); continue
        except RepositoryNotFoundError:
            say(f"{tag}: 찾을 수 없음(삭제·이름 변경?)"); results.append((repo, "not-found", 0)); continue
        except Exception as e:
            say(f"{tag}: 목록 조회 실패 {e}"); results.append((repo, "list-error", 0)); continue
        gb = sum(n for _, n in files) / 1e9
        head = False
        if gb > a.max_gb:
            if a.big == "skip":
                say(f"{tag}: {gb:,.1f}GB > --max-gb {a.max_gb:g}, 건너뜀 ({note})"); results.append((repo, "too-big", gb)); continue
            head = True
        if head:
            pick, acc = [], 0
            for f, n in files:
                if acc + n > a.head_gb * 1e9 and pick and n > 1e6:
                    continue
                pick.append(f); acc += n
            gb_dl = acc / 1e9
        else:
            gb_dl = gb
        total_plan += gb_dl
        say(f"{tag} → {cat}/: {len(files)}개 파일, {gb_dl:,.2f}GB{' (앞쪽 일부만)' if head else ''}  {note}")
        if not a.run:
            results.append((repo, "plan", gb_dl)); continue
        if OVERALL is not None:
            OVERALL.total += int(gb_dl * 1e9); OVERALL.refresh()
        try:
            dest.mkdir(parents=True, exist_ok=True)
            if head:
                for f in pick:
                    hf_hub_download(repo, f, repo_type="dataset", local_dir=dest, token=token)
            else:
                snapshot_download(repo, repo_type="dataset", local_dir=dest, token=token,
                                  allow_patterns=allow, ignore_patterns=ignore, max_workers=a.workers)
            (dest / ".complete").write_text(json.dumps({"files": len(files), "gb": round(gb_dl, 3), "head": head}))
            results.append((repo, "ok", gb_dl))
        except GatedRepoError:
            say(f"   -> gated, 접근 신청 필요"); results.append((repo, "gated", 0))
        except Exception as e:
            say(f"   -> 실패: {e}"); results.append((repo, "error", 0))

    if OVERALL is not None:
        stop.set(); OVERALL.close()
    say("\n==== 요약 ====")
    for st in ["ok", "plan", "skip-have", "done-before", "too-big", "gated", "not-found", "list-error", "error"]:
        rs = [r for r in results if r[1] == st]
        if rs:
            say(f"{st:12s} {len(rs):4d}개  {sum(r[2] for r in rs):10,.1f} GB")
            if st in ("too-big", "gated", "not-found", "list-error", "error"):
                for r in rs: say(f"     {r[0]} {f'{r[2]:,.0f}GB' if st == 'too-big' else ''}")  # tqdm.write 는 문자열 하나만 받는다
    if not a.run:
        say(f"\n계획 합계 {total_plan:,.1f} GB. 실제로 받으려면 --run 을 붙이세요. ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()

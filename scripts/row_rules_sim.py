"""Stage 2 행 단위 규칙 시뮬레이터 (browser-use · GUI agent).

점수만 매긴다: 행을 지우거나 고쳐 쓰지 않는다. 고침은 규칙을 검증한 뒤 따로 한다.
각 규칙을 케이스로 나누고(예: B1-a 정상, B1-b 느슨한 파싱으로 고침, B1-d action 없음),
케이스마다 점수(0, -10, -20, 치명)를 매긴다. HF datasets-server 로 받은 앞 N행에 돌려
케이스별 개수를 낸다. 규칙과 점수 표는 docs/rule-case-scoring.md.

    python scripts/row_rules_sim.py --cache /tmp/rows --out /tmp/sim.json

네트워크: datasets-server.huggingface.co, raw.githubusercontent.com (WebArena 평가 과제).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

CRIT = "치명"
DATASETS = [
    "stanfordnlp/nnetnav-live",
    "weizhepei/WebArena-Lite-SFT",
    "matbee/web_policy_sft",
    "CognitiveKernel/WebEvolver",
    "johannhartmann/nnetnav-exploration-browseruse",
    "gui-wm/agentnet-partial-and-fail-v1",
    "gui-wm/agentnet-success-v1",
    "apurvaga/go-browse-wa",
    "ckg/AndroidControlParsed-20k",
    "vyokky/GUI-360",   # 12/23: Windows Office. G1–G13 (gui_rules.py)
]
# 우리가 평가에 쓰는 벤치마크. 여기에 없는 벤치와 겹치면 기록만 하고 감점하지 않는다 (B10).
# 2026-12-10: WebArena 로는 평가하지 않음. 나중에 쓰게 되면 "webarena" 를 넣으면 B10-b −20, B10-c 치명으로 돌아간다.
EVAL_BENCHMARKS: set[str] = set()
WEBARENA_TEST = "https://raw.githubusercontent.com/web-arena-x/webarena/main/config_files/test.raw.json"

# --------------------------------------------------------------------------- 데이터


def _get(url):
    return json.load(urllib.request.urlopen(url, timeout=120))


def load_rows(ds: str, cache: Path, n: int = 300) -> list[dict]:
    f = cache / (ds.replace("/", "__") + ".json")
    if f.exists():
        return json.loads(f.read_text())["rows"][:n]
    sp = _get("https://datasets-server.huggingface.co/splits?dataset=" + urllib.parse.quote(ds))["splits"]
    s = [x for x in sp if x["split"] == "train"] or sp
    cfg, split = s[0]["config"], s[0]["split"]
    rows = []
    for off in range(0, n, 100):
        q = urllib.parse.urlencode(dict(dataset=ds, config=cfg, split=split, offset=off, length=100))
        d = _get("https://datasets-server.huggingface.co/rows?" + q)
        rows += [r["row"] for r in d["rows"]]
        if len(d["rows"]) < 100:
            break
    cache.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"config": cfg, "split": split, "rows": rows}))
    return rows


# --------------------------------------------------------------------------- 공통 도구

AX_LINE = re.compile(r"\[([A-Za-z]{0,3}\d+)\]\s+([A-Za-z]+)\s*'([^']*)'?")   # 12/29: BrowserGym bid (a180 · b12) 도
INTERACTIVE = {"link", "button", "textbox", "searchbox", "combobox", "checkbox", "radio", "menuitem",
               "option", "tab", "switch", "slider", "spinbutton", "listbox", "menuitemcheckbox"}
TEXT_INPUT = {"textbox", "searchbox", "combobox", "textarea", "input"}
NON_INTERACTIVE = {"heading", "StaticText", "paragraph", "image", "img", "LineBreak", "generic", "main",
                   "region", "article", "contentinfo", "banner", "navigation", "list", "listitem"}
ERROR_PAT = re.compile(
    r"RootWebArea '(?:Just a moment|Access Denied|Attention Required|404|Page not found|Not Found|Forbidden|"
    r"Error|Too Many Requests)[^']*'|Verify you are human|DataDome CAPTCHA|unusual traffic|"
    r"Request blocked|Checking your browser", re.I)
PLACEHOLDER = re.compile(r"^\s*(\*\* Simplified html \*\*|<\|im_omitted\|>|\[omitted\]|\[image\])\s*$")
BASE64 = re.compile(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=]{40,}")
FOREIGN_TOKEN = re.compile(r"<\|(?:begin_of_text|start_header_id|end_header_id|eot_id|im_start|im_end|"
                           r"channel|message|end|start|return|call)\|>")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
FAKE_EMAIL = re.compile(r"@(?:example|email|company|test|domain|mail)\.(?:com|org|net)$|^(?:example|test|user|john\.doe|jane\.doe)@|personatest|scratch\.test", re.I)
PASSWORD = re.compile(r"(?i)\b(?:password|passwd|pwd)\b\s*(?:is|:|=)\s*[\"']?([^\s\"'<>,.]{4,})")
PW_STOP = {"hidden", "required", "incorrect", "invalid", "must", "should", "field", "reset", "forgot", "strength"}
ROLE_EMAIL = re.compile(r"^(?:info|support|help|contact|copyright|press|media|media\.help|sales|privacy|legal|noreply|no-reply|admin|webmaster|abuse|security|hello|team|jobs|careers|feedback|[\w-]+-core|[\w-]+-dev)@", re.I)
PASSWORD2 = re.compile(r"(?i)\b(\S{4,})\s+as the password")
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
SANDBOX = re.compile(r"(?:localhost|127\.0\.0\.1|ec2-[\d-]+\.[a-z0-9.-]*amazonaws\.com|metis\.lti\.cs\.cmu\.edu)"
                     r":(7770|7780|9999|8023|3000|8888|4399|9980|9001|8080|8083|8082)")
VERB = re.compile(r"^(?:find|search|look|get|show|open|go|navigate|click|book|buy|add|create|make|set|change|"
                  r"update|delete|remove|post|reply|compare|check|list|tell|what|which|who|when|where|how|is|"
                  r"are|can|could|please|i|i'm|i'd|my|help|browse|identify|locate|determine|give|calculate|"
                  r"read|download|upload|send|share|select|filter|sort|subscribe|follow|like|rate|review|"
                  r"edit|draft|write|play|watch|visit|explore|research|seek|establish|ask|among|in|on|from|"
                  r"for|use|enter|type|save|view|display|access|retrieve|obtain|discover|summarize|count|extract|modify|carry|"
                  r"dislike|upvote|downvote|thumbs|report|cancel|approve|assign|invite|fork|star|clone|mark|"
                  r"rename|move|print|export|import|generate|provide|present|fetch|start|plan|reserve|order|"
                  r"pay|apply|register|sign|log|join|leave|close|reopen|merge|comment|answer|translate|convert|"
                  r"estimate|measure|track|monitor|schedule|recommend|suggest|learn|study|investigate|analyze|"
                  r"choose|pick|purchase|return|exchange|request|contact|call|email|message|notify|proceed|inspect|"
                  r"execute|currently|perform|conduct|initiate|launch|complete|finalize|this|the|a|an)\b", re.I)


def luhn(num: str) -> bool:
    d = [int(c) for c in num if c.isdigit()]
    if not 13 <= len(d) <= 19 or len(set(d)) == 1:
        return False
    s = 0
    for i, x in enumerate(reversed(d)):
        if i % 2:
            x *= 2
            x -= 9 if x > 9 else 0
        s += x
    return s % 10 == 0


def ax_nodes(obs: str) -> dict[str, tuple[str, str]]:
    return {m.group(1): (m.group(2), m.group(3)) for m in AX_LINE.finditer(obs)}


def html_nodes(obs: str) -> dict[str, tuple[str, str]]:
    out = {}
    for m in re.finditer(r"<(\w+)\s[^>]*?\bid=\"(\d+)\"[^>]*>", obs):
        out[m.group(2)] = (m.group(1), "")
    return out


def tokens(s: str) -> int:
    return len(s) // 4  # 대략. 실제 측정은 우리 tokenizer 로 바꾼다


def shingles(s: str, n: int = 3) -> set:
    w = re.findall(r"[a-z0-9]+", s.lower())
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# --------------------------------------------------------------------------- 설정 기반 adapter (adapters.json)
import stage2_adapters as sa  # noqa: E402
import gui_rules as gr  # noqa: E402
import dataset_types as dty  # noqa: E402
import step_readers as sr  # noqa: E402

ADAPTERS: dict[str, dict] = {}


USE_CANDIDATES = False   # 12/28: 검증 전 후보 adapter (adapters.json status=candidate · step_readers.CANDIDATES) 는 adapter_validate 만 쓴다


def load_adapters(path: Path | None = None, candidates: bool = False) -> int:
    """adapters.json 을 읽어 등록한다. 기본 위치는 이 파일 옆. 등록한 개수를 돌려준다.
    candidates=True 면 검증 전 후보 (status=candidate) 도 등록한다 (adapter_validate.py 전용)."""
    global USE_CANDIDATES
    USE_CANDIDATES = candidates
    path = Path(path) if path else Path(__file__).with_name("adapters.json")
    ADAPTERS.clear()
    ADAPTER_SOURCE.clear()
    if path.exists():
        ADAPTERS.update(sa.load(path, candidates=candidates))
        for ds, c in ADAPTERS.items():
            if c.get("status") == "candidate":
                ADAPTER_SOURCE[ds] = "candidate"
    for ds, c in ADAPTERS.items():  # B9 사전은 관찰 앞부분으로 만든다
        if ds not in VOCAB_DATASETS:
            VOCAB_DATASETS.append(ds)
    return len(ADAPTERS)


def register_adapter(ds: str, cfg: dict, source: str = "config"):
    """실행 중에 adapter 항목을 하나 등록한다 (자동 추정 결과 등)."""
    ADAPTERS[ds] = cfg
    ADAPTER_SOURCE[ds] = source
    if ds not in VOCAB_DATASETS:
        VOCAB_DATASETS.append(ds)


ADAPTER_SOURCE: dict[str, str] = {}


def adapter_source(ds: str) -> str:
    if ds in DATASETS:
        return "builtin"
    if ds in ADAPTERS:
        return ADAPTER_SOURCE.get(ds, "config")
    if ds in sr.READERS and (ds not in sr.CANDIDATES or USE_CANDIDATES):
        return "builtin-candidate" if ds in sr.CANDIDATES else "builtin"
    return ""


NOT_JUDGED = {  # 규칙은 돌았지만 모든 행이 판단 대상이 아니어서 케이스가 하나도 안 나온 이유
    "B1": "action 형식을 읽은 행이 없음", "B2": "action 에서 노드 id 를 못 읽음 (click[12] · click('12') 형태 아님)",
    "B4": "연속 반복을 판단할 action 이 없음", "B6": "관찰을 읽은 행이 없음", "B7": "관찰을 읽은 행이 없음",
    "B8": "관찰(obs)이 모든 행에서 비어 있음", "B9": "instruction 이 모든 행에서 비어 있음"}
DATASET_ONLY = "데이터셋 전용 코드라 설정 · 자동 adapter 에는 안 붙음"


B_RULES = ("B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "B9", "B10", "B11", "B12", "B13")
G_RULES = gr.G_RULES   # 12/23: G1–G13 (예전 G1–G4 는 G2–G7 로 옮김)
G_NO_CODE = "G 규칙 코드는 GUI-360 (G1–G13) · AndroidControlParsed (G2–G7) 형식만 읽음"
DESKTOP_DATASETS = gr.DESKTOP_DATASETS
GUI_ONLY_G = "GUI-360 은 R 대신 G1–G13 으로 본다 (12/23)"
ANDROID_R = "Android 는 아직 R 규칙이 본다 (B1 · B4 · B6 · B8 · B9 · B13). G 로 옮기기 전"
GENERIC_REASON = "일반 텍스트 데이터셋 (Stage 1: trajectory 아님 후보) → N 규칙 (N1–N11, action 없는 데이터) 만 건다"


def rules_not_run(ds: str, planned=(), judged=(), domain: str | None = None, generic: bool = False) -> dict:
    """안 건 규칙, 또는 돌았지만 한 행도 판단 못 한 규칙과 이유. 모든 데이터셋에 쓴다 (12/17 하영님: 상세 페이지에 모든 규칙이 보이게).
    planned: 실제 돈 규칙, judged: 케이스가 한 번이라도 나온 규칙, domain: browser · gui (gui 면 G1–G4 도 적는다)."""
    G = G_RULES if domain == "gui" else ()
    if generic:
        return {r: (GENERIC_REASON if r[0] == "B" else G_NO_CODE) for r in B_RULES + G}
    out = {}
    if ds in DESKTOP_DATASETS:
        for r in B_RULES + G:
            if r[0] == "B":
                out[r] = GUI_ONLY_G
            elif r not in judged:
                out[r] = "이 데이터셋에서 판단할 행이 없음 (대상 · 좌표 · 다음 step 이 없는 action 등)"
        return out
    if ds in DATASETS:
        for r in B_RULES + G:
            if r in planned:
                if r not in judged and r in NOT_JUDGED:
                    out[r] = NOT_JUDGED[r]
                continue
            if r in ("B10", "B11", "B12"):
                out[r] = "보류 (12/10 하영님 결정)"
            elif r == "B2" and ds in GUI_DATASETS:
                out[r] = "좌표 action 이라 G1 이 대신 본다"
            elif r in ("B3", "B5"):
                out[r] = "이 데이터셋용 코드 없음 (결과 라벨 · 다음 관찰 연결)"
            elif r.startswith("G"):
                out[r] = ANDROID_R if ds in GUI_DATASETS else G_NO_CODE
            else:
                out[r] = "이 데이터셋에 거는 코드 없음 (row_rules_sim.PLAN)"
        return out
    if ds not in ADAPTERS:
        return {r: "adapter 가 없어 점수를 안 매김" for r in B_RULES + G}
    cfg, out = ADAPTERS[ds], {}
    for r in B_RULES + (G_RULES if domain == "gui" else ("G1",)):
        if r in planned:
            if r not in judged and r in NOT_JUDGED:
                out[r] = NOT_JUDGED[r]
        elif r == "B1" and not cfg.get("action"):
            out[r] = "action 설정 없음 (action 을 못 읽음)"
        elif r in ("B10", "B11", "B12"):
            out[r] = "보류 (12/10 하영님 결정)"
        elif r in ("B3", "B5", "B13", "G1"):
            out[r] = DATASET_ONLY
        elif r.startswith("G"):
            out[r] = G_NO_CODE
        else:
            out[r] = "adapter 의 rules 에서 뺌"
    return out


class Vocab:
    """관찰 텍스트에서 3번 이상 나온 단어를 '아는 단어'로 본다 (사전 대신)."""

    def __init__(self):
        self.c = collections.Counter()

    def feed(self, text: str):
        self.c.update(w.lower() for w in re.findall(r"[A-Za-z]{3,}", text))

    def unknown_ratio(self, text: str) -> float:
        w = re.findall(r"[A-Za-z]{3,}", text)
        if not w:
            return 0.0
        return sum(self.c[x.lower()] < 3 for x in w) / len(w)


# --------------------------------------------------------------------------- 공통 step 형식
# step = dict(ds, idx, id, instruction, obs, obs_kind('ax'|'html'), target(action 문자열),
#             history(이전 action 목록), raw_output, prev_obs(지난 turn 관찰 목록), extra)


def adapt(ds: str, rows: list[dict]) -> list[dict]:
    out = []
    cfg = ADAPTERS.get(ds) if ds not in DATASETS else None
    if cfg and cfg.get("reader"):   # 12/28 Phase 2: 범용 reader (step_readers.GENERIC) — 설정 한 줄로 같은 꼴의 데이터셋을 붙인다
        f = sr.GENERIC[cfg["reader"]]
        for i, r in enumerate(rows):
            base = dict(ds=ds, idx=i, id=str(i), instruction="", obs="", obs_kind=cfg.get("obs_kind", "text"), target="", history=[],
                        raw_output="", prev_obs=[], targets=[], extra=r, cfg=cfg, meta={})
            got = f(r, cfg)
            if isinstance(got, list):
                out += [{**base, "id": str(k), **g} for k, g in enumerate(got)]
            elif got:
                out.append({**base, **got})
            else:
                out.append(base)   # 못 읽음 → build_steps 가 "추출된 근거 없음" 보류로
        return out
    if ds in ADAPTERS and ds not in DATASETS:
        rows = sa.expand_rows(ADAPTERS[ds], rows)   # "expand" 설정이 있는 데이터셋만 turn × action 으로 펼침
    for i, r in enumerate(rows):
        if ds in ADAPTERS and ds not in DATASETS:
            c = ADAPTERS[ds]
            if c.get("skip_actions") and c.get("skip_path"):   # 12/30 하영님: 판정할 근거가 없는 저수준 event (Reduced-A11y mouse_move) 는 단위로 만들지 않음 (원본은 그대로)
                try:
                    kind = str(sa.get_path(r, c["skip_path"]) or "").lower()
                except (KeyError, IndexError, TypeError):
                    kind = ""
                if kind in {str(x).lower() for x in c["skip_actions"]}:
                    continue
            out.append(sa.adapt_row(ds, c, i, r))
            continue
        s = dict(ds=ds, idx=i, id=str(i), instruction="", obs="", obs_kind="ax", target="", history=[],
                 raw_output="", prev_obs=[], targets=[], extra=r)
        if ds == "stanfordnlp/nnetnav-live":
            u = r["messages"][1]["content"]
            s["id"] = r["id"]
            s["obs"] = u.split("OBSERVATION:", 1)[-1].split("\nURL:", 1)[0]
            m = re.search(r"OBJECTIVE:\s*(.*?)\nPREVIOUS ACTIONS:", u, re.S)
            s["instruction"] = m.group(1).strip() if m else ""
            s["history"] = re.findall(r"^\d+: (.*)$", u.split("PREVIOUS ACTIONS:", 1)[-1], re.M)
            s["raw_output"] = r["output"]
        elif ds in ("weizhepei/WebArena-Lite-SFT",):
            s["obs_kind"] = "html"
            s["obs"] = r["observation"]
            s["instruction"] = r["problem"].replace("Task Instruction:", "").strip()
            s["history"] = [h.get("action", "") for h in r["history"]]
            s["prev_obs"] = [h.get("observation", "") for h in r["history"]]
            s["raw_output"] = r["solution"]
        elif ds == "matbee/web_policy_sft":
            s["obs_kind"] = "html"
            u, a = r["conversations"][-2]["value"], r["conversations"][-1]["value"]
            m = re.search(r"Task Instruction:\s*(.*?)\n", u)
            s["instruction"] = m.group(1) if m else ""
            s["history"] = re.findall(r"^(do\(action=.*?\)|exit\(.*?\))\s*$", u, re.M)
            s["prev_obs"] = re.findall(r"<\|end_header_id\|>\n(\*\* Simplified html \*\*)", u)
            # 12/28 Phase 2: user 글 끝에 다음 차례 머리 (`<|start_header_id|>assistant<|end_header_id|>`) 가 붙어 있어
            # 예전 rsplit 은 빈 글을 관찰로 읽었다 (adapter-check-1228 obs 0%). 마지막 user 차례의 본문을 읽는다
            turns = re.findall(r"user<\|end_header_id\|>\s*(.*?)(?:<\|eot_id\|>|$)", u, re.S)
            turns = [t.strip() for t in turns if t.strip() and not PLACEHOLDER.match(t.strip())]
            s["obs"] = turns[-1] if turns else u.rsplit("<|end_header_id|>", 1)[-1]
            s["user_full"] = u
            s["raw_output"] = a
        elif ds == "CognitiveKernel/WebEvolver":
            M = r["messages"]
            us = [m["content"] for m in M if m["role"] == "user"]
            s["targets"] = [m["content"] for m in M if m["role"] == "assistant"]
            s["prev_obs"] = us[:-1]
            last = us[-1] if us else ""
            s["obs"] = last.split("OBSERVATION:", 1)[1].split("OBJECTIVE:", 1)[0] if "OBSERVATION:" in last else ""
            m = re.search(r"OBJECTIVE:\s*(.*)", last) or re.search(r"given a task:\s*(.*?)\s+Please interact", last, re.S)
            s["instruction"] = m.group(1).strip() if m else ""
            s["raw_output"] = s["targets"][-1] if s["targets"] else ""
            s["system"] = " ".join(m["content"] for m in M if m["role"] == "system")
        elif ds == "johannhartmann/nnetnav-exploration-browseruse":
            s["id"] = r["id"]
            s["obs"] = r["observation"]
            s["instruction"] = r["objective"]
            s["raw_output"] = r["executed"] or ""
        elif ds in sr.READERS and (ds not in sr.CANDIDATES or USE_CANDIDATES):
            # 12/28: Stage 3 와 같은 reader (go-browse · agentnet …). 못 읽으면 빈 step → 평가 보류.
            # reader 가 list 를 돌려주면 행 하나 = 여러 step (episode 를 한 행에 담은 데이터셋)
            got = sr.READERS[ds](r)
            if isinstance(got, list):
                for k, g in enumerate(got):
                    out.append({**s, "id": str(k), "cfg": {"reader": ds}, **g})   # cfg: B1 이 설정 기반처럼 (target 이 있으면 정상)
                continue
            if got:
                s.update(got)
        elif ds in DESKTOP_DATASETS:
            s.update(gr.adapt_gui360(r))
            s["extra"] = {}
        elif ds == "ckg/AndroidControlParsed-20k":   # 12/17: R 규칙도 걸려고 (그 전에는 G1–G4 만)
            M = {m["role"]: m["content"] for m in r["messages"]}
            s["id"] = str(r.get("episode_id"))
            s["instruction"] = (M.get("instruction") or "").replace("\xa0", " ").strip()
            s["obs"] = vh_text(M.get("screen_description") or "", M.get("active_application") or "")
            s["history"] = ["!FUNCTIONCALL" + x.strip() for x in (M.get("previous_actions") or "").splitlines() if x.strip()]
            s["raw_output"] = M.get("assistant") or ""
        out.append(s)
    return out


# --------------------------------------------------------------------------- 규칙
# 확신도 (2026-12-15, 하영님 결정). 규칙 함수는 그대로 두고 Stage 2 가 이 표로 행 등급을 정한다.
# - 확정: 구조 · 결정적 판정 (파싱 실패, 완전 중복, 트리 없음 등). 치명이면 자동 drop.
# - 휴리스틱: 의미를 대신 재는 판정 (깨진 문장, 오류 화면 문구, 왕복, 유사 묶음). 오탐이 있을 수 있다.
# - 의심: 휴리스틱인데 치명인 케이스 → 등급 "review". 12/23 하영님 결정으로 없앰: Stage 3 LLM 이 모든 데이터셋을 판정하므로
#   review 의 역할이 사라졌고, 사내 cross table 에서 review 행(B9-f)의 LLM drop 은 2.1% 뿐이라 B9-f 는 −20 감점으로 내렸다.
#   B1-d1 · B1-d3 은 이름표일 뿐 판정 근거는 "action 을 못 뽑음" 이라 확정으로 둔다.
REVIEW_CASES: dict[str, str] = {}   # 12/23 비움 (B9-f → −20). 다시 쓰려면 케이스를 넣으면 review 등급이 살아난다
HEURISTIC_CASES = {"B4-f", "B6-d", "B9-b", "B9-c", "B9-d", "B9-f", "B13-b", "B13-c", "B13-d"} | gr.HEURISTIC_CASES


def confidence(case: str) -> str:
    return "의심" if case in REVIEW_CASES else "휴리스틱" if case in HEURISTIC_CASES else "확정"


# 각 함수는 (케이스, 점수, 메모) 또는 None(N/A) 을 돌려준다. 점수: 0, -10, -20, CRIT

NL_VERBS = r"(?:click|type|scroll|go_back|go_forward|stop|hover|press|goto|new_tab|tab_focus|close_tab)"


def _tail(t: str, n: int = 80) -> str:
    """끝 n자를 단어 중간에서 자르지 않고 보여 준다 (메모용; 줄바꿈은 ↵)."""
    t = t.strip()
    if len(t) > n:
        t = t[-n:]
        m = re.search(r"\s", t[:25])
        if m:
            t = t[m.end():]
        t = "…" + t
    return t.replace("\n", " ↵ ")


def _r1b_why_ticks(o: str, m) -> str:
    """nnetnav-live: action 앞뒤 backtick 개수로 무엇이 모자란지 적는다."""
    pre = len(re.search(r"`*$", o[:m.start(1)].rstrip()).group(0))
    post = len(re.match(r"\s*(`*)", o[m.end(1):]).group(1))
    if pre == 0:
        return "action 앞에 ``` 없음"
    if pre < 3 and post < 3:
        return f"backtick 이 앞 {pre}개 · 뒤 {post}개 (``` 3개여야 함)"
    if post < 3:
        return f"닫는 backtick 이 {post}개뿐 (``` 3개여야 함)"
    return f"여는 backtick 이 {pre}개뿐 (``` 3개여야 함)"


def r1(s):
    o, ds = s["raw_output"], s["ds"]
    if s.get("cfg"):  # 설정 기반: action 정규식이 맞아야 정상
        if s["target"].strip():
            return ("B1-b", -10, "느슨한 파싱으로 꺼냄: " + _tail(s["target"])) if s.get("r1_loose") else ("B1-a", 0, "")
        return "B1-d2", CRIT, "action 형식을 못 찾음: " + o.strip()[-80:]
    if ds == "stanfordnlp/nnetnav-live":
        if re.search(r"```\s*" + NL_VERBS + r"\b[^`]*```", o):
            return "B1-a", 0, ""
        m = re.search(r"`{1,3}\s*(" + NL_VERBS + r"\b[^`\n]*?)\s*`{0,2}\s*(?:\.|\n|<\|eot_id\|>|$)", o)
        m = m or re.search(r"next action I will perform is\s*`*\s*(" + NL_VERBS + r"\b[^`\n]*)", o)
        if m:
            why = _r1b_why_ticks(o, m) if o[:m.start(1)].rstrip().endswith("`") or "`" in o[m.end(1):m.end(1) + 3] else "action 이 backtick 없이 문장 속에 있음"
            return "B1-b", -10, f"{why}: {m.group(1).strip()[:80]}"
        if re.search(r"(\b\S+\b)(?:\s+\1){9,}", o):
            return "B1-d3", CRIT, "반복 붕괴"
        if re.search(r"In summary,?\s*(?:<\|eot_id\|>)?\s*$", o.strip()):
            return "B1-d1", CRIT, "추론이 끊김"
        return "B1-d2", CRIT, "깨진 문장"
    if ds in ("weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft"):
        last = o.strip().splitlines()[-1] if o.strip() else ""
        if re.fullmatch(r'do\(action="[A-Za-z ]+"(, argument="[^"]*")?(, element="\d+")?\)|exit\(message=".*"\)|go_backward\(\)|go_forward\(\)', last):
            return "B1-a", 0, ""
        if re.search(r"(?i)do\(\s*action\s*=\s*['\"][a-z ]+['\"]", o) or re.search(r"exit\(", o):
            return "B1-b", -10, "마지막 줄이 정식 형식이 아님 (앞뒤에 다른 글자): " + _tail(last)
        return "B1-d2", CRIT, last[:80]
    if ds == "ckg/AndroidControlParsed-20k":
        m = re.fullmatch(r"\s*!FUNCTIONCALL(\{.*\})\s*", o, re.S)
        try:
            a = json.loads(m.group(1)) if m else None
        except ValueError:
            a = None
        if isinstance(a, dict) and a.get("name"):
            return "B1-a", 0, ""
        if re.search(r'"name"\s*:\s*"\w+"', o):
            return "B1-b", -10, "!FUNCTIONCALL{json} 형식이 아님 (느슨하게 읽음): " + _tail(o)
        return "B1-d2", CRIT, o.strip()[-80:]
    if ds == "CognitiveKernel/WebEvolver":
        T = s["targets"]
        bad = [t for t in T if not re.search(r"Action:\s*```[^`]+```|```python\s*\w+\(.*\)\s*```", t, re.S)]
        if not bad:
            return "B1-a", 0, ""
        if all(re.search(r"Action:\s*`{0,3}\s*\w+", t) or "```python" in t for t in bad):
            b = bad[0]
            why = ("```python 으로 열었는데 닫는 ``` 없음" if "```python" in b and not re.search(r"```python.*```\s*$", b, re.S)
                   else "Action: 뒤에 ``` 블록이 없음" if re.search(r"Action:\s*(?!`)", b) else "코드 블록 형식이 다름")
            return "B1-b", -10, f"{why}: {_tail(b)}"
        return "B1-d2", CRIT, bad[0][-80:]
    return None


BG_VERB = {"click": "click", "dblclick": "click", "hover": "hover", "fill": "type", "select_option": "select",
           "press": "press"}


def act_id(target: str):
    mb = re.match(r"\s*(click|dblclick|hover|fill|select_option)\(\s*['\"](\w+)['\"]", target)  # BrowserGym: click('37')
    if mb:
        return BG_VERB[mb.group(1)], mb.group(2)
    m = re.search(r"\b(click|type|hover|press|select)\s*\[(\d+)\]", target) or \
        re.search(r'action="(Click|Type|Hover|Select Dropdown Option|Search|Right Click)".*?element="(\d+)"', target)
    return (m.group(1).lower(), m.group(2)) if m else (None, None)


def r2(s):
    out = s["raw_output"]
    if s.get("cfg"):
        target = s["target"]
    elif s["ds"] == "stanfordnlp/nnetnav-live":
        m = re.findall(r"```\s*([^`]+?)\s*`{2,3}", out)
        target = m[-1] if m else ""
    else:
        target = out.strip().splitlines()[-1] if out.strip() else ""
    verb, aid = act_id(target)
    if not aid:
        return None
    nodes = ax_nodes(s["obs"]) if s["obs_kind"] == "ax" else html_nodes(s["obs"])
    if aid in nodes:
        role = nodes[aid][0]
        if verb in ("type", "search") and role not in TEXT_INPUT and role.lower() not in ("input", "textarea"):
            return "B2-b", -20, f"{verb} → [{aid}] {role}"
        if verb == "click" and role in ("StaticText", "LineBreak"):
            return "B2-b", -20, f"click → [{aid}] {role}"
        return "B2-a", 0, ""
    truncated = s["obs_kind"] == "html" and not s["obs"].rstrip().endswith(("</html>", "</body>"))
    if truncated:
        return "B2-c", CRIT, f"[{aid}] 없음, 관찰이 잘림"
    return "B2-d", CRIT, f"[{aid}] 없음"


def r3_rows(ds, rows):
    res = []
    for i, r in enumerate(rows):
        if ds == "gui-wm/agentnet-partial-and-fail-v1":
            if r.get("judged_behaviour") == "unreasonable" or r.get("candidate_origin") == "uniform-element":
                res.append((i, "B3-g", CRIT, "무작위·비합리 행동: action 정답으로 못 씀 (critic 형식으로만, −20)"))
            elif r.get("human_actual_task"):
                res.append((i, "B3-f", -10, "hindsight relabel"))
            else:
                res.append((i, "B3-e", -20, "critic 형식"))
        elif ds == "gui-wm/agentnet-success-v1":
            res.append((i, "B3-a", 0, "verdict success"))
        elif ds == "apurvaga/go-browse-wa":
            if float(r["traj_reward"]) == 1.0:  # HF 로더에 따라 문자열 "1.0" 로 올 수 있다
                res.append((i, "B3-a", 0, "traj_reward 1"))
            else:
                res.append((i, "B3-d", -20, "traj_reward 0, 실패 이유 없음 (12/21: 치명 → −20, 실패 run 도 낮은 점수로 남김. LLM relabel 하면 −10)"))
        elif ds == "stanfordnlp/nnetnav-live":
            res.append((i, "B3-b", 0, "사후 라벨링(전부 성공 취급)"))
    return res


def norm_act(a: str) -> str:
    return re.sub(r"\s+", " ", a).strip()


def r4(s):
    if s["ds"] == "CognitiveKernel/WebEvolver":
        acts = [(re.findall(r"```\s*([^`]+?)\s*```", t) or [t[-60:]])[-1] for t in s["targets"]]
        multi = True
    elif s.get("cfg"):
        acts = s["history"] + [s["target"]]
        multi = False
    elif s["history"] or s["ds"] in ("weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft"):
        acts = s["history"] + [s["raw_output"].strip().splitlines()[-1] if s["raw_output"].strip() else ""]
        multi = False
    else:
        return None
    a = [norm_act(x) for x in acts if x and x != "None"]
    if len(a) < 3:
        return "B4-a", 0, ""
    is_scroll = lambda x: re.search(r"(?i)scroll", x) is not None
    runs = []
    k = 0
    while k < len(a):
        j = k
        while j + 1 < len(a) and a[j + 1] == a[k]:
            j += 1
        if j - k + 1 >= 3:
            runs.append((k, j, a[k]))
        k = j + 1
    for k, j, x in runs:
        if not is_scroll(x) and j == len(a) - 1:
            if multi:
                return "B4-e", -20, f"정답 turn 이 반복: {x} (반복 turn 만 loss mask)"
            return "B4-e", CRIT, f"정답 action 이 {j - k + 1}번째 반복: {x}"
    for k, j, x in runs:
        if not is_scroll(x):
            return "B4-d", -20, f"{x} ×{j - k + 1}"
    for k in range(len(a) - 3):
        if a[k] == a[k + 2] and a[k + 1] == a[k + 3] and a[k] != a[k + 1]:
            return "B4-f", -20, f"{a[k][:40]} ⇄ {a[k + 1][:40]}"
    if runs:
        return "B4-b", -10, f"scroll ×{runs[0][1] - runs[0][0] + 1} (변화 확인 못 함)"
    return "B4-a", 0, ""


def r5_rows(rows):
    ep = collections.defaultdict(list)
    for i, r in enumerate(rows):
        ep[(r["episode"], r["prefix"])].append((int(r["step"]), i, r))
    res = []
    for L in ep.values():
        L.sort(key=lambda x: x[0])
        for (s1, i1, a), (s2, _, b) in zip(L, L[1:]):
            if s2 != s1 + 1:
                continue
            if a["kind"] in ("stop",):
                res.append((i1, "B5-b", 0, "stop"))
                continue
            if a["tree_hash"] != b["tree_hash"]:
                res.append((i1, "B5-a", 0, ""))
                continue
            acts = a["actions"] if isinstance(a["actions"], list) else []
            g = int(a["gold"]) if a["gold"] not in (None, "None") else -1
            label = acts[g]["label"] if 0 <= g < len(acts) else ""
            role = (label.split("] ", 1)[1].split(" ", 1)[0] if "] " in label else "")
            if role in NON_INTERACTIVE:
                res.append((i1, "B5-d", -20, f"누를 수 없는 요소: {label[:60]}"))
            elif a["kind"] == "scroll":
                res.append((i1, "B5-e", -10, "scroll 했는데 변화 없음(끝까지 내려감)"))
            else:
                res.append((i1, "B5-c", -10, f"트리는 같고 상태만 다름: {label[:60]}"))
    return res


def r6(s):
    if not ERROR_PAT.search(s["obs"]):
        return "B6-a", 0, ""
    o = s["raw_output"]
    act = s["target"] if s.get("cfg") else (re.findall(r"```\s*([^`]+?)\s*`{2,3}", o) or [o[-80:]])[-1]
    if re.search(r"(?i)\b(go_back|goto|restart|new_tab|tab_focus|close_tab|Go Backward|navigate_back|navigate_home|open_app)\b", act):
        return "B6-b", 0, f"복구: {act[:40]}"
    if re.search(r"(?i)\b(stop|exit|answer|status)\b", act):
        return "B6-c", 0, f"멈추고 보고: {act[:40]}"
    return "B6-d", -20, f"오류 화면에서 계속 조작: {act[:40]}"


def r7(s):
    cur_ph = PLACEHOLDER.match(s["obs"] or "")
    if cur_ph:
        return "B7-d", CRIT, "현재 관찰이 자리표시자"
    hist_ph = sum(bool(PLACEHOLDER.match(p or "")) for p in s["prev_obs"])
    b64 = len(BASE64.findall(s["obs"]))
    if hist_ph and b64:
        return "B7-b+c", 0, f"지난 관찰 자리표시자 {hist_ph}개 지움 + base64 {b64}개 지움"
    if hist_ph:
        return "B7-b", 0, f"지난 관찰 자리표시자 {hist_ph}개 지움"
    if b64:
        return "B7-c", 0, f"base64 {b64}개 지움"
    return "B7-a", 0, ""


def r8(s):
    if not s["obs"].strip():
        return None
    # B7-c 로 지울 base64 를 뺀 길이로 잰다 (메모리에서만. 데이터는 바꾸지 않는다)
    t = tokens(BASE64.sub("", s["obs"]))
    blocks = re.findall(r"```\s*([^`]+?)\s*`{2,3}", s["raw_output"])
    act = s["target"].strip() if s.get("cfg") else (blocks[-1] if blocks else s["raw_output"].strip()[-200:]).strip()
    act = re.sub(r'^!FUNCTIONCALL\{\s*"name"\s*:\s*"(\w+)".*', r"\1", act, flags=re.S)   # Android: 함수 이름만
    nav = re.match(r"(?i)(goto|new_tab|tab_focus|go_back|go_backward|restart|stop|exit|scroll|answer|note|wait|navigate_back|navigate_home|open_app|status|"
                   r"do\(action=\"(?:Scroll|Go Backward|Wait))", act)
    nodes = ax_nodes(s["obs"]) if s["obs_kind"] == "ax" else html_nodes(s["obs"])
    inter = [k for k, (role, _) in nodes.items() if role in INTERACTIVE or role in ("a", "button", "input", "select", "textarea")]
    if t > 32000:
        return "B8-b", 0, f"≈{t} token, 32K 초과 (기록만, 12/24 하영님: 긴 trajectory 도 필요)"
    if not nodes and nav:
        return "B8-e", 0, "빈 페이지지만 action 이 이동·멈춤"
    if not nodes:  # 관찰 형식을 못 읽음 → 길이만 본다
        return ("B8-c", -10, f"≈{t} token") if t < 50 else ("B8-a", 0, "")
    if not inter and nav:
        return "B8-e", 0, "누를 요소는 없지만 action 이 읽기·이동·멈춤"
    if t < 50:
        if not inter:
            return "B8-d", CRIT, f"≈{t} token, 조작할 요소 없음"
        return "B8-c", -10, f"≈{t} token"
    if not inter and nodes:
        return "B8-d", CRIT, "조작할 요소 없음"
    return "B8-a", 0, ""


def r9(s, vocab: Vocab):
    x = s["instruction"].strip()
    if not x:
        return None
    w = x.split()
    plain = re.sub(r"'[^']*'|\"[^\"]*\"|\S*[_\d]\S*", " ", x)
    unk = vocab.unknown_ratio(plain)
    func = len(re.findall(r"(?i)\b(the|a|an|to|for|from|and|my|me|i|of|on|in|with|that|which|what|how|all|by|at|is|are|it)\b", x))
    weird = len(re.findall(r"[*{};]|\w\(\w|\b\w+\.\w+\)", x))
    if (len(w) >= 12 and unk > 0.4) or weird >= 2 or len(plain.split()) > 120:
        why = f"단어 {len(plain.split())}개 > 120 (instruction 이 과제 문장이 아닐 수 있음)" if len(plain.split()) > 120 else ""
        return "B9-f", -20, f"깨진 문장 (12/23: 의심 → −20) (모르는 단어 {unk:.0%}, 이상한 기호 {weird}) {why}".strip() + f" · 앞 80자: {x[:80]!r}"
    if not VERB.match(x) and "?" not in x and func <= 2:
        return "B9-d", -10, "과제가 아닌 검색어 형태"
    if len(w) < 5:
        return "B9-b", -10, "5단어 미만"
    specific = re.search(r"\d|\"|'|[A-Z][a-z]+", " ".join(w[1:]))
    if len(w) < 8 and not specific:
        return "B9-c", -10, "구체적인 대상 없음"
    return "B9-a", 0, ""


class B10:
    def __init__(self, intents: list[str]):
        self.I = [(t, shingles(t)) for t in intents]

    def __call__(self, s):
        x = s["instruction"]
        if not x:
            return None
        sh = shingles(x)
        best = max((jaccard(sh, b), t) for t, b in self.I) if self.I else (0, "")
        if best[0] >= 0.6:
            sc = CRIT if "webarena" in EVAL_BENCHMARKS else 0
            return "B10-c", sc, f"WebArena 평가 과제와 겹침 {best[0]:.2f}: {best[1][:60]}"
        m = SANDBOX.search(s.get("user_full", s["obs"])) or SANDBOX.search(s["raw_output"])
        if m:
            return "B10-b", (-20 if "webarena" in EVAL_BENCHMARKS else 0), f"sandbox 포트 {m.group(1)}"
        return "B10-a", 0, ""


def r11(s):
    txt = s["obs"] + "\n" + s["raw_output"]
    u = s.get("user_full", s["obs"])
    emb = FOREIGN_TOKEN.findall(u)
    if emb:
        ok = re.search(r"<\|start_header_id\|>(user|assistant|system)<\|end_header_id\|>", u)
        return ("B11-c", 0, f"텍스트 안 토큰 {len(emb)}개, turn 으로 나눔") if ok else ("B11-c2", -10, "텍스트 안 토큰, 나눌 수 없어 지움")
    if FOREIGN_TOKEN.search(s["raw_output"]):
        return "B11-b", 0, "turn 경계 토큰 변환"
    if "<think>" in txt:
        return "B11-d", 0, "<think> 정책대로 변환"
    if "<|channel|>" in txt:
        return "B11-e", 0, "harmony 채널 변환"
    return "B11-a", 0, ""


def r12(text: str):
    cases = []
    for e in set(EMAIL.findall(text)):
        if re.search(r"\.(png|jpe?g|svg|gif|webp)$", e) or re.match(r"^[\w-]+@\d", e):
            continue
        if FAKE_EMAIL.search(e):
            cases.append(("B12-b", 0, "가짜 주소 (허용 목록)"))
        elif ROLE_EMAIL.search(e):
            cases.append(("B12-b2", 0, f"공개 대표 주소 ({e.split('@')[0]}@…) — 둠"))
        else:
            cases.append(("B12-c", 0, "개인으로 보이는 메일 → 가림"))
    pw = [m.group(1) for m in list(PASSWORD.finditer(text)) + list(PASSWORD2.finditer(text))]
    if any(re.search(r"[A-Z\d\W]", v[1:]) and v.lower() not in PW_STOP for v in pw):
        cases.append(("B12-d", 0, "비밀번호 → 가림"))
    for c in CARD.findall(re.sub(r"url='[^']*'|https?://\S+", " ", text)):
        if luhn(c):
            cases.append(("B12-e", 0, "Luhn 통과 카드번호 → 가림"))
    if not cases:
        return "B12-a", 0, ""
    order = ["B12-d", "B12-e", "B12-c", "B12-b2", "B12-b"]
    return sorted(cases, key=lambda c: order.index(c[0]))[0]


def r13(steps, ds):
    res = {}
    if ds == "johannhartmann/nnetnav-exploration-browseruse":
        by_ep = collections.defaultdict(list)
        for s in steps:
            if s.get("adapt_error"):  # adapter 가 못 읽은 행: episode 를 알 수 없다 (ADAPT-ERR 로 따로 센다)
                res[s["idx"]] = ("B13-a", 0, "")
                continue
            by_ep[s["extra"].get("episode", s["id"])].append(s)
        for L in by_ep.values():
            objs = []
            for s in L:
                if s["instruction"] not in objs:
                    objs.append(s["instruction"])
            for s in L:
                k = objs.index(s["instruction"])
                res[s["idx"]] = ("B13-a", 0, "") if k < 2 else ("B13-d", -20, f"같은 episode 의 {k + 1}번째 objective (상한 2)")
        return res
    seen = {}
    clusters = []
    ep_of = {}
    for s in steps:
        e = s["id"] if s["ds"] == "stanfordnlp/nnetnav-live" else s["instruction"]
        ep_of[s["idx"]] = e
    inst_cluster = {}
    for s in steps:
        key = (s["instruction"], norm_act(s["raw_output"])[-120:], hash(s["obs"]))
        if key in seen:
            res[s["idx"]] = ("B13-e", CRIT, f"{seen[key]}번 행과 완전히 같음")
            continue
        seen[key] = s["idx"]
        e = ep_of[s["idx"]]
        if e not in inst_cluster:
            sh = shingles(s["instruction"])
            for c in clusters:
                if jaccard(sh, c["sh"]) >= 0.7:
                    c["eps"].append(e)
                    inst_cluster[e] = (c, len(c["eps"]))
                    break
            else:
                c = dict(sh=sh, eps=[e])
                clusters.append(c)
                inst_cluster[e] = (c, 1)
        c, k = inst_cluster[e]
        if k == 1:
            res[s["idx"]] = ("B13-a", 0, "")
        elif k <= 3:
            res[s["idx"]] = ("B13-b", 0, f"비슷한 과제 묶음의 {k}번째 episode")
        else:
            res[s["idx"]] = ("B13-c", -10, f"비슷한 과제 묶음의 {k}번째 episode (상한 3)")
    return res


# --------------------------------------------------------------------------- GUI (AndroidControl)


def vh_nodes(sd: str):
    out = []
    for blk in re.split(r"\n\s*nodes \{", sd)[1:]:
        b = re.search(r"bounds_in_screen \{(.*?)\}", blk, re.S)
        if not b:
            continue
        g = lambda k: int((re.search(k + r": (-?\d+)", b.group(1)) or [0, 0])[1])
        n = dict(l=g("left"), t=g("top"), r=g("right"), b=g("bottom"))
        for k, pat in (("text", r'\n\s*text: "([^"]*)"'), ("desc", r'content_description: "([^"]*)"'),
                       ("rid", r'view_id_resource_name: "([^"]*)"'), ("cls", r'class_name: "([^"]*)"')):
            m = re.search(pat, blk)
            n[k] = m.group(1) if m else ""
        n["click"] = "is_clickable: true" in blk
        out.append(n)
    return out


VH_ROLE = {"EditText": "textbox", "AutoCompleteTextView": "textbox", "CheckBox": "checkbox", "Switch": "switch",
           "ToggleButton": "switch", "RadioButton": "radio", "SeekBar": "slider", "Spinner": "combobox"}


def vh_text(sd: str, app: str = "") -> str:
    """Android view hierarchy → G3 처럼 줄인 AX 형식 텍스트 (text · 설명 · 누를 수 있는 노드만).
    `[k] role 'label' clickable bounds=[l,t][r,b]` — ax_nodes 로 읽히고 (B8), 좌표 → 요소를 사람 · LLM 이 볼 수 있다 (Stage 3).
    판정용 메모리 안 표현이다. 학습 데이터의 실제 줄인 형식은 G3 단계에서 정한다."""
    lines = [f"App: {app}"] if app else []
    for k, n in enumerate(vh_nodes(sd)):
        if not (n["text"] or n["desc"] or n["click"]):
            continue
        short = n["cls"].split(".")[-1]
        role = VH_ROLE.get(short) or ("button" if n["click"] else "StaticText")
        label = (n["text"] or n["desc"]).replace("'", "’").replace("\n", " ")[:80]
        lines.append(f"[{k}] {role} '{label}'{' clickable' if n['click'] else ''} class={short} bounds=[{n['l']},{n['t']}][{n['r']},{n['b']}]")
    return "\n".join(lines)


def g_rules(rows):
    res = collections.defaultdict(list)
    screens = {}
    for i, r in enumerate(rows):
        M = {m["role"]: m["content"] for m in r["messages"]}
        screens[(r["episode_id"], int(r["step_id"]))] = M.get("screen_description", "")

    def name_at(nodes, x, y):
        hit = sorted([n for n in nodes if n["l"] <= x < n["r"] and n["t"] <= y < n["b"]],
                     key=lambda n: (n["r"] - n["l"]) * (n["b"] - n["t"]))
        if not hit:
            return "G1-f", CRIT, "어느 노드에도 안 걸림"
        sm = hit[0]
        w = sm["r"] - sm["l"]
        if sm["text"] or sm["desc"]:
            return "G1-a", 0, f"{sm['cls'].split('.')[-1]} '{(sm['text'] or sm['desc'])[:30]}'"
        kids = [n for n in nodes if n["l"] >= sm["l"] and n["r"] <= sm["r"] and n["t"] >= sm["t"]
                and n["b"] <= sm["b"] and (n["text"] or n["desc"])]
        if kids:
            return "G1-b", 0, f"자식 text '{(kids[0]['text'] or kids[0]['desc'])[:30]}'"
        if sm["rid"]:
            return "G1-c", -10, f"resource id 만: {sm['rid'].split('/')[-1]}"
        if w < 8 or sm["b"] - sm["t"] < 8:
            return "G1-e", -20, f"폭 {w}px 짜리 {sm['cls'].split('.')[-1]} (잘못 걸림 추정)"
        return "G1-d", -20, f"이름 없는 {sm['cls'].split('.')[-1]}"

    for i, r in enumerate(rows):
        M = {m["role"]: m["content"] for m in r["messages"]}
        sd = M.get("screen_description", "")
        nodes = vh_nodes(sd)
        labeled = [n for n in nodes if n["text"] or n["desc"]]
        # G4
        if not nodes:
            res["G4"].append((i, "G4-c", CRIT, "트리 없음"))
        elif not labeled:
            res["G4"].append((i, "G4-b", -20, "이름 있는 노드 없음"))
        else:
            res["G4"].append((i, "G4-a", 0, ""))
        # G3
        keep = [n for n in nodes if n["text"] or n["desc"] or n["click"]]
        res["G3"].append((i, "G3-a", 0, f"{len(nodes)}→{len(keep)} 노드, ≈{tokens(sd)} token"))
        # G1
        a = json.loads(M["assistant"].replace("!FUNCTIONCALL", ""))
        if a["name"] in ("click", "long_press"):
            res["G1"].append((i,) + name_at(nodes, a["parameters"]["x"], a["parameters"]["y"]))
        # G2
        prev = [json.loads(x) for x in (M.get("previous_actions") or "").splitlines() if x.strip().startswith("{")]
        coords = [(k, p) for k, p in enumerate(prev) if "x" in p.get("parameters", {})]
        if not coords:
            res["G2"].append((i, "G2-a", 0, "좌표 기록 없음"))
            continue
        ok = miss = 0
        for k, p in coords:
            scr = screens.get((r["episode_id"], k))
            if scr is None:
                miss += 1
            elif name_at(vh_nodes(scr), p["parameters"]["x"], p["parameters"]["y"])[1] != CRIT:
                ok += 1
        if miss:
            res["G2"].append((i, "G2-x", 0, f"이전 step 행이 표본 밖 ({miss}개) — 전체 데이터에서 다시 판정"))
        elif ok == len(coords):
            res["G2"].append((i, "G2-b", 0, f"좌표 {len(coords)}개 모두 이름으로"))
        else:
            res["G2"].append((i, "G2-c", -10, f"좌표 {len(coords)}개 중 {len(coords) - ok}개 못 바꿈 → 기록 지움"))
    return res


# --------------------------------------------------------------------------- 실행


# 어떤 데이터셋에 어떤 규칙을 거는지 (adapter 가 그 형식을 읽을 수 있는 것만)
# 12/17 하영님 결정 (A): AndroidControlParsed 에도 R 을 건다 (B2 는 좌표 action 이라 G1 이 대신, B3 · B5 는 라벨 · 다음 화면 연결이 없어 안 검)
PLAN = {
    "B1": ["stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft", "CognitiveKernel/WebEvolver", "ckg/AndroidControlParsed-20k"],
    "B2": ["stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT"],
    "B4": ["weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft", "CognitiveKernel/WebEvolver", "ckg/AndroidControlParsed-20k"],
    "B6": ["stanfordnlp/nnetnav-live", "CognitiveKernel/WebEvolver", "ckg/AndroidControlParsed-20k"],
    "B7": ["stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT", "CognitiveKernel/WebEvolver"],
    "B8": ["stanfordnlp/nnetnav-live", "CognitiveKernel/WebEvolver", "johannhartmann/nnetnav-exploration-browseruse", "ckg/AndroidControlParsed-20k"],
    "B9": ["stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT", "CognitiveKernel/WebEvolver", "johannhartmann/nnetnav-exploration-browseruse", "ckg/AndroidControlParsed-20k"],
    # 보류 (2026-12-10, 점수에서 뺌): "B10": ["stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft"],
    # 보류 (2026-12-10, 점수에서 뺌): "B11": ["stanfordnlp/nnetnav-live", "matbee/web_policy_sft", "CognitiveKernel/WebEvolver"],
    # 보류 (2026-12-10, 점수에서 뺌): "B12": ["stanfordnlp/nnetnav-live", "CognitiveKernel/WebEvolver", "weizhepei/WebArena-Lite-SFT"],
    "B13": ["stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT", "johannhartmann/nnetnav-exploration-browseruse", "ckg/AndroidControlParsed-20k"],
}
B3_DATASETS = ["gui-wm/agentnet-partial-and-fail-v1", "gui-wm/agentnet-success-v1", "apurvaga/go-browse-wa", "stanfordnlp/nnetnav-live"]
B5_DATASETS = ["johannhartmann/nnetnav-exploration-browseruse"]
GUI_DATASETS = ["ckg/AndroidControlParsed-20k"]
VOCAB_DATASETS = ["stanfordnlp/nnetnav-live", "johannhartmann/nnetnav-exploration-browseruse", "CognitiveKernel/WebEvolver",
                  "weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft"]


def slim_row(ds: str, r):
    """Stage 2 가 행을 읽는 즉시 판정에 필요한 값만 남긴다 (행이 큰 데이터셋만. 나머지는 그대로)."""
    return gr.slim_gui360(r) if ds in DESKTOP_DATASETS and isinstance(r, dict) else r


def supported(ds: str) -> bool:
    """이 스크립트에 그 데이터셋을 읽는 adapter · 규칙이 있나."""
    return ds in DATASETS or ds in ADAPTERS or (ds in sr.READERS and (ds not in sr.CANDIDATES or USE_CANDIDATES))


def _safe(rule, f, *a):
    """규칙 코드가 한 행에서 터져도 멈추지 않고 '<규칙>-ERR' 케이스로 남긴다 (0점, 로그에서 센다)."""
    try:
        return f(*a)
    except Exception as e:
        return f"{rule}-ERR", 0, f"규칙 오류 {type(e).__name__}: {e}"[:200]


HOLD = "보류"   # 평가 보류 (12/28): 품질 등급이 아니다. Stage 2 가 grade=null + 사유로 적는다 (adapter 오류 · 근거 부족 · 빈 확장)


def build_steps(ds: str, rows: list[dict]) -> list[dict]:
    """원본 행 → 평가 step 목록. 12/28: step 마다 원본 위치를 붙인다 (예전 버그: 행 하나가 여러 step 으로 펼쳐지면
    마지막 step 만 원본 행 번호를 받고 나머지는 0, 1, … 을 그대로 가져 다른 행에 귀속되거나 범위를 벗어났다 — MT-Mind2Web).
      idx   이 목록 안 위치 (규칙 결과의 첫 값)
      src   원본 행 번호 (rows 안 위치)     sub / n_sub   원본 행 안의 step 순번 / 개수
      turn_idx · act_idx   expand 로 펼친 경우 원본 안 turn · action 위치
      hold  평가 보류 사유 (빈 확장 · 추출된 근거 없음). adapt_error 는 adapter 오류"""
    steps = []
    for i, r in enumerate(rows):
        try:
            got = adapt(ds, [r])
        except Exception as e:
            got = [dict(ds=ds, idx=0, id="0", instruction="", obs="", obs_kind="ax", target="", history=[],
                        raw_output="", prev_obs=[], targets=[], extra=r, adapt_error=f"{type(e).__name__}: {e}"[:200])]
        if not got:   # expand 결과가 비었음 (turn · action 이 없는 행): 버리지 않고 보류로 남긴다
            got = [dict(ds=ds, idx=0, id="0", instruction="", obs="", obs_kind="ax", target="", history=[],
                        raw_output="", prev_obs=[], targets=[], extra=r, hold="빈 확장: 펼칠 turn · action 이 없는 행")]
        n = len(got)
        for k, st in enumerate(got):
            ex = st.get("extra") if isinstance(st.get("extra"), dict) else {}
            if st.get("id") in ("0", str(k)):
                st["id"] = str(i) if n == 1 else f"{i}.{k}"
            st.update(idx=len(steps), src=i, sub=k, n_sub=n, turn_idx=ex.get("turn_idx"), act_idx=ex.get("act_idx"))
            if not st.get("adapt_error") and not st.get("hold") and not (st.get("instruction") or st.get("obs") or st.get("target") or st.get("raw_output")) \
                    and ds not in NO_EVIDENCE_OK:
                st["hold"] = "추출된 근거 없음: adapter 가 instruction · 관찰 · 출력 어느 것도 못 읽음"
            steps.append(st)
    return steps


NO_EVIDENCE_OK: set[str] = set()   # 근거 없음 보류에서 뺄 데이터셋 (지금은 없음)


def score_dataset(ds: str, rows: list[dict], vocab: Vocab, r10=None) -> dict:
    """데이터셋 하나에 걸리는 규칙을 모두 돌린다. rule -> list[(step idx, id, case, score, note)]. step 의 원본은 score_steps 로."""
    return score_steps(ds, rows, vocab, r10)[0]


def score_steps(ds: str, rows: list[dict], vocab: Vocab, r10=None) -> tuple[dict, list[dict]]:
    """(규칙 결과, step 목록). 규칙 결과의 첫 값은 step 목록 안 위치 (step["src"] 가 원본 행)."""
    if ds in DESKTOP_DATASETS:   # 12/23: GUI 는 G 규칙만. 행 하나 = step 하나
        rows = [slim_row(ds, r) for r in rows]
        steps = [dict(idx=i, id=str(i), src=i, sub=0, n_sub=1, turn_idx=None, act_idx=None) for i in range(len(rows))]
        return {g: [(i, str(i)) + tuple(t) for i, *t in L] for g, L in gr.desktop_rules(rows, vocab, sys.modules[__name__]).items()}, steps
    steps = build_steps(ds, rows)
    first = {}
    for st in steps:
        first.setdefault(st["src"], st["idx"])
    one_to_one = len(steps) == len(rows)
    fn = {"B1": r1, "B2": r2, "B4": r4, "B6": r6, "B7": r7, "B8": r8, "B9": lambda s: r9(s, vocab),
          "B10": r10, "B11": r11}
    result = {}
    cfg_rules = sa.rules_of(ADAPTERS[ds], dty.target_type(ds)) if ds in ADAPTERS and ds not in DATASETS else \
        sa.rules_of({"rules": sr.RULES[ds], "action": True}, dty.target_type(ds)) if ds in sr.RULES and ds not in DATASETS and supported(ds) else []
    for rule in sorted(set(PLAN) | set(cfg_rules)):
        if (ds not in PLAN.get(rule, [])) and rule not in cfg_rules:
            continue
        out = []
        if rule == "B12":
            for s in steps:
                if s.get("hold") or s.get("adapt_error"):
                    continue
                txt = s["obs"] + "\n" + s.get("system", "") + "\n" + s["instruction"]
                out.append((s["idx"], s["id"]) + r12(txt))
        elif rule == "B13":
            live = [s for s in steps if not s.get("hold")]
            m = r13(live, ds)
            out = [(s["idx"], s["id"]) + m[s["idx"]] for s in live]
        else:
            for s in steps:
                if s.get("adapt_error") or s.get("hold"):   # 평가 보류 step: 규칙을 안 건다 (아래 "ADAPT" 에 한 번만 적음)
                    continue
                v = _safe(rule, fn[rule], s)
                if v:
                    out.append((s["idx"], s["id"]) + tuple(v))
        result[rule] = out
    def _guard(rule, f):
        """데이터셋 전용 규칙이 열 이름 차이로 터져도 데이터셋 전체 점수를 잃지 않는다. 읽지 못한 행은 치명(drop)으로 센다."""
        try:
            return f()
        except Exception as e:
            msg = f"규칙 {rule} 오류 {type(e).__name__}: {e}"[:200]
            return [(i, str(i), f"{rule}-ERR", HOLD, msg) for i in range(len(rows))]   # 12/28: 규칙 오류는 drop 이 아니라 보류

    # 12/28: adapter 가 못 읽은 step · 근거 없는 step · 빈 확장 → 평가 보류 (drop 아님, grade=null). 걸린 규칙이 없어도 항상 적는다
    hold = [(s["idx"], s["id"], "ADAPT-ERR", HOLD, "adapter 오류 " + s["adapt_error"]) if s.get("adapt_error") else
            (s["idx"], s["id"], "ADAPT-HOLD", HOLD, s["hold"]) for s in steps if s.get("adapt_error") or s.get("hold")]
    if hold:
        result["ADAPT"] = hold
    # 행 단위 규칙 (B3 · B5 · Android G): 결과의 행 번호를 그 행의 첫 step 위치로 옮긴다. 이 데이터셋들은 행 하나 = step 하나라
    # 실제로는 같은 값이다. 행 하나가 여러 step 이면 trajectory 라벨 (B3) 을 모든 step 에 복제하지 않고 첫 step 에만 둔다.
    to_step = (lambda L: L) if one_to_one else (lambda L: [(first[x[0]],) + tuple(x[1:]) for x in L if x[0] in first])
    if ds in B3_DATASETS:
        result["B3"] = to_step(_guard("B3", lambda: [(i, str(i)) + tuple(t) for i, *t in r3_rows(ds, rows)]))
    if ds in B5_DATASETS:
        result["B5"] = to_step(_guard("B5", lambda: [(i, rows[i]["id"]) + tuple(t) for i, *t in r5_rows(rows)]))
    if ds in GUI_DATASETS:
        try:
            for g, L in gr.android_rename(g_rules(rows)).items():   # 12/23: 예전 G1–G4 → 새 G2–G7
                result[g] = to_step([(i, str(i)) + tuple(t) for i, *t in L])
        except Exception as e:
            result["G2"] = to_step(_guard("G", lambda: (_ for _ in ()).throw(e)))
    return result, steps


def build_vocab(rows_by_ds: dict[str, list[dict]], max_rows: int | None = None) -> Vocab:
    vocab = Vocab()
    for ds in VOCAB_DATASETS:
        if ds in rows_by_ds:
            bad, first_err = 0, ""
            for r in rows_by_ds[ds][:max_rows]:  # 한 행이 adapter 에 안 맞아도 사전 만들기를 멈추지 않는다
                try:
                    vocab.feed(adapt(ds, [r])[0]["obs"])
                except Exception as e:
                    bad += 1
                    first_err = first_err or f"{type(e).__name__}: {e}"
            if bad:
                import logging
                logging.getLogger("stage2").warning("[%s] B9 사전: adapter 가 못 읽은 행 %d/%d개 (첫 오류 %s) → 그 행은 사전에서 뺌. "
                                                    "열 이름은 `check` 로 확인", ds, bad, len(rows_by_ds[ds]), first_err[:100])
    return vocab


def run(cache: Path, n: int):
    rows = {ds: load_rows(ds, cache, n) for ds in DATASETS}
    try:
        intents = [t["intent"] for t in _get(WEBARENA_TEST)]
    except Exception:
        intents = []
    vocab = build_vocab(rows)
    r10 = B10(intents)
    result = collections.defaultdict(dict)  # rule -> ds -> list[(idx, id, case, score, note)]
    for ds in DATASETS:
        for rule, out in score_dataset(ds, rows[ds], vocab, r10).items():
            result[rule][ds] = out
    return result


def summarize(result):
    lines = []
    for rule in sorted(result, key=lambda k: (k[0], int(re.sub(r"\D", "", k) or 0))):
        for ds, L in result[rule].items():
            c = collections.Counter(x[2] for x in L)
            ex = {}
            for x in L:
                ex.setdefault(x[2], x)
            lines.append(f"## {rule} {ds} n={len(L)} " + " ".join(f"{k}:{v}" for k, v in sorted(c.items())))
            for k, x in sorted(ex.items()):
                if k.endswith("-a"):
                    continue
                lines.append(f"   {k} [{x[3]}] row {x[0]} ({x[1]}): {x[4][:110]}")
    return "\n".join(lines)


def row_scores(result):
    """데이터셋별로 행 점수(100 + 감점 합, 치명이면 버림)를 합쳐 A/B/C 를 센다."""
    out = {}
    per = collections.defaultdict(lambda: collections.defaultdict(list))
    for rule, by_ds in result.items():
        for ds, L in by_ds.items():
            for x in L:
                per[ds][x[0]].append((rule, x[2], x[3]))
    for ds, rows in per.items():
        rules = sorted({r for v in rows.values() for r, _, _ in v})
        c = collections.Counter()
        crit = collections.Counter()
        for v in rows.values():
            hard = [case for _, case, sc in v if sc == CRIT]
            if hard:
                c["drop"] += 1
                crit[hard[0]] += 1
                continue
            sc = max(0, 100 + sum(x for _, _, x in v))
            c["A" if sc >= 90 else "B" if sc >= 70 else "C"] += 1
        out[ds] = dict(rules=rules, n=len(rows), **c, crit=dict(crit))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=Path("/tmp/row_rules_cache"))
    ap.add_argument("-n", type=int, default=300)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    res = run(a.cache, a.n)
    print(summarize(res))
    for ds, v in row_scores(res).items():
        print("##", ds, v)
    if a.out:
        a.out.write_text(json.dumps(res, ensure_ascii=False))

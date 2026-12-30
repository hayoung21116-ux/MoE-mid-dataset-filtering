"""adapter 등록과 step 만들기 (Rule v2 · Judge v2 가 같이 쓴다). 이름은 예전 그대로 (v1 규칙 시뮬레이터였음).

- load_adapters · ADAPTERS · adapter_source · supported: adapters.json 을 읽어 데이터셋별 adapter 를 고른다
- adapt · build_steps: 행 → step (instruction · obs · raw_output · history …)
- ax_nodes · html_nodes: 관찰에서 대상 id 를 읽는다 (Rule B2)
- 정규식 상수: PLACEHOLDER · ERROR_PAT · FOREIGN_TOKEN · 개인정보 패턴 (Rule 이 쓴다)
"""
from __future__ import annotations

import re
from pathlib import Path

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

# --------------------------------------------------------------------------- 데이터


# --------------------------------------------------------------------------- 공통 도구

AX_LINE = re.compile(r"\[([A-Za-z]{0,3}\d+)\]\s+([A-Za-z]+)\s*'([^']*)'?")   # 12/29: BrowserGym bid (a180 · b12) 도
TEXT_INPUT = {"textbox", "searchbox", "combobox", "textarea", "input"}
ERROR_PAT = re.compile(
    r"RootWebArea '(?:Just a moment|Access Denied|Attention Required|404|Page not found|Not Found|Forbidden|"
    r"Error|Too Many Requests)[^']*'|Verify you are human|DataDome CAPTCHA|unusual traffic|"
    r"Request blocked|Checking your browser", re.I)
PLACEHOLDER = re.compile(r"^\s*(\*\* Simplified html \*\*|<\|im_omitted\|>|\[omitted\]|\[image\])\s*$")
FOREIGN_TOKEN = re.compile(r"<\|(?:begin_of_text|start_header_id|end_header_id|eot_id|im_start|im_end|"
                           r"channel|message|end|start|return|call)\|>")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
FAKE_EMAIL = re.compile(r"@(?:example|email|company|test|domain|mail)\.(?:com|org|net)$|^(?:example|test|user|john\.doe|jane\.doe)@|personatest|scratch\.test", re.I)
PASSWORD = re.compile(r"(?i)\b(?:password|passwd|pwd)\b\s*(?:is|:|=)\s*[\"']?([^\s\"'<>,.]{4,})")
PW_STOP = {"hidden", "required", "incorrect", "invalid", "must", "should", "field", "reset", "forgot", "strength"}
ROLE_EMAIL = re.compile(r"^(?:info|support|help|contact|copyright|press|media|media\.help|sales|privacy|legal|noreply|no-reply|admin|webmaster|abuse|security|hello|team|jobs|careers|feedback|[\w-]+-core|[\w-]+-dev)@", re.I)
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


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


# --------------------------------------------------------------------------- 설정 기반 adapter (adapters.json)
import stage2_adapters as sa  # noqa: E402
import gui_rules as gr  # noqa: E402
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


ADAPTER_SOURCE: dict[str, str] = {}


def adapter_source(ds: str) -> str:
    if ds in DATASETS:
        return "builtin"
    if ds in ADAPTERS:
        return ADAPTER_SOURCE.get(ds, "config")
    if ds in sr.READERS and (ds not in sr.CANDIDATES or USE_CANDIDATES):
        return "builtin-candidate" if ds in sr.CANDIDATES else "builtin"
    return ""


DESKTOP_DATASETS = gr.DESKTOP_DATASETS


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


# 각 함수는 (케이스, 점수, 메모) 또는 None(N/A) 을 돌려준다. 점수: 0, -10, -20, CRIT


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


# --------------------------------------------------------------------------- 실행


VOCAB_DATASETS = ["stanfordnlp/nnetnav-live", "johannhartmann/nnetnav-exploration-browseruse", "CognitiveKernel/WebEvolver",
                  "weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft"]


def slim_row(ds: str, r):
    """Stage 2 가 행을 읽는 즉시 판정에 필요한 값만 남긴다 (행이 큰 데이터셋만. 나머지는 그대로)."""
    return gr.slim_gui360(r) if ds in DESKTOP_DATASETS and isinstance(r, dict) else r


def supported(ds: str) -> bool:
    """이 스크립트에 그 데이터셋을 읽는 adapter · 규칙이 있나."""
    return ds in DATASETS or ds in ADAPTERS or (ds in sr.READERS and (ds not in sr.CANDIDATES or USE_CANDIDATES))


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

"""Stage 2 설정 기반 adapter: 새 데이터셋은 코드가 아니라 adapters.json 한 항목으로 붙인다.

adapters.json 형식 (데이터셋 id → 설정)::

    "saital/browser-agent-phase1-sft-action-only": {
      "messages": "messages",                       # chat 형식이면 메시지 목록이 있는 열 (없으면 flat 형식)
      "obs_kind": "ax",                             # ax | html | text  (관찰 형식. B2 · B6 · B8 이 이걸로 노드를 읽는다)
      "instruction": {"msg": "last_user", "regex": "Goal:\\s*(.*?)\\n"},
      "obs":         {"msg": "last_user", "regex": "Recent history:.*?\\n(.*)", "flags": "s"},
      "action":      {"msg": "last_assistant"},         # 또는 {"path": "output", "target_regex": "...", "loose_regex": "..."}
      "history":     {"msg": "last_user", "regex": "^\\d+\\. (.*)$", "all": true, "flags": "m"}
    }

필드 지정(spec)은 문자열이면 행의 경로(`a.b[0].c`), dict 이면:
  path        행에서 값을 꺼낼 경로 (`a.b[0]`, 음수 index 가능)
  msg         chat 메시지에서 꺼내기: last_user | first_user | last_assistant | system | all_user
  regex       (선택) 그 텍스트에 적용할 정규식. group 1 (없으면 전체 match) 을 쓴다
  flags       (선택) regex 플래그 문자: s(dotall) m(multiline) i(ignorecase)
  all         (선택) true 면 regex 가 여러 번 맞은 것을 list 로
  target_regex (action 만) raw 에서 action 문자열을 뽑는 정규식. 안 맞으면 B1 치명(B1-d2)
  loose_regex  (action 만) target_regex 가 안 맞을 때 느슨하게 읽는 정규식. 맞으면 B1-b (-10)
  json_decode (선택) 값이 JSON 으로 감싼 문자열이면 한 번 풀기

선택 항목: "files": ["a.jsonl"] 을 주면 폴더 안에서 그 파일만 읽는다 (데이터가 아닌 json 이 같이 있을 때).
선택 항목: "expand": {"outer": "turns", "inner": "actions"} 를 주면 한 행 안에 중첩된 turn · action 마다 step 하나로 펼친 뒤 읽는다 (MT-Mind2Web 꼴).
  펼친 행의 경로: `turn.<turn 의 열>`, `act.<action 의 열>`, `aligned.<turn 안에서 action 과 길이가 같은 list 열의 해당 원소>`, `prev_reprs`(앞선 action 들, 줄바꿈으로 이어 붙임 — history 용).
선택 항목: "rules": ["B2", "B6", ...] 를 주면 그 규칙만 건다. 없으면 obs_kind 로 기본 규칙을 고른다.

12/28 메타데이터 (선택, 평가 경로만 바꾸고 원본 학습 데이터 형식과는 무관):
  "target_type": action | evaluation | next_state | transformation | annotation | none
                 (없으면 dataset_types.csv 의 값. action 이 아니면 B1 · B2 · B4 · LLM Q1 을 걸지 않는다)
  "layout":      single_step | episode_rows | episode_nested | conversation | cumulative_history
  "observation_type": html | dom | axtree | view_hierarchy | screenshot | markdown | natural_language | tool_response | mixed | unknown
  "status":      candidate (검증 전, Stage 2 · 3 에 안 씀. `adapter_validate.py` 로 확인 뒤 지운다) | 없음 = 정식
  "verified":    검증한 날짜 · 표본 (adapter_validate.py 결과) — 기록용
"""
from __future__ import annotations

import json
import re
from pathlib import Path

DEFAULT_RULES = ["B1", "B2", "B4", "B6", "B7", "B8", "B9"]
ACTION_RULES = ("B1", "B2", "B4")   # action 을 읽는 규칙. target 이 action 이 아니면 (가치 점수 · 다음 화면 …) 안 건다
LAYOUTS = ("single_step", "episode_rows", "episode_nested", "conversation", "cumulative_history")
OBS_TYPES = ("html", "dom", "axtree", "view_hierarchy", "screenshot", "markdown", "natural_language", "tool_response", "mixed", "unknown")
TARGET_TYPES = ("action", "evaluation", "next_state", "transformation", "annotation", "none")   # B1 은 "action" 설정이 있을 때만 의미가 있다
OBS_KINDS = ("ax", "html", "text")   # text: WebShop [SEP] · Playwright aria 같은 텍스트 관찰. 노드를 못 읽어 B2 는 안 걸리고 B8 은 길이만 본다
ROLE_MAP = {"human": "user", "gpt": "assistant", "bot": "assistant", "model": "assistant"}
ROLE_KEYS, CONTENT_KEYS = ("role", "from"), ("content", "value")
FLAGS = {"s": re.S, "m": re.M, "i": re.I}


def load(path: Path, candidates: bool = False) -> dict:
    """adapters.json → {데이터셋: 설정}. status=candidate (검증 전) 항목은 candidates=True 일 때만 (adapter_validate 가 쓴다)."""
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    cfg = {k: v for k, v in cfg.items() if not k.startswith("_")}  # "_설명" 같은 주석 항목은 뺌
    if not candidates:
        cfg = {k: v for k, v in cfg.items() if v.get("status") != "candidate"}
    for ds, c in cfg.items():
        problems = validate(c)
        if problems:
            raise ValueError(f"adapters.json [{ds}]: " + "; ".join(problems))
    return cfg


def validate(c: dict) -> list[str]:
    bad = []
    if c.get("obs_kind", "ax") not in OBS_KINDS:
        bad.append(f"obs_kind 는 {OBS_KINDS} 중 하나")
    for f in ("instruction", "obs"):
        if f not in c:
            bad.append(f"'{f}' 가 없음")
    for f in ("instruction", "obs", "action", "history"):
        sp = c.get(f)
        if isinstance(sp, dict):
            if not (sp.get("path") or sp.get("msg")):
                bad.append(f"{f}: path 또는 msg 가 필요")
            if sp.get("msg") and not c.get("messages"):
                bad.append(f"{f}: msg 를 쓰려면 'messages' (메시지 열 이름)도 필요")
            try:
                re.compile(sp.get("regex", ""))
            except re.error as e:
                bad.append(f"{f}: regex 오류 {e}")
    for k, allowed in (("target_type", TARGET_TYPES), ("layout", LAYOUTS), ("observation_type", OBS_TYPES)):
        if c.get(k) is not None and c[k] not in allowed:
            bad.append(f"{k} 는 {allowed} 중 하나")
    ex = c.get("expand")
    if ex is not None and not (isinstance(ex, dict) and ex.get("outer") and ex.get("inner")):
        bad.append("expand 는 {\"outer\": ..., \"inner\": ...} 꼴")
    return bad


# --------------------------------------------------------------------------- 값 꺼내기

def get_path(row, path: str):
    cur = row
    for tok in re.findall(r"[^.\[\]]+|\[-?\d+\]", path):
        if tok.startswith("["):
            i = int(tok[1:-1])
            cur = cur[i]
        else:
            cur = cur[tok]
    return cur


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, list):  # [{"type": "text", "text": ...}] 꼴
        return "\n".join((x.get("text") or "") if isinstance(x, dict) else str(x) for x in v)  # {"text": None} 도 빈 문자열로
    return json.dumps(v, ensure_ascii=False)


def messages_of(row: dict, key: str) -> list[tuple[str, str]]:
    out = []
    for m in get_path(row, key) or []:
        role = next((m[k] for k in ROLE_KEYS if k in m), "")
        content = _text(next((m[k] for k in CONTENT_KEYS if k in m), ""))
        # 12/28: content 밖의 tool call 도 버리지 않는다 (OpenAI 꼴 assistant 메시지는 content 가 비고 tool_calls 에 action 이 있다)
        tc = m.get("tool_calls") or m.get("function_call")
        if tc:
            content = (content + "\n" if content else "") + json.dumps(tc, ensure_ascii=False, default=str)
        out.append((ROLE_MAP.get(str(role).lower(), str(role).lower()), content))
    return out


def pick_msg(msgs: list[tuple[str, str]], which: str):
    users = [t for r, t in msgs if r == "user"]
    asst = [t for r, t in msgs if r == "assistant"]
    sysm = [t for r, t in msgs if r == "system"]
    return {"last_user": users[-1] if users else "", "first_user": users[0] if users else "",
            "last_assistant": asst[-1] if asst else "", "system": "\n".join(sysm),
            "all_user": "\n".join(users)}[which]


def extract(spec, row: dict, msgs):
    """spec 하나를 평가해 문자열(또는 all 이면 list)을 돌려준다. 못 찾으면 '' (또는 [])."""
    if isinstance(spec, str):
        spec = {"path": spec}
    if spec.get("msg"):
        val = pick_msg(msgs, spec["msg"])
    else:
        try:
            val = get_path(row, spec["path"])
        except (KeyError, IndexError, TypeError):
            val = None
    val = _text(val)
    if spec.get("json_decode") and val[:1] in ('"', "{", "["):
        try:
            d = json.loads(val)
            val = d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)
        except ValueError:
            pass
    rx = spec.get("regex")
    if not rx:
        return [] if spec.get("all") else val
    fl = 0
    for ch in spec.get("flags", ""):
        fl |= FLAGS[ch]
    pat = re.compile(rx, fl)
    if spec.get("all"):
        return [m.group(1) if pat.groups else m.group(0) for m in pat.finditer(val)]
    m = pat.search(val)
    return (m.group(1) if pat.groups else m.group(0)).strip() if m else ""


def last_block_or_line(text: str) -> str:
    """action 설정이 없을 때: 마지막 ``` 블록, 없으면 마지막 비어 있지 않은 줄."""
    blocks = re.findall(r"```[a-z]*\s*([^`]+?)\s*`{2,3}", text)
    if blocks:
        return blocks[-1].strip()
    lines = [x for x in text.strip().splitlines() if x.strip()]
    return lines[-1].strip() if lines else ""


# --------------------------------------------------------------------------- adapter 본체

def adapt_row(ds: str, cfg: dict, i: int, r: dict) -> dict:
    """행 하나 → 공통 step (row_rules_sim.adapt 와 같은 필드)."""
    msgs = messages_of(r, cfg["messages"]) if cfg.get("messages") else []
    instr = extract(cfg["instruction"], r, msgs)
    obs = extract(cfg["obs"], r, msgs)
    hist = extract(cfg["history"], r, msgs) if cfg.get("history") else []
    if isinstance(hist, str):
        hist = [hist] if hist else []
    loose = False
    if cfg.get("action"):
        raw = extract(cfg["action"], r, msgs)
        target = raw
        if isinstance(cfg["action"], dict) and cfg["action"].get("target_regex"):
            a = cfg["action"]
            m = re.search(a["target_regex"], raw, re.S)
            target = (m.group(1) if m and m.groups() else m.group(0)) if m else ""
            if not target and a.get("loose_regex"):  # 엄격한 형식은 아니지만 action 으로 읽을 수 있음 → B1-b (-10)
                m = re.search(a["loose_regex"], raw, re.S)
                target = (m.group(1) if m and m.groups() else m.group(0)).strip() if m else ""
                loose = bool(target)
    else:
        # 12/28: action 설정이 없으면 action 을 추정하지 않는다 (예전: 마지막 ``` 블록 · 마지막 줄 → 가치 점수 · 다음 화면의
        # 마지막 줄을 action 으로 읽었다, jadeleiyu/web-value-sft 등). 출력 원문은 raw_output 으로 남겨 LLM 판정이 본다
        raw = pick_msg(msgs, "last_assistant") if msgs else ""
        target = ""
    return dict(ds=ds, idx=i, id=str(i), instruction=instr.strip(), obs=obs, obs_kind=cfg.get("obs_kind", "ax"),
                target=target, history=hist, raw_output=raw, prev_obs=[], targets=[], extra=r, cfg=cfg, r1_loose=loose)


def expand_rows(cfg: dict, rows: list[dict]) -> list[dict]:
    """cfg["expand"] 가 있으면 행 하나(대화 · 세션)를 turn × action 마다 한 행으로 펼친다. 없으면 그대로."""
    ex = cfg.get("expand")
    if not ex:
        return rows
    out = []
    for r in rows:
        base = {k: v for k, v in r.items() if k != ex["outer"]}
        prev: list[str] = []
        for ti, t in enumerate(r.get(ex["outer"]) or []):
            inner = t.get(ex["inner"]) or []
            turn = {k: v for k, v in t.items() if k != ex["inner"]}
            for ai, a in enumerate(inner):
                aligned = {k: v[ai] for k, v in turn.items() if isinstance(v, list) and len(v) == len(inner)}
                out.append({**base, "turn": turn, "act": a, "aligned": aligned, "turn_idx": ti, "act_idx": ai,
                            "prev_reprs": "\n".join(prev)})
                prev.append(str(aligned.get("action_reprs", "")))
    return out


def rules_of(cfg: dict, target_type: str = "") -> list[str]:
    rules = cfg.get("rules") or DEFAULT_RULES
    tt = cfg.get("target_type") or target_type
    if tt and tt != "action":   # 12/28: 가치 점수 · 다음 화면 · 변환 결과는 action 이 아니다
        rules = [x for x in rules if x not in ACTION_RULES]
    return [x for x in rules if x not in ACTION_RULES or cfg.get("action")]   # action 설정이 없으면 action 규칙은 판단할 근거가 없다


def preview(step: dict, width: int = 300) -> str:
    """adapter 가 읽은 결과를 사람이 확인하기 쉽게 (stage2 check 가 쓴다)."""
    cut = lambda s: (s[:width] + f"… (+{len(s) - width}자)") if len(s) > width else s
    L = [f"  instruction : {cut(step['instruction']) or '(비어 있음!)'}",
         f"  obs ({step['obs_kind']}, {len(step['obs'])}자): {cut(step['obs'].replace(chr(10), ' ⏎ ')) or '(비어 있음!)'}",
         f"  action      : {cut(step['target']) or '(비어 있음!)'}",
         f"  history {len(step['history'])}개: {cut(' | '.join(step['history'][-3:]))}"]
    return "\n".join(L)

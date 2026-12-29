"""평가 단위 (Phase 2–4, 12/28): Rule v2 와 Judge v2 가 **같은** 원본 · adapter · step 을 보게 하는 공통 단위 생성기.

원본 행 (파일 · 위치) → adapter (row_rules_sim.build_steps, 범용 reader 포함) → 단위 목록.
  T   step 단위 (episode_uid 로 묶음). 출력 · 관찰 · 목표 · 설명 · 결과 (다음 상태) · 이미지 참조 · 출처 라벨을 원형 그대로 둔다.
  E   원본 행 = record 하나. 역할 (raw · pair · annotation · qa) 별 필수 근거 (source · output · question · answer).
  S   record 하나 (평가 유예: 점수 없음, 원본 보존).
각 단위의 input_hash 는 평가에 쓰는 근거만으로 만든다. Rule · Judge · cross-table 은 (step_uid, input_hash) 가 같을 때만 묶는다.
표현 속성 (관찰 · action · reasoning 형태, 플랫폼, 단일/다단계) 은 다양성 분석용 내부 속성이며 사람이 관리하는 분류가 아니다.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import action_parse as ap
import data_loader as dl
import dataset_types as dty
import row_rules_sim as rr
import stage2_adapters as sa
import text_fields as tf

SCHEMA = "units.v1"
EPISODE_KEYS = {"stanfordnlp/nnetnav-live": "id", "johannhartmann/nnetnav-exploration-browseruse": "episode",
                "ckg/AndroidControlParsed-20k": "episode_id", "gui-wm/agentnet-partial-and-fail-v1": "task_id",
                "apurvaga/go-browse-wa": "traj_id", "gui-wm/agentnet-success-v1": "task_id", "vyokky/GUI-360": "execution_id"}
STEP_KEYS = {"johannhartmann/nnetnav-exploration-browseruse": "step", "ckg/AndroidControlParsed-20k": "step_id",
             "gui-wm/agentnet-partial-and-fail-v1": "step", "apurvaga/go-browse-wa": "step_number", "vyokky/GUI-360": "step_id"}
LABEL_KEYS = ("label", "reward", "success", "traj_reward", "judged_behaviour", "verdict", "judge_success", "accepted", "exclude_reason", "recovery")
SOURCE_KEYS = ("html", "raw_html", "cleaned_html", "page", "source", "input", "document", "context", "dom", "view_hierarchy",
               "accessibility_tree", "axtree", "a11y", "screen", "ui", "content", "text", "website_html", "raw")
OUTPUT_KEYS = ("output", "target", "json", "markdown", "clean_text", "labeled_html", "label", "labels", "annotation", "annotations",
               "screen_annotation", "semantic_annotations", "caption", "captions", "summary", "response", "completion", "result", "code",
               "selenium", "extraction", "extracted", "expected")
QUESTION_KEYS = ("question", "query", "instruction", "prompt", "task")
ANSWER_KEYS = ("answer", "answers", "response", "output")
IMG_KEYS = ("image", "image_path", "screenshot", "file_name", "img", "image_file", "screenshot_path", "local_image_path")


def sha(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, default=str, sort_keys=True).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- 데이터셋 문맥

def e_role_of(ds: str, cfg: dict) -> str:
    if cfg.get("e_role"):
        return cfg["e_role"]
    e = dty.get(ds)
    tt = e.get("target_type") or ""
    text = " ".join(str(e.get(k) or "") for k in ("role", "basis", "check"))
    if re.search(r"QA|질문", text):
        return "qa"
    return {"transformation": "pair", "annotation": "annotation"}.get(tt, "raw")


def platform_of(ds: str, entry: dict | None, cfg: dict) -> str:
    if cfg.get("platform"):
        return cfg["platform"]
    if ds in rr.DESKTOP_DATASETS or re.search(r"(?i)desktop|windows|macos|computer-use|cua|agentnet|screen2ax", ds):
        return "desktop"
    cat = (entry or {}).get("category") or ""
    if cat == "gui-agent" or re.search(r"(?i)android|rico|aitz|zoo|mobile|autodroid", ds):
        return "android"
    return "browser" if cat == "browser-use" or cat == "" else cat


E_CONFIG_PATH = Path(__file__).with_name("e_fields.json")
E_CONFIG = {k: v for k, v in json.loads(E_CONFIG_PATH.read_text(encoding="utf-8")).items() if not k.startswith("_")} if E_CONFIG_PATH.exists() else {}


def cfg_of(ds: str) -> dict:
    """T 는 adapters.json, E 는 e_fields.json (12/29). E 를 adapters.json 에 넣으면 기존 Stage 2 가 T adapter 로 볼 수 있어 따로 둔다."""
    return rr.ADAPTERS.get(ds) or E_CONFIG.get(ds) or {}


def context(ds: str, entry: dict | None = None) -> dict:
    cfg = cfg_of(ds)
    typ = dty.type_of(ds)
    tt = cfg.get("target_type") or dty.target_type(ds) or ("action" if typ in ("T", dty.UNCLASSIFIED) else "none")
    return dict(dataset=ds, type=typ, target_type=tt, e_role=e_role_of(ds, cfg) if typ == "E" else None,
                platform=platform_of(ds, entry, cfg), supported=rr.supported(ds), adapter=rr.adapter_source(ds) or None,
                adapter_hash=adapter_hash(ds), obs_type_declared=cfg.get("observation_type"), action_format=cfg.get("action_format"),
                obs_complete=bool(cfg.get("obs_complete")), action_contract=cfg.get("action_contract"), value_scale=cfg.get("value_scale"))


def adapter_hash(ds: str) -> str:
    cfg = rr.ADAPTERS.get(ds)
    if cfg is not None:
        return "cfg:" + sha(cfg)[:10]
    if ds in rr.DATASETS or ds in rr.sr.READERS:
        src = Path(rr.__file__).read_text(encoding="utf-8") + Path(rr.sr.__file__).read_text(encoding="utf-8")
        return "builtin:" + hashlib.sha1(src.encode()).hexdigest()[:10]
    return "none"


# --------------------------------------------------------------------------- 표현 속성 (다양성)

def obs_repr(obs: str, kind: str = "", declared: str | None = None, has_image: bool = False) -> str:
    o = (obs or "").strip()
    if declared and declared not in ("mixed", "unknown") and o:
        return declared
    if not o:
        return "screenshot" if has_image else "none"
    head = o[:3000]
    if kind == "image_ref" or re.fullmatch(r"\S+\.(png|jpe?g|webp)", o, re.I):
        return "screenshot"
    if re.search(r"(?m)^\s*\[\d+\]\s+\w+", head) or re.search(r"(?m)^\s*(RootWebArea|WebArea|button|link|textbox)\b.*'", head):
        return "axtree"
    if re.search(r"resource-id|\"class\"\s*:\s*\"android|android\.widget|<node\b", head):
        return "view_hierarchy"
    if re.search(r"<(html|body|div|span|a|input|button|table|p)\b", head, re.I):
        return "html"
    if head[:1] in "{[":
        return "json"
    if re.search(r"(?m)^#{1,4} \S|^\|.*\|\s*$", head):
        return "markdown"
    if re.search(r"(?m)^\S+\t\S+", head):
        return "table_text"
    if "[SEP]" in head:
        return "sep_text"
    return "natural_language"


def reasoning_form(explanation: str, raw: str) -> str:
    t = (explanation or "").strip()
    if not t:
        return "none"
    if re.search(r"<think>|<thinking>|^\s*(thought|reasoning|think)\s*:", t + "\n" + (raw or "")[:500], re.I | re.M):
        return "tagged"
    return "free_text"


# --------------------------------------------------------------------------- 단위 만들기

def _get(row, key):
    if not key or not isinstance(row, dict):
        return None
    try:
        return sa.get_path(row, key)
    except (KeyError, IndexError, TypeError):
        return None


REASON_KEYS = ("thought", "thoughts", "reasoning", "rationale", "explanation", "think", "analysis", "reason", "plan")


def embedded_explanation(raw: str) -> str:
    """출력 안에 함께 있는 설명: JSON 의 thought · reasoning 키, <think>…</think>, `Thought:` 줄. 형식 표기에 점수를 주지 않고 위치만 찾는다."""
    t = (raw or "").strip()
    if not t:
        return ""
    if t[:1] == "{":
        try:
            d = json.loads(t)
        except ValueError:
            d = None
        if isinstance(d, dict):
            got = [str(d[k]) for k in d if isinstance(k, str) and k.lower() in REASON_KEYS and d[k] not in (None, "", [])]
            return "\n".join(got).strip()
    m = re.search(r"\[Rationale\]\s*(.*?)\s*(?:\[Action\]|\[Score\]|\Z)", t, re.S)   # LangAGI · WebArena 계열 "[Rationale] … [Action]"
    if m and m.group(1).strip():
        return m.group(1).strip()
    m = re.search(r"<think(?:ing)?>(.*?)</think(?:ing)?>", t, re.S | re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"^\s*(?:thought|thoughts|reasoning|think|analysis)\s*:\s*(.+?)(?=^\s*(?:action|answer|code)\s*:|\Z)", t, re.S | re.I | re.M)
    return m.group(1).strip() if m else ""


def _explanation(st: dict, action_text: str) -> str:
    if st.get("explanation"):
        return str(st["explanation"]).strip()
    raw = (st.get("raw_output") or "").strip()
    if not raw:
        return ""
    emb = embedded_explanation(raw)
    if emb or not action_text:
        return emb
    rest = raw.replace(action_text, " ").strip()
    rest = re.sub(r"```[a-z]*\s*```", "", rest).strip()
    return rest if len(rest) > 20 else ""


def _labels(st: dict, row) -> dict:
    out = {}
    meta = st.get("meta") or {}
    for k in LABEL_KEYS:
        v = meta.get(k)
        if v is None and isinstance(row, dict):
            v = row.get(k)
        if v not in (None, "", [], {}):
            out[k] = v if isinstance(v, (int, float, bool)) else str(v)[:200]
    return out


def _images(st: dict, row) -> list[str]:
    meta = st.get("meta") or {}
    out = []
    for k in IMG_KEYS:
        v = meta.get(k) if k in meta else (row.get(k) if isinstance(row, dict) else None)
        if isinstance(v, str) and v and v != dl.HEAVY_MARK and len(v) < 500:
            out.append(v)
        elif isinstance(v, (bytes, dict)) or (isinstance(v, str) and v == dl.HEAVY_MARK):
            out.append("<inline image>")
    return out[:4]


def t_units(ds: str, split: str, rows: list, locs: list, ctx: dict) -> list[dict]:
    steps = rr.build_steps(ds, rows)
    units = []
    for st in steps:
        row = rows[st["src"]]
        rel, pos = locs[st["src"]]
        suid = dl.source_uid(ds, split, rel, pos)
        ti, ai = st.get("turn_idx"), st.get("act_idx")
        step_uid = suid + (f"#t{ti}a{ai}" if ti is not None else f"#s{st['sub']}" if st["n_sub"] > 1 else "")
        meta = st.get("meta") or {}
        ep_val = meta.get("episode")
        if ep_val is None:
            ep_val = _get(row, EPISODE_KEYS.get(ds))
        if st["n_sub"] > 1:
            ep_uid, step_index = suid, st["sub"]
        elif ep_val not in (None, ""):
            ep_uid = f"{ds}|{split}|ep:{ep_val}"
            sv = meta.get("step")
            sv = _get(row, STEP_KEYS.get(ds)) if sv is None else sv
            try:
                step_index = float(sv) if sv is not None else None
            except (TypeError, ValueError):
                step_index = None
        else:
            ep_uid, step_index = None, 0
        tt = ctx["target_type"]
        target = (st.get("target") or "").strip()
        raw = (st.get("raw_output") or "").strip()
        # T/action: 학습 출력은 assistant 출력 전체다. action 위치를 정한 설정이 없으면 출력 전체를 parser 에 준다 (마지막 줄 추정 안 함)
        action_text = target or (raw if tt in ("action",) else "")
        expl = _explanation(st, target)
        imgs = _images(st, row)
        u = dict(schema=SCHEMA, dataset=ds, kind="T", unit="step", split=split, source_uid=suid, step_uid=step_uid, episode_uid=ep_uid,
                 src_file=rel, src_pos=pos, sub=st["sub"], n_sub=st["n_sub"], turn_idx=ti, act_idx=ai, step_index=step_index,
                 target_type=tt, platform=ctx["platform"],
                 instruction=st.get("instruction") or "", obs=st.get("obs") or "", obs_kind=st.get("obs_kind") or "",
                 output=target or raw, action_text=action_text, raw_output=raw, explanation=expl,
                 history=[str(h) for h in (st.get("history") or [])], result=meta.get("result"),
                 meta={k: v for k, v in meta.items() if k not in ("result",)}, labels=_labels(st, row), images=imgs,
                 adapter=ctx["adapter"], adapter_hash=ctx["adapter_hash"],
                 hold=st.get("hold") or (("adapter 오류: " + st["adapt_error"]) if st.get("adapt_error") else None),
                 adapt_error=bool(st.get("adapt_error")))
        u["obs_repr"] = obs_repr(u["obs"], u["obs_kind"], ctx.get("obs_type_declared"), bool(imgs))
        p = ap.parse(action_text, ctx.get("action_format")) if tt == "action" and action_text else None
        u["action_repr"] = (p.get("format") if p and p["status"] == "parsed" else "unknown") if p else ("none" if tt == "action" else tt)
        u["reasoning_form"] = reasoning_form(expl, raw)
        u["input_hash"] = sha(u["instruction"], u["obs"], u["output"], u["explanation"], u["result"], u["history"][-5:], u["meta"])
        units.append(u)
    # episode 안 순서 · 단일/다단계
    by_ep = {}
    for u in units:
        if u["episode_uid"]:
            by_ep.setdefault(u["episode_uid"], []).append(u)
    for ep, L in by_ep.items():
        for u in L:
            u["layout"] = "multi" if len(L) > 1 else "single"
    for u in units:
        u.setdefault("layout", "single")
    return units


def _first(row: dict, keys, used=()):
    for k in keys:
        for rk in row:
            if rk in used:
                continue
            if rk.lower() == k or rk.lower().endswith("_" + k) or rk.lower().startswith(k + "_"):
                v = row[rk]
                if v not in (None, "", [], {}):
                    return rk, sa._text(v)
    return None, ""


def e_fields(row, ctx: dict, cfg: dict) -> dict:
    """E 역할별 필수 근거. adapters.json "e_fields" 가 있으면 그것, 없으면 열 이름 · 메시지 역할로 찾는다 (못 찾으면 빈 값 → 근거 부족)."""
    if not isinstance(row, dict):
        return dict(source=sa._text(row), output="", question="", answer="", found={})
    spec = cfg.get("e_fields") or {}
    found = {}
    out = {}
    if spec:
        for k, sp in spec.items():
            v = sa.extract(sp, row, sa.messages_of(row, cfg["messages"]) if cfg.get("messages") else []) if sp else ""   # "" = 이 역할 글 없음 (이미지 등)
            out[k] = "\n".join(map(str, v)) if isinstance(v, list) else v
            found[k] = "config"
    else:
        plan = tf.plan_auto([row])
        if plan["mode"] == "messages":
            t = tf.texts_of(row, plan)
            user, asst = t.get("user", ""), t.get("assistant", "")
            out = dict(source=user, output=asst, question=user, answer=asst)
            found = dict(source="messages:user", output="messages:assistant", question="messages:user", answer="messages:assistant")
        else:
            used = []
            for name, keys in (("question", QUESTION_KEYS), ("answer", ANSWER_KEYS), ("output", OUTPUT_KEYS), ("source", SOURCE_KEYS)):
                if ctx.get("e_role") != "qa" and name in ("question", "answer"):
                    continue
                k, v = _first(row, keys, used)
                if k:
                    used.append(k)
                    found[name] = k
                out[name] = v
            if not out.get("source"):   # 원문 열 이름을 못 찾으면 가장 긴 글 열 (남은 것 중)
                rest = [(len(sa._text(row[k])), k) for k in row if k not in used and isinstance(row[k], (str, list, dict))]
                if rest:
                    n, k = max(rest)
                    if n > 0:
                        out["source"], found["source"] = sa._text(row[k]), k + " (가장 긴 열)"
    for k in ("source", "output", "question", "answer"):
        out.setdefault(k, "")
    out["found"] = found
    return out


def e_units(ds: str, split: str, rows: list, locs: list, ctx: dict) -> list[dict]:
    cfg = cfg_of(ds)
    units = []
    for i, row in enumerate(rows):
        rel, pos = locs[i]
        suid = dl.source_uid(ds, split, rel, pos)
        f = e_fields(row, ctx, cfg) if ctx["type"] == "E" else dict(source="", output="", question="", answer="", found={})
        texts = {}
        if isinstance(row, dict):
            plan = tf.plan_auto([row])
            texts = tf.texts_of(row, plan)
        imgs = _images({}, row)
        u = dict(schema=SCHEMA, dataset=ds, kind=ctx["type"], unit="record", split=split, source_uid=suid, step_uid=suid, episode_uid=None,
                 src_file=rel, src_pos=pos, target_type=ctx["target_type"], e_role=ctx.get("e_role"), platform=ctx["platform"],
                 source=f["source"], output=f["output"], question=f["question"], answer=f["answer"], fields_found=f["found"],
                 texts={k: v for k, v in texts.items()}, images=imgs, adapter=ctx["adapter"], adapter_hash=ctx["adapter_hash"],
                 hold=None, layout="single")
        u["obs_repr"] = obs_repr(u["source"] or "\n".join(texts.values()), "", ctx.get("obs_type_declared"), bool(imgs))
        u["action_repr"] = "none"
        u["reasoning_form"] = "none"
        u["input_hash"] = sha(u["source"], u["output"], u["question"], u["answer"], sorted(texts.items()))
        units.append(u)
    return units


def build(entry: dict, split: str, rows: list, locs: list) -> tuple[dict, list[dict]]:
    ds = entry["id"]
    ctx = context(ds, entry)
    if ctx["type"] in ("T", dty.UNCLASSIFIED) and ctx["supported"]:
        return ctx, t_units(ds, split, rows, locs, ctx)
    if ctx["type"] in ("E", "S"):
        return ctx, e_units(ds, split, rows, locs, ctx)
    return ctx, []


def strip_heavy(u: dict, n: int = 400) -> dict:
    """출력 파일용: 긴 근거 글은 잘라서 (원본은 source_uid 로 다시 읽는다)."""
    out = dict(u)
    for k in ("instruction", "obs", "output", "action_text", "raw_output", "explanation", "source", "question", "answer"):
        v = out.get(k)
        if isinstance(v, str) and len(v) > n:
            out[k] = v[:n] + f" … (+{len(v) - n:,}자)"
            out[k + "_chars"] = len(v)
        elif isinstance(v, str):
            out[k + "_chars"] = len(v)
    if isinstance(out.get("result"), str) and len(out["result"]) > n:
        out["result"] = out["result"][:n] + " …"
    out["history"] = [h[:120] for h in (out.get("history") or [])[-5:]]
    if out.get("texts"):
        out["texts"] = {k: (v[:200] + " …" if len(v) > 200 else v) for k, v in out["texts"].items()}
    return out

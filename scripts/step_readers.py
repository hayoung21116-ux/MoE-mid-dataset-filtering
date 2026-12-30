"""데이터셋 전용 step reader — Stage 2 규칙 (row_rules_sim.adapt) 과 Stage 3 LLM 판정이 같이 쓴다 (12/28).

예전에는 go-browse-wa 의 페이지 · 출력을 Stage 3 만 읽고 (stage3_traj.gobrowse_step) Stage 2 는 못 읽어,
같은 행을 Rule 과 Judge 가 다르게 해석했다. 이제 adapt() 가 이 함수를 부르고 Stage 3 도 adapt() 를 쓴다.

반환: dict(instruction, obs, obs_kind, raw_output, history, target) 일부 또는 None (못 읽음 → 평가 보류).
Judge 용 context 축약 · prompt 구성은 여기서 하지 않는다 (stage3_traj.build_traj_request).
"""
from __future__ import annotations

import json
import re


def _json(v):
    if isinstance(v, str) and v[:1] in "{[":
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v


def gobrowse_step(row) -> dict | None:
    """apurvaga/go-browse-wa: step_data.prompt 의 user 메시지 (# 절) + completion. 긴 '# Action Space' 설명은 뺀다."""
    sd = _json(row.get("step_data")) if isinstance(row, dict) else None
    if not isinstance(sd, dict):
        return None
    try:
        u = next(m["content"] for m in sd["prompt"] if m.get("role") == "user")
        out = sd["completion"][0]["content"]
    except Exception:
        return None
    sec = {m.group(1).strip(): m.end() for m in re.finditer(r"^# (.+)$", u, re.M)}

    def part(name):
        if name not in sec:
            return ""
        a = sec[name]
        b = min([v - len(k) - 3 for k, v in sec.items() if v > a] or [len(u)])
        return u[a:b].strip()
    m = re.search(r"```\s*([a-z_]+\(.*?\))\s*```", out, re.S)
    return dict(instruction=part("Goal"), obs=part("Current page Accessibility Tree"), obs_kind="ax", raw_output=out,
                target=m.group(1).strip() if m else "",
                history=[h for h in part("History of past actions").split("\n\n") if h.strip()])


def agentnet_step(row) -> dict | None:
    """gui-wm/agentnet-*: 평평한 step 행 (instruction · before_a11y_txt · action_pyautogui · action_nl).
    관찰은 a11y 표 (탭 구분 텍스트). 한 행 안에 steps 목록이 있는 예전 형식은 읽지 않는다 (None → 평가 보류)."""
    if not isinstance(row, dict) or not row.get("action_pyautogui"):
        return None
    obs = row.get("before_a11y_txt") or row.get("before_awb_txt") or ""
    act = str(row.get("action_pyautogui") or "")
    nl = str(row.get("action_nl") or "")
    return dict(instruction=str(row.get("instruction") or row.get("user_task_description") or "").strip(),
                obs=obs if isinstance(obs, str) else "", obs_kind="text", target=act,
                raw_output=act + (f"\n# {nl}" if nl else ""), history=[])


PATH_ONLY = re.compile(r"(?:[A-Za-z]:\\|/|\\\\)[^\n]{0,400}\.(?:json|html?|png|jpe?g|txt|xml)")   # 내용 없이 파일 경로 하나
WEBSHOP_TASK = re.compile(r"Instruction:\s*\[SEP\]\s*(.*?)\s*\[SEP\]", re.S)
ACK = re.compile(r"(?i)(ok|okay|sure|understood|got it|alright)[.!]?")
ADC_ACTIONS = ("api_action", "code_action", "message_action")
ADC_OBS = ("web_observation", "text_observation", "image_observation")


def adc_steps(row) -> list[dict] | None:
    """neulab/agent-data-collection (후보, 12/28 — 실제 행으로 확인 전): `content` = 관찰 · action 이 번갈아 나오는 목록
    (`class_` = text_observation · web_observation · api_action · message_action …). action 마다 step 하나:
    그 앞의 마지막 관찰 = obs, 첫 user 텍스트 = 과제, 앞선 action 들 = history. 웹 관찰이 없으면 텍스트 관찰을 쓴다."""
    items = _json(row.get("content")) if isinstance(row, dict) else None
    if (not isinstance(items, list) or not items) and isinstance(row, dict) and row.get("conversations"):
        # 12/29 peek-1229: full_sft_openhands.jsonl 등은 `content` 가 아니라 OpenHands 대화 (`conversations`, <function=…>) → 대화 reader
        return chat_steps(row, {"messages": "conversations"})
    if not isinstance(items, list) or not items:
        return None
    task, last_obs, kind, hist, out, task_set = "", "", "text", [], [], False
    for it in items:
        if not isinstance(it, dict):
            continue
        c = re.sub(r"(?<!^)(?=[A-Z])", "_", str(it.get("class_") or it.get("class") or it.get("type") or "")).lower().replace("__", "_")
        c = {"textobservation": "text_observation", "webobservation": "web_observation", "imageobservation": "image_observation",
             "apiaction": "api_action", "codeaction": "code_action", "messageaction": "message_action"}.get(c.replace("_", ""), c)
        if c in ADC_OBS:
            if c == "web_observation":
                last_obs = str(it.get("axtree") or it.get("html") or it.get("content") or it.get("url") or "")
                kind = "ax" if it.get("axtree") else "html" if it.get("html") else "text"
            elif c == "image_observation":   # 12/28 Phase 2: 이미지 관찰도 관찰로 (경로 · 내용 참조). 없으면 빈 관찰이 아니라 이미지 참조
                last_obs, kind = str(it.get("content") or it.get("image") or it.get("path") or "[image]"), "image_ref"
            else:
                txt = str(it.get("content") or "")
                if not task and str(it.get("source") or "user") == "user":
                    task = txt
                m = WEBSHOP_TASK.search(txt)
                if m and not task_set:   # 12/29: 첫 user 글은 역할 소개 ("You are web shopping…"), 과제는 WebShop 화면의 Instruction
                    task, task_set = m.group(1).strip(), True
                last_obs, kind = txt, "text"
        elif c in ADC_ACTIONS:
            if c == "api_action":
                act = f"{it.get('function')}({json.dumps(it.get('kwargs') or {}, ensure_ascii=False)})"
            else:
                act = str(it.get("content") or it.get("code") or "")
            thought = str(it.get("description") or "")
            if c == "message_action" and ACK.fullmatch(act.strip()):   # 12/29: 역할 소개에 답한 "Ok." 는 행동이 아님 → step 아님 (원본 그대로)
                continue
            out.append(dict(instruction=task, obs=last_obs, obs_kind=kind, target=act, history=list(hist),
                            raw_output=(thought + "\n" if thought else "") + act))
            hist.append(act)
    return out or None


# --------------------------------------------------------------------------- 범용 reader (Phase 2, 12/28)
# adapters.json 의 "reader": "<이름>" 으로 고른다. 데이터셋 이름에 묶이지 않아 같은 꼴의 새 데이터셋도 설정 한 줄로 붙는다.
ROLE_N = {"human": "user", "gpt": "assistant", "bot": "assistant", "model": "assistant", "function": "tool", "observation": "tool",
          "ipython": "tool", "environment": "tool", "env": "tool"}


def _msgs(row, key):
    import stage2_adapters as sa
    try:
        v = sa.get_path(row, key)
    except (KeyError, IndexError, TypeError):
        return None
    v = _json(v)
    if not isinstance(v, list):
        return None
    out = []
    for m in v:
        if not isinstance(m, dict):
            continue
        role = str(next((m[k] for k in ("role", "from", "speaker") if k in m), "")).lower()
        role = ROLE_N.get(role, role)
        c = sa._text(next((m[k] for k in ("content", "value", "text") if k in m), ""))
        tc = m.get("tool_calls") or m.get("function_call")
        out.append(dict(role=role, content=c, tool=json.dumps(tc, ensure_ascii=False, default=str) if tc else ""))
    return out


def chat_steps(row, cfg: dict) -> list[dict] | None:
    """대화 (messages · conversations) 한 행 = episode. assistant 발화마다 step 하나.
    관찰 = 그 앞의 마지막 tool 응답 또는 user 발화 (첫 user 는 과제 + 첫 화면일 수 있다). action = tool call 이 있으면 그것,
    없으면 assistant 글 (형식은 action_parse 가 읽는다). 설명 = tool call 이 있을 때의 assistant 글.
    설정: messages (열), instruction (spec, 없으면 첫 user), obs_kind, only_tool_calls (true 면 tool call 없는 발화는 마지막 것만)."""
    import stage2_adapters as sa
    M = _msgs(row, cfg.get("messages", "messages"))
    if not M:
        return None
    first_user = next((m["content"] for m in M if m["role"] == "user"), "")
    instr = (sa.extract(cfg["instruction"], row, []) if cfg.get("instruction") else "") or first_user   # 12/30: 설정으로 못 찾으면 첫 user (AgentBank: mind2web 만 Task: 줄)
    if isinstance(instr, list):
        instr = "\n".join(map(str, instr))
    last_obs, hist, out = first_user, [], []
    asst = [i for i, m in enumerate(M) if m["role"] == "assistant"]
    for i, m in enumerate(M):
        if m["role"] in ("tool", "user") and i > 0:
            last_obs = m["content"]
        if m["role"] != "assistant":
            continue
        act = m["tool"] or m["content"]
        if cfg.get("only_tool_calls") and not m["tool"] and i != asst[-1]:
            continue
        out.append(dict(instruction=str(instr or "").strip(), obs=last_obs, obs_kind=cfg.get("obs_kind", "text"), target=act,
                        raw_output=((m["content"] + "\n") if m["tool"] and m["content"] else "") + act, history=list(hist),
                        explanation=m["content"] if m["tool"] else ""))
        hist.append(act[:500])
    return out or None


AITW_ACT = {3: "type", 4: "dual_point", 5: "back", 6: "home", 7: "enter", 10: "stop", 11: "stop", 1: "wait", 0: "wait"}


def aitw_step(row, cfg: dict) -> dict | None:
    """Android-in-the-Wild 계열 step 행 (AitZ 등): result_action_type (숫자) · result_touch_yx / result_lift_yx (정규화 [y, x]) ·
    result_action_text · image_path · ui_text/ui_types/ui_positions (화면 요소). 좌표는 [x, y] 로 바꿔 coords 에 둔다 (원본 yx 보존)."""
    if not isinstance(row, dict) or "result_action_type" not in row:
        return None
    def yx(v):
        v = _json(v)
        return [float(v[1]), float(v[0])] if isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v) else None
    try:
        t = int(row.get("result_action_type"))
    except (TypeError, ValueError):
        t = None
    kind = AITW_ACT.get(t, str(row.get("result_action_type")))
    touch, lift = yx(row.get("result_touch_yx")), yx(row.get("result_lift_yx"))
    act = {"action": kind}
    if kind == "dual_point" and touch:
        tap = not lift or max(abs(p - q) for p, q in zip(touch, lift)) < 0.04   # 손 뗀 위치가 거의 같으면 tap, 아니면 swipe
        act = {"action": "click", "coordinate": touch} if tap else {"action": "swipe", "coordinate": touch + lift}
    if row.get("result_action_text"):
        act["text"] = row["result_action_text"]
    ui = [_json(row.get(k)) for k in ("ui_types", "ui_text", "ui_positions")]
    obs = ""
    if all(isinstance(x, list) for x in ui) and ui[0]:
        obs = "\n".join(f"{a}\t{b}\t{c}" for a, b, c in zip(*ui))
    obs = obs or str(row.get("coat_screen_desc") or "")
    return dict(instruction=str(row.get("instruction") or "").strip(), obs=obs, obs_kind="text",
                target=json.dumps(act, ensure_ascii=False), raw_output=json.dumps(act, ensure_ascii=False),
                explanation=str(row.get("coat_action_think") or ""), history=[],
                meta=dict(image=row.get("image_path"), coord_axis="yx→xy", coord_system="normalized",
                          result=row.get("coat_action_result"), episode=row.get("episode_id"), step=row.get("step_id")))


def events_steps(row, cfg: dict) -> list[dict] | None:
    """이벤트 기록 한 행 = episode (events 목록, 화면 · DOM 참조 목록). event 마다 step. 화면 목록이 event 수와 같으면 짝짓는다.
    설정: events (열, 기본 events) · instruction (spec) · screens (열) · dom (열) ·
    skip_actions (12/29: 행동이 아닌 저수준 event, 예: 마우스 move) · obs_from_event (event 안 관찰 key, 예: accessibility_tree)."""
    import stage2_adapters as sa
    ev = _json(row.get(cfg.get("events", "events"))) if isinstance(row, dict) else None
    if not isinstance(ev, list) or not ev:
        return None
    instr = sa.extract(cfg["instruction"], row, []) if cfg.get("instruction") else ""
    screens = _json(row.get(cfg.get("screens", "screenshots")))
    screens = screens if isinstance(screens, list) and len(screens) == len(ev) else None
    dom = row.get(cfg.get("dom", "dom_snaps_file"))
    skip = {str(x).lower() for x in cfg.get("skip_actions") or []}
    okey = cfg.get("obs_from_event")
    out, hist, last_tree, last_ref = [], [], "", ""
    for k, e in enumerate(ev):
        if isinstance(e, dict) and okey and e.get(okey):
            last_tree = e[okey] if isinstance(e[okey], str) else json.dumps(e[okey], ensure_ascii=False, default=str)
            if PATH_ONLY.fullmatch(last_tree.strip()):   # 12/29 Judge 시험: psai 의 tree 는 내용이 아니라 녹화 PC 의 파일 경로 → 관찰 아님 (참조로만)
                last_ref, last_tree = last_tree.strip(), ""
        if isinstance(e, dict) and str(e.get("action") or e.get("type") or "").lower() in skip:
            continue
        ev_ = {x: y for x, y in e.items() if x != okey} if isinstance(e, dict) and okey else e
        act = json.dumps(ev_, ensure_ascii=False, default=str)[:2000] if not isinstance(ev_, str) else ev_
        img = screens[k] if screens else None
        obs, kind = (str(img), "image_ref") if img else (last_tree, "ax") if last_tree else ("", "text")
        out.append(dict(instruction=str(instr or "").strip(), obs=obs, obs_kind=kind,
                        target=act, raw_output=act, history=list(hist), meta=dict(image=img, dom=dom, obs_ref=last_ref or None)))
        hist.append(act[:300])
    return out


GENERIC = {"chat_steps": chat_steps, "aitw_step": aitw_step, "events_steps": events_steps}


READERS = {"apurvaga/go-browse-wa": gobrowse_step,
           "gui-wm/agentnet-success-v1": agentnet_step, "gui-wm/agentnet-partial-and-fail-v1": agentnet_step,
           "neulab/agent-data-collection": adc_steps}
CANDIDATES = {"neulab/agent-data-collection"}   # 검증 전 (adapter_validate --candidates 로만 씀)
RULES = {"neulab/agent-data-collection": ["B1", "B6", "B7", "B8", "B9"]}   # READERS 중 내장 PLAN 이 없는 데이터셋에 걸 규칙

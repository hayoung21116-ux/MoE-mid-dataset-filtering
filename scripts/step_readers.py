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


ADC_ACTIONS = ("api_action", "code_action", "message_action")
ADC_OBS = ("web_observation", "text_observation", "image_observation")


def adc_steps(row) -> list[dict] | None:
    """neulab/agent-data-collection (후보, 12/28 — 실제 행으로 확인 전): `content` = 관찰 · action 이 번갈아 나오는 목록
    (`class_` = text_observation · web_observation · api_action · message_action …). action 마다 step 하나:
    그 앞의 마지막 관찰 = obs, 첫 user 텍스트 = 과제, 앞선 action 들 = history. 웹 관찰이 없으면 텍스트 관찰을 쓴다."""
    items = _json(row.get("content")) if isinstance(row, dict) else None
    if not isinstance(items, list) or not items:
        return None
    task, last_obs, kind, hist, out = "", "", "text", [], []
    for it in items:
        if not isinstance(it, dict):
            continue
        c = str(it.get("class_") or it.get("class") or "")
        if c in ADC_OBS:
            if c == "web_observation":
                last_obs = str(it.get("axtree") or it.get("html") or it.get("content") or "")
                kind = "ax" if it.get("axtree") else "html"
            else:
                txt = str(it.get("content") or "")
                if not task and str(it.get("source") or "user") == "user":
                    task = txt
                last_obs, kind = txt, "text"
        elif c in ADC_ACTIONS:
            if c == "api_action":
                act = f"{it.get('function')}({json.dumps(it.get('kwargs') or {}, ensure_ascii=False)})"
            else:
                act = str(it.get("content") or it.get("code") or "")
            thought = str(it.get("description") or "")
            out.append(dict(instruction=task, obs=last_obs, obs_kind=kind, target=act, history=list(hist),
                            raw_output=(thought + "\n" if thought else "") + act))
            hist.append(act)
    return out or None


READERS = {"apurvaga/go-browse-wa": gobrowse_step,
           "gui-wm/agentnet-success-v1": agentnet_step, "gui-wm/agentnet-partial-and-fail-v1": agentnet_step,
           "neulab/agent-data-collection": adc_steps}
CANDIDATES = {"neulab/agent-data-collection"}   # 검증 전 (adapter_validate --candidates 로만 씀)
RULES = {"neulab/agent-data-collection": ["B1", "B6", "B7", "B8", "B9"]}   # READERS 중 내장 PLAN 이 없는 데이터셋에 걸 규칙

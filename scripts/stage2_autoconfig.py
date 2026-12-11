"""adapter 가 없는 데이터셋의 adapters.json 항목을 열 이름 · 값 모양으로 추정해 만든다.

추정은 틀릴 수 있어서, 만든 항목을 표본 행에 실제로 돌려 본 뒤에만 쓴다:
  ok      instruction · obs 가 표본 행의 90% 이상에서 비어 있지 않고, obs 에서 AXTree 또는 HTML 표식이 나옴
          (action 이 읽히면 action 도 넣는다 → R1 이 걸린다)  → 자동으로 점수에 쓴다
  review  일부만 읽힘 → 항목은 만들지만 자동으로는 쓰지 않는다 (사람이 확인하고 adapters.json 에 옮김)
  skip    관찰(AXTree · HTML)이 어느 열에도 없음, 또는 행이 dict 가 아님 → trajectory 데이터가 아닐 가능성 (제외 후보)

판단 근거는 항상 `_auto` 필드(상태 · 읽힌 비율 · 이유)로 항목에 같이 남긴다.
"""
from __future__ import annotations

import json
import re

import stage2_adapters as sa

# 관찰 표식 (stage1_dataset_gates.OBS_MARK 와 같은 기준. AXTree · HTML 만 R2 · R6 · R8 이 읽을 수 있다)
OBS_PATS = {"ax": r"\[\d+\]\s+[A-Za-z]+\s+'|RootWebArea", "html": r"<(?:html|body|div|button|input|a)\b[^>]*>"}
INSTR_COLS = ("instruction", "task", "objective", "goal", "intent", "problem", "query", "question", "confirmed_task",
              "user_task_description", "task_description", "high_level_goal")
ACTION_COLS = ("action", "output", "response", "target", "solution", "next_action", "operation", "completion",
               "target_action_reprs", "ui_tars_call")
INSTR_LABELS = ("OBJECTIVE", "Objective", "User objective", "Task Instruction", "Instruction", "Goal", "Task", "Intent")
OBS_LABELS = ("OBSERVATION", "Observation", "Current observation", "Current web page accessibility tree",
              "Current page", "Accessibility tree", "Page content")
OBS_END = r"(?=\n\s*(?:URL|OBJECTIVE|Objective|PREVIOUS ACTIONS|HISTORY_ACTION|HISTORY|Previous Actions|Task|Goal)\s*:|\Z)"
SAMPLE = 30
OK_RATE = 0.9      # ok 로 자동 사용하는 최소 비율
CAND_RATE = 0.6    # 후보를 만들 때 라벨이 맞아야 하는 최소 비율 (최종 판단은 OK_RATE 로)


def _rate(vals) -> float:
    vals = list(vals)
    return sum(bool(v) for v in vals) / len(vals) if vals else 0.0


def _obs_kind(texts: list[str]) -> str | None:
    best = None
    for kind, pat in OBS_PATS.items():
        n = sum(bool(re.search(pat, t)) for t in texts)
        if n / max(1, len(texts)) >= 0.8 and (best is None or n > best[1]):
            best = (kind, n)
    return best[0] if best else None


def _messages_col(rows: list[dict]) -> str | None:
    for k, v in rows[0].items():
        if isinstance(v, list) and v and isinstance(v[0], dict) and any(x in v[0] for x in sa.ROLE_KEYS):
            return k
    return None


def _str_cols(rows: list[dict]) -> list[str]:
    return [k for k, v in rows[0].items() if isinstance(v, str)]


def _decoded(v) -> str:
    """JSON 으로 한 번 감싼 문자열("\"...\"")이면 풀어서."""
    if isinstance(v, str) and v[:1] == '"':
        try:
            d = json.loads(v)
            return d if isinstance(d, str) else v
        except ValueError:
            return v
    return v if isinstance(v, str) else ""


def _try(cfg: dict, rows: list[dict]) -> dict:
    """항목 cfg 를 표본 행에 돌려 읽힌 비율을 잰다."""
    steps = []
    for i, r in enumerate(rows):
        try:
            steps.append(sa.adapt_row("x", cfg, i, r))
        except Exception:
            steps.append(None)
    ok = [s for s in steps if s]
    n = len(rows)
    kind = cfg.get("obs_kind", "ax")
    return dict(
        instruction=sum(bool(s["instruction"]) for s in ok) / n,
        obs=sum(bool(s["obs"]) and bool(re.search(OBS_PATS[kind], s["obs"])) for s in ok) / n,
        action=sum(bool(s["target"]) for s in ok) / n,
        errors=n - len(ok))


def propose(ds: str, rows: list[dict]) -> dict:
    """(상태, 항목, 읽힌 비율, 이유) 를 돌려준다. rows 는 앞쪽 표본 행."""
    rows = [r for r in rows[:SAMPLE] if isinstance(r, dict)]
    if not rows:
        return dict(status="skip", entry=None, stats={}, reasons=["행이 dict 가 아니거나 없음"])
    reasons, cands = [], []
    mcol = _messages_col(rows)

    # ---- chat 형식
    if mcol:
        msgs = [sa.messages_of(r, mcol) for r in rows]
        last_user = [sa.pick_msg(m, "last_user") for m in msgs]
        kind = _obs_kind(last_user)
        if not kind:
            reasons.append(f"messages 열 '{mcol}' 의 마지막 user 메시지에서 AXTree · HTML 표식을 못 찾음")
        else:
            obs_spec = {"msg": "last_user"}
            for lab in OBS_LABELS:  # 관찰 구간이 라벨로 나뉘어 있으면 그 구간만 쓴다
                rx = rf"(?:^|\n)\s*{re.escape(lab)}\s*:\s*(.*?){OBS_END}"
                if sum(bool(re.search(rx, t, re.S)) for t in last_user) / len(rows) >= CAND_RATE:
                    obs_spec = {"msg": "last_user", "regex": rx, "flags": "s"}
                    break
            instr_specs = []
            for who in ("last_user", "first_user", "system"):
                txt = [sa.pick_msg(m, who) for m in msgs]
                for lab in INSTR_LABELS:
                    rx = rf"(?:^|\n)\s*{re.escape(lab)}\s*:\s*(.*?)(?=\n\s*\n|\n[A-Z][A-Za-z_ ]{{1,40}}:|\Z)"
                    if sum(bool(re.search(rx, t, re.S)) for t in txt) / len(rows) >= CAND_RATE:
                        instr_specs.append({"msg": who, "regex": rx, "flags": "s"})
            instr_specs += [c for c in INSTR_COLS if c in rows[0] and isinstance(rows[0][c], str)]
            asst = [sa.pick_msg(m, "last_assistant") for m in msgs]
            act_specs = [None]
            if sum("</think>" in t for t in asst) / len(rows) >= 0.9:
                act_specs = [{"msg": "last_assistant", "regex": r"</think>\s*(.*)$", "flags": "s"}]
            elif sum(bool(re.search(r"```[^`]+?```\s*$", t, re.S)) for t in asst) / len(rows) >= 0.9:
                act_specs = [{"msg": "last_assistant", "regex": r"```[a-z]*\s*([^`]+?)```\s*$", "flags": "s"}, None]
            for ins in instr_specs:
                for act in act_specs:
                    c = {"messages": mcol, "obs_kind": kind, "instruction": ins, "obs": obs_spec}
                    if act:
                        c["action"] = act
                    cands.append(c)

    # ---- flat 형식: 열마다 따로
    else:
        scols = _str_cols(rows)
        texts = {c: [_decoded(r.get(c)) for r in rows] for c in scols}
        obs_cols = [(c, _obs_kind(t)) for c, t in texts.items() if _obs_kind(t)]
        if not obs_cols:
            reasons.append("문자열 열 어디에도 AXTree · HTML 표식이 없음")
        else:
            oc, kind = max(obs_cols, key=lambda x: sum(len(v) for v in texts[x[0]]))
            ospec = {"path": oc, "json_decode": True} if any(rows[0].get(oc, "")[:1] == '"' for _ in [0]) else oc
            ins_cols = [c for c in INSTR_COLS if c in scols and c != oc]
            act_cols = [c for c in ACTION_COLS if c in scols and c != oc] + [None]
            for ic in ins_cols:
                for ac in act_cols:
                    c = {"obs_kind": kind, "instruction": ic, "obs": ospec}
                    if ac:
                        c["action"] = ac
                    cands.append(c)
            if not ins_cols:
                reasons.append("instruction 으로 볼 열(task · goal · objective 등)이 없음")

    if not cands:
        status = "skip" if any("표식" in x for x in reasons) else "review"
        return dict(status=status, entry=None, stats={}, reasons=reasons or ["후보를 못 만듦"])

    # ---- 후보를 표본에 돌려 가장 잘 읽히는 것을 고른다 (action 이 읽히는 후보를 우선)
    scored = []
    for c in cands:
        st = _try(c, rows)
        scored.append((min(st["instruction"], st["obs"]) , st["action"] if c.get("action") else -1, st, c))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    _, _, st, best = scored[0]
    if best.get("action") and st["action"] < OK_RATE:
        no_act = [x for x in scored if not x[3].get("action") and x[0] >= scored[0][0]]
        if no_act:  # action 설정이 불안정하면 빼고 (R1 은 안 건다) 나머지만 쓴다
            _, _, st, best = no_act[0]
            reasons.append("action 을 안정적으로 못 읽어 action 설정은 뺌 (R1 안 걸림)")
    ok = st["instruction"] >= OK_RATE and st["obs"] >= OK_RATE and st["errors"] == 0
    if not ok:
        reasons.append(f"읽힌 비율 부족: instruction {st['instruction']:.0%}, obs {st['obs']:.0%}")
    status = "ok" if ok else "review"
    entry = dict(best)
    entry["_auto"] = dict(status=status, rows_tried=len(rows), instruction_rate=round(st["instruction"], 2),
                          obs_rate=round(st["obs"], 2), action_rate=round(st["action"], 2) if entry.get("action") else None,
                          reasons=reasons)
    return dict(status=status, entry=entry, stats=st, reasons=reasons)


def report_md(results: dict) -> str:
    icon = {"ok": "✅ 자동 사용", "review": "🔍 확인 필요", "skip": "⏭ 제외 후보"}
    L = ["# adapter 자동 추정 결과", "",
         "`ok` 만 점수에 씁니다. `review` 는 항목을 확인하고 adapters.json 에 옮기세요. `skip` 은 관찰(AXTree · HTML)이 없어 trajectory 데이터가 아닐 가능성이 큽니다.", "",
         "| 데이터셋 | 상태 | instruction | obs | action | 메모 |", "|---|---|---|---|---|---|"]
    for ds, r in sorted(results.items(), key=lambda x: (x[1]["status"], x[0])):
        e = (r["entry"] or {}).get("_auto") or {}
        pc = lambda v: "" if v is None else f"{v:.0%}"
        L.append(f"| {ds} | {icon[r['status']]} | {pc(e.get('instruction_rate'))} | {pc(e.get('obs_rate'))} | {pc(e.get('action_rate'))} | {'; '.join(r['reasons'])[:160]} |")
    return "\n".join(L) + "\n"

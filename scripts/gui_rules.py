"""GUI agent 규칙 G1–G13 (12/23 하영님 요청: "R 과 겹쳐도 GUI 는 G 규칙만 따로").

GUI 데이터는 R 규칙 대신 이 G 규칙으로 본다. 겹치는 규칙은 R 의 판정 코드를 그대로 쓰고 이름만 G 로 붙인다.

| G | 무엇 | 같은 R |
|---|---|---|
| G1 | action 형식 | B1 |
| G2 | action 의 대상 컨트롤이 화면 목록에 있다 | B2-d |
| G3 | 대상이 맞다 (이름 있음 · 글이 같음 · 입력칸에 입력) | B2-b |
| G4 | 클릭 좌표가 맞다 (대상 상자 안 · 화면 안 · 상자 크기 · 좌표계) | — |
| G5 | 화면 정보(트리 · 컨트롤 목록)가 있다 | — |
| G6 | 화면 정보 길이 | B8 |
| G7 | 이전 action 기록을 이름으로 쓸 수 있다 | — |
| G8 | 성공 라벨 | B3 |
| G9 | 반복 · 제자리걸음 | B4 |
| G10 | action 뒤 화면이 바뀐다 | B5 |
| G11 | 오류 창 · 팝업에서 계속 조작 | B6 |
| G12 | 과제 문장 | B9 |
| G13 | 비슷한 과제 몰림 · 완전 중복 | B13 |

지금 읽는 형식:
- vyokky/GUI-360 (Windows Word · Excel · PowerPoint): G1–G13 모두.
- ckg/AndroidControlParsed-20k: 예전 G1–G4 코드를 새 이름(G2–G7)으로 옮겨 붙임. 나머지는 아직 R 규칙이 본다.

점수는 12/23 채팅 제안값 (초안, 하영님이 정함). 점수만 매기고 데이터는 바꾸지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import re


DESKTOP_DATASETS = ["vyokky/GUI-360"]


# --------------------------------------------------------------------------- GUI-360 행 읽기


ERROR_TEXT = re.compile(
    r"(?i)not responding|stopped working|keeps stopping|encountered (?:an?|some) (?:error|problem)|unexpected error|"
    r"unlicensed product|product activation|activation wizard|sign in to (?:set up|activate)|"
    r"(?:can't|cannot|couldn't|could not) (?:open|find|save|access|be opened|be found)|is locked for editing|"
    r"file in use|access (?:is )?denied|program error")
SLIM_OBS = 3000   # Stage 2 가 메모리에 남기는 화면 글 (확인용 표본 · 사람 확인). Stage 3 는 원본 행을 다시 읽어 전부 쓴다


def _obj(v):
    """parquet · json 에 따라 dict 열이 문자열로 올 수 있다."""
    if isinstance(v, str) and v[:1] in "{[":
        try:
            return json.loads(v)
        except ValueError:
            return {}
    return v if v is not None else {}


def _rect(v):
    """{left, top, right, bottom} 또는 [l, t, r, b] → (l, t, r, b). 못 읽으면 None."""
    try:
        if isinstance(v, dict):
            return tuple(float(v[k]) for k in ("left", "top", "right", "bottom"))
        if isinstance(v, (list, tuple)) and len(v) == 4:
            return tuple(float(x) for x in v)
    except (KeyError, TypeError, ValueError):
        pass
    return None


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(t or "").lower()).strip()


def _controls(step: dict) -> list:
    ci = _obj(step.get("control_infos"))
    return (ci.get("merged_controls_info") or ci.get("uia_controls_info") or []) if isinstance(ci, dict) else []


def compact_screen(step: dict, limit: int | None = None) -> str:
    """컨트롤 목록 → `[label] Type 'text'` 줄 (AX 형식이라 row_rules_sim.ax_nodes 로 읽힌다). 판정 · 사람 확인용 표현이고,
    학습 데이터의 관찰 형식(컨트롤 목록 · ui_tree · observation 글 중 무엇)은 아직 정하지 않았다."""
    ci = _obj(step.get("control_infos"))
    app = (ci.get("application_windows_info") or {}).get("control_text", "") if isinstance(ci, dict) else ""
    lines = [f"Window: {app}"] if app else []
    size = len(lines[0]) if lines else 0
    for c in _controls(step):
        txt = str(c.get("control_text") or "").replace("'", "’").replace("\n", " ")[:80]
        rc = c.get("control_rect")   # 12/30 하영님: 좌표 클릭을 Judge 가 확인하도록 위치도 (원본 control_rect, 픽셀 [l, t, r, b])
        ln = f"[{c.get('label')}] {c.get('control_type') or 'Unknown'} '{txt}'" + (f" @[{','.join(str(int(x)) for x in rc)}]" if isinstance(rc, list) and len(rc) == 4 and all(isinstance(x, (int, float)) for x in rc) else "")
        if limit and size + len(ln) + 1 > limit:
            lines.append("...")
            break
        lines.append(ln)
        size += len(ln) + 1
    return "\n".join(lines)


def act_text(a: dict) -> str:
    """action → 한 줄. 대상이 있으면 `click [18] 'File Tab' {...}` (act_id 가 [18] 을 읽는다)."""
    if not a:
        return ""
    fn = a.get("function") or ""
    args = {k: v for k, v in (_obj(a.get("args")) or {}).items()} if isinstance(_obj(a.get("args")), dict) else a.get("args")
    lab = str(a.get("control_label") or "").strip()
    name = a.get("control_test") if a.get("control_test") is not None else a.get("control_text")
    tgt = f" [{lab}] '{name or ''}'" if lab else ""
    return f"{fn}{tgt} {json.dumps(args, ensure_ascii=False, default=str)}".strip()


def slim_gui360(r: dict) -> dict:
    """원본 행(ui_tree · 컨트롤 460개 등, 행 하나가 수십 KB)을 판정에 필요한 값만 남긴 작은 dict 로 바꾼다.
    Stage 2 는 데이터셋 행을 모두 메모리에 들고 규칙을 돌리므로 읽는 즉시 줄인다 (메모리). 원본 파일은 그대로."""
    if r.get("_slim"):
        return r
    try:
        st = _obj(r.get("step"))
        ev = _obj(r.get("evaluation"))
        a = _obj(st.get("action"))
        a = a if isinstance(a, dict) else {}
        ctls = _controls(st)
        lab = str(a.get("control_label") or "").strip()
        tgt = next((c for c in ctls if str(c.get("label")) == lab), None) if lab else None
        aname = _norm(a.get("control_test") if a.get("control_test") is not None else a.get("control_text"))
        named = [c.get("control_rect") for c in ctls if aname and _norm(c.get("control_text")) == aname][:5]   # G3-e 좌표 확인용
        tree = _obj(st.get("ui_tree"))
        win = _rect(tree.get("adjusted_rectangle")) if isinstance(tree, dict) else None
        texts = [str(c.get("control_text") or "") for c in ctls]
        ci = _obj(st.get("control_infos"))
        title = (ci.get("application_windows_info") or {}).get("control_text", "") if isinstance(ci, dict) else ""
        err = next((t for t in [title] + texts if t and ERROR_TEXT.search(t)), "")
        sig = "\n".join(f"{c.get('control_type')}|{c.get('control_text')}|{c.get('control_rect')}" for c in ctls)
        full = compact_screen(st)
        shot = str(st.get("screenshot_clean") or "")
        return dict(
            _slim=1, execution_id=r.get("execution_id"), step_id=r.get("step_id"), total_steps=r.get("total_steps"),
            app_domain=r.get("app_domain"), template=r.get("template"), request=r.get("request") or "",
            evaluation=dict(complete=ev.get("complete"), sub_scores=ev.get("sub_scores"), reason=str(ev.get("reason") or "")[:300])
            if isinstance(ev, dict) and ev else None,
            status=st.get("status"), subtask=st.get("subtask"), thought=str(st.get("thought") or "")[:2000],
            action=a, tags=st.get("tags"),
            target=dict(label=lab, type=tgt.get("control_type"), text=tgt.get("control_text"), rect=tgt.get("control_rect"))
            if tgt else None,
            named_rects=named, n_ctl=len(ctls), n_named=sum(bool(t.strip()) for t in texts), has_tree=bool(tree),
            ctl_hash=hashlib.sha1(sig.encode("utf-8", "replace")).hexdigest()[:16] if ctls else None,
            screen_chars=len(full), win=win, err=err[:120], shot_dir=shot.split("/", 1)[0] if "/" in shot else "",
            obs_head=full[:SLIM_OBS])
    except Exception as e:   # 못 읽은 행은 ADAPT-ERR 로 센다 (데이터셋 전체를 잃지 않게)
        return dict(_slim=1, _err=f"{type(e).__name__}: {e}"[:200], execution_id=r.get("execution_id"), step_id=r.get("step_id"))


def adapt_gui360(r: dict) -> dict:
    """공통 step 형식 (row_rules_sim.adapt). 원본 행이 오면 (Stage 3) 화면 글을 다 쓰고, 줄인 행이면 앞부분만."""
    if r.get("_slim"):
        if r.get("_err"):
            raise ValueError(r["_err"])
        s, obs = r, r.get("obs_head") or ""
    else:
        s, obs = slim_gui360(r), compact_screen(_obj(r.get("step")))
        if s.get("_err"):
            raise ValueError(s["_err"])
    out = (f"Thought: {s['thought']}\n" if s.get("thought") else "") + "Action: " + (act_text(s.get("action")) or "(none)") + \
          (f"\nStatus: {s['status']}" if s.get("status") else "")
    return dict(id=str(s.get("execution_id")), instruction=s.get("request") or "", obs=obs, obs_kind="ax",
                target=act_text(s.get("action")), raw_output=out)


# --------------------------------------------------------------------------- 규칙 (GUI-360)


# --------------------------------------------------------------------------- Android: 예전 G1–G4 → 새 이름



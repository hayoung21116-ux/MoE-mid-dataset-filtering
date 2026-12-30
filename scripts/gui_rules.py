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

import collections
import hashlib
import json
import re

CRIT = "치명"   # row_rules_sim.CRIT 와 같은 값

DESKTOP_DATASETS = ["vyokky/GUI-360"]
G_RULES = tuple(f"G{i}" for i in range(1, 14))

# 평가표 (viewer · 문서용). pt 는 문자열 그대로 보여 준다.
SHEET = [
    ("G1", "action 형식 (B1)", [
        ("G1-a", "action 을 읽음 (function + args)", "`click [18] 'File Tab' {\"button\": \"left\", \"x\": 39, \"y\": 71}`", "0"),
        ("G1-b", "args 가 dict 가 아님", "`click('search')` — args 가 `{\"x\": …, \"y\": …}` 가 아니라 문자열 `'search'` (가상)", "−10"),
        ("G1-c", "click 인데 좌표도 대상도 없음 (실행할 수 없음)", "`click {\"button\": \"left\", \"x\": null, \"y\": null}`, control_label 없음", "치명"),
        ("G1-d", "action 이 없음 (마지막 step 아님)", "status `CONTINUE` 인데 action `{\"function\": \"\"}` (가상)", "치명"),
        ("G1-e", "마지막 step 이라 action 없음", "마지막 step: status `OVERALL_FINISH`, action 없음", "0")]),
    ("G2", "누른 대상이 화면에 있나 (B2-d)", [
        ("G2-a", "action 이 가리키는 번호가 화면 컨트롤 목록에 있음 → G3 로", "`click [18] 'File Tab'` → 목록에 `[18] TabItem 'File Tab'` 있음", "0"),
        ("G2-b", "번호가 목록에 없음 (없는 것을 누름 · 지어낸 번호) · Android 는 좌표가 어느 노드에도 안 걸림", "`click [25]` 인데 화면 컨트롤은 8개뿐, `[25]` 없음", "치명")]),
    ("G3", "있는 그 대상이 맞나 (B2-b)", [
        ("G3-f", "① 글을 넣을 수 없는 대상에 글 입력 (단축키 `{ENTER}` · `^s` 는 제외)", "`type 'hello'` → `[12] Button 'OK'` (가상)", "−20"),
        ("G3-d", "② 대상에 이름이 없음 → 무엇을 눌렀는지 글로 알 수 없음 (scroll 대상은 이름 없어도 G3-a)", "`click [61]` → `[61]` 은 이름 없는 `ComboBox`", "−20"),
        ("G3-g", "③ 이름이 다르지만, 좌표로 보면 action 이 말한 컨트롤을 누름 → 번호만 틀림", "action 은 `'Add Sheet'`, label `[7]` 은 `DataItem 'B'`, 그런데 좌표는 `'Add Sheet'` 버튼 위", "0"),
        ("G3-e", "③ 이름이 다르고, 좌표도 label 의 컨트롤 위 (또는 좌표로 확인 못 함) → 말과 행동이 다름", "action 은 `'Close & Load'`, label `[18]` 은 `TabItem 'Transform'`, 좌표도 `Transform` 위", "−20"),
        ("G3-a", "④ 이름이 같음 (단어 절반 이상 겹침) · 정상", "`click [18] 'File Tab'` → `[18]` 은 `TabItem 'File Tab'`", "0"),
        ("G3-b", "(Android) 대상은 이름이 없지만 자식 노드 text 로 이름을 앎", "`click (540, 1210)` → 이름 없는 `FrameLayout`, 자식 text `'Blinds'`", "0"),
        ("G3-c", "(Android) 대상에 resource id 만 있음", "`ImageButton` 이 이름 없이 `com.app:id/btn_share` 만", "−10")]),
    ("G4", "클릭 좌표가 맞음", [
        ("G4-a", "좌표가 대상 상자 안 · 화면 안", "`click {\"x\": 39, \"y\": 71}` → 대상 상자 `[12,56,66,86]` 안", "0"),
        ("G4-b", "대상 상자가 8px 미만", "대상 상자 6×17px 에 `click`", "−20"),
        ("G4-c", "창 좌표와 데스크톱 좌표의 차이가 상자 차이와 다름", "창 좌표 (520, 73) · 데스크톱 좌표 (528, 81) → 차 (8, 8), 상자 차는 (0, 0) (가상)", "−10"),
        ("G4-d", "좌표가 대상 상자 밖", "좌표 (520, 73) 인데 대상 상자는 `[894,147,1209,167]`", "−20"),
        ("G4-e", "좌표가 화면 밖", "좌표 (643, 581) 인데 창은 `[0,0,768,519]`", "치명"),
        ("G4-f", "대상 상자가 0×0 (클릭이 아무 데도 안 감)", "대상 상자 0×0px 에 `click`", "치명")]),
    ("G5", "화면 정보 있음", [
        ("G5-a", "이름 있는 노드 · 컨트롤 있음", "컨트롤 목록 `[1] Button 'Save'` · `[2] TabItem 'Home'` … 460개", "0"),
        ("G5-b", "노드는 있는데 이름 있는 것 0개", "컨트롤 120개가 모두 이름 없는 `Pane` · `Custom` (가상)", "−20"),
        ("G5-c", "트리 · 컨트롤 목록 없음", "`merged_controls_info` 가 빈 목록 (ui_tree 는 있음)", "치명")]),
    ("G6", "화면 정보 길이 (B8)", [
        ("G6-a", "32K token 이하", "컨트롤 460개 ≈ 6K token", "0"),
        ("G6-b", "32K token 초과 (기록만, 12/24 하영님: 긴 trajectory 도 필요해서 감점 안 함)", "컨트롤 3,000개 ≈ 40K token (가상)", "0 (기록만)")]),
    ("G7", "이전 action 기록", [
        ("G7-a", "좌표 기록 없음", "첫 step (이전 action 없음)", "0"),
        ("G7-b", "이전 좌표 action 을 모두 이름으로 바꿀 수 있음", "Android 이전 `click (789, 1523)` → 그 화면에서 `'DONE'` 버튼 → \"DONE 클릭\" 으로 바꿈", "0"),
        ("G7-c", "이름으로 못 바꾸는 이전 action 이 있음 (기록 지움)", "이전 좌표 action 9개 중 1개가 이름 없는 대상 위 → 기록 지움", "−10"),
        ("G7-x", "이전 step 행이 표본 밖 (판정 보류)", "`--limit 3000` 이라 이전 step 행을 안 읽음", "0")]),
    ("G8", "성공 라벨 (B3)", [
        ("G8-a", "성공", "`evaluation.complete = \"yes\"`", "0"),
        ("G8-b", "일부 성공 (하위 항목 일부만 yes)", "`complete = \"no\"`, sub_scores `{a: yes, b: yes, c: no}` (가상)", "−10"),
        ("G8-c", "실패", "`complete = \"no\"`, sub_scores 모두 `no` (가상)", "−20"),
        ("G8-d", "라벨 없음", "`evaluation` 없음 (가상)", "−20")]),
    ("G9", "반복 · 제자리걸음 (B4)", [
        ("G9-a", "반복 없음", "—", "0"),
        ("G9-b", "scroll 3번 이상 연속", "`wheel_mouse_input [55] {\"wheel_dist\": -3}` ×3", "−10"),
        ("G9-d", "앞 step 에 반복이 있음 (이 step 은 정상, 기록만)", "앞 step 에 `wheel_mouse_input [55]` ×9, 이 step 은 다른 `click` (정상)", "0"),
        ("G9-e", "이 step 의 정답 action 이 3번째 이상 반복", "`click [46] 'Maps'` 의 3번째 반복이 정답 action", "치명"),
        ("G9-f", "이 step 이 A → B → A → B 왕복의 끝", "`wheel_mouse_input [55]` ⇄ `click [46] 'More Options'` 왕복의 끝", "−20")]),
    ("G10", "action 뒤 화면이 바뀜 (B5)", [
        ("G10-a", "다음 step 화면이 다름", "—", "0"),
        ("G10-b", "마지막 step (다음 화면 없음)", "마지막 step: status `OVERALL_FINISH`", "0"),
        ("G10-c", "버튼 · 메뉴 · 탭을 눌렀는데 다음 step 컨트롤 목록이 같음 (헛클릭 추정)", "`click [23] 'Insert'` 뒤 다음 step 컨트롤 목록이 같음", "−10"),
        ("G10-d", "목록은 같지만 입력칸 · 셀 · 콤보 등이라 정상", "`click [61] 'Name Box'` 뒤 목록 같음 (`ComboBox` 라 정상)", "0")]),
    ("G11", "오류 창 · 팝업 (B6)", [
        ("G11-a", "오류 창 없음", "—", "0"),
        ("G11-b", "오류 창을 닫음 (복구)", "`'… - Excel (Unlicensed Product)'` 창에서 `click 'Close'`", "0"),
        ("G11-c", "멈추고 끝냄", "`'Excel (Unlicensed Product)'` 창에서 status `FINISH`", "0"),
        ("G11-d", "오류 창이 있는데 다른 조작을 계속", "`'… - Excel (Unlicensed Product)'` 창 위에서 다른 `click [8]`", "−20")]),
    ("G12", "과제 문장 (B9)", [
        ("G12-a", "쓸 만함", "\"Insert a pivot table for sales by region in Sheet1\" (가상)", "0"),
        ("G12-b", "5단어 미만", "\"Save file\" (가상)", "−10"),
        ("G12-c", "구체적인 대상 없음", "\"Change the font\" (가상)", "−10"),
        ("G12-d", "과제가 아닌 검색어 형태", "\"excel pivot table\" (가상)", "−10"),
        ("G12-f", "깨진 문장", "\"…longBer wrestakes For Flood Moddy…\" (browser 데이터 예)", "−20")]),
    ("G13", "비슷한 과제 몰림 · 중복 (B13)", [
        ("G13-a", "처음 나온 과제", "—", "0"),
        ("G13-b", "비슷한 과제 묶음의 2–3번째", "\"Bold the title in slide 2\" · \"Bold the title in slide 3\" (가상)", "0"),
        ("G13-c", "비슷한 과제 묶음의 4번째 이후", "같은 template 과제의 4번째 trajectory", "−10"),
        ("G13-e", "다른 행과 완전히 같음 (과제 · action · 화면)", "`request` · `step_id` · action · 화면이 같은 행이 두 번", "치명")]),
]
# 평가표에서 규칙마다 보여 주는 설명 (12/24 하영님: G2 · G3 차이가 이해가 안 됨 → 질문 · 판정 순서 · 예를 적음)
ABOUT = {
    "G1": "action 을 실행할 수 있는 모양으로 읽을 수 있나 (function + args).",
    "G2": "질문: action 이 가리키는 대상이 화면에 있나? (존재). 예: `click [18] 'File Tab'` 이면 화면 컨트롤 목록에 `[18]` 이 있는지만 본다. "
          "없으면 모델에게 '없는 것을 누르라' 고 가르치므로 치명. 번호가 없는 action (단축키 · summary) 은 판정 안 함.",
    "G3": "질문: G2 를 통과한 그 대상이 action 과 같은 것인가? (일치). G2 를 통과한 행만 본다. "
          "판정 순서 ① 글 입력이면 입력 가능한 대상인가 (G3-f) → ② 대상에 이름이 있나 (G3-d) → "
          "③ action 이 말한 이름 (control_text) 과 대상 이름이 같나, 다르면 좌표로 실제 누른 곳을 확인 (G3-g · G3-e) → ④ 정상 (G3-a). "
          "G3 는 대상이 있긴 하므로 버리지 않고 감점만 한다 (무엇을 왜 눌렀는지가 흐려지는 행).",
    "G4": "클릭 좌표가 대상 상자 · 창 안에 있나.",
    "G5": "화면 정보 (컨트롤 목록 · 트리) 가 있나.",
    "G6": "화면 정보가 32K token 을 넘나. 12/24 하영님: 긴 trajectory 도 필요하므로 기록만 하고 감점하지 않는다.",
    "G7": "이전 step 의 좌표 action 을 이름으로 바꿔 history 에 쓸 수 있나.",
    "G8": "trajectory 성공 라벨.",
    "G9": "같은 action 반복 · 왕복 (이 step 이 반복에 들어갈 때만 감점).",
    "G10": "action 뒤에 화면이 바뀌었나.",
    "G11": "오류 창 · 팝업에 맞게 대응했나.",
    "G12": "과제 문장이 쓸 만한가.",
    "G13": "비슷한 과제가 몰려 있거나 똑같은 행이 있나.",
}
HEURISTIC_CASES = {"G3-e", "G3-g", "G9-f", "G10-c", "G11-d", "G12-b", "G12-c", "G12-d", "G12-f", "G13-b", "G13-c"}


# --------------------------------------------------------------------------- GUI-360 행 읽기

CLICK_FN = re.compile(r"(?i)click|tap|press_on|long_press")
EDIT_FN = re.compile(r"(?i)^(set_edit_text|input_text|type_text|type)$")   # 12/24 하영님: GUI-360 의 입력은 `type` (16,641행)
# 단축키 입력 (pywinauto 꼴 `{ENTER}` · `^s` · `%f` · `+{TAB}`) 은 글 입력이 아니라 G3-f 에서 뺀다
HOTKEY = re.compile(r"^\s*(\{[A-Za-z0-9_ ]+\}|[\^%+]\S)")


def _typed(a) -> str:
    args = _obj(a.get("args"))
    if not isinstance(args, dict):
        return ""
    v = next((args[k] for k in ("text", "keys", "content", "value") if k in args), "")
    return v if isinstance(v, str) else str(v)
SCROLL_FN = re.compile(r"(?i)wheel|scroll")
# 12/24: TabItem 은 뺌 — Excel 시트 탭은 더블클릭 뒤 type 으로 이름을 바꾼다 (사내 G3-f 4건 모두 이 경우)
NOT_EDITABLE = {"Button", "MenuItem", "Hyperlink", "Image", "Text", "CheckBox", "RadioButton", "Separator",
                "StatusBar", "ToolBar", "TitleBar", "ScrollBar", "SplitButton", "MenuBar", "Menu", "Header", "HeaderItem"}
ERROR_TEXT = re.compile(
    r"(?i)not responding|stopped working|keeps stopping|encountered (?:an?|some) (?:error|problem)|unexpected error|"
    r"unlicensed product|product activation|activation wizard|sign in to (?:set up|activate)|"
    r"(?:can't|cannot|couldn't|could not) (?:open|find|save|access|be opened|be found)|is locked for editing|"
    r"file in use|access (?:is )?denied|program error")
BUTTON_LIKE = {"Button", "MenuItem", "TabItem", "SplitButton", "Hyperlink", "CheckBox", "RadioButton", "ListItem", "TreeItem"}
CLOSE_TEXT = re.compile(r"(?i)^(ok|close|cancel|no|don't save|not now|dismiss|got it|yes|end now|close the program)$")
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


def _xy(a: dict, desktop=False):
    k = "desktop_coordinate_" if desktop else "coordinate_"
    x, y = a.get(k + "x"), a.get(k + "y")
    if x is None and not desktop:
        args = _obj(a.get("args"))
        if isinstance(args, dict):
            x, y = args.get("x"), args.get("y")
    try:
        return (float(x), float(y)) if x is not None and y is not None else None
    except (TypeError, ValueError):
        return None


def is_end(status) -> bool:
    """끝 step 인가. GUI-360 은 FINISH 외에 OVERALL_FINISH 를 쓴다 (12/23 사내 로그)."""
    st = str(status or "").upper()
    return any(w in st for w in ("FINISH", "DONE", "FAIL", "COMPLETE"))


def g1(s):
    a, fn = s["action"], (s["action"] or {}).get("function")
    if not fn:
        if is_end(s.get("status")):
            return "G1-e", 0, f"마지막 step ({s.get('status')})"
        return "G1-d", CRIT, f"action 없음 (status {s.get('status')})"
    args = _obj(a.get("args"))
    if not isinstance(args, dict):
        return "G1-b", -10, f"{fn}: args 가 dict 가 아님"
    if CLICK_FN.search(fn) and not _xy(a) and not s.get("target"):
        return "G1-c", CRIT, f"{fn}: 좌표도 대상도 없음 (실행할 수 없는 action, 12/23 하영님: 치명)"
    return "G1-a", 0, fn


NON_GUI_FN = re.compile(r"(?i)summary|answer|finish|report")
# GUI 과제에 흔한 동사 (B9 의 VERB 는 웹 과제로 만들어 turn · insert · enable 등이 없다. 12/23 사내: "Turn off Flash Fill…" 이 G12-d)
GUI_VERBS = {"turn", "insert", "enable", "disable", "format", "freeze", "unfreeze", "merge", "unmerge", "wrap", "adjust", "resize",
             "align", "center", "highlight", "protect", "unprotect", "replace", "transpose", "alphabetize", "demonstrate", "hide",
             "unhide", "show", "apply", "bold", "italicize", "underline", "indent", "group", "ungroup", "split", "duplicate",
             "copy", "paste", "cut", "undo", "redo", "zoom", "pin", "unpin", "lock", "unlock", "collapse", "expand", "toggle",
             "switch", "reset", "restore", "clear", "fill", "calculate", "sum", "average", "round", "number", "label", "name",
             "rotate", "crop", "flip", "resize", "draw", "add", "attach", "embed", "link", "unlink", "accept", "reject",
             "track", "spell", "proofread", "check", "configure", "customize", "personalize", "set", "change", "modify"}


def g2(s):
    a = s["action"] or {}
    lab = str(a.get("control_label") or "").strip()
    if not lab or not s.get("n_ctl") or NON_GUI_FN.search(a.get("function") or "") or not lab.isdigit():
        return None   # 대상 없는 action (단축키 · 좌표만), 목록 없음 (G5), 끝 보고 (`summary [H5]` 의 H5 는 셀 이름)
    if s.get("target"):
        return "G2-a", 0, ""
    return "G2-b", CRIT, f"label {lab} 가 컨트롤 목록({s['n_ctl']}개)에 없음"


def g3(s):
    t, a = s.get("target"), s["action"] or {}
    if not t:
        return None
    name = a.get("control_test") if a.get("control_test") is not None else a.get("control_text")
    have = str(t.get("text") or "")
    fn = a.get("function") or ""
    if EDIT_FN.match(fn) and t.get("type") in NOT_EDITABLE:
        txt = _typed(a)
        if not HOTKEY.match(txt):
            return "G3-f", -20, f"{fn} '{txt[:30]}' → {t.get('type')} '{have[:40]}'"
    if not have.strip() and SCROLL_FN.search(fn):
        return "G3-a", 0, f"scroll 대상 {t.get('type')} (이름 필요 없음, 12/23 하영님)"
    if not have.strip():
        return ("G3-d", -20, f"이름 없는 {t.get('type')}" + (f" (action 은 '{name}' 라고 함)" if name else ""))
    if name and _norm(name) and _norm(have):
        n1, n2 = _norm(name), _norm(have)
        w1, w2 = set(n1.split()), set(n2.split())
        if not (n1 in n2 or n2 in n1 or len(w1 & w2) / len(w1 | w2) >= 0.5):
            hit = clicked(s)   # 12/23 하영님: 좌표로 실제 누른 컨트롤을 본다
            if hit == "named":
                return "G3-g", 0, f"label 번호만 다름: 누른 곳은 '{name[:40]}' (label 은 {t.get('type')} '{have[:30]}')"
            why = "누른 곳이 label 의 컨트롤" if hit == "target" else "좌표로 확인 못 함"
            return "G3-e", -20, f"action '{name[:40]}' ≠ 대상 {t.get('type')} '{have[:40]}' ({why})"
    return "G3-a", 0, f"{t.get('type')} '{have[:40]}'"


def _same(r1, r2, tol=2) -> bool:
    return bool(r1 and r2) and all(abs(x - y) <= tol for x, y in zip(r1, r2))


def _inside(p, r) -> bool:
    return bool(p and r) and r[0] - 1 <= p[0] <= r[2] + 1 and r[1] - 1 <= p[1] <= r[3] + 1


def clicked(s) -> str | None:
    """action 이 실제로 누른 컨트롤: 'named' (action 이 말한 이름의 컨트롤) · 'target' (label 의 컨트롤) · None (모름).
    먼저 action 의 desktop_rectangle 이 어느 컨트롤 상자와 같은지, 안 되면 데스크톱 좌표가 어느 상자 안인지 본다."""
    a = s["action"] or {}
    box, p = _rect(a.get("desktop_rectangle")), _xy(a, desktop=True)
    named = [_rect(r) for r in s.get("named_rects") or []]
    trect = _rect((s.get("target") or {}).get("rect"))
    for test in ((lambda r: _same(box, r)), (lambda r: _inside(p, r))):
        n_hit, t_hit = any(test(r) for r in named), test(trect)
        if n_hit and not t_hit:
            return "named"
        if t_hit and not n_hit:
            return "target"
    return None


def g4(s):
    a = s["action"] or {}
    if not CLICK_FN.search(a.get("function") or ""):
        return None
    p = _xy(a)
    if not p:
        return None
    win = s.get("win")
    if win and not (win[0] - 1 <= p[0] <= win[2] + 1 and win[1] - 1 <= p[1] <= win[3] + 1):
        return "G4-e", CRIT, f"좌표 ({p[0]:.0f}, {p[1]:.0f}) 가 창 [{win[0]:.0f},{win[1]:.0f},{win[2]:.0f},{win[3]:.0f}] 밖"
    box = _rect(a.get("rectangle"))
    if box:
        w, h = box[2] - box[0], box[3] - box[1]
        if w <= 0 or h <= 0:
            return "G4-f", CRIT, f"대상 상자 {w:.0f}×{h:.0f}px — 클릭이 아무 데도 안 감 (12/23 하영님: 치명)"
        if w < 8 or h < 8:
            return "G4-b", -20, f"대상 상자 {w:.0f}×{h:.0f}px"
        if not (box[0] - 1 <= p[0] <= box[2] + 1 and box[1] - 1 <= p[1] <= box[3] + 1):
            return "G4-d", -20, f"좌표 ({p[0]:.0f}, {p[1]:.0f}) 가 대상 상자 [{box[0]:.0f},{box[1]:.0f},{box[2]:.0f},{box[3]:.0f}] 밖"
    dp, dbox = _xy(a, desktop=True), _rect(a.get("desktop_rectangle"))
    if dp and box and dbox:
        cd = (p[0] - dp[0], p[1] - dp[1])
        bd = (box[0] - dbox[0], box[1] - dbox[1])
        if abs(cd[0] - bd[0]) > 2 or abs(cd[1] - bd[1]) > 2:
            return "G4-c", -10, f"좌표 차 ({cd[0]:.0f},{cd[1]:.0f}) · 상자 차 ({bd[0]:.0f},{bd[1]:.0f})"
    return "G4-a", 0, ""


def g5(s):
    if not s.get("n_ctl"):
        return "G5-c", CRIT, "컨트롤 목록 없음" + (" (ui_tree 는 있음)" if s.get("has_tree") else "")
    if not s.get("n_named"):
        return "G5-b", -20, f"컨트롤 {s['n_ctl']}개 모두 이름 없음"
    return "G5-a", 0, ""


def g6(s):
    if not s.get("n_ctl"):
        return None
    t = s.get("screen_chars", 0) // 4
    return ("G6-b", 0, f"컨트롤 목록 ≈{t:,} token (기록만)") if t > 32000 else ("G6-a", 0, f"≈{t:,} token")


def g8(s):
    ev = s.get("evaluation")
    if not ev or ev.get("complete") is None:
        return "G8-d", -20, "evaluation 없음"
    yes = lambda v: str(v).strip().lower() in ("yes", "true", "1", "success", "complete", "completed")
    if yes(ev.get("complete")):
        note = "complete = yes" + (" (스크린샷 폴더는 fail)" if s.get("shot_dir", "").lower().startswith("fail") else "")
        return "G8-a", 0, note
    sub = ev.get("sub_scores") or {}
    k = sum(yes(v) for v in sub.values()) if isinstance(sub, dict) else 0
    if k:
        return "G8-b", -10, f"complete = no, 하위 항목 {len(sub)}개 중 {k}개 yes"
    return "G8-c", -20, f"complete = {ev.get('complete')}: {ev.get('reason', '')[:60]}"


def g9(hist: list[str], cur: str):
    """B4 와 같은 기준 (3연속 · A⇄B 왕복 · scroll 3연속) 이지만 이 step 의 action 이 그 반복에 들어갈 때만 감점."""
    a = [x for x in hist if x] + ([cur] if cur else [])
    if not cur or len(a) < 3:
        return "G9-a", 0, ""
    run = 1
    while run < len(a) and a[-1 - run] == cur:
        run += 1
    if run >= 3:
        if cur.startswith("scroll"):
            return "G9-b", -10, f"scroll ×{run} (변화 확인 못 함)"
        return "G9-e", CRIT, f"정답 action 이 {run}번째 반복: {cur[:80]}"
    if len(a) >= 4 and a[-1] == a[-3] and a[-2] == a[-4] and a[-1] != a[-2]:
        return "G9-f", -20, f"{a[-2][:40]} ⇄ {a[-1][:40]}"
    k = 0
    while k < len(a) - 1:
        j = k
        while j + 1 < len(a) - 1 and a[j + 1] == a[k]:
            j += 1
        if j - k + 1 >= 3:
            return "G9-d", 0, f"앞 step 에 반복 {a[k][:60]} ×{j - k + 1} (이 step 은 정상)"
        k = j + 1
    return "G9-a", 0, ""


def _act_key(a: dict) -> str:
    """반복 비교용 action 문자열. scroll 은 B4 가 알아보도록 'scroll' 을 넣는다."""
    fn = (a or {}).get("function") or ""
    if not fn:
        return ""
    s = act_text(a)
    return ("scroll " + s) if SCROLL_FN.search(fn) else s


def desktop_rules(rows: list[dict], vocab, rr) -> dict:
    """GUI-360 줄인 행들 → {rule: [(idx, case, points, note)]}. rr = row_rules_sim (r4 · r9 · shingles 를 빌림)."""
    res = collections.defaultdict(list)
    ok = [i for i, s in enumerate(rows) if not s.get("_err")]
    for i, s in enumerate(rows):
        if s.get("_err"):
            res["G1"].append((i, "ADAPT-ERR", CRIT, "GUI-360 행을 못 읽음 " + s["_err"]))
    # 행 하나 규칙
    for i in ok:
        s = rows[i]
        for g, f in (("G1", g1), ("G2", g2), ("G3", g3), ("G4", g4), ("G5", g5), ("G6", g6), ("G8", g8)):
            try:
                v = f(s)
            except Exception as e:
                v = (f"{g}-ERR", 0, f"규칙 오류 {type(e).__name__}: {e}"[:200])
            if v:
                res[g].append((i,) + tuple(v))
        x = rr.r9(dict(instruction=s.get("request") or ""), vocab)
        w = (s.get("request") or "").split()
        if x and x[0] == "B9-d" and w and w[0].lower().strip(",.") in GUI_VERBS:   # GUI 동사로 시작 → 검색어 꼴 아님. 나머지 (b · c) 는 B9 그대로
            specific = re.search(r"\d|\"|'|[A-Z][a-z]+", " ".join(w[1:]))
            x = ("B9-b", -10, "5단어 미만") if len(w) < 5 else ("B9-c", -10, "구체적인 대상 없음") if len(w) < 8 and not specific else ("B9-a", 0, "")
        if x:
            res["G12"].append((i, x[0].replace("B9", "G12"), x[1], x[2]))
    # trajectory 규칙: execution_id 로 묶고 step_id 순서
    by = collections.defaultdict(list)
    for i in ok:
        by[rows[i].get("execution_id")].append(i)
    for L in by.values():
        L.sort(key=lambda i: (int(rows[i].get("step_id") or 0), i))
        steps = {int(rows[i].get("step_id") or 0): i for i in L}
        for k, i in enumerate(L):
            s = rows[i]
            sid = int(s.get("step_id") or 0)
            prev = [steps.get(t) for t in range(1, sid)] if sid > 1 else []
            # G7: 이전 좌표 action 을 이름으로
            if None in prev:
                res["G7"].append((i, "G7-x", 0, f"이전 step 행이 표본 밖 ({prev.count(None)}개)"))
            else:
                coords = [rows[j] for j in prev if _xy(rows[j]["action"] or {})]
                bad = [x for x in coords if not ((x["action"] or {}).get("control_test") or (x.get("target") or {}).get("text"))]
                if not coords:
                    res["G7"].append((i, "G7-a", 0, "좌표 기록 없음"))
                elif bad:
                    res["G7"].append((i, "G7-c", -10, f"좌표 action {len(coords)}개 중 {len(bad)}개 이름 없음 → 기록 지움"))
                else:
                    res["G7"].append((i, "G7-b", 0, f"좌표 action {len(coords)}개 모두 이름 있음"))
            # G9: 반복. 12/23 하영님: 반복된 step 만 감점 (반복이 앞에 있었다고 뒤의 정상 step 을 깎지 않음 → G9-d 0점)
            if None not in prev:
                res["G9"].append((i,) + g9([_act_key(rows[j]["action"]) for j in prev], _act_key(s["action"])))
            # G10: 다음 화면
            nxt = steps.get(sid + 1)
            fn = (s["action"] or {}).get("function")
            if not fn or is_end(s.get("status")):
                res["G10"].append((i, "G10-b", 0, f"마지막 step ({s.get('status')})"))
            elif nxt is not None and s.get("ctl_hash") and rows[nxt].get("ctl_hash"):
                if rows[nxt]["ctl_hash"] == s["ctl_hash"]:
                    ty = (s.get("target") or {}).get("type")
                    if ty in BUTTON_LIKE:   # 12/23 하영님: 버튼 · 메뉴 · 탭만 감점. 입력칸 · 셀 · 콤보 클릭 · 입력은 목록이 안 바뀌어도 정상
                        res["G10"].append((i, "G10-c", -10, f"{fn} 뒤 컨트롤 목록이 같음: {act_text(s['action'])[:60]}"))
                    else:
                        res["G10"].append((i, "G10-d", 0, f"목록은 같지만 {ty or '대상 없음'} 이라 정상: {act_text(s['action'])[:50]}"))
                else:
                    res["G10"].append((i, "G10-a", 0, ""))
            # G11: 오류 창
            if not s.get("err"):
                res["G11"].append((i, "G11-a", 0, ""))
            else:
                a = s["action"] or {}
                name = str(a.get("control_test") or a.get("control_text") or "")
                keys = json.dumps(_obj(a.get("args")), default=str)
                if CLOSE_TEXT.match(name.strip()) or re.search(r"(?i)\{?esc(ape)?\}?", keys):
                    res["G11"].append((i, "G11-b", 0, f"오류 창 닫음: {name or keys[:30]} ('{s['err'][:40]}')"))
                elif not a.get("function") or is_end(s.get("status")):
                    res["G11"].append((i, "G11-c", 0, f"멈춤 ('{s['err'][:40]}')"))
                else:
                    res["G11"].append((i, "G11-d", -20, f"오류 창 '{s['err'][:50]}' 위에서 {act_text(a)[:50]}"))
    # G13: 완전 중복 · 비슷한 과제 (B13 과 같은 기준, 3-gram Jaccard ≥ 0.7, 상한 3. 후보를 shingle 색인으로 좁혀 빠르게)
    seen, clusters, index, ep_c = {}, [], collections.defaultdict(set), {}
    for i in ok:
        s = rows[i]
        key = (s.get("request"), s.get("step_id"), act_text(s["action"]), s.get("ctl_hash"))   # 같은 trajectory 안 반복은 G9 가 본다
        if key in seen:
            res["G13"].append((i, "G13-e", CRIT, f"{seen[key]}번 행과 과제 · action · 화면이 같음"))
            continue
        seen[key] = i
        e = s.get("execution_id")
        if e not in ep_c:
            sh = rr.shingles(s.get("request") or "")
            cand = set().union(*(index[x] for x in sh)) if sh else set()
            hit = next((c for c in sorted(cand) if rr.jaccard(sh, clusters[c]["sh"]) >= 0.7), None)
            if hit is None:
                clusters.append(dict(sh=sh, n=0))
                hit = len(clusters) - 1
                for x in sh:
                    index[x].add(hit)
            clusters[hit]["n"] += 1
            ep_c[e] = clusters[hit]["n"]
        k = ep_c[e]
        res["G13"].append((i,) + (("G13-a", 0, "") if k == 1 else ("G13-b", 0, f"비슷한 과제 묶음의 {k}번째 trajectory") if k <= 3
                                  else ("G13-c", -10, f"비슷한 과제 묶음의 {k}번째 trajectory (상한 3)")))
    return res


# --------------------------------------------------------------------------- Android: 예전 G1–G4 → 새 이름

ANDROID_MAP = {   # 예전 케이스 → [(새 규칙, 새 케이스)]. 예전 G1 하나가 새 G2 (대상 있음) 와 G3/G4 로 나뉜다
    "G1-a": [("G2", "G2-a"), ("G3", "G3-a")], "G1-b": [("G2", "G2-a"), ("G3", "G3-b")],
    "G1-c": [("G2", "G2-a"), ("G3", "G3-c")], "G1-d": [("G2", "G2-a"), ("G3", "G3-d")],
    "G1-e": [("G2", "G2-a"), ("G4", "G4-b")], "G1-f": [("G2", "G2-b")],
    "G2-a": [("G7", "G7-a")], "G2-b": [("G7", "G7-b")], "G2-c": [("G7", "G7-c")], "G2-x": [("G7", "G7-x")],
    "G3-a": [("G6", "G6-a")], "G3-b": [("G6", "G6-b")],
    "G4-a": [("G5", "G5-a")], "G4-b": [("G5", "G5-b")], "G4-c": [("G5", "G5-c")],
}


RECORD_ONLY = {"G6-b"}   # 점수 0 으로 기록만 하는 케이스


def android_rename(old: dict) -> dict:
    """row_rules_sim.g_rules 결과 {G1..G4: [(i, case, pts, note)]} → 새 이름. 점수는 그대로 (G2-a · G3-a 같은 새 0점 케이스만 추가)."""
    out = collections.defaultdict(list)
    for L in old.values():
        for i, case, pts, note in L:
            for k, (rule, new) in enumerate(ANDROID_MAP.get(case, [(case.split("-")[0], case)])):
                p = pts if k == len(ANDROID_MAP.get(case, [0])) - 1 else 0
                if new in RECORD_ONLY:   # 12/24 하영님: 기록만 (Android 예전 G3-b −10 도)
                    p = 0
                out[rule].append((i, new, p, note))
    return out

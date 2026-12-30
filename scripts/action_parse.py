"""형식 중립 action parser (Rule B1/G1, docs/SCORING.md 1-3).

같은 행동이 JSON · 함수 호출 · bracket · Mind2Web 표기 · 좌표 · bbox · 자연어 · tool call 어느 것으로 와도
같은 모양으로 읽는다. 모르는 표기는 감점 사유가 아니라 status="unknown_format" (Rule 은 보류, Judge 가 의미를 본다).

parse(text, declared=None) → dict
  status   parsed | unknown_format | empty
  format   json | tool_call | function | pyautogui | bracket | mind2web | coords | bbox | nl | android_func
  verb     click | type | select | hover | press | scroll | goto | back | forward | tab | wait | stop | swipe |
           long_press | drag | open_app | key | other
  args     dict (value · text · direction · url · key …)
  target   {"id": …, "text": …, "role": …}  (있는 것만)
  coords   [x, y] 또는 [x1, y1, x2, y2] (있으면)
  coord_system  pixel | normalized | unknown (좌표가 있을 때)
declared = adapters.json "action_format" (선택). 주면 그 parser 를 먼저 쓰고, 실패하면 나머지도 시도한다.
"""
from __future__ import annotations

import ast
import warnings

# 12/30: action 문자열 (예: type("C:\Program Files")) 을 ast 로 읽을 때 Python 이 "invalid escape sequence" SyntaxWarning 을
# 행마다 stderr 에 찍는다. 읽은 값은 같고 (백슬래시 그대로) 로그만 덮으므로 끈다.
warnings.filterwarnings("ignore", category=SyntaxWarning)
import json
import re

VERB_ALIAS = {
    "click": "click", "tap": "click", "long_tap": "click", "long_click": "click", "long_press": "click", "dblclick": "click", "double_click": "click", "doubleclick": "click", "left_click": "click",
    "right_click": "click", "rightclick": "click", "mouse_click": "click", "click_element": "click", "press_button": "click",
    "type": "type", "fill": "type", "input": "type", "input_text": "type", "type_text": "type", "write": "type", "typewrite": "type",
    "enter_text": "type", "set_text": "type", "search": "type",
    "select": "select", "select_option": "select", "selectoption": "select", "select dropdown option": "select", "choose": "select",
    "hover": "hover", "move": "hover", "moveto": "hover", "mouse_move": "hover",
    "press": "press", "hotkey": "key", "key": "key", "keypress": "key", "key_press": "key", "keyboard": "key", "press_key": "key",
    "scroll": "scroll", "scroll_up": "scroll", "scroll_down": "scroll", "vscroll": "scroll", "hscroll": "scroll",
    "goto": "goto", "go_to": "goto", "navigate": "goto", "open_url": "goto", "visit": "goto", "open": "goto", "browse": "goto",
    "go_back": "back", "goback": "back", "back": "back", "go_backward": "back", "navigate_back": "back", "navigate_back_page": "back",
    "go_forward": "forward", "forward": "forward",
    "new_tab": "tab", "tab_focus": "tab", "close_tab": "tab", "switch_tab": "tab",
    "wait": "wait", "noop": "wait", "sleep": "wait", "restart": "restart", "start_over": "restart",
    "stop": "stop", "answer": "stop", "finish": "stop", "done": "stop", "exit": "stop", "terminate": "stop", "complete": "stop",
    "send_msg_to_user": "stop", "report_infeasible": "stop", "status": "stop", "final_answer": "stop", "respond": "stop",
    "swipe": "swipe", "fling": "swipe", "long_press": "long_press", "longpress": "long_press", "drag": "drag",
    "drag_and_drop": "drag", "dragto": "drag", "open_app": "open_app", "launch_app": "open_app", "navigate_home": "key",
    # browser-use 라이브러리 action 이름 (12/29, 사내 adapter-check-v2: cloot2/browser-use-text 의 action 꼴 0%)
    "click_element_by_index": "click", "go_to_url": "goto", "search_google": "goto", "open_tab": "tab", "send_keys": "key",
    "select_dropdown_option": "select", "scroll_to_text": "scroll", "keyboard_press": "key", "keyboard_type": "type",
}
TARGETLESS = {"stop", "wait", "goto", "back", "forward", "tab", "key", "open_app", "scroll", "restart"}  # 대상 연결 검사를 건너뛰는 verb
ID_KEYS = ("bid", "element_id", "element", "id", "index", "ref", "backend_node_id", "node_id", "target_id", "selector", "uid", "xpath")
TEXT_KEYS = ("text", "value", "content", "query", "keys", "keywords", "message", "answer", "argument")
CODE_BLOCK = re.compile(r"```(?:[a-zA-Z]+[ \t]*\n)?\s*(.+?)\s*```", re.S)
FUNC = re.compile(r"^\s*(?:[\w]+\.)?([A-Za-z_][\w]*)\s*\((.*)\)\s*;?\s*$", re.S)
BRACKET = re.compile(r"^\s*([a-z_ ]+?)\s*\[\s*([^\]]+?)\s*\](?:\s*\[\s*(.*?)\s*\])?(?:\s*\[\s*(.*?)\s*\])?\s*$", re.I | re.S)
M2W = re.compile(r"^\s*\[(\w+)\]\s*(.*?)\s*->\s*([A-Z][A-Z_ ]*)(?::\s*(.*))?\s*$", re.S)
NL = re.compile(r"^\s*(click|tap|type|enter|input|select|choose|hover|press|scroll|go back|go forward|navigate|open|swipe|long press|wait|stop|answer)\b(.*)$", re.I | re.S)
NUM = r"-?\d+(?:\.\d+)?"
# 12/29 (사내 peek-1229): 태그로 나뉜 action · XML 함수 호출 · 객체 메서드 script
TAG = lambda n: re.compile(rf"<{n}>\s*(.*?)\s*</{n}>", re.S | re.I)
ACTION_TAG, TOOL_TAG = TAG("action"), TAG("tool_call")
SEL_TAGS = ("selector", "element", "target", "element_id")
VAL_TAGS = ("value", "text", "input", "argument")
XML_FUNC = re.compile(r"<function=([\w.-]+)>(.*?)</function>", re.S)
XML_PARAM = re.compile(r"<parameter=([\w.-]+)>\s*(.*?)\s*</parameter>", re.S)
METHOD = re.compile(r"^\s*\$?([A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*(?:\([^()]*\))?|\[[^\]]*\])*)\.([A-Za-z_]\w*)\((.*)\)\s*;?\s*$", re.S)
TRAIL_COMMENT = re.compile(r"\s+#[^'\"]*$")
CTRL_LINE = re.compile(r"^\s*(#|//|(if|elif|else|for|while|try|except|finally|with)\b.*:\s*$|pass\s*$|\}?\s*$)")
SCRIPT_KEYS = ("script", "code", "actions", "action_sequence", "commands")
COORDS = re.compile(rf"^\s*[\(\[]\s*({NUM})\s*,\s*({NUM})\s*[\)\]]\s*$")
BBOX = re.compile(rf"^\s*[\(\[]\s*({NUM})\s*,\s*({NUM})\s*,\s*({NUM})\s*,\s*({NUM})\s*[\)\]]\s*$")


def _verb(v) -> str:
    v = str(v or "").strip().lower().replace("-", "_")
    v = re.sub(r"^(?:browser|mobile|computer|page|web|playwright|ui|android)_(?=\w)", "", v)
    return VERB_ALIAS.get(v) or VERB_ALIAS.get(v.replace("_", " ")) or VERB_ALIAS.get(v.replace(" ", "_")) or ("other" if v else "")


def _coord_system(c: list[float]) -> str:
    if not c:
        return ""
    return "normalized" if all(0 <= x <= 1 for x in c) else "pixel" if all(x >= 0 for x in c) else "unknown"


def _out(fmt, verb, args=None, target=None, coords=None, raw=""):
    target = {k: v for k, v in (target or {}).items() if v not in (None, "")}
    o = dict(status="parsed", format=fmt, verb=verb or "other", args=args or {}, target=target, raw=raw)
    if coords:
        o["coords"] = [float(x) for x in coords]
        o["coord_system"] = _coord_system(o["coords"])
    return o


def _from_dict(d: dict, raw: str, fmt="json"):
    if "function" in d and isinstance(d["function"], dict):   # OpenAI tool call {"function": {"name", "arguments"}}
        f = d["function"]
        args = f.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"_raw": args}
        return _from_dict({"name": f.get("name"), **(args if isinstance(args, dict) else {})}, raw, "tool_call")
    name = next((d[k] for k in ("action", "action_type", "name", "type", "op", "operation", "function", "command") if isinstance(d.get(k), str)), None)
    if name is None and isinstance(d.get("action"), dict):
        return _from_dict(d["action"], raw, fmt)
    if name is None and isinstance(d.get("action"), list) and d["action"] and isinstance(d["action"][0], dict):
        return _from_list(d["action"], raw)   # browser-use {"current_state": …, "action": [{…}, …]}
    if name is None:
        for k in SCRIPT_KEYS:   # {"plan": …, "script": "$button.tap()"} (AutoDroid-V2 등): 행동은 script 안
            if isinstance(d.get(k), str) and d[k].strip():
                got = _script(d[k].strip(), raw, lenient=True)
                if got:
                    return got
    if name is None and len(d) == 1:
        (k, v), = d.items()
        if isinstance(k, str) and (v is None or isinstance(v, dict)) and re.fullmatch(r"[A-Za-z_][\w]*", k):
            return _from_dict({"action": k, **(v or {})}, raw, "browser_use")   # browser-use {"click_element": {"index": 12}}
    if name is None:
        return None
    for ak in ("arguments", "parameters", "params", "args", "input", "action_input"):   # {"name": "click", "arguments": {...}}
        v = d.get(ak)
        if isinstance(v, str) and v[:1] == "{":
            try:
                v = json.loads(v)
            except ValueError:
                v = None
        if isinstance(v, dict):
            d = {**{k: x for k, x in d.items() if k != ak}, **v}
    tid = next((d[k] for k in ID_KEYS if d.get(k) not in (None, "")), None)
    txt = next((d[k] for k in TEXT_KEYS if isinstance(d.get(k), (str, int, float)) and str(d.get(k)) != ""), None)
    coords = None
    for k in ("coordinate", "coordinates", "point", "position", "touch_point", "xy", "loc"):
        if isinstance(d.get(k), (list, tuple)) and len(d[k]) in (2, 4):
            coords = d[k]
            break
        if isinstance(d.get(k), dict) and all(isinstance(d[k].get(a), (int, float)) for a in ("x", "y")):
            coords = [d[k]["x"], d[k]["y"]]   # {"coordinate": {"x": 0.23, "y": 0.36}}
            break
    if coords is None and all(isinstance(d.get(k), (int, float)) for k in ("x", "y")):
        coords = [d["x"], d["y"]]
    if coords is None and isinstance(d.get("bbox"), (list, tuple)) and len(d["bbox"]) == 4:
        coords = d["bbox"]
    args = {k: v for k, v in d.items() if k not in ("action", "action_type", "name", "type", "op", "operation", "function", "command")}
    if txt is not None:
        args.setdefault("text", txt)
    return _out(fmt, _verb(name), args, {"id": str(tid) if tid is not None else None}, coords, raw)


def _method(s: str):
    """객체 메서드 호출: `$camera__shutter_button.tap()`, `elem.set_text("hi")` → verb = 메서드, 대상 = 객체 이름."""
    m = METHOD.match(s)
    if not m or m.group(1).split(".")[0].lower() in ("pyautogui", "page", "browser", "driver", "self", "os", "json", "re", "time"):
        return None
    verb = _verb(m.group(2))
    if verb in ("", "other") and m.group(2).lower() not in ("set_text", "input"):
        return None
    pos, kw = _py_args(m.group(3))
    args = dict(kw)
    if pos:
        args.setdefault("text" if verb == "type" else "value", pos[0])
    return _out("method", verb if verb != "other" else "type", args, {"id": m.group(1)}, None, s)


def _call(line: str):
    line = TRAIL_COMMENT.sub("", line)   # `back()  # 설명` (AutoDroid script)
    m = FUNC.match(line)
    if m and m.group(1).lower() not in ("print",):
        return _from_func(m.group(1), m.group(2), line)
    return _method(line)


ASSIGN = re.compile(r"^\s*[A-Za-z_][\w]*\s*=\s*(.+)$")


def _script(s: str, raw: str | None = None, lenient: bool = False):
    """여러 줄 script: 주석 · 제어문 줄을 빼고 남은 줄이 모두 행동 호출이면 첫 행동 + 순서.
    lenient (12/29, script 열이라고 밝힌 출력만): 대입 · 조건 · 반복 줄이 섞여도 행동 호출 줄만 모은다 (AutoDroid-V2 script)."""
    lines = [x.strip() for x in s.splitlines() if x.strip()]
    calls = [x for x in lines if not CTRL_LINE.match(x)]
    if lenient:
        calls = [ASSIGN.match(x).group(1) if ASSIGN.match(x) and not re.match(r"^\s*\w+\s*==", x) else x for x in calls]
        calls = [re.sub(r"^(?:if|elif|while|for)\b.*?:\s*", "", x) or x for x in calls]
        ps = [p for p in (_call(x) for x in calls) if p]
        if not ps:
            return None
        return dict(ps[0], sequence=[p["verb"] for p in ps], raw=raw or s, format="script")
    ps = [_call(x) for x in calls]
    if not calls or not all(ps):
        return None
    first = dict(ps[0], sequence=[p["verb"] for p in ps], raw=raw or s)
    if len(lines) != len(calls):
        first["format"] = "script"
    return first


def _tagged(t: str):
    """태그로 나뉜 출력: <action>CLICK</action><selector>button=Go</selector><value>x</value> (oumi 등),
    <action>click('a1')</action> (BrowserGym), <tool_call>[…]</tool_call>, OpenHands <function=click><parameter=…>."""
    m = XML_FUNC.search(t)
    if m:
        params = {k: v for k, v in XML_PARAM.findall(m.group(2))}
        code = next((params[k] for k in ("code", "command", "cmd") if params.get(k)), "")
        if code and re.match(r"(execute|run|bash|ipython|python|shell)", m.group(1), re.I):   # OpenHands execute_ipython_cell(code="click(...)")
            got = _single(code.strip()) or _script(code.strip(), lenient=True)
            if got:
                return dict(got, format="xml_function", raw=t)
        return _from_dict({"action": m.group(1), **params}, t, "xml_function")
    m = TOOL_TAG.search(t)
    if m:
        got = _try_json(m.group(1))
        if got:
            return dict(got, format="tool_call", raw=t)
    m = ACTION_TAG.search(t)
    if not m:
        return None
    inner = m.group(1).strip()
    if re.fullmatch(r"[A-Za-z_ ]{2,30}", inner):   # 동사만 있고 대상 · 값은 다른 태그
        sel = next((x.group(1) for n in SEL_TAGS for x in [TAG(n).search(t)] if x), "")
        val = next((x.group(1) for n in VAL_TAGS for x in [TAG(n).search(t)] if x), None)
        role, _, name = sel.partition("=") if "=" in sel else ("", "", sel)
        verb = _verb(inner)
        if verb in ("", "other"):
            return None
        return _out("tagged", verb, {"text": val} if val is not None else {}, {"role": role.strip(), "text": name.strip()}, None, t)
    got = _single(inner) or _script(inner)
    return dict(got, raw=t) if got else None


def _from_list(L: list, raw: str):
    """행동 목록 (browser-use 등 한 출력에 여러 행동): 첫 행동 + 순서."""
    ps = [_from_dict(x, raw) if isinstance(x, dict) else None for x in L]
    first = next((p for p in ps if p), None)
    if first:
        first = dict(first, sequence=[p["verb"] if p else None for p in ps])
    return first


def _py_args(s: str):
    """함수 인자 문자열 → (위치 인자, 키워드 인자). 파이썬 문법이 아니면 쉼표로 자른다."""
    try:
        node = ast.parse(f"f({s})", mode="eval").body
        pos = [ast.literal_eval(a) if not isinstance(a, ast.Name) else a.id for a in node.args]
        kw = {k.arg: (ast.literal_eval(k.value) if not isinstance(k.value, ast.Name) else k.value.id) for k in node.keywords if k.arg}
        return pos, kw
    except Exception:
        parts = [p.strip().strip("'\"") for p in s.split(",") if p.strip()]
        return parts, {}


def _from_func(name: str, argstr: str, raw: str):
    pos, kw = _py_args(argstr)
    if len(pos) == 1 and isinstance(pos[0], dict) and not kw and all(isinstance(k, str) for k in pos[0]):
        pos, kw = [], dict(pos[0])   # 12/30 neulab webshop: search({"keywords": "..."}) — 인자를 dict 하나로 넘기는 형식
    n = name.lower()
    if n == "do" and "action" in kw:   # WebArena-Lite: do(action="Click", element="12", argument="...")
        return _out("function", _verb(kw["action"]), {"text": kw.get("argument")} if kw.get("argument") else {},
                    {"id": str(kw["element"]) if kw.get("element") is not None else None}, None, raw)
    fmt = "pyautogui" if raw.lstrip().startswith("pyautogui.") else "function"
    verb = _verb(n)
    coords, tid, args = None, kw.get("bid") or kw.get("element_id") or kw.get("element") or kw.get("ref") or kw.get("index"), dict(kw)
    nums = [p for p in pos if isinstance(p, (int, float)) and not isinstance(p, bool)]
    if all(isinstance(kw.get(k), (int, float)) for k in ("x", "y")):
        coords = [kw["x"], kw["y"]]
    elif len(nums) >= 2 and len(pos) >= 2 and isinstance(pos[0], (int, float)) and isinstance(pos[1], (int, float)):
        coords = nums[:4] if len(nums) >= 4 and verb in ("swipe", "drag") else nums[:2]
    elif pos and tid is None and isinstance(pos[0], (str, int)) and verb in ("click", "type", "select", "hover", "long_press") \
            and not (verb == "type" and len(pos) == 1):
        tid = pos[0]
    strs = [p for p in pos if isinstance(p, str)]
    if verb == "type" and strs:
        args.setdefault("text", strs[-1])
    elif verb in ("goto",) and strs:
        args.setdefault("url", strs[0])
    elif verb in ("stop",) and strs:
        args.setdefault("text", strs[0])
    elif verb in ("press", "key") and strs:
        args.setdefault("key", "+".join(strs))
    elif verb == "scroll" and pos:
        args.setdefault("amount", pos)
    if verb == "select" and len(strs) >= 2:
        args.setdefault("value", strs[-1])
    if verb in ("type", "stop") and not args.get("text"):   # 12/30: search(keywords=…) · search(query=…) — JSON 형식 (_from_dict) 과 같은 키로 입력값을 찾는다
        t = next((kw[k] for k in TEXT_KEYS if isinstance(kw.get(k), (str, int, float)) and str(kw.get(k)) != ""), None)
        if t is not None:
            args["text"] = str(t)
    return _out(fmt, verb, args, {"id": str(tid) if tid is not None else None}, coords, raw)


def _try_json(s: str):
    s2 = s.strip()
    if s2.startswith("!FUNCTIONCALL"):
        s2 = s2[len("!FUNCTIONCALL"):]
    if not s2[:1] in ("{", "["):
        m = re.search(r"\{.*\}", s2, re.S)
        if not m:
            return None
        s2 = m.group(0)
    try:
        d = json.loads(s2, strict=False)   # 12/29: 문자열 안 실제 줄바꿈 허용 (AutoDroid {"plan": "Plan:⏎1. …"})
    except ValueError:
        try:
            d = ast.literal_eval(s2)
        except Exception:
            return None
    if isinstance(d, list) and d and isinstance(d[0], dict):
        return _from_list(d, s)
    if isinstance(d, dict):
        return _from_dict(d, s, "android_func" if s.strip().startswith("!FUNCTIONCALL") else "json")
    if isinstance(d, list) and len(d) in (2, 4) and all(isinstance(x, (int, float)) for x in d):
        return _out("bbox" if len(d) == 4 else "coords", "click", {}, {}, d, s)
    return None


def _single(s: str, declared: str | None = None):
    s = s.strip()
    if not s:
        return None
    if re.fullmatch(r"[A-Za-z][A-Za-z_ ]{1,20}", s) and _verb(s) not in ("", "other", "type", "click", "select", "hover"):
        return _out("bare", _verb(s), {}, {}, None, s)   # 12/29: 인자 없는 한 단어 (goback · restart · stop, WebCoT · WebEvolver)
    if s.startswith("<") and (m := re.fullmatch(r"<(finish|stop|submit|done|answer|exit)>\s*(.*?)\s*</\1>", s, re.S | re.I)):
        return _out("tag", "stop", {"text": m.group(2)} if m.group(2) else {}, {}, None, s)   # <finish> </finish> (neulab message_action)
    m = M2W.match(s)
    if m:   # Mind2Web: "[span]  Foo -> CLICK" / "[textbox] Search -> TYPE: shoes"
        op = m.group(3).strip().lower()
        verb = {"click": "click", "type": "type", "select": "select", "hover": "hover", "enter": "press"}.get(op, _verb(op))
        args = {"text": m.group(4).strip()} if m.group(4) else {}
        return _out("mind2web", verb, args, {"role": m.group(1), "text": m.group(2).strip()}, None, s)
    m = BBOX.match(s)
    if m:
        return _out("bbox", "click", {}, {}, [m.group(i) for i in range(1, 5)], s)
    m = COORDS.match(s)
    if m:
        return _out("coords", "click", {}, {}, [m.group(1), m.group(2)], s)
    if s[:1] in "{[" or s.startswith("!FUNCTIONCALL"):
        got = _try_json(s)
        if got:
            return got
    if len([x for x in s.splitlines() if x.strip()]) > 1:   # 여러 줄 = 행동 여러 개 (fill(...) 다음 keyboard_press(...)): 첫 행동 + 순서
        got = _script(s)
        if got:
            return got
    got = _call(s)
    if got:
        return got
    m = BRACKET.match(s)
    if m and _verb(m.group(1)):
        verb = _verb(m.group(1))
        a2, a3 = m.group(3), m.group(4)
        tgt = m.group(2)
        args = {}
        if verb in TARGETLESS and verb != "scroll":
            args = {"value": tgt}
            tgt = None
        elif verb == "scroll":
            args = {"direction": tgt}
            tgt = None
        if a2 is not None:
            args["text"] = a2
        if a3 is not None:
            args["enter"] = a3
        return _out("bracket", verb, args, {"id": tgt}, None, s)
    m = NL.match(s)
    if m and len(s) < 400:
        v = m.group(1).lower()
        verb = {"enter": "type", "input": "type", "choose": "select", "go back": "back", "go forward": "forward",
                "navigate": "goto", "open": "goto", "long press": "long_press"}.get(v, _verb(v))
        rest = m.group(2).strip(" .:")
        q = re.findall(r"[\"'“‘]([^\"'”’]+)[\"'”’]", rest)
        args = {"text": q[-1]} if verb == "type" and q else {}
        return _out("nl", verb, args, {"text": (q[0] if q else rest)[:120]}, None, s)
    return None


CHOICE = re.compile(r"(?im)^\s*(?:selection|answer)\s*[:：]\s*([A-Z])\b\.?[^\n]*$")
CHOICE_ACT = re.compile(r"(?im)^\s*action\s*[:：]\s*([A-Za-z_ ]+?)\s*$")
CHOICE_VAL = re.compile(r"(?im)^\s*value\s*[:：]\s*(.*?)\s*$")


def _choice(t: str):
    """12/30 객관식 (MindAct · AgentBank mind2web): `Selection: E` + `Action: CLICK` (+ `Value: …`). 대상은 보기 글자
    → target.choice. 보기 글자를 관찰의 보기 목록 (`E. <a id=3> …`) 에서 요소로 바꾸는 일은 rules_v2 (관찰이 있는 곳) 가 한다."""
    m = CHOICE.search(t)
    if not m:
        return None
    a = CHOICE_ACT.search(t)
    if not a:
        if m.group(1).upper() == "A":   # `Selection: A` 만 있고 Action 줄이 없음 = None of the above (AgentBank)
            return _out("choice", "other", {}, {"choice": "A"}, None, t)
        return None
    verb = _verb(a.group(1).strip())
    v = CHOICE_VAL.search(t)
    args = {}
    if v and v.group(1):
        args["value" if verb == "select" else "text"] = v.group(1)
    return _out("choice", verb, args, {"choice": m.group(1).upper()}, None, t)


def candidates(text: str) -> list[str]:
    """출력 글에서 action 후보 조각: 전체 · ``` 블록 · 'Action:' 뒤 · 마지막 줄."""
    t = (text or "").strip()
    out = [t]
    out += [b.strip() for b in CODE_BLOCK.findall(t)][::-1]
    m = re.findall(r"(?im)^\s*(?:final\s+)?action\s*[:：]\s*(.+)$", t)
    out += [x.strip() for x in m][::-1]
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    if lines:
        out.append(lines[-1])
    seen, res = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            res.append(x)
    return res


def parse(text, declared: str | None = None) -> dict:
    if isinstance(text, (dict, list)):
        got = _from_dict(text, json.dumps(text, ensure_ascii=False)) if isinstance(text, dict) else _try_json(json.dumps(text))
        return got or dict(status="unknown_format", raw=str(text)[:300])
    t = str(text or "").strip()
    if not t:
        return dict(status="empty", raw="")
    got = _choice(t)
    if got:
        return got
    if "<" in t:
        got = _tagged(t)
        if got:
            return got
    for c in candidates(t):
        got = _single(c, declared)
        if got:
            return got
    return dict(status="unknown_format", raw=t[:300])


def norm_key(p: dict) -> tuple:
    """반복 비교용: (verb, 대상 id, 대상 글, 정규화된 인자). 같은 표기라도 대상 id 가 다르면 다른 행동이다."""
    if p.get("status") != "parsed":
        return ("?", (p.get("raw") or "")[:80])
    t = p.get("target") or {}
    a = p.get("args") or {}
    val = str(a.get("text") or a.get("value") or a.get("url") or a.get("key") or a.get("direction") or "").strip().lower()
    co = tuple(round(x, 3) for x in p.get("coords") or [])
    return (p["verb"], str(t.get("id") or ""), re.sub(r"\s+", " ", str(t.get("text") or "")).strip().lower(), val, co)

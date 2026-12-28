"""Stage 2 N 규칙 (action 없는 데이터): "보류 (trajectory 아님 후보)" 데이터셋의 행을 점수만 매긴다.

12/24 하영님: B 는 browser-use (12/28 R 에서 이름 바꿈), G 는 GUI agent, N 은 action 없는 데이터 (페이지 · HTML · 화면 · 과제 · QA).
action 없는 데이터도 web · browser · GUI 환경 형식을 익히는 데 쓸 수 있어 학습에 넣을지 본다 → N1–N5 에 N6–N11 을 더함.

trajectory 규칙(B1–B13)은 action · 관찰을 전제로 하므로 HTML 변환 · 추출 · QA 같은 데이터에는 안 맞는다.
그렇다고 통째로 건너뛰면 샘플별로 mid-training 에 도움이 될지 볼 기회가 없어서, 형식과 무관한 최소 규칙만 건다.
"도움이 되는가" 의 의미 판정은 Stage 3 의 일이다 (이 규칙은 명백히 못 쓰는 행만 거른다).
임계값은 시작값이다 — 하영님이 정한 것이 아니므로 로그 · verify_samples.csv 를 보고 조정한다.

| 규칙 | 케이스 | 조건 | 점수 |
|---|---|---|---|
| N1 비어 있음 | N1-d | 센 텍스트가 20자 미만 | 치명 |
| N2 너무 짧음 | N2-b | 20자 이상 100자 미만 | -10 |
| N3 너무 김 | N3-b | 100만 자 초과 | -20 |
| N4 깨진 글자 | N4-b / N4-d | U+FFFD · 제어문자 비율 1% 이상 / 5% 이상 | -20 / 치명 |
| N5 중복 | N5-d | 같은 데이터셋 안에서 앞 행과 텍스트가 똑같음 | 치명 |
| N6 환경 내용 | N6-b | HTML · AX tree · view hierarchy · DOM 이 없음 (과제 · QA 글만) | -20 (12/24 하영님: 버리지 않고 감점) |
| N7 잘림 · 깨짐 | N7-b | HTML 이 태그 중간에서 끊김 · JSON 이 닫히지 않음 · `[truncated]` 표시 | -20 |
| N8 boilerplate | N8-b | HTML 의 절반 이상이 script · style · svg · 주석 (HTML 1,000자 이상일 때) | -10 |
| N9 거의 중복 | N9-b | 태그 · 숫자 · 공백을 빼면 앞 행과 같음 (N5 가 아닐 때, 100자 이상) | -10 |
| N10 쌍 불일치 | N10-b | 입력 → 출력 쌍 (HTML → JSON · Markdown 등) 에서 출력 단어의 절반 미만이 입력에 있음 | -20 |
| N11 길이 | N11-b | 32K token 초과 (B8-b 와 같음: 기록만) | 0 |

N6–N11 의 점수는 12/24 하영님이 정함 (N6 −20, N7–N10 은 Claude 초안 그대로 OK). 감지 기준 (태그 수 · 50% 등) 은 Claude 시작값.
센 텍스트 = `text_fields.plan_auto` 가 고른 열(또는 messages)의 텍스트를 이어 붙인 것. 어떤 열을 골랐는지는 summary 의 `text_fields` 에 남는다.
"""
from __future__ import annotations

import hashlib

import row_rules_sim as rr

CRIT = rr.CRIT
RULES = ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8", "N9", "N10", "N11"]
MIN_EMPTY, MIN_SHORT, MAX_LONG = 20, 100, 1_000_000
BAD_WARN, BAD_CRIT = 0.01, 0.05
BAD_SAMPLE_CHARS = 200_000   # 깨진 글자 비율은 앞 20만 자로 잼 (큰 HTML 을 끝까지 훑지 않음)
_CTRL = set(range(0, 32)) - {9, 10, 13}


def _case(rule: str, case: str, points, note: str) -> dict:
    return dict(rule=rule, case=case, points=None if points == CRIT else points, critical=points == CRIT, note=note)


def text_hash(text: str) -> int:
    return int.from_bytes(hashlib.sha1(text.encode("utf-8", "replace")).digest()[:8], "big")


import itertools
import json
import re

# N6: 환경 내용 (페이지 · 화면 구조) 이 있는가
ENV_PATTERNS = [
    ("HTML", re.compile(r"(?i)<(?:html|body|div|span|a|input|button|form|table|tr|td|ul|li|p|select|textarea|img|nav|h[1-6]|label)\b"), 3),
    ("AX tree", re.compile(r"\[\d+\]\s+(?:link|button|textbox|combobox|heading|StaticText|checkbox|menuitem|tab|img|RootWebArea|generic|searchbox|option|listitem|radio|LabelText|paragraph)\b"), 2),
    ("view hierarchy", re.compile(r"android\.widget\.|android\.view\.|resource-id|content-desc|\"class\"\s*:\s*\"android|view_hierarchy|\"bounds\"\s*:"), 2),
    ("DOM", re.compile(r"\"(?:tag|tagName|nodeName|xpath)\"\s*:"), 3),
    ("a11y", re.compile(r"\"role\"\s*:\s*\"(?:button|link|textbox|heading|checkbox|combobox|menuitem|tab)"), 2),
]
HTML_TAG = ENV_PATTERNS[0][1]
CUT_MARK = re.compile(r"(?i)\[(?:truncated|omitted|cut)\]|\((?:truncated|omitted)\)|<\|im_omitted\|>|\.\.\. ?\(\d[\d,]* (?:more )?chars?")
BOILER = re.compile(r"(?is)<script\b.*?</script>|<style\b.*?</style>|<svg\b.*?</svg>|<!--.*?-->")
OUT_COL = re.compile(r"(?i)(?:^|[._])(?:output|response|completion|answer|target|markdown|md|json|result|extracted|label|chosen)s?$")
WORD = re.compile(r"[a-z][a-z0-9]{3,}|\d{2,}")
BOILER_MIN, BOILER_RATE, NEAR_MIN, PAIR_MIN_WORDS, PAIR_RATE, LONG_TOKENS = 1000, 0.5, 100, 5, 0.5, 32000


def env_kind(text: str) -> str | None:
    """N6: 텍스트에 페이지 · 화면 구조가 보이면 그 종류 (HTML · AX tree · …), 없으면 None."""
    head = text[:BAD_SAMPLE_CHARS]
    for name, rx, k in ENV_PATTERNS:
        if sum(1 for _ in itertools.islice(rx.finditer(head), k)) >= k:
            return name
    return None


def cut_note(fields: dict[str, str]) -> str | None:
    """N7: 잘리거나 깨진 필드가 있으면 그 설명."""
    for k, v in fields.items():
        t = v.strip()
        if CUT_MARK.search(t):
            return f"{k}: 잘림 표시 '{CUT_MARK.search(t).group(0)}'"
        if len(HTML_TAG.findall(t[:20000])[:3]) >= 3 and t.rfind("<") > t.rfind(">"):
            return f"{k}: HTML 이 태그 중간에서 끊김 (…{t[-40:]!r})"
        if len(t) > 2 and (t[0] == "{" or t[:2] in ('[{', '["', '[[')) and t[-1] not in "}]":   # AX tree 의 "[1] link" 는 JSON 아님
            try:
                json.loads(t)
            except ValueError:
                return f"{k}: JSON 이 닫히지 않음 (…{t[-40:]!r})"
    return None


def boiler_rate(fields: dict[str, str]) -> tuple[float, int] | None:
    """N8: HTML 필드 중 script · style · svg · 주석이 차지하는 비율 (HTML 이 있을 때만)."""
    html = [v for v in fields.values() if len(HTML_TAG.findall(v[:20000])[:3]) >= 3]
    n = sum(len(v) for v in html)
    if n < BOILER_MIN:
        return None
    junk = sum(len(m.group(0)) for v in html for m in BOILER.finditer(v[:BAD_SAMPLE_CHARS]))   # 큰 HTML 은 앞 20만 자로 잼
    n = sum(min(len(v), BAD_SAMPLE_CHARS) for v in html)
    return junk / n, n


def near_key(text: str) -> str:
    """N9: 태그 · 숫자 · 공백 · 대소문자를 지운 모양 (거의 같은 행 찾기)."""
    t = re.sub(r"<[^>]{0,500}>", " ", text[:BAD_SAMPLE_CHARS]).lower()
    return re.sub(r"\s+", " ", re.sub(r"\d+", "0", t)).strip()


def _words(text: str) -> set[str]:
    t = text.strip()
    if t[:1] in "{[":   # JSON 출력이면 키 말고 값만 본다
        try:
            vals, stack = [], [json.loads(t)]
            while stack:
                x = stack.pop()
                if isinstance(x, dict):
                    stack += list(x.values())
                elif isinstance(x, list):
                    stack += x
                elif x is not None:
                    vals.append(str(x))
            t = " ".join(vals)
        except ValueError:
            pass
    return set(WORD.findall(t.lower()))


def pair_check(fields: dict[str, str]) -> tuple[float, int, str, str] | None:
    """N10: 입력 → 출력 쌍이면 (출력 단어 중 입력에 있는 비율, 출력 단어 수, 입력 필드, 출력 필드). 쌍이 아니면 None.
    입력은 환경 내용 (N6) 이 있는 가장 긴 필드, 출력은 이름이 output · answer · markdown · json 등인 필드 (messages 면 assistant)."""
    out_k = "assistant" if "assistant" in fields else next((k for k in fields if OUT_COL.search(k)), None)
    if not out_k:
        return None
    ins = [k for k in fields if k != out_k and env_kind(fields[k])]
    if not ins:
        return None
    in_k = max(ins, key=lambda k: len(fields[k]))
    w = _words(fields[out_k])
    if len(w) < PAIR_MIN_WORDS:
        return None
    src = re.sub(r"\s+", " ", fields[in_k].lower())
    return sum(1 for x in w if x in src) / len(w), len(w), in_k, out_k


def check(text: str, seen: set[int], fields: dict[str, str] | None = None, near: set[int] | None = None) -> list[dict]:
    """텍스트 하나에 N1–N11 을 건다. 걸린 케이스 목록 (없으면 []). seen · near 는 이 데이터셋에서 앞서 본 텍스트 hash — 여기에 추가한다.
    fields 는 {필드: 텍스트} (text 는 그것을 이어 붙인 것). 없으면 텍스트 하나를 필드 하나로 본다."""
    fields = fields if fields is not None else ({"text": text} if text else {})
    near = near if near is not None else set()
    out = []
    n = len(text)
    if n < MIN_EMPTY:
        out.append(_case("N1", "N1-d", CRIT, f"센 텍스트 {n}자 (< {MIN_EMPTY})"))
    elif n < MIN_SHORT:
        out.append(_case("N2", "N2-b", -10, f"{n}자 (< {MIN_SHORT})"))
    elif n > MAX_LONG:
        out.append(_case("N3", "N3-b", -20, f"{n:,}자 (> {MAX_LONG:,})"))
    if n:
        sample = text[:BAD_SAMPLE_CHARS]
        bad = sample.count("�") + sum(1 for ch in sample if ord(ch) in _CTRL)
        ratio = bad / len(sample)
        if ratio >= BAD_CRIT:
            out.append(_case("N4", "N4-d", CRIT, f"깨진 글자 · 제어문자 {ratio:.1%} (≥ {BAD_CRIT:.0%})"))
        elif ratio >= BAD_WARN:
            out.append(_case("N4", "N4-b", -20, f"깨진 글자 · 제어문자 {ratio:.1%} (≥ {BAD_WARN:.0%})"))
    dup = False
    if n >= MIN_EMPTY:   # 빈 텍스트끼리 중복으로 세지 않음 (N1 이 이미 잡음)
        h = text_hash(text)
        if h in seen:
            out.append(_case("N5", "N5-d", CRIT, "앞 행과 텍스트가 같음"))
            dup = True
        else:
            seen.add(h)
    if n < MIN_EMPTY:
        return out
    env = env_kind(text)
    if not env:
        out.append(_case("N6", "N6-b", -20, "HTML · AX tree · view hierarchy · DOM 이 없음 (과제 · QA 글만)"))
    note = cut_note(fields)
    if note:
        out.append(_case("N7", "N7-b", -20, note[:160]))
    br = boiler_rate(fields)
    if br and br[0] >= BOILER_RATE:
        out.append(_case("N8", "N8-b", -10, f"HTML {br[1]:,}자 중 script · style · svg · 주석 {br[0]:.0%}"))
    key = near_key(text)
    if not dup and len(key) >= NEAR_MIN:
        h = text_hash(key)
        if h in near:
            out.append(_case("N9", "N9-b", -10, "태그 · 숫자 · 공백을 빼면 앞 행과 같음"))
        else:
            near.add(h)
    pc = pair_check(fields)
    if pc and pc[0] < PAIR_RATE:
        out.append(_case("N10", "N10-b", -20, f"{pc[3]} 단어 {pc[1]}개 중 {pc[0]:.0%} 만 {pc[2]} 에 있음"))
    t = n // 4
    if t > LONG_TOKENS:
        out.append(_case("N11", "N11-b", 0, f"≈{t:,} token, 32K 초과 (기록만, B8-b 와 같음)"))
    return out

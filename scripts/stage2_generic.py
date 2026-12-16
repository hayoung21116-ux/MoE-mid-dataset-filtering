"""Stage 2 일반 텍스트 규칙 N1–N5: "보류 (trajectory 아님 후보)" 데이터셋의 행을 점수만 매긴다.

trajectory 규칙(R1–R13)은 action · 관찰을 전제로 하므로 HTML 변환 · 추출 · QA 같은 데이터에는 안 맞는다.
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

센 텍스트 = `text_fields.plan_auto` 가 고른 열(또는 messages)의 텍스트를 이어 붙인 것. 어떤 열을 골랐는지는 summary 의 `text_fields` 에 남는다.
"""
from __future__ import annotations

import hashlib

import row_rules_sim as rr

CRIT = rr.CRIT
RULES = ["N1", "N2", "N3", "N4", "N5"]
MIN_EMPTY, MIN_SHORT, MAX_LONG = 20, 100, 1_000_000
BAD_WARN, BAD_CRIT = 0.01, 0.05
BAD_SAMPLE_CHARS = 200_000   # 깨진 글자 비율은 앞 20만 자로 잼 (큰 HTML 을 끝까지 훑지 않음)
_CTRL = set(range(0, 32)) - {9, 10, 13}


def _case(rule: str, case: str, points, note: str) -> dict:
    return dict(rule=rule, case=case, points=None if points == CRIT else points, critical=points == CRIT, note=note)


def text_hash(text: str) -> int:
    return int.from_bytes(hashlib.sha1(text.encode("utf-8", "replace")).digest()[:8], "big")


def check(text: str, seen: set[int]) -> list[dict]:
    """텍스트 하나에 N1–N5 를 건다. 걸린 케이스 목록 (없으면 []). seen 은 이 데이터셋에서 앞서 본 텍스트 hash — 여기에 추가한다."""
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
    if n >= MIN_EMPTY:   # 빈 텍스트끼리 중복으로 세지 않음 (N1 이 이미 잡음)
        h = text_hash(text)
        if h in seen:
            out.append(_case("N5", "N5-d", CRIT, "앞 행과 텍스트가 같음"))
        else:
            seen.add(h)
    return out

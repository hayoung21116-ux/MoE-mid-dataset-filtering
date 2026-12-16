"""행(dict) 하나에서 "센 텍스트" 를 뽑는 공통 도구 (count_tokens.py · stage2_generic.py 가 같이 쓴다).

필드 계획(plan): {"mode": "messages", "messages": 열} 또는 {"mode": "columns", "columns": [...]}.
`plan_auto` 가 앞 몇 행으로 자동 추정하고 (메타데이터 · 숫자 · bytes 열은 뺌), `texts_of` 가 행 하나에서 {필드: 텍스트} 를 돌려준다.
"""
from __future__ import annotations

import collections
import json
import re
import statistics

import stage2_adapters as sa

ROLES = ("system", "user", "assistant")


# 이름만 보고 토큰에 안 세는 열 (메타데이터). 틀렸으면 token_fields.json 에서 고쳐 --fields 로 준다.
BLOCK = re.compile(r"(^|_)(id|uid|uuid|url|uri|link|path|file|filename|image|img|screenshot|license|timestamp|time|date|"
                   r"hash|sha1|md5|idx|index|split|source|domain|website|lang|language)s?($|_)", re.I)


def get(row, path: str):
    try:
        return row[path] if path in row else sa.get_path(row, path)
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _as_msgs(v):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None
    if isinstance(v, list) and v and all(isinstance(m, dict) for m in v) \
            and all(any(k in m for k in sa.ROLE_KEYS) and any(k in m for k in sa.CONTENT_KEYS) for m in v):
        return v
    return None


def plan_auto(rows: list[dict]) -> dict:
    keys = list(dict.fromkeys(k for r in rows if isinstance(r, dict) for k in r))
    for k in keys:   # 메시지 열이 있으면 그것으로
        vals = [r.get(k) for r in rows if isinstance(r, dict) and r.get(k) is not None]
        if vals and all(_as_msgs(v) for v in vals):
            return dict(source="auto", mode="messages", messages=k, excluded={})
    cols, excl = [], {}
    for k in keys:
        vals = [r.get(k) for r in rows if isinstance(r, dict) and r.get(k) is not None]
        if BLOCK.search(k):
            excl[k] = "이름이 메타데이터 같음 (id · url · path · 시간 등)"
        elif not vals:
            excl[k] = "값이 모두 비어 있음"
        elif all(isinstance(v, (int, float, bool)) for v in vals):
            excl[k] = "숫자 · 불리언"
        elif any(isinstance(v, str) and v.startswith("<bytes") for v in vals):
            excl[k] = "이미지 · bytes"
        else:
            texts = [sa._text(v) for v in vals]
            if all(isinstance(v, str) for v in vals) and statistics.mean(len(t) for t in texts) < 12 and max(map(len, texts)) <= 40:
                excl[k] = "짧은 범주값 같음 (평균 12자 미만)"
            else:
                cols.append(k)
    return dict(source="auto", mode="columns", columns=cols, excluded=excl)


def plan_desc(plan: dict) -> list[str]:
    """로그 · 표에 보일 '센 필드' 이름들. 센 열이 하나도 없으면 빈 목록."""
    return [f"messages:{plan['messages']}"] if plan["mode"] == "messages" else list(plan.get("columns", []))


def texts_of(row, plan: dict) -> dict[str, str]:
    """행 하나 → {필드: 텍스트}. messages 모드의 필드 이름은 역할(system · user · assistant · other)."""
    out: dict[str, str] = {}
    if plan["mode"] == "messages":
        by = collections.defaultdict(list)
        for m in _as_msgs(get(row, plan["messages"])) or []:
            role = str(next((m[k] for k in sa.ROLE_KEYS if k in m), "")).lower()
            role = sa.ROLE_MAP.get(role, role)
            by[role if role in ROLES else "other"].append(sa._text(next((m[k] for k in sa.CONTENT_KEYS if k in m), "")))
        for role, L in by.items():
            if role not in plan.get("exclude_roles", ()):
                out[role] = "\n".join(L)
    else:
        for c in plan["columns"]:
            v = get(row, c)
            if isinstance(v, str) and v.startswith("<bytes"):
                continue
            t = sa._text(v)
            if t:
                out[c] = t
    return {k: v for k, v in out.items() if v}

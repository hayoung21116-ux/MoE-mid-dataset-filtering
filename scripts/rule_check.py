"""Rule v2 실행 점검 한 장 (12/29). `rules_v2.py score` 결과 폴더의 rule_summary.jsonl 만 읽는다 (원본 데이터 · API 불필요).

    python scripts/rule_check.py --rule runs/rule-v2-1229b --out runs/rule-check-1229b.md

보는 것 (통과 기준은 제안, 정하는 것은 하영님):
  1. 실행      끝까지 돌았나, 데이터셋 수, 느린 데이터셋 (읽기 · 단위 · 규칙 초)
  2. 경로      평가하지 못한 데이터셋과 이유 (read_error · hold_adapter · missing_files · X · 보류)
  3. 단위      전체 상태 · 등급
  4. 데이터셋  단위 수 · 등급 · 보류와 주된 사유 · 주된 실패 aspect
  5. 눈여겨볼 곳  단위 0 · 보류 50% 이상 · 전부 A (변별 없음)
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path


def read_jsonl(p: Path):
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "-"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rule", type=Path, required=True)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    S = list(read_jsonl(a.rule / "rule_summary.jsonl"))
    run = next((x for x in S if x.get("type") == "run"), {})
    ds = [x for x in S if x.get("type") == "dataset"]
    log = a.rule / "rule_v2.log"
    done = log.exists() and "끝:" in log.read_text(encoding="utf-8", errors="replace")[-2000:]
    L = [f"# Rule v2 점검 (`{a.rule.name}`)", ""]

    # 1. 실행
    scored = [x for x in ds if x.get("units")]
    secs = [(x["dataset"], x.get("seconds") or {}) for x in scored]
    total = sum(sum(v.values()) for _, v in secs)
    L += ["## 1. 실행", "",
          f"- 끝까지 돎: {'예' if done else '아니오 (로그에 끝 줄 없음 — 중단 · 진행 중?)'} · rule {run.get('rule_version')} · sample {run.get('sample')} · seed {run.get('seed')} · candidates {run.get('candidates')}",
          f"- 데이터셋 {len(ds)}개 중 단위가 나온 것 {len(scored)}개 · 데이터셋 시간 합 {total / 60:.1f}분 (병렬이면 실제 경과는 더 짧음)"]
    slow = sorted(secs, key=lambda t: -sum(t[1].values()))[:8]
    if slow and any(sum(v.values()) for _, v in slow):
        L.append("- 느린 데이터셋 (읽기 · 단위 · 규칙 초): " + " · ".join(
            f"`{d}` {v.get('read', 0):.0f}/{v.get('build', 0):.0f}/{v.get('rules', 0):.0f}" for d, v in slow))
    L.append("")

    # 2. 경로
    route = collections.defaultdict(list)
    for x in ds:
        if not x.get("units"):
            k = next(iter(x.get("status") or {"?": 1}))
            route[k].append(x)
    L += ["## 2. 평가하지 못한 데이터셋", ""]
    if not route:
        L.append("- 없음")
    for k, xs in sorted(route.items(), key=lambda t: -len(t[1])):
        L.append(f"- **{k}** {len(xs)}개: " + " · ".join(f"`{x['dataset']}`" + (f" ({x['note'][:80]})" if k == "read_error" and x.get("note") else "") for x in xs))
    L.append("")

    # 3. 단위
    st, gr = collections.Counter(), collections.Counter()
    for x in scored:
        st.update(x.get("status") or {})
        gr.update(x.get("grades") or {})
    n = sum(st.values())
    L += ["## 3. 단위", "",
          f"- 단위 {n:,}개: " + " · ".join(f"{k} {v:,} ({pct(v, n)})" for k, v in st.most_common()),
          "- 등급 (graded 중): " + " · ".join(f"{k} {v:,}" for k, v in gr.items() if v), ""]

    # 4. 데이터셋
    L += ["## 4. 데이터셋", "", "| 데이터셋 | 종류 | 단위 | A | B | C | drop | 보류 | 주된 보류 사유 | 주된 실패 aspect |", "|---|---|---:|---:|---:|---:|---:|---:|---|---|"]
    for x in sorted(scored, key=lambda x: x["dataset"].lower()):
        g = x.get("grades") or {}
        hr = x.get("hold_reasons") or {}
        fa = x.get("fail_aspects") or {}
        top_h = max(hr.items(), key=lambda t: t[1]) if hr else None
        top_f = max(fa.items(), key=lambda t: t[1]) if fa else None
        L.append(f"| `{x['dataset']}` | {x.get('dataset_type', '')} | {x['units']} | {g.get('A', 0)} | {g.get('B', 0)} | {g.get('C', 0)} | {g.get('drop', 0)} | "
                 f"{(x.get('status') or {}).get('hold', 0)} | {f'{top_h[0]} {top_h[1]}' if top_h else ''} | {f'{top_f[0]} {top_f[1]}' if top_f else ''} |")
    L.append("")

    # 5. 눈여겨볼 곳
    L += ["## 5. 눈여겨볼 곳", ""]
    flags = []
    for x in scored:
        u, s = x["units"], x.get("status") or {}
        g = x.get("grades") or {}
        graded = sum(g.values())
        if s.get("hold", 0) >= 0.5 * u:
            flags.append(f"- `{x['dataset']}`: 보류 {s.get('hold', 0)}/{u} — 사유 {dict(list((x.get('hold_reasons') or {}).items())[:3])}")
        elif graded >= 20 and g.get("A", 0) == graded:
            flags.append(f"- `{x['dataset']}`: graded {graded} 전부 A (Rule 변별 없음 — Judge 로 봐야 함)")
    for x in ds:
        if x.get("units") == 0 and (x.get("status") or {}).get("graded") is None and x.get("source_rows"):
            flags.append(f"- `{x['dataset']}`: 원본 {x['source_rows']}행 읽었는데 단위 0")
    L += flags or ["- 없음"]
    L.append("")

    text = "\n".join(L)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
        print(f"→ {a.out} ({len(text):,}자)")
    else:
        print(text)


if __name__ == "__main__":
    main()

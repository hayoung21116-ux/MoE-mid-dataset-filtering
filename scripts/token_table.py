"""종류별 토큰 표를 만든다. 이미 만든 jsonl 만 읽는다 (데이터셋은 안 읽음, 가벼움).

    python scripts/token_table.py --stage1 runs/1213-1444/stage1/stage1_gates.json \
        --all runs/tokens-all-full --stage2 runs/1213-1444/stage2-draft-1215-122528 \
        --draft-all <S2>/tokens-draft-all --abc <S2>/tokens-abc --a <S2>/tokens-a
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

KIND = {"browser": "browser-use", "browser-use": "browser-use", "gui": "gui-agent", "gui-agent": "gui-agent"}


def jl(p):
    out = {}
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                out[r.get("dataset") or r.get("id")] = r
    return out


def sel_tokens(r):
    if not r or r.get("status") != "ok":
        return 0
    v = r.get("tokens_est_selected")
    return v if v is not None else r.get("tokens_counted") or 0


def counted(r):  # 시간 초과 (부분 집계) 도 추정 총 토큰이 있으면 센 것으로 본다
    return bool(r) and (r.get("status") == "ok" or str(r.get("status", "")).startswith("시간 초과")) and bool(r.get("tokens_est_total") or r.get("tokens_counted"))


def all_tokens(r):
    if not counted(r):
        return 0
    v = r.get("tokens_est_total")
    return v if v is not None else r.get("tokens_counted") or 0


def cell(t, c):
    v = f"{t[c]:,}"
    if c in ("abc 토큰 수", "a 토큰 수") and t["draft 전체 토큰 수"]:
        v += f" ({t[c] / t['draft 전체 토큰 수'] * 100:.1f}%)"  # draft 전체 토큰 수 대비
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage1", required=True, type=Path)
    ap.add_argument("--all", required=True, type=Path, help="count_tokens all 결과 폴더 (token_counts.jsonl)")
    ap.add_argument("--stage2", required=True, type=Path)
    ap.add_argument("--draft-all", type=Path)
    ap.add_argument("--abc", type=Path)
    ap.add_argument("--a", type=Path)
    a = ap.parse_args()

    s1 = json.load(open(a.stage1, encoding="utf-8"))
    allc = jl(a.all / "token_counts.jsonl")
    s2 = {r["dataset"]: r for r in map(json.loads, open(a.stage2 / "stage2_summary.jsonl", encoding="utf-8"))
          if r.get("type") == "dataset" and r.get("grades")}
    used = {k: (jl(p / "token_counts.jsonl") if p else {}) for k, p in
            (("draft", a.draft_all), ("abc", a.abc), ("a", a.a))}

    names = set(s1) | set(allc) | set(s2)
    kind = {}
    for n in names:
        c = (s1.get(n) or {}).get("category") or (allc.get(n) or {}).get("category") or (s2.get(n) or {}).get("domain")
        kind[n] = KIND.get(c, c)
    cols = ["전체", "전체 토큰을 센 것", "전체 토큰 수", "Stage 1에서 빠진 것", "빠진 토큰 수",
            "draft 점수를 매긴 것", "draft 전체 토큰 수", "abc 토큰 수", "a 토큰 수"]
    T = defaultdict(lambda: defaultdict(int))
    for n in names:
        k = kind[n]
        for key in (k, "합계"):
            t = T[key]
            t["전체"] += 1
            r = allc.get(n)
            if counted(r):
                t["전체 토큰을 센 것"] += 1
                t["전체 토큰 수"] += all_tokens(r)
            if (s1.get(n) or {}).get("decision") == "제외" and counted(r):  # 센 것 중 빠진 것
                t["Stage 1에서 빠진 것"] += 1
                t["빠진 토큰 수"] += all_tokens(r)
            if n in s2:
                t["draft 점수를 매긴 것"] += 1
                t["draft 전체 토큰 수"] += sel_tokens(used["draft"].get(n))
                t["abc 토큰 수"] += sel_tokens(used["abc"].get(n))
                t["a 토큰 수"] += sel_tokens(used["a"].get(n))
    print("| 종류 | " + " | ".join(cols) + " |")
    print("|---|" + "---:|" * len(cols))
    for k in sorted(x for x in T if x != "합계") + ["합계"]:
        print(f"| {k} | " + " | ".join(cell(T[k], c) for c in cols) + " |")
    miss = [n for n in s2 if n not in used["draft"]] if used["draft"] else []
    if miss:
        print(f"\n(draft 전체를 못 센 {len(miss)}개: {', '.join(sorted(miss)[:8])}…)")


if __name__ == "__main__":
    main()

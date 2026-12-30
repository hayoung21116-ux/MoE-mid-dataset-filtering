"""전체 실행 예상 (12/30 하영님 요청): 10행 시험 결과 × Stage 1 의 전체 행 수 → 데이터셋별 Judge 요청 · token · 시간, Rule 시간.

파일만 읽는다 (원본 데이터 · API 불필요):
    python scripts/estimate_full.py --stage1 runs/1218-0900/stage1/stage1_gates.json --run runs/s10-1230j \
        [--judge-workers 4 8 16] [--rule-workers 3] [--out runs/s10-1230j/estimate.md]

- 행당 요청 수 · token · 초 는 시험에서 그 데이터셋이 받은 값 (시험에서 단위 · 요청이 0 이면 전체에서도 0 으로 봄).
- Judge 시간 = 요청 수 × 평균 응답 초 ÷ 동시 요청 수 (gateway 가 그만큼 받아 준다는 가정).
- Rule 시간은 거칠다: 시험의 (단위 만들기 + 규칙) 초 ÷ 표본 행 × 전체 행 + 읽기 초 ÷ 훑은 행 × 전체 행. 병렬 · 큰 데이터셋 순차는 반영하지 않은 합.
- num_rows 는 Stage 1 이 센 값 (zip · 여러 파일 데이터셋은 실제와 다를 수 있음).
"""
import argparse
import collections
import json
import statistics
from pathlib import Path


def iter_jsonl(p: Path):
    if not p.exists():
        return
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def hours(s: float) -> str:
    return f"{s / 3600:,.1f}h" if s >= 3600 else f"{s / 60:,.0f}m"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stage1", type=Path, required=True)
    p.add_argument("--run", type=Path, required=True, help="10행 시험 폴더 (rule/ · judge/ 가 있는 곳)")
    p.add_argument("--judge-workers", type=int, nargs="+", default=[4, 8, 16])
    p.add_argument("--rule-workers", type=int, default=3)
    p.add_argument("--scan-cap", type=int, default=1000, help="시험에서 준 --scan-cap (읽기 초를 행당으로 나눌 때)")
    p.add_argument("--caps", type=int, nargs="+", default=[1000, 2000, 5000, 10000], help="데이터셋당 행 상한을 두면 (표본) 얼마인지")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)

    g = json.loads(a.stage1.read_text())
    summ = {s["dataset"]: s for s in iter_jsonl(a.run / "rule" / "rule_summary.jsonl") if s.get("type") == "dataset"}
    req_ds = {}
    for r in iter_jsonl(a.run / "judge" / "requests.jsonl"):
        req_ds[r["uid"]] = r.get("dataset")
    resp = {}
    for r in iter_jsonl(a.run / "judge" / "responses.jsonl"):
        if r.get("usage") and not r.get("error"):
            resp[r["uid"]] = r   # 마지막 성공
    n_req = collections.Counter(req_ds.values())
    tok = collections.defaultdict(lambda: [[], [], []])
    for uid, r in resp.items():
        d = tok[req_ds.get(uid)]
        d[0].append(int(r["usage"].get("prompt_tokens") or 0))
        d[1].append(int(r["usage"].get("completion_tokens") or 0))
        if isinstance(r.get("seconds"), (int, float)):
            d[2].append(r["seconds"])
    allp = [x for v in tok.values() for x in v[0]]
    allc = [x for v in tok.values() for x in v[1]]
    alls = [x for v in tok.values() for x in v[2]]
    mp, mc, ms = (statistics.mean(x) if x else 0 for x in (allp, allc, alls))

    rows, miss, unknown = [], [], []
    for ds, v in g.items():
        if v.get("decision") == "제외":
            continue
        N = int(v.get("num_rows") or 0)
        s = summ.get(ds)
        if s is None:
            miss.append(ds)
            continue
        k = min(10, N) or 1                          # 시험에서 뽑은 행 수
        q = n_req.get(ds, 0) / k                     # 행당 요청
        t = tok.get(ds)
        pin = statistics.mean(t[0]) if t and t[0] else mp
        pout = statistics.mean(t[1]) if t and t[1] else mc
        sec = statistics.mean(t[2]) if t and t[2] else ms
        R = q * N
        sc = s.get("seconds") or {}
        rule = (sc.get("build", 0) + sc.get("rules", 0)) / k * N + sc.get("read", 0) / max(1, min(a.scan_cap, N)) * N
        if N == 0 and s.get("units"):
            unknown.append(ds)
        rows.append(dict(ds=ds, N=N, R=R, q=q, sec=sec, pin=pin, pout=pout,
                         tin=R * pin, tout=R * pout, jsec=R * sec, rule=rule, units=s.get("units", 0)))
    rows.sort(key=lambda r: -r["R"])
    TR = sum(r["R"] for r in rows)
    TI = sum(r["tin"] for r in rows)
    TO = sum(r["tout"] for r in rows)
    TJ = sum(r["jsec"] for r in rows)
    TRu = sum(r["rule"] for r in rows)

    L = [f"# 전체 실행 예상 (`{a.run.name}` 10행 시험 × Stage 1 행 수)", "",
         "## 합계", "",
         f"- 데이터셋 {len(rows)}개 · 전체 행 {sum(r['N'] for r in rows):,}",
         f"- **Judge 요청 {TR:,.0f}개** · 입력 {TI / 1e6:,.0f}M · 출력 {TO / 1e6:,.0f}M token "
         f"(시험 평균: 입력 {mp:,.0f} · 출력 {mc:,.0f} token · {ms:.1f}s / 요청)",
         "- **Judge 시간** (요청 × 평균 초 ÷ 동시 요청 수): " + " · ".join(f"{w}개 동시 {hours(TJ / w)}" for w in a.judge_workers),
         f"- Rule 시간 (참고만): 10행 시험의 초가 너무 작아 믿기 어렵다 (순차 합 {hours(TRu)}). 실제 기록: Synatra 10만 행 152초 · MT-Mind2Web 600행 181초",
         "", "## 데이터셋당 행 상한을 두면 (표본)", "",
         "| 행 상한 | 요청 | 입력 M token | 출력 M token | " + " | ".join(f"Judge {w}개 동시" for w in a.judge_workers) + " |",
         "|---:|---:|---:|---:|" + "---:|" * len(a.judge_workers)]
    for c in a.caps:
        R = sum(r["q"] * min(r["N"], c) for r in rows)
        I = sum(r["q"] * min(r["N"], c) * r["pin"] for r in rows)
        O = sum(r["q"] * min(r["N"], c) * r["pout"] for r in rows)
        S = sum(r["q"] * min(r["N"], c) * r["sec"] for r in rows)
        L.append(f"| {c:,} | {R:,.0f} | {I / 1e6:,.0f} | {O / 1e6:,.0f} | " + " | ".join(hours(S / w) for w in a.judge_workers) + " |")
    if unknown:
        L += ["", f"- ⚠ Stage 1 행 수가 0 인데 시험에서는 단위가 나온 데이터셋 {len(unknown)}개 → 위 합계에서 빠짐 (실제는 더 큼): "
              + " · ".join(f"`{x}`" for x in unknown)]
    L += ["", "## 데이터셋 (요청 많은 순)", "",
         "| 데이터셋 | 전체 행 | 예상 요청 | 비중 | 입력 M token | 출력 M token | Judge 시간 (동시 %d) | Rule 시간 (순차) |" % a.judge_workers[0],
         "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        L.append(f"| `{r['ds']}` | {r['N']:,} | {r['R']:,.0f} | {r['R'] / TR * 100 if TR else 0:.1f}% | {r['tin'] / 1e6:,.1f} | {r['tout'] / 1e6:,.1f} | "
                 f"{hours(r['jsec'] / a.judge_workers[0])} | {hours(r['rule'])} |")
    if miss:
        L += ["", f"- 시험 결과에 없는 데이터셋 {len(miss)}개 (예상에서 빠짐): " + " · ".join(f"`{x}`" for x in miss[:20])]
    L += ["", "- 행당 요청 · token · 초는 시험 10행에서 잰 값이라 데이터셋마다 오차가 크다. 요청 수는 `--no-call` 전체 실행이 정확한 값."]
    txt = "\n".join(L) + "\n"
    if a.out:
        a.out.write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()

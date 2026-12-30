"""Judge v2 시험 응답 점검 (12/29). 실제 호출 몇십 건을 받은 뒤 "써도 되나" 를 보는 표 하나.

    python scripts/judge_check.py --judge runs/judge-v2-1229-p20 [--rule runs/rule-v2-1229] [-k 5] [--out runs/judge-check.md]

먼저 `judge_v2.py score --judge <같은 폴더>` 를 돌려 judge_units.jsonl 을 만든다.

1. 통신   — API 오류 · finish_reason (length = 답이 잘림) · 요청당 token · 시간 · 전체 예상 token
2. 형식   — 단위 상태 (graded · hold · parser_error) · parser_error 사유
3. 점수   — 문항별 0–5 분포 · null 사유 · 등급 · 보류 사유 · 상한. 한 값만 나오는 문항 (변별 없음) 표시
4. 근거   — 점수를 줬는데 관찰 메모 · 근거 id 가 빈 비율
5. Rule 대비 (--rule) — 같은 단위 (step_uid + input_hash) 의 등급 교차표
6. 표본   — k 개 단위의 입력 (앞 · 뒤) · 답 원문 · 점수 · Rule 등급. 사람이 직접 맞는지 읽는다

판단 기준 (제안, 하영님이 정함): API 오류 0 · length 0, parser_error < 5%, 문항마다 점수가 한 값만은 아님,
근거 빈 비율 낮음, 표본을 읽었을 때 점수 · 메모가 입력과 맞음.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import statistics
from pathlib import Path


def iter_jsonl(p: Path):
    if not p.exists():
        return
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def short(s, n):
    s = str(s or "").replace("\n", "⏎")
    return s if len(s) <= n else s[: n // 2] + f" …(+{len(s) - n:,})… " + s[-n // 2:]


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "-"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--judge", type=Path, required=True)
    p.add_argument("--rule", type=Path)
    p.add_argument("-k", type=int, default=5, help="사람이 읽을 표본 수")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--dataset", help="표본을 이 이름이 들어간 데이터셋에서만 (쉼표로 여러 개: 데이터셋마다 k 개)")
    p.add_argument("--status", help="표본을 이 등급 · 상태 (hold · C · parser_error …) 에서만")
    a = p.parse_args(argv)
    # 12/30: 큰 파일은 흘려 읽고 필요한 것만 남긴다 (전체 실행의 requests · rule_steps 는 수십 GB, 컨테이너 메모리 28GB)
    reqs = {}
    for r in iter_jsonl(a.judge / "requests.jsonl"):
        reqs[r["uid"]] = dict(dataset=r.get("dataset"))
    resp = {}
    for r in iter_jsonl(a.judge / "responses.jsonl"):
        resp[r["uid"]] = r   # 마지막 것
    got = [u for u in iter_jsonl(a.judge / "judge_units.jsonl") if u["request_uid"] in resp]
    L = [f"# Judge 시험 점검 (`{a.judge.name}`)", ""]

    # 1. 통신
    R = list(resp.values())
    err = [r for r in R if r.get("error")]
    fin = collections.Counter(r.get("finish") or "-" for r in R if not r.get("error"))
    pt = [int((r.get("usage") or {}).get("prompt_tokens") or 0) for r in R if r.get("usage")]
    ct = [int((r.get("usage") or {}).get("completion_tokens") or 0) for r in R if r.get("usage")]
    sec = [r["seconds"] for r in R if isinstance(r.get("seconds"), (int, float))]
    L += ["## 1. 통신", "", f"- 요청 {len(reqs):,}개 중 응답 {len(R):,}개 · API 오류 {len(err)} · finish {dict(fin)}"]
    if pt:
        L.append(f"- token/요청: 입력 평균 {statistics.mean(pt):,.0f} (최대 {max(pt):,}) · 출력 평균 {statistics.mean(ct):,.0f} (최대 {max(ct):,})"
                 + (f" · 시간 평균 {statistics.mean(sec):.1f}s" if sec else ""))
        rest = len(reqs) - len(R)
        L.append(f"- 남은 {rest:,}개 예상: 입력 {statistics.mean(pt) * rest:,.0f} · 출력 {statistics.mean(ct) * rest:,.0f} token")
    per = collections.Counter(r.get("dataset") for r in reqs.values())
    L.append("- 요청이 많은 데이터셋 (비용이 가는 곳): " + " · ".join(f"`{k}` {v} ({pct(v, len(reqs))})" for k, v in per.most_common(6)))
    for r in err[:5]:
        L.append(f"  - 오류 `{r['uid']}`: {short(r.get('error'), 200)}")
    if fin.get("length"):
        L.append("  - ⚠ finish=length: 답이 max_tokens 에서 잘림 → eval_config judge.max_tokens 또는 --max-tokens 를 올려야 함")
    L.append("")

    # 2. 형식
    st = collections.Counter(u["status"] for u in got)
    L += ["## 2. 형식", "", f"- 응답 받은 단위 {len(got):,}개: " + " · ".join(f"{k} {v} ({pct(v, len(got))})" for k, v in st.most_common())]
    pe = collections.Counter(u.get("error", "")[:120] for u in got if u["status"] == "parser_error")
    for m, n in pe.most_common(5):
        L.append(f"  - parser_error {n}: {m}")
    warn = collections.Counter(w.split(":", 1)[-1].strip()[:80] for u in got for w in u.get("warnings") or [])
    if warn:
        L.append("- 경고: " + " · ".join(f"{k} {v}" for k, v in warn.most_common(5)))
    L.append("")

    # 3. 점수
    scored = [u for u in got if u.get("scores")]
    qs = sorted({q for u in scored for q in u["scores"]})
    L += ["## 3. 점수", "", "| 문항 | 0 | 1 | 2 | 3 | 4 | 5 | null: not_applicable | null: insufficient_evidence | 변별 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for q in qs:
        vals = [u["scores"][q] for u in scored if q in u["scores"]]
        stt = [u["statuses"].get(q) for u in scored if q in u["scores"]]
        h = collections.Counter(v for v in vals if isinstance(v, (int, float)))
        flat = "⚠ 한 값만" if len(h) == 1 and sum(h.values()) >= 10 else ""
        L.append(f"| {q} | " + " | ".join(str(h.get(i, 0)) for i in range(6))
                 + f" | {stt.count('not_applicable')} | {stt.count('insufficient_evidence')} | {flat} |")
    g = collections.Counter(u.get("grade") or u["status"] for u in got)
    L += ["", "- 등급: " + " · ".join(f"{k} {v}" for k, v in g.most_common())]
    hold = collections.Counter(h for u in got for h in u.get("hold_reasons") or [])
    if hold:
        L.append("- 보류 사유: " + " · ".join(f"{k} {v}" for k, v in hold.most_common(6)))
    cap = collections.Counter(u.get("cap") for u in got if u.get("cap"))
    if cap:
        L.append("- 상한 적용: " + " · ".join(f"{k} {v}" for k, v in cap.most_common()))
    iss = collections.Counter(i.get("code") for u in got for i in u.get("issues") or [])
    if iss:
        L.append("- issue code: " + " · ".join(f"{k} {v}" for k, v in iss.most_common(8)))
    by_ds = collections.defaultdict(collections.Counter)
    for u in got:
        by_ds[u["dataset"]][u.get("grade") or u["status"]] += 1
    L += ["", "| 데이터셋 | 단위 | 등급 · 상태 |", "|---|---:|---|"]
    for ds, c in sorted(by_ds.items()):
        L.append(f"| `{ds}` | {sum(c.values())} | " + " · ".join(f"{k} {v}" for k, v in c.most_common()) + " |")
    L.append("")

    # 4. 근거
    n_sc = n_empty = 0
    for u in scored:
        for q, ev in (u.get("evidence") or {}).items():
            if u["statuses"].get(q) != "scored":
                continue
            n_sc += 1
            note, ids = (ev + [None, None])[:2]
            if not str(note or "").strip() and not ids:
                n_empty += 1
    L += ["## 4. 근거", "", f"- 점수를 준 문항 {n_sc:,}개 중 관찰 메모 · 근거 id 가 모두 빈 것 {n_empty} ({pct(n_empty, n_sc)})", ""]

    # 5. Rule 대비
    rule = {}
    if a.rule:
        need = {u["step_uid"] for u in got}
        for r in iter_jsonl(a.rule / "rule_steps.jsonl"):
            if r["step_uid"] in need:
                rule[r["step_uid"]] = r
        x = collections.Counter()
        n_mis = 0
        for u in got:
            r = rule.get(u["step_uid"])
            if not r:
                continue
            if r.get("input_hash") != u.get("input_hash"):
                n_mis += 1
                continue
            x[(r["grade"] if r["status"] == "graded" else r["status"], u.get("grade") or u["status"])] += 1
        rows = sorted({k[0] for k in x})
        cols = sorted({k[1] for k in x})
        L += ["## 5. Rule 대비 (행 = Rule, 열 = Judge)", "", f"- 입력 hash 불일치 {n_mis} (0 이어야 함)", "",
              "| Rule \\ Judge | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
        for rk in rows:
            L.append(f"| {rk} | " + " | ".join(str(x.get((rk, c), 0)) for c in cols) + " |")
        L.append("")

    # 6. 표본
    rng = random.Random(a.seed)
    pool = [u for u in got if (not a.dataset or any(x.strip() and x.strip() in u.get("dataset", "") for x in a.dataset.split(","))) and (not a.status or a.status in (u.get("grade"), u.get("status")))]
    if a.dataset and "," in a.dataset:   # 여러 데이터셋이면 데이터셋마다 k 개
        by = collections.defaultdict(list)
        for u in pool:
            by[u["dataset"]].append(u)
        pick = [x for d in sorted(by) for x in rng.sample(by[d], min(a.k, len(by[d])))]
    else:
        pick = rng.sample(pool, min(a.k, len(pool)))
    L += ["## 6. 표본 (직접 읽고 점수 · 메모가 입력과 맞는지 본다)", ""]
    want = {u["request_uid"] for u in pick}
    full = {r["uid"]: r for r in iter_jsonl(a.judge / "requests.jsonl") if r["uid"] in want} if want else {}
    for u in pick:
        rq = full.get(u["request_uid"]) or {}
        msgs = rq.get("messages") or []
        user = next((m.get("content") for m in reversed(msgs) if m.get("role") == "user"), "")
        if isinstance(user, list):
            user = " ".join(str(c.get("text") or "[image]") for c in user if isinstance(c, dict))
        r = rule.get(u["step_uid"]) or {}
        L += [f"### `{u['dataset']}` · {u['step_uid']} · Judge {u.get('grade') or u['status']}"
              + (f" · Rule {r.get('grade') if r.get('status') == 'graded' else r.get('status')}" if r else ""), ""]
        L.append("- 점수: " + ", ".join(f"{q}={v}({u['statuses'].get(q, '')[:3]})" for q, v in (u.get("scores") or {}).items()))
        for q, ev in (u.get("evidence") or {}).items():
            L.append(f"  - {q}: {short((ev or [''])[0], 220)} · 근거 {(ev + [None, None])[1]}")
        if r.get("issues"):
            L.append("- Rule issue: " + ", ".join(i["issue_id"] for i in r["issues"]))
        L += ["", "입력 (요청의 마지막 user 글, 앞 · 뒤):", "```", short(user, 2400), "```",
              "답 원문:", "```", short((resp.get(u["request_uid"]) or {}).get("content"), 1500), "```", ""]
    txt = "\n".join(L) + "\n"
    if a.out:
        a.out.write_text(txt, encoding="utf-8")
        print(f"→ {a.out} ({len(txt):,}자)")
    else:
        print(txt)


if __name__ == "__main__":
    main()

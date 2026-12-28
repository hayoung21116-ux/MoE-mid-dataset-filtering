"""Phase 4 (12/28): Rule v2 × Judge v2 교차표 · 다양성 보존 · viewer.

같은 단위 (step_uid) 와 같은 입력 (input_hash) 일 때만 잇는다. Judge 가 없는 단위에 Rule 등급을 대신 넣지 않는다:
상태 (보류 · 미평가 · parser 오류 · 미연결) 는 등급 칸 밖에 따로 센다.

    python scripts/cross_v2.py --rule runs/rule-v2-1228 --judge runs/judge-v2-1228 --out runs/cross-v2-1228
    python scripts/cross_v2.py ... --tokenizer /path/to/local/tokenizer     # 실제 tokenizer (없으면 글자 수 / 4 추정)
    python scripts/cross_v2.py ... --config my.json                          # selection_preview 만 바꿔 다시

출력: cross_report.json (모든 표), cross_rows.jsonl (단위별 Rule · Judge 한 줄), eval_v2_viewer.html (한 파일 viewer).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_v2 as rv  # noqa: E402

G = ["A", "B", "C", "drop"]
ORD = {"A": 3, "B": 2, "C": 1, "drop": 0}
# Rule aspect ↔ Judge 문항 · issue code: 같은 결함을 둘 다 보는 곳만 비교한다 (나머지는 서로 못 보는 영역)
ASPECT_MAP = {"Grounding": dict(q=["q1", "p3"], codes=["wrong_target"]),
              "Repetition": dict(q=["q1"], codes=["loop"]),
              "Consistency": dict(q=["q1"], codes=["bad_transition"]),
              "Validity": dict(q=["q1", "p3"], codes=["wrong_value", "broken_pair"]),
              "Usability": dict(q=["p1", "p2"], codes=["missing_context"]),
              "Integrity": dict(q=["p2"], codes=[])}
DIV_AXES = ("platform", "obs", "action", "reasoning", "layout", "task", "recovery", "unknown_format")


def read_jsonl(p: Path):
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


# --------------------------------------------------------------------------- 지표

def rank(v):
    s = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and v[s[j + 1]] == v[s[i]]:
            j += 1
        for k in range(i, j + 1):
            r[s[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x, y):
    if len(x) < 3:
        return None
    rx, ry = rank(x), rank(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return round(num / den, 4) if den else None


def weighted_kappa(pairs):
    """quadratic weighted kappa on A/B/C/drop."""
    n = len(pairs)
    if n < 2:
        return None
    k = len(G)
    O = [[0] * k for _ in range(k)]
    for a, b in pairs:
        O[G.index(a)][G.index(b)] += 1
    ra = [sum(O[i]) for i in range(k)]
    cb = [sum(O[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * O[i][j]
            den += w * ra[i] * cb[j] / n
    return round(1 - num / den, 4) if den else None


def table(rows):
    """4×4 + 상태 칸. rows = cross 레코드."""
    T = {r: {j: 0 for j in G} for r in G}
    states = collections.Counter()
    pairs, sx, sy = [], [], []
    for r in rows:
        rg, jg = r["rule_grade"], r["judge_grade"]
        if rg in G and jg in G:
            T[rg][jg] += 1
            pairs.append((rg, jg))
            if r["rule_score"] is not None and r["judge_score"] is not None:
                sx.append(r["rule_score"])
                sy.append(r["judge_score"])
        else:
            states[f"rule:{rg or r['rule_status']}|judge:{jg or r['judge_status']}"] += 1
    n = len(pairs)
    agree = sum(a == b for a, b in pairs)
    adj = sum(abs(ORD[a] - ORD[b]) <= 1 for a, b in pairs)
    severe = sum(abs(ORD[a] - ORD[b]) >= 2 for a, b in pairs)
    return dict(n_total=len(rows), n_both=n, table=T, states=dict(states.most_common()),
                agreement=round(agree / n, 4) if n else None, adjacent=round(adj / n, 4) if n else None,
                severe=severe, kappa_w=weighted_kappa(pairs), spearman=spearman(sx, sy),
                rule_only_flags=sum(1 for a, b in pairs if ORD[a] < ORD[b]),
                judge_only_flags=sum(1 for a, b in pairs if ORD[b] < ORD[a]))


def coverage(rows):
    c = collections.Counter()
    for r in rows:
        c["units"] += 1
        c["rule:" + (r["rule_status"] or "missing")] += 1
        c["judge:" + (r["judge_status"] or "missing")] += 1
        if r["rule_grade"] in G and r["judge_grade"] in G:
            c["both_graded"] += 1
    return dict(c)


def aspect_compare(rows):
    out = {}
    for asp, m in ASPECT_MAP.items():
        both = rule_only = judge_only = 0
        n = 0
        for r in rows:
            if r["judge_status"] != "graded":
                continue
            n += 1
            rf = asp in (r.get("rule_fail_aspects") or [])
            jl = any((r.get("judge_scores") or {}).get(q) is not None and r["judge_scores"][q] <= 2 for q in m["q"]) or \
                any(c in (r.get("judge_issue_codes") or []) for c in m["codes"])
            both += rf and jl
            rule_only += rf and not jl
            judge_only += jl and not rf
        out[asp] = dict(comparable=n, both=both, rule_only=rule_only, judge_only=judge_only, judge_questions=m["q"], judge_codes=m["codes"])
    return out


# --------------------------------------------------------------------------- 다양성

def axes(u: dict, rrec: dict | None) -> dict:
    tt = u.get("target_type") or ""
    return dict(platform=u.get("platform") or "unknown", obs=u.get("obs_repr") or ("image" if u.get("images") else "unknown"),
                action=u.get("action_repr") or ("n/a" if u.get("kind") != "T" else "unknown"),
                reasoning=u.get("reasoning_form") or "none", layout=u.get("layout") or ("record" if u.get("kind") != "T" else "single"),
                task=f"{u.get('kind')}:{tt}" + (f"/{u.get('e_role')}" if u.get("e_role") else ""),
                recovery="recovery" if rrec and rrec.get("recovery") else "no",
                unknown_format="unknown" if (u.get("action_repr") in ("unknown", "unknown_format") or u.get("obs_repr") == "unknown") else "known")


def tokens_of(u: dict, tok):
    chars = sum(u.get(k + "_chars", 0) or 0 for k in ("instruction", "obs", "output", "explanation", "source", "question", "answer"))
    if tok is None:
        return chars / 4, "chars/4"
    text = " ".join(str(u.get(k) or "") for k in ("instruction", "obs", "output"))   # units.jsonl 은 잘린 글 → 비율로 보정
    shown = max(1, len(text))
    return len(tok.encode(text)) * chars / shown, "tokenizer(scaled)"


def diversity(units, keep, rule_by, tok):
    before = {a: collections.Counter() for a in DIV_AXES}
    after = {a: collections.Counter() for a in DIV_AXES}
    tb = {a: collections.Counter() for a in DIV_AXES}
    ta = {a: collections.Counter() for a in DIV_AXES}
    method = "chars/4"
    for u in units:
        ax = axes(u, rule_by.get(u["step_uid"]))
        t, method = tokens_of(u, tok)
        k = keep(u["step_uid"])
        for a, v in ax.items():
            before[a][v] += 1
            tb[a][v] += t
            if k:
                after[a][v] += 1
                ta[a][v] += t
    out = {}
    for a in DIV_AXES:
        cats = sorted(set(before[a]) | set(after[a]), key=lambda c: -before[a][c])
        nb, na = sum(before[a].values()) or 1, sum(after[a].values()) or 1
        out[a] = [dict(value=c, before=before[a][c], after=after[a][c], share_before=round(before[a][c] / nb, 4),
                       share_after=round(after[a][c] / na, 4), kept=round(after[a][c] / before[a][c], 4) if before[a][c] else None,
                       tokens_before=round(tb[a][c]), tokens_after=round(ta[a][c]), lost=before[a][c] > 0 and after[a][c] == 0) for c in cats]
    return out, method


# --------------------------------------------------------------------------- main

def build(rule_dir: Path, judge_dir: Path | None, cfg: dict, tok=None) -> dict:
    units = read_jsonl(rule_dir / "units.jsonl")
    U = {u["step_uid"]: u for u in units}
    rsteps = {r["step_uid"]: r for r in read_jsonl(rule_dir / "rule_steps.jsonl")}
    reps = {e["episode_uid"]: e for e in read_jsonl(rule_dir / "rule_episodes.jsonl")}
    jun = {}
    if judge_dir:
        for j in read_jsonl(judge_dir / "judge_units.jsonl"):
            jun.setdefault(j["step_uid"], j)
    jeps = {e["episode_uid"]: e for e in read_jsonl(judge_dir / "judge_episodes.jsonl")} if judge_dir else {}
    targets = {t["step_uid"]: t for t in read_jsonl(judge_dir / "targets.jsonl")} if judge_dir else {}
    rows = []
    for uid, r in rsteps.items():
        u = U.get(uid, {})
        j = jun.get(uid)
        jstatus = None
        if j is None:
            jstatus = (targets.get(uid) or {}).get("state") or "not_requested"
        elif j["input_hash"] != r["input_hash"]:
            jstatus, j = "join_hash_mismatch", None
        else:
            jstatus = j["status"]
        rows.append(dict(step_uid=uid, source_uid=r["source_uid"], dataset=r["dataset"], kind=r["kind"], unit=r["unit"],
                         input_hash=r["input_hash"], rule_version=r.get("rule_version"), judge_version=(j or {}).get("judge_version"),
                         rule_status=r["status"], rule_grade=r["grade"] if r["status"] == "graded" else None, rule_score=r.get("score"),
                         judge_status=jstatus, judge_grade=(j or {}).get("grade") if jstatus == "graded" else None,
                         judge_score=(j or {}).get("score") if jstatus == "graded" else None,
                         judge_scores=(j or {}).get("scores"), judge_issue_codes=[x["code"] for x in (j or {}).get("issues") or []],
                         judge_q4=(j or {}).get("q4"), action_grade=(j or {}).get("action_grade"), explanation_grade=(j or {}).get("explanation_grade"),
                         rule_fail_aspects=sorted({c["aspect"] for c in r["checks"] if c["status"] == "fail" and c.get("severity") not in (None, "warning")}),
                         rule_issues=[i["issue_id"] for i in r.get("issues") or []], rule_hold=r.get("hold_reasons"),
                         eligibility=r.get("eligibility"), obs_repr=u.get("obs_repr"), action_repr=u.get("action_repr"),
                         platform=u.get("platform"), target_type=r.get("target_type"), e_role=r.get("e_role")))
    ep_rows = []
    for ep, e in reps.items():
        j = jeps.get(ep)
        ep_rows.append(dict(step_uid=ep, dataset=e["dataset"], kind="T", unit="episode", rule_status=e["status"],
                            rule_grade=e["grade"] if e["status"] == "graded" else None, rule_score=e.get("score"),
                            judge_status=(j or {}).get("status") or "not_requested",
                            judge_grade=(j or {}).get("grade") if (j or {}).get("status") == "graded" else None,
                            judge_score=(j or {}).get("score") if (j or {}).get("status") == "graded" else None))

    def grp(key):
        d = collections.defaultdict(list)
        for r in rows:
            d[key(r)].append(r)
        return {k: table(v) for k, v in sorted(d.items(), key=lambda kv: -len(kv[1]))}

    sev = [dict(step_uid=r["step_uid"], dataset=r["dataset"], rule=r["rule_grade"], judge=r["judge_grade"], rule_issues=r["rule_issues"],
                judge_issue_codes=r["judge_issue_codes"], judge_scores=r["judge_scores"])
           for r in rows if r["rule_grade"] in G and r["judge_grade"] in G and abs(ORD[r["rule_grade"]] - ORD[r["judge_grade"]]) >= 2]
    sp = cfg.get("selection_preview", {})

    def keep(uid):
        r = next((x for x in [row_by.get(uid)] if x), None)
        if not r:
            return False
        if r["rule_status"] == "graded" and r["rule_grade"] not in sp.get("rule_keep", ["A", "B"]):
            return False
        if r["judge_status"] == "graded":
            return r["judge_grade"] in sp.get("judge_keep", ["A", "B"])
        return bool(sp.get("keep_unjudged", True))

    row_by = {r["step_uid"]: r for r in rows}
    div, tmethod = diversity(units, keep, rsteps, tok)
    elig = collections.Counter(x.split(":")[0] for r in rows for x in ((r.get("eligibility") or {}).get("reasons") or []))
    rep = dict(schema="cross.v2", config_hash=cfg["_hash"], grade_bounds=cfg["grade_bounds"], selection_preview=sp,
               note="selection_preview 는 다양성 비교용 가상 선택이다. 학습 데이터 채택 · 가중치가 아니며 아무것도 지우지 않는다.",
               coverage=coverage(rows), coverage_by_dataset={d: coverage([r for r in rows if r["dataset"] == d]) for d in sorted({r["dataset"] for r in rows})},
               overall=table(rows), by_kind=grp(lambda r: r["kind"]), by_unit={"step/record": table(rows), "episode": table(ep_rows)},
               by_dataset=grp(lambda r: r["dataset"]), by_obs=grp(lambda r: r["obs_repr"] or "n/a"),
               by_action=grp(lambda r: r["action_repr"] or "n/a"), by_platform=grp(lambda r: r["platform"] or "n/a"),
               aspects=aspect_compare(rows), severe=sev[:500], n_severe=len(sev), eligibility=dict(elig),
               diversity=div, token_method=tmethod,
               q4_by_judge_grade={g: summarize([r["judge_q4"] for r in rows if r["judge_grade"] == g and r["judge_q4"] is not None]) for g in G})
    return dict(report=rep, rows=rows, ep_rows=ep_rows)


def summarize(v):
    return dict(n=len(v), mean=round(sum(v) / len(v), 3) if v else None)


def load_tokenizer(path):
    if not path:
        return None
    try:
        from transformers import AutoTokenizer
        return AutoTokenizer.from_pretrained(path, local_files_only=True)
    except Exception as e:  # tokenizer 가 없으면 추정으로
        print(f"tokenizer 를 못 읽음 ({type(e).__name__}: {e}) → 글자 수 / 4 추정")
        return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rule", type=Path, required=True)
    p.add_argument("--judge", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--config", type=Path)
    p.add_argument("--tokenizer")
    a = p.parse_args(argv)
    cfg = rv.load_config(a.config)
    res = build(a.rule, a.judge, cfg, load_tokenizer(a.tokenizer))
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "cross_report.json").write_text(json.dumps(res["report"], ensure_ascii=False, indent=1), encoding="utf-8")
    with open(a.out / "cross_rows.jsonl", "w", encoding="utf-8") as f:
        for r in res["rows"] + res["ep_rows"]:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    viewer = Path(__file__).with_name("eval_v2_viewer.html").read_text(encoding="utf-8")
    slim = [dict(u=r["step_uid"], d=r["dataset"], k=r["kind"], rs=r["rule_status"], rg=r["rule_grade"], js=r["judge_status"], jg=r["judge_grade"],
                 ri=r["rule_issues"], jc=r["judge_issue_codes"], h=(r["rule_hold"] or [""])[0][:120] if r["rule_hold"] else "",
                 o=r["obs_repr"], a=r["action_repr"]) for r in res["rows"]]
    data = json.dumps(dict(report=res["report"], rows=slim), ensure_ascii=False).replace("</", "<\\/")
    (a.out / "eval_v2_viewer.html").write_text(viewer.replace("/*__DATA__*/null", data), encoding="utf-8")
    o = res["report"]["overall"]
    print(f"→ {a.out}: 단위 {o['n_total']} · 둘 다 등급 {o['n_both']} · 일치 {o['agreement']} · 인접 {o['adjacent']} · κw {o['kappa_w']} · 심한 불일치 {res['report']['n_severe']}")


if __name__ == "__main__":
    main()

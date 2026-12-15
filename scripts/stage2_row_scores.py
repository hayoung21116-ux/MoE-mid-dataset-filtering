"""Stage 2: 행 단위 규칙 점수 (browser-use · GUI agent).

Stage 1 을 통과한 데이터셋의 **모든 행**에 R1~R13 · G1~G4 케이스 점수를 매긴다.
점수만 매긴다: 행을 지우거나 고쳐 쓰지 않는다 (고침은 규칙을 검증한 뒤 따로).
규칙 · 케이스 · 점수는 row_rules_sim.py 와 docs/rule-case-scoring.md 가 기준이다.

    python scripts/stage2_row_scores.py score --stage1 latest     # 가장 최근 runs/*/stage1 → 같은 폴더의 stage2/
    # 사람이 verify_samples.csv 의 check 열을 o / x 로 채운 뒤
    python scripts/stage2_row_scores.py precision runs/1211-1105/stage2/verify_samples.csv

score 결과 (out 폴더):
    stage2_rows.jsonl      행 하나에 한 줄. uid, 걸린 케이스 전부, 점수, 등급 (자세한 기록)
    stage2_summary.jsonl   요약. type=run (1줄) · dataset (데이터셋마다) · case (데이터셋 × 케이스마다)
    verify_samples.csv     케이스마다 무작위 K행 + 깨끗한 A 행 표본. 사람이 check 열에 o(판정 맞음) / x(틀림)
    stage2.log             진행, 케이스 개수, 규칙 오류(-ERR), 데이터셋 판정

uid = "<dataset>:<split>:<row_idx 8자리>" (원본 파일 순서의 행 번호). 같은 파일이면 실행마다 같다.
row_sha1 = 행 내용(JSON, key 정렬)의 sha1 앞 16자리. 파일이 바뀌었는지 · 같은 행이 다른 데이터셋에도 있는지 볼 때 쓴다.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import os
import logging
import random
import signal
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_loader as dl  # noqa: E402
import row_rules_sim as rr  # noqa: E402

log = logging.getLogger("stage2")
SCHEMA_VERSION = "stage2.v2"  # v2 (12/15): 케이스에 confidence, 등급에 review(의심)
GRADE_A, GRADE_B = 90, 70
WEIGHT = {"A": 1.0, "B": 0.5, "C": 0.0, "review": 0.0, "drop": 0.0}
GRADES = ("A", "B", "C", "review", "drop")
PAUSED_RULES = ["R10", "R11", "R12"]
VOCAB_ROWS = 3000

# 데이터셋마다 원본 id · episode · step 이 들어 있는 열 (없으면 None)
SOURCE_ID = {"stanfordnlp/nnetnav-live": "id", "johannhartmann/nnetnav-exploration-browseruse": "id",
             "ckg/AndroidControlParsed-20k": "uid", "gui-wm/agentnet-partial-and-fail-v1": "task_id",
             "gui-wm/agentnet-success-v1": "task_id"}
EPISODE = {"stanfordnlp/nnetnav-live": "id", "johannhartmann/nnetnav-exploration-browseruse": "episode",
           "ckg/AndroidControlParsed-20k": "episode_id", "gui-wm/agentnet-partial-and-fail-v1": "task_id",
           "gui-wm/agentnet-success-v1": "task_id"}
STEP = {"johannhartmann/nnetnav-exploration-browseruse": "step", "ckg/AndroidControlParsed-20k": "step_id",
        "gui-wm/agentnet-partial-and-fail-v1": "step", "apurvaga/go-browse-wa": "step_number"}


# --------------------------------------------------------------------------- 도구


def row_sha1(r: dict) -> str:
    return hashlib.sha1(json.dumps(r, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


def field(r: dict, key: str | None):
    v = r.get(key) if key else None
    return v if isinstance(v, (str, int, float)) else None


def is_crit(points) -> bool:
    return points == rr.CRIT


def grade_of(cases: list[dict]) -> tuple[int, str, list[str]]:
    """치명(확정) → drop. 그다음 의심 케이스가 있으면 review (Stage 3 확인 전까지 가중치 0). 나머지는 점수로 A/B/C."""
    crit = [c["case"] for c in cases if c["critical"]]
    score = max(0, 100 + sum(c["points"] or 0 for c in cases))
    if crit:
        return score, "drop", crit
    if any(c.get("review") for c in cases):
        return score, "review", crit
    return score, "A" if score >= GRADE_A else "B" if score >= GRADE_B else "C", crit


def case_record(rule: str, case: str, points, note: str) -> dict:
    """규칙 결과 하나 → 행 기록의 케이스. 의심 케이스는 치명을 풀고 review 로 표시한다 (점수 0)."""
    conf = rr.confidence(case)
    if conf == "의심":
        return dict(rule=rule, case=case, points=0, critical=False, review=True, confidence=conf, note=note)
    return dict(rule=rule, case=case, points=None if is_crit(points) else points, critical=is_crit(points),
                review=False, confidence=conf, note=note)


def excerpt(ds: str, r: dict) -> dict:
    """사람이 확인할 때 볼 짧은 발췌 (instruction · action · 관찰 앞부분)."""
    try:
        s = rr.adapt(ds, [r])[0]
    except Exception:
        s = {}
    inst = s.get("instruction") or next((r[k] for k in ("instruction", "objective", "task", "user_task_description",
                                                         "problem", "question") if isinstance(r.get(k), str)), "")
    act = (s.get("raw_output") or "").strip()[-300:]
    obs = (s.get("obs") or "").strip()[:500]
    if not act and not obs:
        obs = json.dumps(r, ensure_ascii=False, default=str)[:600]
    return dict(instruction=inst[:300], action=act, obs_excerpt=obs)


def decision(d: dict) -> tuple[str, list[str]]:
    """score-sheet 4절 판정."""
    holds = []
    n = d["rows_scored"] or 1
    kept = d["grades"].get("A", 0) + d["grades"].get("B", 0)
    rv = d["grades"].get("review", 0)
    if kept / n < 0.30:
        holds.append(f"치명으로 버린 뒤 A+B 가 {kept / n:.0%} (< 30%)"
                     + (f", 의심 {rv / n:.0%} 는 Stage 3 확인 뒤 다시 판정" if rv else ""))
    g1 = d.get("g1_unnamed_rate")
    if g1 is not None and g1 >= 0.5:
        holds.append(f"G1 이름 없는 click {g1:.0%} (≥ 50%)")
    if holds:
        return "보류", holds
    dr, mean = d["drop_rate"], d["mean_score_kept"] or 0
    if dr <= 0.10 and mean >= 90:
        return "사용", []
    if dr <= 0.30 and mean >= 70:
        return "사용 (A · B 만, 비중 상한)", []
    return "LLM 검사 뒤 결정", []


# --------------------------------------------------------------------------- 점수


def load_dataset_rows(entry: dict, limit: int | None, sample_eps: int | None, seed: int):
    path = Path(entry["path"])
    sp = dl.splits(path)
    split = entry.get("split") or dl.pick_split(sp)
    if not split:
        raise RuntimeError(f"읽을 데이터 파일이 없음: {path}")
    rows = list(dl.iter_rows(sp[split], limit=limit))
    idx = list(range(len(rows)))
    mode = f"first {limit}" if limit else "all"
    if sample_eps:
        key = EPISODE.get(entry["id"])
        eps = collections.defaultdict(list)
        for i, r in enumerate(rows):
            eps[field(r, key) if key else i].append(i)
        pick = sorted(eps)
        random.Random(seed).shuffle(pick)
        keep = sorted(i for e in pick[:sample_eps] for i in eps[e])
        rows, idx = [rows[i] for i in keep], keep
        mode = f"{mode}, episode {min(sample_eps, len(eps))}/{len(eps)} 무작위 (seed {seed})"
    return split, rows, idx, mode


def score_one(entry: dict, vocab, args, run_id: str, fout, case_rows: dict) -> dict:
    ds = entry["id"]
    t0 = time.time()
    split, rows, idx, mode = load_dataset_rows(entry, args.limit, args.sample_episodes, args.seed)
    log.info("[%s] 읽음 split=%s 행=%d (%s) %.1fs", ds, split, len(rows), mode, time.time() - t0)
    res = rr.score_dataset(ds, rows, vocab)
    planned = sorted(res, key=lambda k: (k[0], int(re.sub(r"\D", "", k) or 0)))
    per_row = collections.defaultdict(list)
    for rule, L in res.items():
        for i, _sid, case, points, note in L:
            per_row[i].append(case_record(rule, case, points, note))
    grades = collections.Counter()
    crit_c, err_c, cases_c = collections.Counter(), collections.Counter(), collections.Counter()
    applied_c, review_c = collections.Counter(), collections.Counter()
    scores_kept = []
    cat = entry.get("category")  # Stage 1 의 폴더 (browser-use / gui-agent). 없으면 adapter 목록으로
    domain = ("gui" if cat == "gui-agent" else "browser") if cat else ("gui" if ds in rr.GUI_DATASETS else "browser")
    for i, r in enumerate(rows):
        cases = sorted(per_row.get(i, []), key=lambda c: planned.index(c["rule"]))
        score, grade, crit = grade_of(cases)
        grades[grade] += 1
        if crit:
            crit_c[crit[0]] += 1
        elif grade == "review":
            review_c.update({c["case"] for c in cases if c.get("review")})
        else:
            scores_kept.append(score)
        for c in cases:
            cases_c[(c["rule"], c["case"], c["points"], c["critical"], c["confidence"])] += 1
            applied_c[c["rule"]] += 1
            if c["case"].endswith("ERR"):
                err_c[c["case"]] += 1
                if err_c[c["case"]] <= 3:
                    log.warning("[%s] row %d %s: %s", ds, idx[i], c["case"], c["note"])
        uid = f"{ds}:{split}:{idx[i]:08d}"
        rec = dict(uid=uid, dataset=ds, split=split, row_idx=idx[i],
                   source_id=field(r, SOURCE_ID.get(ds)), episode_id=field(r, EPISODE.get(ds)), step=field(r, STEP.get(ds)),
                   row_sha1=row_sha1(r), domain=domain, rules=cases,
                   not_applied=[k for k in planned if k not in {c["rule"] for c in cases}],
                   penalty=sum(c["points"] or 0 for c in cases), score=score, grade=grade, critical_cases=crit,
                   weight=WEIGHT[grade], schema=SCHEMA_VERSION, run_id=run_id)
        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
        for c in cases:
            case_rows[(ds, c["case"])].append((uid, i, c["note"]))
        if grade == "A" and all(c["case"].endswith("-a") or c["points"] == 0 for c in cases):
            case_rows[(ds, "A-sample")].append((uid, i, "규칙에 안 걸린 A 행 (놓친 문제가 있는지)"))
    n = len(rows)
    g1 = [c for (rule, case, _, _, _), v in cases_c.items() for c in [case] * v if rule == "G1"]
    d = dict(type="dataset", run_id=run_id, dataset=ds, split=split, domain=domain, path=entry["path"], sample_mode=mode,
             adapter_source=rr.adapter_source(ds),
             rows_scored=n, rules_applied=planned, grades={k: grades.get(k, 0) for k in GRADES},
             drop_rate=round(grades["drop"] / n, 4) if n else None,
             review_rate=round(grades["review"] / n, 4) if n else None, review_cases=dict(review_c),
             mean_score_kept=round(sum(scores_kept) / len(scores_kept), 2) if scores_kept else None,
             kept_rows_AB=grades["A"] + grades["B"], top_critical=dict(crit_c.most_common(5)), errors=dict(err_c),
             g1_unnamed_rate=round(sum(c in ("G1-d", "G1-e", "G1-f") for c in g1) / len(g1), 4) if g1 else None,
             seconds=round(time.time() - t0, 1))
    d["decision"], d["hold_reasons"] = decision(d)
    cases_out = []
    for (rule, case, points, crit, conf), v in sorted(cases_c.items(), key=lambda x: (planned.index(x[0][0]), x[0][1])):
        ex = case_rows[(ds, case)][:5]
        cases_out.append(dict(type="case", run_id=run_id, dataset=ds, rule=rule, case=case, points=points, critical=crit,
                              confidence=conf, review=conf == "의심",
                              n=v, rate_in_rule=round(v / applied_c[rule], 4), rate_all=round(v / n, 4) if n else None,
                              example_uids=[u for u, _, _ in ex], example_notes=[t for _, _, t in ex[:3]]))
    log.info("[%s] A %d · B %d · C %d · 의심 %d · drop %d (치명 %.1f%%, 남은 평균 %s) → %s %s", ds, *d["grades"].values(),
             100 * (d["drop_rate"] or 0), d["mean_score_kept"], d["decision"], "; ".join(d["hold_reasons"]))
    for c in cases_out:
        if not c["case"].endswith("-a"):
            log.info("    %-8s %-4s n=%-6d %5.1f%% of %s  예: %s", c["case"], "의심" if c["review"] else "치명" if c["critical"] else c["points"],
                     c["n"], 100 * c["rate_in_rule"], c["rule"], (c["example_notes"] or [""])[0][:80])
    return dict(dataset=d, cases=cases_out, rows=rows, split=split)


def write_verify(path: Path, picks: list[dict]):
    cols = ["uid", "dataset", "rule", "case", "points", "note", "instruction", "action", "obs_excerpt", "check", "memo"]
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel 에서 한글이 안 깨짐
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for p in picks:
            w.writerow({k: p.get(k, "") for k in cols})


DRAFT_ROWS = 300


def cmd_check(args):
    """새 데이터셋을 붙이기 전에: adapter 가 첫 몇 행을 어떻게 읽었는지, 어떤 규칙이 걸리는지 보여 준다."""
    import stage2_adapters as sa
    n = rr.load_adapters(args.adapters)
    ds = args.dataset
    entry = None
    if args.stage1:
        g = json.loads(args.stage1.read_text())
        if ds in g:
            entry = dict(id=ds, path=g[ds].get("path"), split=g[ds].get("split"), category=g[ds].get("category"))
    if entry is None and args.data_root:
        entry = next((e for e in dl.scan_root(args.data_root) if e["id"] == ds), None)
    if entry is None or not entry.get("path"):
        raise SystemExit(f"{ds}: 폴더를 못 찾음 (--stage1 stage1_gates.json 또는 --data-root 를 주세요)")
    split, rows, _, _ = load_dataset_rows(entry, args.rows, None, 0)
    print(f"# {ds}  (adapters.json {n}개 등록, 행 {len(rows)}개 읽음, split={split})")
    if ds in rr.DATASETS:
        print("→ 코드에 내장된 adapter (adapters.json 대상 아님)")
    elif ds not in rr.ADAPTERS:
        print("→ adapters.json 에 없음. 첫 행의 열 이름:")
        print("  ", list(rows[0])[:40] if rows and isinstance(rows[0], dict) else type(rows[0]).__name__ if rows else "(행 없음)")
        print("  항목을 추가하는 방법: stage2_adapters.py 머리말")
        return
    steps = rr.adapt(ds, rows)
    cfg = rr.ADAPTERS.get(ds)
    print("걸리는 규칙:", ", ".join(sa.rules_of(cfg)) if cfg else "(내장 PLAN)")
    for st in steps:
        print(f"\n[행 {st['idx']}]")
        print(sa.preview(st))
    vocab = rr.Vocab()
    for st in steps:
        vocab.feed(st["obs"])
    res = rr.score_dataset(ds, rows, vocab)
    print("\n케이스 (이 행들):")
    for rule, L in sorted(res.items()):
        print(f"  {rule}: {dict(collections.Counter(x[2] for x in L))}")
    empty = [f for f in ("instruction", "obs", "target") if not all(st[f] for st in steps)]
    if empty:
        print(f"\n⚠ 비어 있는 행이 있는 필드: {empty} → regex · path 를 확인하세요")


AUTO_ROWS = 30
DEFAULT_TIMEOUT = 300   # 데이터셋 하나를 읽는 · 점수 매기는 데 쓸 수 있는 최대 초 (넘으면 건너뛰고 로그)


class DatasetTimeout(Exception):
    pass


class time_limit:
    """with time_limit(초): ... 안이 그 시간을 넘으면 DatasetTimeout. (Linux 메인 스레드 · 0 이면 끔)
    한 데이터셋(거대한 파일 등)이 전체 실행을 몇십 분씩 막는 것을 막는다."""

    def __init__(self, seconds):
        self.sec = int(seconds or 0)

    def __enter__(self):
        if self.sec > 0 and hasattr(signal, "SIGALRM"):
            def _raise(signum, frame):
                raise DatasetTimeout(f"{self.sec}초 넘음")
            self._old = signal.signal(signal.SIGALRM, _raise)
            signal.alarm(self.sec)
        return self

    def __exit__(self, *a):
        if self.sec > 0 and hasattr(signal, "SIGALRM"):
            signal.alarm(0)
            signal.signal(signal.SIGALRM, self._old)
        return False


def run_autoconfig(entries: list[dict], rows_n: int = AUTO_ROWS, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """adapter 가 없는 데이터셋마다 앞 몇 행으로 항목을 추정한다. {id: propose() 결과}"""
    import stage2_autoconfig as ac
    out = {}
    for k, e in enumerate(entries, 1):
        t0 = time.time()
        try:
            with time_limit(timeout):
                _, rows, _, _ = load_dataset_rows(e, rows_n, None, 0)
                out[e["id"]] = ac.propose(e["id"], rows)
            if time.time() - t0 > 20:
                log.info("[%d/%d] [%s] 자동 추정에 %.0fs 걸림 (느린 데이터셋)", k, len(entries), e["id"], time.time() - t0)
        except Exception as ex:
            out[e["id"]] = dict(status="skip", entry=None, stats={}, reasons=[f"행 읽기 실패: {type(ex).__name__}: {ex}"[:150]])
    return out


def cmd_autoconfig(args):
    """adapter 가 없는 데이터셋의 항목을 만들어 파일로 저장 (score 도 같은 일을 자동으로 한다)."""
    import stage2_autoconfig as ac
    rr.load_adapters(args.adapters)
    if str(args.stage1) == "latest":
        d = dl.latest_run_dir("stage1", "stage1_gates.json", args.runs_dir)
        if d is None:
            raise SystemExit(f"{args.runs_dir}/*/stage1/stage1_gates.json 이 없습니다")
        args.stage1 = d / "stage1_gates.json"
    g = json.loads(args.stage1.read_text())
    ents = [dict(id=ds, path=v.get("path"), split=v.get("split"), category=v.get("category")) for ds, v in g.items()
            if v["decision"] != "제외" and v.get("path") and not rr.supported(ds)]
    print(f"adapter 없는 데이터셋 {len(ents)}개를 추정합니다 (앞 {args.rows}행씩)…")
    res = run_autoconfig(ents, args.rows)
    cfg = {ds: r["entry"] for ds, r in res.items() if r["entry"]}
    args.out.write_text(json.dumps({"_설명": "자동 추정. _auto.status 가 ok 인 것만 score 가 씀. review 는 확인 후 adapters.json 으로 옮김", **cfg},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    args.out.with_suffix(".md").write_text(ac.report_md(res), encoding="utf-8")
    c = collections.Counter(r["status"] for r in res.values())
    print(f"ok {c['ok']} · review {c['review']} · skip {c['skip']}  → {args.out} · {args.out.with_suffix('.md')}")


def survey_columns(e: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """adapter 가 없는 데이터셋의 열 이름 · 타입 · 값 앞부분 (adapters.json 항목을 쓸 때 보는 자료)."""
    try:
        with time_limit(timeout):
            _, rows, _, _ = load_dataset_rows(e, 2, None, 0)
    except Exception as ex:
        return dict(error=f"{type(ex).__name__}: {ex}"[:150], columns={}, guess="읽지 못함")
    if not rows or not isinstance(rows[0], dict):
        return dict(error=None, columns={}, guess="행이 dict 가 아님" if rows else "행 없음")
    cols, guess = {}, "flat"
    for k, v in rows[0].items():
        cols[k] = dict(type=type(v).__name__, sample=re.sub(r"\s+", " ", json.dumps(v, ensure_ascii=False, default=str))[:100])
        if isinstance(v, list) and v and isinstance(v[0], dict) and any(x in v[0] for x in ("role", "from")):
            guess = f"chat (messages 열: {k})"
    return dict(error=None, columns=cols, guess=guess)


def write_adapter_todo(out: Path, rows: list[dict]):
    with (out / "adapter_todo.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    L = ["# adapter 가 없어 점수를 못 매긴 데이터셋", "",
         "adapters.json 항목을 쓸 때 보는 표. `chat` 은 messages 열이 있는 형식, `flat` 은 열마다 따로.", "",
         "| 데이터셋 | 형식 추정 | 열 (타입) |", "|---|---|---|"]
    for r in rows:
        cols = ", ".join(f"{k} ({v['type']})" for k, v in list(r["columns"].items())[:14]) or (r.get("error") or "")
        L.append(f"| {r['dataset']} | {r['guess']} | {cols} |")
    (out / "adapter_todo.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def cmd_score(args):
    if args.nice:  # 사내 공유 서버: 다른 작업을 막지 않게 우선순위를 낮춘다 (Stage 1 과 같음)
        try:
            os.nice(args.nice)
        except OSError:
            pass
    n_ad = rr.load_adapters(args.adapters)
    if args.draft and args.limit is None:  # 초안: 데이터셋마다 앞 300행만 (전체 실행 전 점검용)
        args.limit = DRAFT_ROWS
    if args.stage1 is not None and str(args.stage1) == "latest":
        d = dl.latest_run_dir("stage1", "stage1_gates.json", args.runs_dir)
        if d is None:
            raise SystemExit(f"--stage1 latest: {args.runs_dir}/*/stage1/stage1_gates.json 이 없습니다")
        args.stage1 = d / "stage1_gates.json"
    if args.out is None:  # Stage 1 과 같은 실행 폴더에 둔다. 이미 있으면 stage2-HHMM
        if args.stage1:
            base = args.stage1.parent.parent / ("stage2-draft" if args.draft else "stage2")
            args.out = base if not base.exists() else base.with_name(dt.datetime.now().strftime("stage2-draft-%H%M%S" if args.draft else "stage2-%H%M%S"))
        else:
            args.out = dl.new_run_dir("stage2", args.runs_dir)
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    setup_logging(out / "stage2.log")
    log.info("결과 폴더: %s (Stage 1: %s)", out, args.stage1)
    log.info("adapters.json: %d개 등록 %s", n_ad, args.adapters or "")
    run_id = args.run_id or dt.datetime.now().strftime("s2-%Y%m%d-%H%M%S")
    entries = []
    if args.stage1:
        g = json.loads(args.stage1.read_text())
        ok = ("통과",) if args.only_passed else ("통과", "보류")
        for ds, v in g.items():
            if v["decision"] in ok:
                entries.append(dict(id=ds, path=v.get("path"), split=v.get("split"), category=v.get("category")))
            else:
                log.info("[%s] Stage 1 %s → 건너뜀", ds, v["decision"])
    if args.list:
        have = {e["id"] for e in entries}
        for e in dl.read_list(args.list):
            if e["id"] not in have and not args.stage1:
                p = dl.resolve(e, args.data_root)
                entries.append(dict(id=e["id"], path=str(p) if p else None))
    run_line = dict(type="run", run_id=run_id, schema=SCHEMA_VERSION, started=dt.datetime.now().isoformat(timespec="seconds"),
                    git_commit=git_commit(), argv=sys.argv, eval_benchmarks=sorted(rr.EVAL_BENCHMARKS),
                    draft=bool(args.draft), paused_rules=PAUSED_RULES, grade_thresholds=dict(A=GRADE_A, B=GRADE_B), weights=WEIGHT,
                    datasets=[e["id"] for e in entries])
    log.info("Stage 2 시작 run_id=%s commit=%s 데이터셋 %d개 limit=%s sample_episodes=%s",
             run_id, run_line["git_commit"], len(entries), args.limit, args.sample_episodes)
    auto_res = {}
    if not args.no_auto:
        missing = [e for e in entries if not rr.supported(e["id"]) and e.get("path")]
        if missing:
            import stage2_autoconfig as ac
            log.info("adapter 없는 %d개를 열 이름 · 값 모양으로 자동 추정합니다 (앞 %d행씩, 표본에 실제로 돌려 확인)", len(missing), AUTO_ROWS)
            auto_res = run_autoconfig(missing, AUTO_ROWS, args.dataset_timeout)
            for ds, r in auto_res.items():
                if r["status"] == "ok":
                    rr.register_adapter(ds, r["entry"], "auto")
            (out / "adapters.auto.json").write_text(json.dumps({ds: r["entry"] for ds, r in auto_res.items() if r["entry"]},
                                                               ensure_ascii=False, indent=1), encoding="utf-8")
            (out / "adapters.auto.md").write_text(ac.report_md(auto_res), encoding="utf-8")
            c = collections.Counter(r["status"] for r in auto_res.values())
            log.warning("자동 adapter: 사용 %d · 확인 필요 %d · 제외 후보 %d → %s (사용된 것은 summary 의 adapter_source=auto)",
                        c["ok"], c["review"], c["skip"], out / "adapters.auto.md")
    todo, skipped = [], []
    for e in entries:
        if not rr.supported(e["id"]):
            ar = auto_res.get(e["id"])
            why = ["adapter 없음"] + ([f"자동 추정 {ar['status']}: " + "; ".join(ar["reasons"])] if ar else [])
            skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], decision="adapter 없음",
                                auto_status=ar["status"] if ar else None, hold_reasons=why))
            log.debug("[%s] adapter 없음", e["id"])
        elif not e.get("path"):
            skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], decision="폴더 없음", hold_reasons=[]))
            log.warning("[%s] 폴더를 못 찾음", e["id"])
        else:
            todo.append(e)
    no_ad = [x for x in skipped if x["decision"] == "adapter 없음"]
    if no_ad:
        todo_rows = []
        for x in no_ad:
            e = next(y for y in entries if y["id"] == x["dataset"])
            todo_rows.append(dict(dataset=e["id"], category=e.get("category"), path=e.get("path"), **survey_columns(e, args.dataset_timeout)))
        write_adapter_todo(out, todo_rows)
        log.warning("adapter 없음 %d개 → 점수 못 매김. 열 이름 · 형식 추정은 %s (adapters.json 에 항목을 추가하세요)",
                    len(no_ad), out / "adapter_todo.md")
    # R9 가 쓰는 '아는 단어' 사전: 이번에 돌리는 데이터셋들의 관찰 앞부분으로 만든다
    vocab_rows = {}
    vocab_n = min(args.limit, VOCAB_ROWS) if args.limit else VOCAB_ROWS   # --draft · --limit 이면 사전도 그만큼만
    vocab_todo = [e for e in todo if e["id"] in rr.VOCAB_DATASETS]
    log.info("R9 사전용으로 %d개 데이터셋의 앞 %d행씩 읽습니다", len(vocab_todo), vocab_n)
    for k, e in enumerate(vocab_todo, 1):
        t0 = time.time()
        try:
            with time_limit(args.dataset_timeout):
                _, rows, _, _ = load_dataset_rows(e, vocab_n, None, args.seed)
            vocab_rows[e["id"]] = rows
            log.info("  [%d/%d] [%s] %d행 %.1fs", k, len(vocab_todo), e["id"], len(rows), time.time() - t0)
        except DatasetTimeout as ex:
            log.error("  [%d/%d] [%s] 사전용 읽기 시간 초과 (%s) → 사전에서 뺌", k, len(vocab_todo), e["id"], ex)
        except Exception:
            log.exception("[%s] vocab 용 읽기 실패", e["id"])
    vocab = rr.build_vocab(vocab_rows)
    log.info("R9 vocab: 데이터셋 %d개 × 앞 %d행, 단어 %d개", len(vocab_rows), vocab_n, len(vocab.c))
    del vocab_rows
    rng = random.Random(args.seed)
    picks, summary = [], [run_line]
    with (out / "stage2_rows.jsonl").open("w", encoding="utf-8") as fout:
        for k, e in enumerate(todo, 1):
            case_rows = collections.defaultdict(list)
            log.info("[%d/%d] [%s] 점수 매기는 중", k, len(todo), e["id"])
            try:
                with time_limit(args.dataset_timeout):
                    r = score_one(e, vocab, args, run_id, fout, case_rows)
            except DatasetTimeout as ex:
                log.error("[%s] 시간 초과 (%s) → 건너뜀. --dataset-timeout 을 늘리거나 --limit 을 줄여 이 데이터셋만 다시", e["id"], ex)
                summary.append(dict(type="dataset", run_id=run_id, dataset=e["id"], decision="시간 초과",
                                    hold_reasons=[f"{args.dataset_timeout}초 안에 못 끝냄 (파일이 매우 크거나 행이 큼)"]))
                continue
            except Exception as ex:
                log.exception("[%s] 실패", e["id"])
                summary.append(dict(type="dataset", run_id=run_id, dataset=e["id"], decision="오류", hold_reasons=[repr(ex)[:200]]))
                continue
            summary += [r["dataset"]] + r["cases"]
            for (ds, case), L in case_rows.items():
                if case.endswith("-a") and case != "A-sample":
                    continue
                k = args.verify_k * (2 if case == "A-sample" else 1)
                for uid, i, note in rng.sample(L, min(k, len(L))):
                    c = next((c for c in r["cases"] if c["case"] == case), {})
                    picks.append(dict(uid=uid, dataset=ds, rule=c.get("rule", "A"), case=case,
                                      points="의심" if c.get("review") else "치명" if c.get("critical") else c.get("points", 0), note=note,
                                      **excerpt(ds, r["rows"][i])))
            del r
    run_line["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    summary += skipped
    with (out / "stage2_summary.jsonl").open("w", encoding="utf-8") as f:
        for x in summary:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    write_verify(out / "verify_samples.csv", picks)
    log.info("Stage 2 끝: %s (확인용 표본 %d행)", out, len(picks))


def cmd_precision(args):
    """사람이 채운 verify_samples.csv → 케이스마다 precision, A 표본의 놓친 비율."""
    setup_logging(args.csv.with_name("precision.log"))
    tot = collections.defaultdict(lambda: collections.Counter())
    with args.csv.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            ch = (row.get("check") or "").strip().lower()
            if ch in ("o", "x"):
                tot[(row["dataset"], row["case"], row["points"])][ch] += 1
    lines = ["| 데이터셋 | 케이스 | 점수 | 확인 | 맞음 | precision | 판정 |", "|---|---|---|---|---|---|---|"]
    for (ds, case, pts), c in sorted(tot.items()):
        n = c["o"] + c["x"]
        p = c["o"] / n
        if case == "A-sample":
            verdict = "놓친 비율 %.0f%% %s" % (100 * c["x"] / n, "→ 새 케이스 필요" if c["x"] / n > 0.10 else "OK")
        else:
            verdict = ("OK" if p >= 0.80 else "판정이 자주 틀림 → 케이스 조건 고치기" if pts in ("0", "")
                       else "규칙이 너무 엄격 → 조건 고치기 / 점수 낮추기")
        if n < 10:
            verdict += " (확인 10행 미만, 참고만)"
        lines.append(f"| `{ds}` | {case} | {pts} | {n} | {c['o']} | {p:.0%} | {verdict} |")
    md = "\n".join(lines) + "\n\nprecision = check 가 o 인 비율 (규칙 판정이 맞음). A-sample 은 x 가 '놓친 문제'.\n"
    args.csv.with_name("precision.md").write_text(md)
    print(md)
    log.info("precision 계산: 케이스 %d개 → %s", len(tot), args.csv.with_name("precision.md"))


def setup_logging(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in (logging.FileHandler(path, encoding="utf-8"), logging.StreamHandler()):
        h.setFormatter(fmt)
        root.addHandler(h)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score", help="점수 매기기")
    s.add_argument("--stage1", type=Path, help="stage1_gates.json (통과한 데이터셋과 경로). latest 면 가장 최근 runs/*/stage1")
    s.add_argument("--only-passed", action="store_true", help="Stage 1 통과 데이터셋만 점수 매김 (기본은 보류도 포함, 제외는 항상 뺌)")
    s.add_argument("--include-held", action="store_true", help=argparse.SUPPRESS)  # 예전 옵션: 이제 기본값이라 아무 일도 안 함
    s.add_argument("--draft", action="store_true", help=f"초안: 데이터셋마다 앞 {DRAFT_ROWS}행만, 결과는 stage2-draft 폴더 (--limit 으로 바꿀 수 있음)")
    s.add_argument("--adapters", type=Path, help="설정 기반 adapter 파일 (기본: 이 폴더의 adapters.json)")
    s.add_argument("--dataset-timeout", type=int, default=DEFAULT_TIMEOUT,
                   help="데이터셋 하나를 읽거나 점수 매기는 최대 초. 넘으면 그 데이터셋만 건너뛰고 계속 (0 이면 제한 없음)")
    s.add_argument("--nice", type=int, default=10, help="CPU 우선순위를 낮춤 (기본 10, 0 이면 끔)")
    s.add_argument("--no-auto", action="store_true", help="adapter 없는 데이터셋의 자동 추정을 끔 (기본: 추정해서 ok 인 것만 씀)")
    s.add_argument("--list", type=Path, help="Stage 1 없이 돌릴 때 데이터셋 목록 (data_loader.py 형식)")
    s.add_argument("--data-root", type=Path)
    s.add_argument("--out", type=Path, help="결과 폴더. 없으면 Stage 1 과 같은 runs/<MMDD-HHMM>/stage2")
    s.add_argument("--runs-dir", type=Path, default=dl.RUNS_DIR)
    s.add_argument("--limit", type=int, help="데이터셋마다 앞 N행만 (시험용)")
    s.add_argument("--sample-episodes", type=int, help="데이터셋마다 무작위 episode K개만")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--verify-k", type=int, default=20, help="케이스마다 확인용 표본 수 (A-sample 은 2배)")
    s.add_argument("--run-id")
    u = sub.add_parser("autoconfig", help="adapter 없는 데이터셋의 항목을 자동 추정해 파일로 저장 (score 가 자동으로도 함)")
    u.add_argument("--stage1", type=Path, default=Path("latest"))
    u.add_argument("--runs-dir", type=Path, default=dl.RUNS_DIR)
    u.add_argument("--adapters", type=Path)
    u.add_argument("--rows", type=int, default=AUTO_ROWS)
    u.add_argument("--out", type=Path, default=Path("adapters.auto.json"))
    c = sub.add_parser("check", help="새 데이터셋 adapter 확인: 첫 몇 행을 어떻게 읽는지 보기")
    c.add_argument("dataset")
    c.add_argument("--stage1", type=Path, help="stage1_gates.json (폴더 위치를 거기서 찾음)")
    c.add_argument("--data-root", type=Path)
    c.add_argument("--adapters", type=Path)
    c.add_argument("--rows", type=int, default=3)
    p = sub.add_parser("precision", help="사람이 채운 verify_samples.csv 로 precision 계산")
    p.add_argument("csv", type=Path)
    a = ap.parse_args(argv)
    {"score": cmd_score, "check": cmd_check, "autoconfig": cmd_autoconfig}.get(a.cmd, cmd_precision)(a)


if __name__ == "__main__":
    main()

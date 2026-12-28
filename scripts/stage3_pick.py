"""Stage 3 후보 고르기: Stage 2 결과에서 LLM(GPT-6)에 보낼 행을 뽑는다.

LLM 을 부르지 않는다. stage2_rows.jsonl 을 읽고 고른 행의 목록만 쓴다 (CPU 서버에서 돌려도 된다).
무엇을 왜 뽑는지는 docs/stage3-llm-judge.md 0 · 2절.

    python scripts/stage3_pick.py --stage2 latest          # runs/<실행>/CURRENT (없으면 가장 최근 Stage 2) → <stage2>/stage3/pick-v3-MMDD-HHMMSS/
    python scripts/stage3_pick.py --stage2 runs/1215-1225/stage2 --seed 1

데이터셋마다 묶음 (한 행이 여러 묶음에 들 수 있고, 후보 파일에는 한 번만 쓴다):

    묶음          대상                                   양 (기본)      갈래
    review        등급 review (의심 케이스, 지금 B9-f)    전부, 최대 1000  살리기
    fix           LLM 으로 고칠 수 있는 케이스 (B3-d −20 · B9-f)  전부      살리기
    bc            등급 B · C                             전부, 최대 1000  등급
    a_sample      등급 A                                 무작위 200      규칙 검증
    drop:<케이스>  확정 치명 케이스마다 (-ERR 제외)         무작위 50       규칙 검증
    heur:<케이스>  휴리스틱 케이스마다 (감점이 있는 것)       무작위 50       규칙 검증
    judge:<케이스> --judge-cases 로 준 케이스 (B5-c 등, 결정 대기) 전부, 최대 1000  등급

표본은 episode 단위로 퍼뜨린다: episode 를 섞고 episode 마다 한 행씩 돌아가며 뽑는다.
episode 열이 없는 데이터셋은 행 하나를 episode 하나로 본다.

출력 (stage3/):
    stage3_candidates.jsonl   후보 행 하나에 한 줄. 원본을 다시 읽을 수 있게 path · split · row_idx 를 같이 쓴다
    stage3_pick.md            데이터셋 × 묶음 행 수 표
    stage3_pick.log
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import logging
import os
import random
import sys
from pathlib import Path
import re

OLD_R = re.compile(r'"R(1[0-3]|[1-9])(?=[-"])')   # 12/28: 규칙 R → B (browser-use). 예전 Stage 2 결과의 "R1-a" 를 B 로 읽는다


def old_r(line: str) -> str:
    return OLD_R.sub(r'"B\1', line)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_loader as dl  # noqa: E402

log = logging.getLogger("stage3_pick")

SCHEMA_VERSION = "stage3_pick.v1"
# LLM 이 고치면 살릴 수 있는 치명 · 의심 케이스 (stage3-llm-judge.md 4절). Stage 2 에 fixable 표시가 생기면 그걸 쓴다
FIXABLE_CASES = {"B3-d": "실패 run → 실제로 해낸 과제로 relabel", "B9-f": "깨진 instruction → 다시 쓰기"}
DEFAULTS = dict(review_max=1000, bc_max=1000, a_n=200, drop_n=50, heur_n=50, judge_max=1000)
BRANCH = {"review": "save", "fix": "save", "bc": "grade", "a_sample": "verify", "drop": "verify", "heur": "verify",
          "judge": "grade"}


def spread_sample(rows: list[dict], k: int | None, rng: random.Random) -> list[dict]:
    """k 행 이하로 episode 에 고르게 퍼뜨려 뽑는다. k 가 None 이거나 행이 k 이하이면 전부."""
    if k is None or len(rows) <= k:
        return rows
    eps: dict = collections.defaultdict(list)
    for r in rows:
        eps[r["episode_id"] if r["episode_id"] is not None else ("row", r["uid"])].append(r)
    groups = list(eps.values())
    rng.shuffle(groups)
    for g in groups:
        rng.shuffle(g)
    out, depth = [], 0
    while len(out) < k:
        took = False
        for g in groups:
            if depth < len(g):
                out.append(g[depth])
                took = True
                if len(out) == k:
                    break
        if not took:
            break
        depth += 1
    return out


def slim(rec: dict) -> dict:
    """행 기록에서 고르기에 필요한 것만 남긴다 (메모리 절약)."""
    cases = [c for c in rec.get("rules", []) if c.get("critical") or c.get("review") or (c.get("points") or 0) != 0]
    return dict(uid=rec["uid"], dataset=rec["dataset"], split=rec.get("split"), row_idx=rec.get("row_idx"),
                episode_id=rec.get("episode_id"), step=rec.get("step"), grade=rec["grade"], score=rec.get("score"),
                src_sub=rec.get("src_sub"), src_n_sub=rec.get("src_n_sub"), step_uid=rec.get("step_uid"), source_uid=rec.get("source_uid"),
                hold_reasons=rec.get("hold_reasons"),
                cases=[dict(case=c["case"], points=c.get("points"), critical=c.get("critical", False),
                            review=c.get("review", False), confidence=c.get("confidence")) for c in cases])


def pick_dataset(rows: list[dict], args, rng: random.Random) -> dict[str, list[dict]]:
    """한 데이터셋의 행 → {묶음 이름: 고른 행}."""
    by_grade = collections.defaultdict(list)
    by_case = collections.defaultdict(list)
    for r in rows:
        by_grade[r["grade"]].append(r)
        for c in r["cases"]:
            by_case[c["case"]].append(r)
    b: dict[str, list[dict]] = {}
    b["review"] = spread_sample(by_grade["review"], args.review_max, rng)
    # 고칠 수 있는 케이스가 있고, 그 밖의 확정 치명이 없는 행만 (B9-f 를 고쳐도 B1-d 가 있으면 못 살린다)
    b["fix"] = [r for r in rows if any(c["case"] in FIXABLE_CASES for c in r["cases"])
                and all(c["case"] in FIXABLE_CASES for c in r["cases"] if c["critical"])]
    b["bc"] = spread_sample(by_grade["B"] + by_grade["C"], args.bc_max, rng)
    b["a_sample"] = spread_sample(by_grade["A"], args.a_n, rng)
    for case, L in sorted(by_case.items()):
        any_c = next(c for c in L[0]["cases"] if c["case"] == case)
        if case.endswith("ERR"):  # 규칙 · adapter 오류: LLM 에 볼 것이 아니다 (로그로 고친다)
            continue
        if any_c["critical"]:
            b[f"drop:{case}"] = spread_sample(L, args.drop_n, rng)
        elif any_c["confidence"] == "휴리스틱" and (any_c["points"] or 0) != 0:
            b[f"heur:{case}"] = spread_sample(L, args.heur_n, rng)
        if case in args.judge_cases:
            b[f"judge:{case}"] = spread_sample(L, args.judge_max, rng)
    return {k: v for k, v in b.items() if v}


def read_paths(summary: Path) -> dict[str, str]:
    paths = {}
    if summary.exists():
        with summary.open(encoding="utf-8") as f:
            for line in f:
                d = json.loads(old_r(line))
                if d.get("type") == "dataset" and d.get("path"):
                    paths[d["dataset"]] = d["path"]
    return paths


def iter_datasets(rows_file: Path):
    """stage2_rows.jsonl 을 데이터셋 단위로 끊어 읽는다 (Stage 2 는 데이터셋마다 이어서 쓴다)."""
    cur, buf, seen = None, [], set()
    with rows_file.open(encoding="utf-8") as f:
        for line in f:
            rec = json.loads(old_r(line))
            ds = rec["dataset"]
            if ds != cur:
                if cur is not None:
                    yield cur, buf
                if ds in seen:
                    log.warning("[%s] 행이 이어져 있지 않음: 묶음이 둘로 나뉘어 뽑힐 수 있음", ds)
                seen.add(ds)
                cur, buf = ds, []
            buf.append(slim(rec))
    if cur is not None:
        yield cur, buf


def resolve_stage2(arg: str, runs: Path) -> Path:
    if arg in ("latest", "current"):   # 12/23: runs/<실행>/CURRENT 가 있으면 그것 (data_loader.current_stage2)
        d = dl.current_stage2(runs)
        if d is None:
            raise SystemExit(f"--stage2 latest: {runs}/*/CURRENT 도, stage2_rows.jsonl 이 있는 Stage 2 폴더도 없습니다")
        return d
    p = Path(arg)
    return p.parent if p.is_file() else p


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
    ap.add_argument("--stage2", default="latest", help="Stage 2 결과 폴더 (stage2_rows.jsonl 이 있는 곳). latest 면 가장 최근 runs/*/stage2")
    ap.add_argument("--runs-dir", type=Path, default=dl.RUNS_DIR)
    ap.add_argument("--out", type=Path, help="기본: <stage2>/stage3/pick-v3-MMDD-HHMMSS")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--review-max", type=int, default=DEFAULTS["review_max"])
    ap.add_argument("--bc-max", type=int, default=DEFAULTS["bc_max"])
    ap.add_argument("--a-n", type=int, default=DEFAULTS["a_n"])
    ap.add_argument("--drop-n", type=int, default=DEFAULTS["drop_n"])
    ap.add_argument("--heur-n", type=int, default=DEFAULTS["heur_n"])
    ap.add_argument("--judge-max", type=int, default=DEFAULTS["judge_max"])
    ap.add_argument("--judge-cases", default="", help="판정만 할 감점 케이스, 쉼표로 (예: B5-c,B2-b). 결정 대기라 기본은 없음")
    ap.add_argument("--nice", type=int, default=10, help="CPU 우선순위를 낮춤 (기본 10, 0 이면 끔)")
    args = ap.parse_args(argv)
    args.judge_cases = {c.strip() for c in args.judge_cases.split(",") if c.strip()}
    if args.nice:
        try:
            os.nice(args.nice)
        except OSError:
            pass

    s2 = resolve_stage2(args.stage2, args.runs_dir)
    rows_file = s2 / "stage2_rows.jsonl"
    if not rows_file.exists():
        raise SystemExit(f"{rows_file} 이 없습니다")
    if args.out is None:
        args.out = s2 / "stage3" / dt.datetime.now().strftime("pick-v3-%m%d-%H%M%S")   # 12/23: 표본을 뽑은 Stage 2 아래
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    setup_logging(out / "stage3_pick.log")
    log.info("Stage 3 후보 고르기: %s → %s (seed %d)", rows_file, out, args.seed)
    log.info("양: review ≤%d · B·C ≤%d · A %d · drop 케이스마다 %d · 휴리스틱 케이스마다 %d · fix 전부 · judge %s",
             args.review_max, args.bc_max, args.a_n, args.drop_n, args.heur_n, sorted(args.judge_cases) or "없음")
    paths = read_paths(s2 / "stage2_summary.jsonl")
    rng = random.Random(args.seed)
    table: dict[str, collections.Counter] = {}
    n_total = n_rows = 0
    with (out / "stage3_candidates.jsonl").open("w", encoding="utf-8") as fout:
        for ds, rows in iter_datasets(rows_file):
            n_rows += len(rows)
            buckets = pick_dataset(rows, args, rng)
            why: dict[str, list[str]] = collections.defaultdict(list)
            keep: dict[str, dict] = {}
            for name, L in buckets.items():
                for r in L:
                    why[r["uid"]].append(name)
                    keep[r["uid"]] = r
            c = collections.Counter({k.split(":")[0] if k.startswith(("drop", "heur", "judge")) else k: 0 for k in buckets})
            for name, L in buckets.items():
                c[name.split(":")[0]] += len(L)
            c["rows"] = len(rows)
            c["picked"] = len(keep)
            table[ds] = c
            for uid, r in keep.items():
                names = why[uid]
                rec = dict(r, path=paths.get(ds), why=names,
                           branch=sorted({BRANCH[n.split(":")[0]] for n in names}),
                           fixable=[x["case"] for x in r["cases"] if x["case"] in FIXABLE_CASES],
                           schema=SCHEMA_VERSION, stage2_dir=str(s2))
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n_total += len(keep)
            log.info("[%s] %d행 중 %d행: %s", ds, len(rows), len(keep),
                     ", ".join(f"{k} {len(v)}" for k, v in buckets.items()))
            if not paths.get(ds):
                log.warning("[%s] stage2_summary 에 path 가 없음: 판정 때 원본을 찾을 수 없음", ds)
    cols = ["review", "fix", "bc", "a_sample", "drop", "heur", "judge"]
    L = ["# Stage 3 후보", "", f"- Stage 2: `{s2}`", f"- seed {args.seed}, 만든 시각 {dt.datetime.now().isoformat(timespec='seconds')}",
         f"- 전체 {n_rows}행 중 후보 {n_total}행 (한 행이 여러 묶음에 들면 한 번만 셈)", "",
         "| 데이터셋 | 행 | 후보 | " + " | ".join(cols) + " |", "|---|---:|---:|" + "---:|" * len(cols)]
    for ds, c in table.items():
        L.append(f"| `{ds}` | {c['rows']} | {c['picked']} | " + " | ".join(str(c[k]) for k in cols) + " |")
    L += ["", "묶음 칸은 묶음마다 뽑은 행 수 (겹침 포함). drop · heur · judge 는 케이스마다 뽑은 것의 합.",
          "갈래: review · fix = 행 살리기, a_sample · drop · heur = 규칙 검증, bc · judge = 등급 (stage3-llm-judge.md 0절)."]
    (out / "stage3_pick.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log.info("끝: 후보 %d행 / 전체 %d행 → %s", n_total, n_rows, out / "stage3_candidates.jsonl")


if __name__ == "__main__":
    main()

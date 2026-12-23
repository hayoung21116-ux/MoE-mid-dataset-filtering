"""runs 폴더를 새 구조로 옮긴다 (12/23, 하영님 결정). 파일 내용은 바꾸지 않고 폴더만 옮긴다 (같은 디스크 안 rename).

새 구조 (data_loader.py 의 "runs 폴더 구조" 설명):
    runs/<Stage 1 실행>/
      stage1/
      stage2/<MMDD-HHMM>[-draft]/        Stage 2 실행마다 하나
        stage3/traj-v4-<MMDD-HHMMSS>/    trajectory 판정 (v4) — 표본을 뽑은 Stage 2 아래
        stage3/pick-v3-<MMDD-HHMMSS>/    step 판정 후보 (v3) + 그 안의 judge-*/
      CURRENT -> stage2/<…>              --stage2 latest 가 고르는 Stage 2 (옮긴 뒤 set-current 로 정함)

예전 구조:
    runs/<실행>/stage2/ (파일이 바로) · stage2-MMDD-HHMMSS/ · stage2-draft*/
    runs/<실행>/stage3/ (v3 후보 파일이 바로 + judge-*/ + traj/ · traj-MMDD-HHMMSS/) · stage3-HHMMSS/

Stage 3 폴더가 어느 Stage 2 에서 뽑혔는지는 그 폴더의 로그(traj_pick.log · stage3_pick.log)에서 읽는다.
못 찾으면 옮기지 않고 그대로 둔다 (보고만).

    python scripts/runs_layout.py plan  --run runs/1218-0900     # 무엇을 어디로 옮길지만 보여 줌 (기본)
    python scripts/runs_layout.py apply --run runs/1218-0900     # 실제로 옮김 → runs/<실행>/layout_moves.log
    python scripts/stage2_row_scores.py set-current runs/1218-0900/stage2/<폴더>
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import data_loader as dl  # noqa: E402

S2_FILE = "stage2_summary.jsonl"


def started_stamp(s2: Path) -> str:
    """summary 첫 줄(run)의 started → MMDD-HHMM. 없으면 폴더 수정 시각."""
    try:
        first = json.loads((s2 / S2_FILE).open(encoding="utf-8").readline())
        t = dt.datetime.fromisoformat(first["started"])
    except Exception:
        t = dt.datetime.fromtimestamp((s2 / S2_FILE).stat().st_mtime)
    return t.strftime("%m%d-%H%M")


def unique(p: Path, taken: set[Path]) -> Path:
    q, i = p, 2
    while q.exists() or q in taken:
        q, i = p.with_name(f"{p.name}-{i}"), i + 1
    taken.add(q)
    return q


def source_stage2(d: Path, log_name: str, marker: str) -> str | None:
    """Stage 3 로그의 첫 '<marker> <…>/stage2_rows.jsonl →' 에서 Stage 2 폴더 이름(마지막 두 칸: 실행/폴더)."""
    f = d / log_name
    if not f.exists():
        return None
    for line in f.open(encoding="utf-8", errors="replace"):
        if marker in line:
            m = re.search(r"(\S+)/stage2_rows\.jsonl", line)
            if m:
                parts = Path(m.group(1)).parts
                return "/".join(parts[-2:]) if len(parts) >= 2 else parts[-1]
    return None


def log_stamp(d: Path, log_name: str) -> str:
    f = d / log_name
    try:
        t = dt.datetime.strptime(f.open(encoding="utf-8").readline()[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        t = dt.datetime.fromtimestamp(d.stat().st_mtime)
    return t.strftime("%m%d-%H%M%S")


def plan(run: Path) -> tuple[list[tuple[Path, Path]], list[str], dict[str, Path]]:
    """(옮길 것 [(원래, 새)], 남겨 둔 것 설명, 예전 Stage 2 이름 → 새 폴더)."""
    moves, kept, taken = [], [], set()
    s2_new: dict[str, Path] = {}      # "<실행>/<예전 폴더 이름>" → 새 Stage 2 폴더
    container = run / "stage2"
    # 1) Stage 2
    if (container / S2_FILE).exists():     # 예전: runs/X/stage2/ 에 파일이 바로 있음 → 안쪽 새 폴더로
        dst = unique(container / started_stamp(container), taken)
        for child in sorted(container.iterdir()):
            if child.is_dir() and (child / S2_FILE).exists():
                continue                    # 이미 새 구조인 하위 폴더
            if child.name == "stage3":
                continue                    # 아래 3) 에서 Stage 3 로 다룸
            moves.append((child, dst / child.name))
        s2_new[f"{run.name}/stage2"] = dst
    for d in sorted(run.glob("stage2-*")):
        if d.is_dir() and (d / S2_FILE).exists():
            m = re.search(r"(\d{4})-(\d{4})\d{2}$", d.name)   # stage2-1223-144349 → 1223-1443 (알아보기 쉽게 예전 이름의 시각)
            name = (f"{m.group(1)}-{m.group(2)}" if m else started_stamp(d)) + ("-draft" if "draft" in d.name else "")
            dst = unique(container / name, taken)
            moves.append((d, dst))
            s2_new[f"{run.name}/{d.name}"] = dst
    for d in sorted(container.glob("[0-9]*")) if container.is_dir() else []:
        if (d / S2_FILE).exists():
            s2_new[f"{run.name}/stage2/{d.name}"] = d
    # 2) Stage 3: 예전 runs/X/stage3*, 그리고 예전 stage2 안의 stage3 (있다면)
    s3_dirs = [d for d in sorted(run.glob("stage3*")) if d.is_dir()]
    if (container / "stage3").is_dir() and not (container / S2_FILE).exists():
        pass                                # 새 구조의 stage2/stage3 는 없음 (stage3 는 각 Stage 2 폴더 안)
    for d in s3_dirs:
        trajs = [t for t in sorted(d.iterdir()) if t.is_dir() and (t / "traj_sample.jsonl").exists()]
        for t in trajs:
            src = source_stage2(t, "traj_pick.log", "trajectory 표본")
            s2 = s2_new.get(src or "")
            if s2 is None:
                kept.append(f"{t} — 뽑은 Stage 2 ({src}) 를 못 찾아 그대로 둠")
                continue
            m = re.search(r"(\d{4}-\d{6})$", t.name)
            moves.append((t, unique(s2 / "stage3" / f"traj-v4-{m.group(1) if m else log_stamp(t, 'traj_pick.log')}", taken)))
        if (d / "stage3_candidates.jsonl").exists():
            src = source_stage2(d, "stage3_pick.log", "Stage 3 후보 고르기")
            s2 = s2_new.get(src or "")
            if s2 is None:
                kept.append(f"{d} (v3 후보 · judge) — 뽑은 Stage 2 ({src}) 를 못 찾아 그대로 둠")
                continue
            moves.append((d, unique(s2 / "stage3" / f"pick-v3-{log_stamp(d, 'stage3_pick.log')}", taken)))
        elif not trajs:
            kept.append(f"{d} — Stage 3 결과 파일이 없어 그대로 둠")
    return moves, kept, s2_new


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "apply"])
    ap.add_argument("--run", type=Path, required=True, help="runs/<Stage 1 실행> 폴더")
    a = ap.parse_args(argv)
    run = a.run
    if not (run / "stage1").exists() and not (run / "stage2").exists():
        raise SystemExit(f"{run} 은 실행 폴더가 아닌 것 같습니다 (stage1/ · stage2/ 없음)")
    moves, kept, s2_new = plan(run)
    print(f"# {run}: 옮길 것 {len(moves)}개" + ("" if moves else " (이미 새 구조)"))
    for s, d in moves:
        print(f"  {s}  →  {d}")
    for k in kept:
        print(f"  그대로: {k}")
    # 옮긴 뒤 CURRENT 후보: 초안이 아니고 점수 없는 데이터셋이 없는 가장 최근 Stage 2
    final = sorted({v for v in s2_new.values()}, key=lambda p: p.name)
    ok = [p for p in final if "draft" not in p.name]
    if a.cmd == "plan":
        print("\n실제로 옮기려면: python scripts/runs_layout.py apply --run", run)
        return
    with (run / "layout_moves.log").open("a", encoding="utf-8") as lg:
        for s, d in moves:
            d.parent.mkdir(parents=True, exist_ok=True)
            os.rename(s, d)
            lg.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\t{s}\t{d}\n")
    # 예전 stage3* 폴더가 비었으면 지운다
    for d in sorted(run.glob("stage3*")):
        try:
            d.rmdir()
        except OSError:
            pass
    print(f"\n옮김 {len(moves)}개 → {run / 'layout_moves.log'}")
    if not (run / dl.CURRENT).exists() and ok:
        best = [p for p in ok if not dl.stage2_problems(p)]
        print("CURRENT 를 정하세요 (--stage2 latest 가 고르는 Stage 2):")
        for p in ok:
            probs = dl.stage2_problems(p)
            print(f"  {p}  " + ("점수 없는 데이터셋 없음" if not probs else f"점수 없음 {len(probs)}: {probs}"))
        if best:
            print(f"  예: python scripts/stage2_row_scores.py set-current {best[-1]}")


if __name__ == "__main__":
    main()

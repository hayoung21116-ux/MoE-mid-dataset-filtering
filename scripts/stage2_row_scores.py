"""Stage 2: 행 단위 규칙 점수 (browser-use · GUI agent).

Stage 1 을 통과한 데이터셋의 **모든 행**에 B1~B13 · G1~G4 케이스 점수를 매긴다.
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

import os as _os
for _k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "ARROW_DEFAULT_MEMORY_POOL_THREADS"):
    _os.environ.setdefault(_k, "1")   # 공유 서버: 라이브러리 import 전에 스레드를 1개로 (프로세스를 늘려도 스레드가 곱해지지 않게)
_os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import argparse
import collections
import csv
import datetime as dt
import hashlib
import itertools
import json
import os
import logging
import random
import signal
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_loader as dl  # noqa: E402
import row_rules_sim as rr  # noqa: E402
import stage2_generic as sg  # noqa: E402
import text_fields as tf  # noqa: E402

log = logging.getLogger("stage2")
SCHEMA_VERSION = "stage2.v3"  # v2 (12/15): 케이스에 confidence. v3 (12/28): 평가 단위 = step (source_uid · step_uid · src_row), 평가 보류 grade=null + hold_reasons
GRADE_A, GRADE_B = 90, 70
WEIGHT = {"A": 1.0, "B": 0.5, "C": 0.0, "review": 0.0, "drop": 0.0}   # review: REVIEW_CASES 가 비어 있으면 안 나옴 (12/23)
GRADES = ("A", "B", "C", "drop")   # 12/23 review 없앰 (B9-f → −20)
PAUSED_RULES = ["B10", "B11", "B12"]
VOCAB_ROWS = 3000

# 데이터셋마다 원본 id · episode · step 이 들어 있는 열 (없으면 None)
SOURCE_ID = {"stanfordnlp/nnetnav-live": "id", "johannhartmann/nnetnav-exploration-browseruse": "id",
             "ckg/AndroidControlParsed-20k": "uid", "gui-wm/agentnet-partial-and-fail-v1": "task_id",
             "gui-wm/agentnet-success-v1": "task_id", "vyokky/GUI-360": "execution_id"}
EPISODE = {"stanfordnlp/nnetnav-live": "id", "johannhartmann/nnetnav-exploration-browseruse": "episode",
           "ckg/AndroidControlParsed-20k": "episode_id", "gui-wm/agentnet-partial-and-fail-v1": "task_id",
           "gui-wm/agentnet-success-v1": "task_id", "vyokky/GUI-360": "execution_id",
           "leosltl/Android-in-the-Zoo-mirror": "episode_id", "shanghong/oumi-web-agent": "annotation_id",
           "webagentlab/webchain": "trace_uid", "zwright/hermes-flight-recorder-browser-tool-calling-trajectories": "episode_id"}
STEP = {"leosltl/Android-in-the-Zoo-mirror": "step_id", "webagentlab/webchain": "source_step_index",
        "johannhartmann/nnetnav-exploration-browseruse": "step", "ckg/AndroidControlParsed-20k": "step_id",
        "gui-wm/agentnet-partial-and-fail-v1": "step", "apurvaga/go-browse-wa": "step_number",
        "vyokky/GUI-360": "step_id"}


# --------------------------------------------------------------------------- 도구


def row_sha1(r: dict) -> str:
    return hashlib.sha1(json.dumps(r, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        return None


def adapter_hash(ds: str) -> str:
    """이 실행이 쓴 adapter 설정의 지문 (Stage 3 가 같은 adapter 로 읽었는지 확인용). builtin 은 코드 commit 이 기준."""
    src = rr.adapter_source(ds)
    if src == "builtin" or ds in rr.DESKTOP_DATASETS:
        return f"builtin@{git_commit() or '?'}"
    cfg = rr.ADAPTERS.get(ds)
    if not cfg:
        return ""
    return f"{src}:" + hashlib.sha1(json.dumps(cfg, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


def field(r: dict, key: str | None):
    v = r.get(key) if key else None
    return v if isinstance(v, (str, int, float)) else None


def is_crit(points) -> bool:
    return points == rr.CRIT


def grade_of(cases: list[dict]) -> tuple[int | None, str | None, list[str]]:
    """치명(확정) → drop. 나머지는 점수로 A/B/C. (의심 케이스 → review 는 REVIEW_CASES 가 빈 12/23 부터 안 나옴)
    12/28: 평가 보류 케이스 (adapter 오류 · 규칙 오류 · 근거 없음 · 빈 확장) 가 있으면 (None, None, []) — 품질 등급이 아니다."""
    if any(c.get("hold") for c in cases):
        return None, None, []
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
    if points == rr.HOLD:   # 12/28: 평가 보류 (drop 아님)
        return dict(rule=rule, case=case, points=None, critical=False, review=False, hold=True, confidence="보류", note=note)
    if conf == "의심":
        return dict(rule=rule, case=case, points=0, critical=False, review=True, confidence=conf, note=note)
    return dict(rule=rule, case=case, points=None if is_crit(points) else points, critical=is_crit(points),
                review=False, confidence=conf, note=note)


def excerpt(ds: str, r: dict, step: dict | None = None) -> dict:
    """사람이 확인할 때 볼 짧은 발췌 (instruction · action · 관찰 앞부분). step 을 주면 그 step (행 하나가 여러 step 인 데이터셋)."""
    if step is not None and ("obs" in step or "raw_output" in step):
        s = step
    else:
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
    n = sum(d["grades"].get(k, 0) for k in GRADES) or 0   # 12/28: 평가 보류 단위는 분모 밖
    if not n:
        return "보류", [f"평가 보류 {d.get('units_held', 0)}개 뿐 (채점된 단위 없음): " + ", ".join(f"{k} {v}" for k, v in (d.get("held_reasons") or {}).items())[:200]]
    kept = d["grades"].get("A", 0) + d["grades"].get("B", 0)
    rv = d["grades"].get("review", 0)
    if kept / n < 0.30:
        holds.append(f"치명으로 버린 뒤 A+B 가 {kept / n:.0%} (< 30%)"
                     + (f", 의심 {rv / n:.0%} 는 Stage 3 확인 뒤 다시 판정" if rv else ""))
    g1 = d.get("unnamed_click_rate")
    if g1 is not None and g1 >= 0.5:
        holds.append(f"이름 없는 대상 click {g1:.0%} (≥ 50%, G2-b · G3-d · G4-b)")
    if holds:
        return "보류", holds
    dr, mean = d["drop_rate"], d["mean_score_kept"] or 0
    if dr <= 0.10 and mean >= 90:
        return "사용", []
    if dr <= 0.30 and mean >= 70:
        return "사용 (A · B 만, 비중 상한)", []
    return "LLM 검사 뒤 결정", []


# --------------------------------------------------------------------------- 점수


HOLD_NOT_TRAJ = "보류 (trajectory 아님 후보)"   # 점수 전 표시: N 규칙으로 채점할 데이터셋. 채점하면 decision() 으로 바뀜, 못 하면 이대로 남음
# 자동 추정이 `review` 로 끝났지만 내용이 에이전트 trajectory 가 아니라 HTML 변환 · 추출 · 정리 작업이라고 하영님이 확인한 것 (12/14).
# 자동 판정(표식 없음)으로는 못 거르므로 이름으로 지정한다. 새로 추가할 때는 하영님 확인 뒤에.
NOT_TRAJECTORY_REVIEWED = {
    "espsluar/crawlerlm-html-to-json", "franktheglock/html-to-markdown-10000-pairs", "Jiraya/html_to_json_information_extraction_dataset",
    "kgmyh/html_to_content_1240_sft_trainset", "cowWhySo/selenium-finetuning-dataset", "zstanjj/HtmlRAG-train",
    "Mozilla/smart-form-fill-field-detection", "Mozilla/smart-form-fill-non-standard-field-detection",
}


def load_dataset_rows(entry: dict, limit: int | None, sample_eps: int | None, seed: int):
    L = load_rows_loc(entry, limit, sample_eps, seed)
    return L["split"], L["rows"], L["idx"], L["mode"]


def load_rows_loc(entry: dict, limit: int | None, sample_eps: int | None, seed: int) -> dict:
    """행과 원본 위치. 12/28: 파일 선택은 dl.data_files (dataset_types.csv 의 input_files → adapters.json 의 files → 자동),
    Stage 3 · adapter 검증도 같은 함수를 쓴다. locs[i] = (데이터셋 폴더 기준 파일, 파일 안 위치)."""
    path = Path(entry["path"])
    sp, split, spec = dl.data_files(entry, (rr.ADAPTERS.get(entry["id"]) or {}).get("files"))
    if not split:
        raise RuntimeError(f"읽을 데이터 파일이 없음: {path}")
    rows, locs = [], []
    for rel, pos, r in dl.iter_rows_loc(sp[split], limit, path, spec.get("row_filter", "")):
        rows.append(rr.slim_row(entry["id"], r))   # 큰 행은 읽는 즉시 줄임 (GUI-360)
        locs.append((rel, pos))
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
        rows, idx, locs = [rows[i] for i in keep], keep, [locs[i] for i in keep]
        mode = f"{mode}, episode {min(sample_eps, len(eps))}/{len(eps)} 무작위 (seed {seed})"
    return dict(split=split, rows=rows, idx=idx, mode=mode, locs=locs, spec=spec, files=[f.relative_to(path).as_posix() if f.is_relative_to(path) else f.name for f in sp[split]])


def _dom(e):  # 점수를 못 매긴 데이터셋도 viewer 에서 종류를 구분할 수 있게
    return "gui" if e.get("category") == "gui-agent" else "browser" if e.get("category") else None


def score_one(entry: dict, vocab, args, run_id: str, fout, case_rows: dict) -> dict:
    ds = entry["id"]
    t0 = time.time()
    LD = load_rows_loc(entry, args.limit, args.sample_episodes, args.seed)
    split, rows, idx, mode, locs = LD["split"], LD["rows"], LD["idx"], LD["mode"], LD["locs"]
    log.info("[%s] 읽음 split=%s 행=%d (%s, 파일 %s) %.1fs", ds, split, len(rows), mode, LD["spec"].get("source"), time.time() - t0)
    res, steps = rr.score_steps(ds, rows, vocab)
    planned = sorted(res, key=lambda k: (k[0], int(re.sub(r"\D", "", k) or 0)))
    per_row = collections.defaultdict(list)   # 12/28: 키 = step 위치 (예전: 원본 행 번호라 펼친 step 이 엉뚱한 행에 붙었다)
    for rule, L in res.items():
        for i, _sid, case, points, note in L:
            per_row[i].append(case_record(rule, case, points, note))
    multi = any(st["n_sub"] > 1 for st in steps)
    a_hash = adapter_hash(ds)
    held_c = collections.Counter()
    grades = collections.Counter()
    crit_c, err_c, cases_c = collections.Counter(), collections.Counter(), collections.Counter()
    applied_c, review_c = collections.Counter(), collections.Counter()
    scores_kept = []
    cat = entry.get("category")  # Stage 1 의 폴더 (browser-use / gui-agent). 없으면 adapter 목록으로
    domain = ("gui" if cat == "gui-agent" else "browser") if cat else ("gui" if ds in rr.GUI_DATASETS + rr.DESKTOP_DATASETS else "browser")
    for st in steps:
        p, i = st["idx"], st["src"]
        r = rows[i]
        cases = sorted(per_row.get(p, []), key=lambda c: planned.index(c["rule"]))
        score, grade, crit = grade_of(cases)
        if grade is None:   # 평가 보류: 분모 밖, 사유별로 센다
            held_c.update({c["case"] for c in cases if c.get("hold")})
        else:
            grades[grade] += 1
        if grade is None:
            pass
        elif crit:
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
        rel, pos = locs[i]
        suid = dl.source_uid(ds, split, rel, pos)
        many = st["n_sub"] > 1
        sub_tag = (f"t{st['turn_idx']}a{st['act_idx']}" if st.get("turn_idx") is not None else f"s{st['sub']}") if many else ""
        uid = f"{ds}:{split}:{idx[i]:08d}" + (f":{st['sub']:03d}" if many else "")   # 행 하나 = step 하나면 예전과 같은 uid
        ep = field(r, EPISODE.get(ds))
        stp = field(r, STEP.get(ds))
        if many:   # 행 하나 안의 여러 step: 그 행이 episode, 행 안 순번이 step (Stage 3 가 같은 원본 행에서 step 을 고른다)
            ep, stp = ep if ep is not None else suid, st["sub"]
        rec = dict(uid=uid, dataset=ds, split=split, row_idx=idx[i],
                   source_uid=suid, step_uid=suid + ("#" + sub_tag if sub_tag else ""), src_file=rel, src_pos=pos,
                   src_sub=st["sub"], src_n_sub=st["n_sub"], turn_idx=st.get("turn_idx"), act_idx=st.get("act_idx"),
                   source_id=field(r, SOURCE_ID.get(ds)), episode_id=ep, step=stp,
                   row_sha1=row_sha1(r), domain=domain, dataset_type=rr.dty.type_of(ds), unit_type=rr.dty.unit_type(ds, r, rel),
                   adapter=a_hash, rules=cases,
                   not_applied=[k for k in planned if k not in {c["rule"] for c in cases}],
                   penalty=sum(c["points"] or 0 for c in cases), score=score, grade=grade, critical_cases=crit,
                   hold_reasons=[f"{c['case']}: {c['note']}" for c in cases if c.get("hold")] or None,
                   weight=WEIGHT.get(grade, 0.0), schema=SCHEMA_VERSION, run_id=run_id)
        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
        for c in cases:
            case_rows[(ds, c["case"])].append((uid, p, c["note"]))
        if grade == "A" and all(c["case"].endswith("-a") or c["points"] == 0 for c in cases):
            case_rows[(ds, "A-sample")].append((uid, p, "규칙에 안 걸린 A 행 (놓친 문제가 있는지)"))
    n = sum(grades.values())   # 12/28: 채점된 단위 (평가 보류는 분모 밖)
    n_tgt = sum(v for (rule, *_), v in cases_c.items() if rule == "G2")   # 대상이 있는 click 수 (G2 는 대상마다 한 번)
    n_unnamed = sum(v for (_, case, *_), v in cases_c.items() if case in ("G2-b", "G3-d", "G4-b"))
    d = dict(type="dataset", run_id=run_id, dataset=ds, split=split, domain=domain, path=entry["path"], sample_mode=mode,
             adapter_source=rr.adapter_source(ds),
             rule_set="G" if any(k.startswith("G") for k in planned) and not any(k.startswith("B") for k in planned) else "B" if not any(k.startswith("G") for k in planned) else "B+G",
             rows_scored=n, source_rows=len(rows), units=len(steps), unit="step" if multi else "row",
             units_held=sum(1 for st in steps) - n, held_reasons=dict(held_c), dataset_type=rr.dty.type_of(ds), route="traj",
             target_type=rr.dty.target_type(ds) or (rr.ADAPTERS.get(ds) or {}).get("target_type"), adapter=a_hash,
             input=dict(source=LD["spec"].get("source"), files=LD["files"][:20], n_files=len(LD["files"]), row_filter=LD["spec"].get("row_filter") or None),
             rules_applied=planned, rules_not_run=rr.rules_not_run(ds, planned, set(applied_c), domain=domain), grades={k: grades.get(k, 0) for k in GRADES},
             drop_rate=round(grades["drop"] / n, 4) if n else None,
             review_rate=round(grades.get("review", 0) / n, 4) if n else None, review_cases=dict(review_c),
             mean_score_kept=round(sum(scores_kept) / len(scores_kept), 2) if scores_kept else None,
             kept_rows_AB=grades["A"] + grades["B"], top_critical=dict(crit_c.most_common(5)), errors=dict(err_c),
             unnamed_click_rate=round(n_unnamed / n_tgt, 4) if n_tgt else None,
             seconds=round(time.time() - t0, 1))
    d["decision"], d["hold_reasons"] = decision(d)
    cases_out = []
    for (rule, case, points, crit, conf), v in sorted(cases_c.items(), key=lambda x: (planned.index(x[0][0]), x[0][1])):
        ex = case_rows[(ds, case)][:5]
        cases_out.append(dict(type="case", run_id=run_id, dataset=ds, rule=rule, case=case, points=points, critical=crit,
                              confidence=conf, review=conf == "의심",
                              n=v, rate_in_rule=round(v / applied_c[rule], 4), rate_all=round(v / n, 4) if n else None,
                              example_uids=[u for u, _, _ in ex], example_notes=[t for _, _, t in ex[:3]]))
    log.info("[%s] A %d · B %d · C %d · drop %d (치명 %.1f%%, 남은 평균 %s)%s%s → %s %s", ds, *d["grades"].values(),
             100 * (d["drop_rate"] or 0), d["mean_score_kept"],
             f" · 평가 보류 {d['units_held']} ({', '.join(f'{k} {v}' for k, v in held_c.items())})" if d["units_held"] else "",
             f" · 원본 행 {len(rows)} → step {len(steps)}" if multi else "", d["decision"], "; ".join(d["hold_reasons"]))
    for c in cases_out:
        if not c["case"].endswith("-a"):
            log.info("    %-8s %-4s n=%-6d %5.1f%% of %s  예: %s", c["case"], "의심" if c["review"] else "치명" if c["critical"] else c["points"],
                     c["n"], 100 * c["rate_in_rule"], c["rule"], (c["example_notes"] or [""])[0][:80])
    return dict(dataset=d, cases=cases_out, rows=rows, steps=steps, split=split)


def score_generic(entry: dict, x: dict, args, run_id: str, fout, rng: random.Random):
    """"보류 (trajectory 아님 후보)" 데이터셋에 N 규칙 (N1–N11, action 없는 데이터) 만 걸어 행마다 점수를 매긴다 (stage2_generic.py).
    행은 스트리밍으로 읽고 보관하지 않는다. 돌려주는 값: (dataset 요약, case 요약 목록, verify 표본 목록)."""
    ds, t0 = entry["id"], time.time()
    sp, split, spec = dl.data_files(entry)   # 12/28: Stage 2 traj · Stage 3 와 같은 파일 선택
    if not split or split not in sp:
        raise RuntimeError("읽을 수 있는 데이터 파일이 없음")
    it = iter(dl.iter_rows_loc(sp[split], args.limit, Path(entry["path"]), spec.get("row_filter", "")))
    head = list(itertools.islice(it, 20))
    dicts = [r for _, _, r in head if isinstance(r, dict)]
    if not dicts:
        raise RuntimeError("행이 dict 가 아님")
    plan = tf.plan_auto(dicts)
    cat = entry.get("category")
    domain = "gui" if cat == "gui-agent" else "browser"
    seen: set[int] = set()
    near: set[int] = set()   # N9 거의 중복
    grades, crit_c = collections.Counter(), collections.Counter()
    first_ex, reservoir, res_n = collections.defaultdict(list), collections.defaultdict(list), collections.Counter()
    case_info: dict[str, dict] = {}
    scores_kept, n, K = [], 0, args.verify_k
    skip_rules = set(x.get("skip_rules") or [])   # S (보조): N6 (환경 없음) 을 안 건다 (12/28)
    for idx, (rel, pos, r) in enumerate(itertools.chain(head, it)):
        fields = tf.texts_of(r, plan) if isinstance(r, dict) else {}
        text = "\n".join(fields.values())
        cases = [case_record(c["rule"], c["case"], rr.CRIT if c["critical"] else c["points"], c["note"])
                 for c in sg.check(text, seen, fields, near) if c["rule"] not in skip_rules]   # N 규칙은 결정적 판정 → confidence "확정"
        score, grade, crit = grade_of(cases)
        grades[grade] += 1
        n += 1
        if crit:
            crit_c[crit[0]] += 1
        else:
            scores_kept.append(score)
        uid = f"{ds}:{split}:{idx:08d}"
        suid = dl.source_uid(ds, split, rel, pos)
        fout.write(json.dumps(dict(uid=uid, dataset=ds, split=split, row_idx=idx, source_uid=suid, step_uid=suid, src_file=rel, src_pos=pos,
                                   source_id=None, episode_id=None, step=None, dataset_type=rr.dty.type_of(ds),
                                   unit_type=rr.dty.unit_type(ds, r if isinstance(r, dict) else None, rel),
                                   row_sha1=hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16], domain=domain, rules=cases,
                                   not_applied=[], penalty=sum(c["points"] or 0 for c in cases), score=score, grade=grade,
                                   critical_cases=crit, weight=WEIGHT[grade], schema=SCHEMA_VERSION, run_id=run_id,
                                   text_chars=len(text)), ensure_ascii=False) + "\n")
        labels = [(c["case"], c["note"]) for c in cases] or ([("A-sample", "규칙에 안 걸린 A 행 (놓친 문제가 있는지)")] if grade == "A" else [])
        for case, note in labels:
            if case != "A-sample":
                case_info[case] = next(c for c in cases if c["case"] == case)
            res_n[case] += 1
            if len(first_ex[case]) < 5:
                first_ex[case].append((uid, note, text[:500]))
            cap = K * (2 if case == "A-sample" else 1)
            item = (uid, note, text[:500])
            if len(reservoir[case]) < cap:
                reservoir[case].append(item)
            else:
                j = rng.randrange(res_n[case])
                if j < cap:
                    reservoir[case][j] = item
    cases_out, picks = [], []
    for case in sorted(c for c in res_n if c != "A-sample"):
        c = case_info[case]
        cases_out.append(dict(type="case", run_id=run_id, dataset=ds, rule=c["rule"], case=case, points=c["points"], critical=c["critical"],
                              confidence=c["confidence"], review=c["review"],
                              n=res_n[case], rate_in_rule=round(res_n[case] / n, 4), rate_all=round(res_n[case] / n, 4),
                              example_uids=[u for u, _, _ in first_ex[case]], example_notes=[t for _, t, _ in first_ex[case][:3]]))
    for case in list(reservoir) + [c for c in first_ex if c not in reservoir and c != "A-sample"]:
        c = case_info.get(case, {})
        have = {u for u, _, _ in reservoir.get(case, [])}
        extra = [] if case == "A-sample" else [x for x in first_ex.get(case, []) if x[0] not in have]
        for uid, note, ex in reservoir.get(case, []) + extra:   # 예시(처음 5개)는 무작위 표본에 안 들어도 내용을 남긴다
            picks.append(dict(uid=uid, dataset=ds, rule=c.get("rule", "A"), case=case, points="치명" if c.get("critical") else c.get("points", 0),
                              note=note, instruction="", action="", obs_excerpt=ex))
    d = dict(type="dataset", run_id=run_id, dataset=ds, split=split, domain=domain, path=entry["path"],
             sample_mode=f"first {args.limit}" if args.limit else "all", adapter_source="generic", rows_scored=n,
             rules_applied=sg.RULES, rules_not_run=rr.rules_not_run(ds, domain=domain, generic=True), grades={k: grades.get(k, 0) for k in GRADES},
             drop_rate=round(grades["drop"] / n, 4) if n else None,
             review_rate=round(grades.get("review", 0) / n, 4) if n else None, review_cases={},
             mean_score_kept=round(sum(scores_kept) / len(scores_kept), 2) if scores_kept else None,
             kept_rows_AB=grades["A"] + grades["B"], top_critical=dict(crit_c.most_common(5)), errors={}, unnamed_click_rate=None,
             seconds=round(time.time() - t0, 1), auto_status=x.get("auto_status"), text_fields=tf.plan_desc(plan), text_plan=plan,
             rule_set="N", dataset_type=rr.dty.type_of(ds), route=x.get("route"), rules_skipped=sorted(skip_rules) or None,
             input=dict(source=spec.get("source"), files=[f.name for f in sp[split]][:20], n_files=len(sp[split]), row_filter=spec.get("row_filter") or None))
    d["decision"], d["hold_reasons"] = decision(d)   # 12/28 하영님: N 데이터셋도 B · G 와 같은 판정 (예전엔 늘 "보류 (trajectory 아님 후보)")
    log.info("[%s] 일반 규칙: A %d · B %d · C %d · drop %d (센 열 %s)", ds, *d["grades"].values(), d["text_fields"] or "없음!")
    for c in cases_out:
        log.info("    %-6s %-4s n=%-6d %5.1f%%  예: %s", c["case"], "치명" if c["critical"] else c["points"], c["n"], 100 * c["rate_all"],
                 (c["example_notes"] or [""])[0][:80])
    return d, cases_out, picks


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
        import stage2_autoconfig as ac  # score 가 하듯 자동 추정을 해 보고, ok 면 그 항목으로 읽어 보여 준다
        res = ac.propose(ds, rows)
        print(f"→ 자동 추정: {res['status']}  {res.get('stats') or ''}  {'; '.join(res.get('reasons') or [])}")
        if res["status"] != "ok":
            print("  항목을 추가하는 방법: stage2_adapters.py 머리말")
            return
        print("  추정한 항목:", json.dumps(res["entry"], ensure_ascii=False)[:600])
        rr.register_adapter(ds, res["entry"], "auto")
    if rows and isinstance(rows[0], dict):
        print("첫 행의 열 이름:", list(rows[0])[:40])
    try:
        steps = rr.adapt(ds, rows)
    except Exception as e:  # 열 이름이 달라 못 읽는 경우: 열과 첫 행 값을 보여 준다
        print(f"\n⚠ adapter 가 행을 못 읽음: {type(e).__name__}: {e}")
        if rows and isinstance(rows[0], dict):
            for k, v in list(rows[0].items())[:20]:
                print(f"  {k}: {str(v)[:120]!r}")
        return
    cfg = rr.ADAPTERS.get(ds)
    print("걸리는 규칙:", ", ".join(sa.rules_of(cfg, rr.dty.target_type(ds))) if cfg else "(내장 PLAN)")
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
    # 내장 adapter 는 target 대신 raw_output 으로 규칙을 건다 → 설정 기반일 때만 target 을 검사
    fields = ("instruction", "obs", "target") if cfg else ("instruction", "obs", "raw_output")
    empty = [f for f in fields if not all(st[f] for st in steps)]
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


def write_adapter_todo(out: Path, rows: list[dict], merge: bool = False):
    """merge=True (--resume): 예전 adapter_todo.jsonl 에서 이번 데이터셋만 바꾸고 나머지는 남긴다."""
    out.mkdir(parents=True, exist_ok=True)
    old = out / "adapter_todo.jsonl"
    if merge and old.exists():
        redo = {r["dataset"] for r in rows}
        rows = [json.loads(l) for l in old.read_text(encoding="utf-8").splitlines() if l.strip() and json.loads(l).get("dataset") not in redo] + rows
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



MAX_WORKERS = 4    # 공유 서버 보호 (cpu-safe 규칙): --workers 가 이보다 커도 이만큼만
_CTX: dict = {}    # fork 된 프로세스가 물려받는 실행 정보 (args · vocab · run_id · parts 폴더)


def _init_worker(args):
    """프로세스마다 한 번: 스레드 수 1 · 메모리 상한."""
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "TOKENIZERS_PARALLELISM"):
        os.environ.setdefault(k, "false" if k == "TOKENIZERS_PARALLELISM" else "1")
    try:   # pyarrow 는 기본으로 코어 수(128)만큼 스레드를 만든다 → 프로세스당 1 · I/O 2 로 제한
        import pyarrow as pa
        pa.set_cpu_count(1)
        pa.set_io_thread_count(2)
    except Exception:
        pass
    if args.workers > 1:
        signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl-C 는 부모가 처리 (nice 는 부모가 이미 걸어 fork 가 물려받음)
    if args.max_mem_gb:   # 메모리가 넘치면 서버가 아니라 이 프로세스(그 데이터셋)가 먼저 실패하게 한다
        import resource
        hard = int(args.max_mem_gb * 4 * 2**30)   # 가상 메모리 상한 (pyarrow 등이 주소를 넉넉히 잡아서 4배)
        try:
            resource.setrlimit(resource.RLIMIT_AS, (hard, hard))
        except (ValueError, OSError) as ex:
            log.warning("메모리 상한(RLIMIT_AS)을 못 걸음: %s", ex)


def _task(t) -> dict:
    """데이터셋 하나를 점수 매겨 행 기록을 parts/<번호>.jsonl 에 쓰고 (요약 · 확인용 표본 · 일반 규칙 요약)을 돌려준다.
    t = (번호, "traj" | "gen", entry, skipped 항목 또는 None). 실패 · 시간 초과는 그 데이터셋만 기록하고 넘어간다."""
    k, kind, e, x = t
    args, run_id = _CTX["args"], _CTX["run_id"]
    ds = e["id"]
    rng = random.Random(f"{args.seed}:{ds}")   # 데이터셋마다 독립 (프로세스 수 · 순서와 무관하게 같은 표본)
    res = dict(summary=[], picks=[], gen=None)
    log.info("[%d/%d] [%s] %s 점수 매기는 중", k + 1, _CTX["total"], ds, "N1–N11" if kind == "gen" else "")
    try:
        with (_CTX["parts"] / f"{k:05d}.jsonl").open("w", encoding="utf-8") as fout, time_limit(args.dataset_timeout):
            if kind == "gen":
                d, cases_out, gpicks = score_generic(e, x, args, run_id, fout, rng)
                res.update(summary=cases_out, picks=gpicks, gen=d)
                return res
            case_rows = collections.defaultdict(list)
            r = score_one(e, _CTX["vocab"], args, run_id, fout, case_rows)
            res["summary"] = [r["dataset"]] + r["cases"]
            for (cds, case), L in case_rows.items():
                normal = case.endswith("-a") and case != "A-sample"   # 정상(0점) 케이스는 viewer 예시용 처음 5개만
                kk = 0 if normal else args.verify_k * (2 if case == "A-sample" else 1)
                # viewer 의 예시(case 레코드의 example_uids = 처음 5개)는 내용이 항상 있어야 한다 → 먼저 넣고, 나머지는 무작위로 채운다
                head = L[:5] if case != "A-sample" else []
                rest = L[len(head):]
                chosen = head + rng.sample(rest, max(0, min(kk - len(head), len(rest))))
                for uid, i, note in chosen:
                    c = next((c for c in r["cases"] if c["case"] == case), {})
                    res["picks"].append(dict(uid=uid, dataset=cds, rule=c.get("rule", "A"), case=case,
                                             points="의심" if c.get("review") else "치명" if c.get("critical") else c.get("points", 0),
                                             note=note, **excerpt(cds, r["rows"][r["steps"][i]["src"]], r["steps"][i])))
            return res
    except DatasetTimeout as ex:
        log.error("[%s] 시간 초과 (%s) → 건너뜀. --dataset-timeout 을 늘리거나 --limit 을 줄여 이 데이터셋만 다시", ds, ex)
        why, dec = f"{args.dataset_timeout}초 안에 못 끝냄 (파일이 매우 크거나 행이 큼)", "시간 초과"
    except MemoryError as ex:
        log.error("[%s] 메모리 부족 (%s) → 건너뜀. --max-mem-gb 를 늘리거나 --workers 를 줄여 이 데이터셋만 다시", ds, ex)
        why, dec = f"프로세스당 메모리 상한(--max-mem-gb {args.max_mem_gb:g})을 넘음", "메모리 부족"
    except Exception as ex:
        log.exception("[%s] 실패", ds)
        why, dec = repr(ex)[:200], "오류"
    if kind == "gen":   # 일반 규칙을 못 걸면 보류 사유만 덧붙인다
        res["summary"] = [f"일반 규칙: {dec} — {why}"]
        res["picks"] = []
    else:
        res["summary"] = [dict(type="dataset", run_id=run_id, dataset=ds, domain=_dom(e), decision=dec, hold_reasons=[why])]
    return res



def _mem_available_gb() -> float:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 2**20
    except (OSError, ValueError):
        pass
    return float("inf")   # 못 읽으면 막지 않는다


def _child(t, conn, args):
    try:
        _init_worker(args)
        conn.send(_task(t))
    finally:
        conn.close()


def _run_pool(tasks, workers: int, args, run_id: str) -> dict[int, dict]:
    """데이터셋마다 프로세스를 하나씩 fork 해 최대 workers 개를 동시에 돌린다. 끝나면 프로세스가 사라지므로 큰 데이터셋의 메모리가
    바로 반환되고, 프로세스가 죽어도(OOM kill 등) 그 데이터셋만 '오류' 로 기록하고 계속한다."""
    import multiprocessing as mp
    from multiprocessing.connection import wait
    ctx = mp.get_context("fork")   # vocab · 규칙 사전을 복사 없이 물려받는다
    queue, running, results = list(tasks), {}, {}
    last_warn = 0.0
    try:
        while queue or running:
            while queue and len(running) < workers:
                avail = _mem_available_gb()
                if args.min_avail_gb and avail < args.min_avail_gb:   # 서버 여유 메모리가 모자라면 새 프로세스를 띄우지 않고 기다린다
                    if time.time() - last_warn > 60:
                        log.warning("서버 여유 메모리 %.0f GB < %g GB → 새 데이터셋 시작을 미룸 (도는 프로세스 %d개)", avail, args.min_avail_gb, len(running))
                        last_warn = time.time()
                    break
                t = queue.pop(0)
                rc, wc = ctx.Pipe(duplex=False)
                pr = ctx.Process(target=_child, args=(t, wc, args), daemon=True)
                pr.start()
                wc.close()
                running[pr.sentinel] = (pr, rc, t)
            if not running:   # 메모리 때문에 대기 중이고 도는 것이 없음 → 잠깐 쉬고 다시 확인
                time.sleep(5)
                continue
            ready = wait([v[1] for v in running.values()] + list(running), timeout=5)
            for key, (pr, rc, t) in list(running.items()):
                if rc in ready or key in ready:
                    res = None
                    try:
                        if rc.poll(1):
                            res = rc.recv()
                    except (EOFError, OSError):
                        pass
                    pr.join()
                    rc.close()
                    del running[key]
                    if res is None:
                        log.error("[%s] 프로세스가 결과 없이 죽음 (exitcode %s; OOM kill 이면 --max-mem-gb · --workers 를 줄임)", t[2]["id"], pr.exitcode)
                        res = dict(summary=[dict(type="dataset", run_id=run_id, dataset=t[2]["id"], domain=_dom(t[2]), decision="오류",
                                                 hold_reasons=[f"프로세스가 죽음 (exitcode {pr.exitcode})"])], picks=[], gen=None)
                        if t[1] == "gen":
                            res["summary"] = [f"일반 규칙: 프로세스가 죽음 (exitcode {pr.exitcode})"]
                    results[t[0]] = res
    except KeyboardInterrupt:
        log.error("중단됨 — 도는 프로세스를 끕니다 (끝난 데이터셋의 부분 결과는 parts/ 에 남음)")
        for pr, _, _ in running.values():
            pr.terminate()
        raise
    return results


def cmd_score(args):
    if args.nice:  # 사내 공유 서버: 다른 작업을 막지 않게 우선순위를 낮춘다 (Stage 1 과 같음)
        try:
            os.nice(args.nice)
        except OSError:
            pass
        try:   # 디스크 I/O 도 최저 우선순위 (자식 프로세스가 물려받음)
            subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
    n_ad = rr.load_adapters(args.adapters)
    if args.draft and args.limit is None:  # 초안: 데이터셋마다 앞 300행만 (전체 실행 전 점검용)
        args.limit = DRAFT_ROWS
    if args.stage1 is not None and str(args.stage1) == "latest":
        d = dl.latest_run_dir("stage1", "stage1_gates.json", args.runs_dir)
        if d is None:
            raise SystemExit(f"--stage1 latest: {args.runs_dir}/*/stage1/stage1_gates.json 이 없습니다")
        args.stage1 = d / "stage1_gates.json"
    if args.resume:   # 12/23: 이미 있는 Stage 2 폴더에 일부 데이터셋만 다시 돌려 합친다 (시간 초과로 빠진 데이터셋 등)
        if not args.only:
            raise SystemExit("--resume 에는 --only 로 다시 돌릴 데이터셋을 적어야 합니다")
        if not (args.resume / "stage2_summary.jsonl").exists():
            raise SystemExit(f"--resume: {args.resume}/stage2_summary.jsonl 이 없습니다")
        args.out = args.resume
    if args.out is None:  # 12/23 구조: runs/<Stage 1 실행>/stage2/<MMDD-HHMM>[-label]/ (data_loader 의 runs 폴더 구조 설명)
        label = "-".join(x for x in (args.label, "draft" if args.draft else None) if x) or None
        run_dir = args.stage1.parent.parent if args.stage1 else dl.new_run_dir("stage2", args.runs_dir).parent
        args.out = dl.new_stage2_dir(run_dir, label)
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
    all_entries = list(entries)
    only = [x.strip() for x in (args.only or "").split(",") if x.strip()]
    if only:
        unknown = sorted(set(only) - {e["id"] for e in entries})
        if unknown:
            raise SystemExit(f"--only: Stage 1 에서 점수 대상이 아닌 데이터셋: {unknown}")
        entries = [e for e in entries if e["id"] in only]
        log.info("--only: %d개만 돌림 %s%s", len(entries), only, f" → {out} 에 합침" if args.resume else "")
    run_line = dict(type="resume" if args.resume else "run", run_id=run_id, schema=SCHEMA_VERSION, started=dt.datetime.now().isoformat(timespec="seconds"),
                    git_commit=git_commit(), argv=sys.argv, eval_benchmarks=sorted(rr.EVAL_BENCHMARKS),
                    draft=bool(args.draft), paused_rules=PAUSED_RULES, grade_thresholds=dict(A=GRADE_A, B=GRADE_B), weights=WEIGHT,
                    datasets=[e["id"] for e in entries], dataset_timeout=args.dataset_timeout)
    log.info("Stage 2 시작 run_id=%s commit=%s 데이터셋 %d개 limit=%s sample_episodes=%s",
             run_id, run_line["git_commit"], len(entries), args.limit, args.sample_episodes)
    auto_res = {}
    if args.resume and only:
        # 12/24: --only 로 돌리면 자동 추정을 이번 데이터셋에만 해서, 전체 실행이 자동 adapter 로 쓴 12개가
        # B9 사전에서 빠졌다 (단어 862K → 246K). 예전 실행이 auto 로 쓴 adapter 를 다시 등록해 사전을 맞춘다.
        aj_path = out / "adapters.auto.json"
        aj = json.loads(aj_path.read_text(encoding="utf-8")) if aj_path.exists() else {}
        used = {d["dataset"] for d in (json.loads(l) for l in (out / "stage2_summary.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
                if d.get("type") == "dataset" and d.get("adapter_source") == "auto"}
        back = sorted(ds for ds in used if ds in aj and not rr.supported(ds))
        for ds in back:
            rr.register_adapter(ds, aj[ds], "auto")
        if back:
            log.info("예전 실행이 자동 adapter 로 쓴 %d개를 다시 등록 (B9 사전을 전체 실행과 맞춤)", len(back))
    if not args.no_auto:
        # 12/28: 유형이 정해진 E · S · X · pending 은 자동 추정을 안 한다 (경로가 유형으로 정해짐). 미분류 · T 만
        missing = [e for e in entries if not rr.supported(e["id"]) and e.get("path") and (args.no_types or rr.dty.type_of(e["id"]) in (rr.dty.UNCLASSIFIED, "T"))]
        if missing:
            import stage2_autoconfig as ac
            log.info("adapter 없는 %d개를 열 이름 · 값 모양으로 자동 추정합니다 (앞 %d행씩, 표본에 실제로 돌려 확인)", len(missing), AUTO_ROWS)
            auto_res = run_autoconfig(missing, AUTO_ROWS, args.dataset_timeout)
            for ds, r in auto_res.items():
                if r["status"] == "ok":
                    rr.register_adapter(ds, r["entry"], "auto")
            aj = {ds: r["entry"] for ds, r in auto_res.items() if r["entry"]}
            md_name = "adapters.auto.md"
            if args.resume:   # 합치기: 예전 추정은 남기고 이번 데이터셋만 덮어쓴다
                old = out / "adapters.auto.json"
                aj = {**(json.loads(old.read_text(encoding="utf-8")) if old.exists() else {}), **aj}
                md_name = f"adapters.auto-{run_id}.md"
            (out / "adapters.auto.json").write_text(json.dumps(aj, ensure_ascii=False, indent=1), encoding="utf-8")
            (out / md_name).write_text(ac.report_md(auto_res), encoding="utf-8")
            c = collections.Counter(r["status"] for r in auto_res.values())
            log.warning("자동 adapter: 사용 %d · 확인 필요 %d · 제외 후보 %d → %s (사용된 것은 summary 의 adapter_source=auto)",
                        c["ok"], c["review"], c["skip"], out / "adapters.auto.md")
    todo, skipped = [], []
    n_types = rr.dty.load(args.types) if args.types else len(rr.dty.load())
    log.info("데이터셋 유형 (dataset_types.csv): %d개 등록. 경로 = T → B · G (adapter) / E → N / S → N (N6 뺌) / X · 분류 보류 → 점수 안 매김 (품질 drop 아님)",
             n_types if isinstance(n_types, int) else len(n_types))
    route_c = collections.Counter()
    for e in entries:
        rt, why = rr.dty.route(e["id"], rr.supported(e["id"]))
        if args.no_types:
            rt, why = ("traj", "") if rr.supported(e["id"]) else ("auto", "")
        route_c[rt] += 1
        typ = rr.dty.type_of(e["id"])
        if rt in ("skip_x", "skip_pending", "hold_adapter"):
            skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], domain=_dom(e), dataset_type=typ, route=rt,
                                decision={"skip_x": "범위 밖 (X)", "skip_pending": "분류 보류"}.get(rt, "adapter 필요 (평가 보류)"), hold_reasons=[why]))
            continue
        if rt in ("generic", "generic_s"):
            if not e.get("path"):
                skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], domain=_dom(e), decision="폴더 없음", hold_reasons=[]))
                continue
            skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], domain=_dom(e), dataset_type=typ, route=rt,
                                decision=HOLD_NOT_TRAJ, skip_rules=["N6"] if rt == "generic_s" else [], hold_reasons=[why]))
            continue
        if rt == "traj" and not rr.supported(e["id"]):
            rt = "auto"
        if rt == "auto":
            ar = auto_res.get(e["id"])
            # 관찰(AXTree · HTML · 텍스트 표식)이 어느 열에도 없으면 trajectory 가 아닐 가능성이 크다 (QA · 과제 목록 · 변환 쌍).
            # 제외하지 않고 보류로 둔다 (Stage 3 에서 LLM 으로 Mid-Training 에 쓸 만한지 볼 수 있게).
            not_traj = (bool(ar) and ar["status"] == "skip" and any("표식" in x or "dict 가 아니" in x for x in ar["reasons"])) \
                or e["id"] in NOT_TRAJECTORY_REVIEWED
            kind = HOLD_NOT_TRAJ if not_traj else "adapter 없음"
            why = [kind] + ([f"자동 추정 {ar['status']}: " + "; ".join(ar["reasons"])] if ar else []) \
                + (["하영님 확인(12/14): HTML 변환 · 추출 · 정리 작업이라 trajectory 아님"] if e["id"] in NOT_TRAJECTORY_REVIEWED else [])
            skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], domain=_dom(e), decision=kind, dataset_type=typ, route="auto",
                                auto_status=ar["status"] if ar else None, hold_reasons=why))
            log.debug("[%s] adapter 없음", e["id"])
        elif not e.get("path"):
            skipped.append(dict(type="dataset", run_id=run_id, dataset=e["id"], domain=_dom(e), decision="폴더 없음", hold_reasons=[]))
            log.warning("[%s] 폴더를 못 찾음", e["id"])
        else:
            todo.append(e)
    log.info("경로: %s", ", ".join(f"{k} {v}" for k, v in sorted(route_c.items())))
    no_ad = [x for x in skipped if x["decision"] in ("adapter 없음", HOLD_NOT_TRAJ)]
    n_hold = sum(x["decision"] == HOLD_NOT_TRAJ for x in no_ad)
    if no_ad:
        todo_rows = []
        for x in no_ad:
            e = next(y for y in entries if y["id"] == x["dataset"])
            todo_rows.append(dict(dataset=e["id"], category=e.get("category"), path=e.get("path"), **survey_columns(e, args.dataset_timeout)))
        write_adapter_todo(out, todo_rows, merge=bool(args.resume))
        log.warning("점수 못 매긴 %d개 = 보류(trajectory 아님 후보 — 관찰 열 없음, 제외 아님) %d + adapter 없음(자동 추정이 못 풂) %d. "
                    "열 이름 · 형식은 %s, 자동 추정 사유는 summary 의 hold_reasons · %s",
                    len(no_ad), n_hold, len(no_ad) - n_hold, out / "adapter_todo.md", out / "adapters.auto.md")
    # B9 가 쓰는 '아는 단어' 사전: 이번에 돌리는 데이터셋들의 관찰 앞부분으로 만든다
    vocab_rows = {}
    vocab_n = min(args.limit, VOCAB_ROWS) if args.limit else VOCAB_ROWS   # --draft · --limit 이면 사전도 그만큼만
    # --only 로 일부만 돌려도 사전은 전체 실행과 같은 데이터셋으로 만든다 (B9 점수가 달라지지 않게)
    vocab_todo = [e for e in (all_entries if only else todo) if e["id"] in rr.VOCAB_DATASETS and e.get("path") and rr.supported(e["id"])]
    log.info("B9 사전용으로 %d개 데이터셋의 앞 %d행씩 읽습니다", len(vocab_todo), vocab_n)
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
    log.info("B9 vocab: 데이터셋 %d개 × 앞 %d행, 단어 %d개", len(vocab_rows), vocab_n, len(vocab.c))
    del vocab_rows
    gen = [] if args.no_generic else [x for x in skipped if x["decision"] == HOLD_NOT_TRAJ and x.get("dataset")]
    tasks = [(k, "traj", e, None) for k, e in enumerate(todo)]
    for x in gen:   # trajectory 아님 후보: 일반 텍스트 규칙만 걸어 샘플별 점수를 남긴다
        e = next(y for y in entries if y["id"] == x["dataset"])
        if e.get("path"):
            tasks.append((len(tasks), "gen", e, x))
    parts = out / "parts"   # 데이터셋마다 행 기록을 따로 쓰고 끝에 순서대로 합친다 (프로세스끼리 같은 파일에 안 쓰도록)
    parts.mkdir(exist_ok=True)
    _CTX.update(args=args, vocab=vocab, run_id=run_id, parts=parts, total=len(tasks))
    workers = max(1, min(args.workers, MAX_WORKERS, len(tasks) or 1))
    log.info("점수 매기기: 데이터셋 %d개 (trajectory %d + 일반 규칙 %d), 프로세스 %d개 (nice %s, 프로세스당 메모리 상한 %s GB)",
             len(tasks), len(todo), len(tasks) - len(todo), workers, args.nice, args.max_mem_gb or "없음")
    results: dict[int, dict] = {}
    if workers == 1:
        _init_worker(args)
        for t in tasks:
            results[t[0]] = _task(t)
    else:
        results.update(_run_pool(tasks, workers, args, run_id))
    picks, summary = [], [run_line]
    redo = {e["id"] for e in entries}
    if args.resume:   # 예전 결과에서 다시 돈 데이터셋을 빼고 남긴다 (rows 는 다시 쓰기 전에 옮겨 둠)
        old_rows = out / f"stage2_rows.jsonl.before-{run_id}"
        if (out / "stage2_rows.jsonl").exists():
            os.replace(out / "stage2_rows.jsonl", old_rows)
        old_sum = [json.loads(l) for l in (out / "stage2_summary.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        summary = [x for x in old_sum if x.get("dataset") not in redo] + [run_line]
        if (out / "verify_samples.csv").exists():
            with (out / "verify_samples.csv").open(encoding="utf-8-sig") as f:
                picks = [r for r in csv.DictReader(f) if r.get("dataset") not in redo]
    with (out / "stage2_rows.jsonl").open("w", encoding="utf-8") as fout:
        if args.resume and old_rows.exists():
            keys = [f'"{d}' for d in redo]
            kept = 0
            with old_rows.open(encoding="utf-8") as fin:
                for line in fin:
                    if any(k in line for k in keys) and json.loads(line).get("dataset") in redo:
                        continue
                    fout.write(line)
                    kept += 1
            log.info("예전 행 %d개를 남기고 다시 돈 %d개 데이터셋의 행을 바꿉니다", kept, len(redo))
        for t in tasks:
            r = results.get(t[0])
            if r is None:
                continue
            part = parts / f"{t[0]:05d}.jsonl"
            if part.exists():
                with part.open("r", encoding="utf-8") as fin:
                    shutil.copyfileobj(fin, fout)
                part.unlink()
            if t[1] == "traj":
                summary += r["summary"]
            else:
                x = t[3]
                if r["gen"]:   # 일반 규칙이 성공하면 skipped 의 그 항목을 데이터셋 요약으로 바꾼다
                    x.clear()
                    x.update(r["gen"])
                    summary += r["summary"]
                else:
                    x["hold_reasons"] = list(x.get("hold_reasons", [])) + r["summary"]
            picks += r["picks"]
    try:
        parts.rmdir()
    except OSError:
        pass
    run_line["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    summary += skipped
    with (out / "stage2_summary.jsonl").open("w", encoding="utf-8") as f:
        for x in summary:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    write_verify(out / "verify_samples.csv", picks)
    if args.resume and old_rows.exists():
        old_rows.unlink()   # 합치기가 끝났으면 옮겨 둔 예전 rows 는 지운다 (디스크)
    log.info("Stage 2 끝: %s (확인용 표본 %d행)%s", out, len(picks), f" · 다시 돈 데이터셋 {sorted(redo)} 를 합침" if args.resume else "")
    update_current(out, args)


def update_current(out: Path, args):
    """깨끗이 끝난 전체 실행이면 runs/<실행>/CURRENT 를 이 폴더로. 아니면 이유와 직접 정하는 명령을 남긴다."""
    if args.draft or args.limit or args.sample_episodes or (args.only and not args.resume):
        log.info("CURRENT 는 그대로 (초안 · --limit · --sample-episodes · --only 실행)")
        return
    if out.resolve().parent.name != "stage2":
        log.info("CURRENT 는 그대로 (runs/<실행>/stage2/<폴더> 구조 밖: %s). 필요하면 set-current", out)
        return
    probs = dl.stage2_problems(out)
    if probs:
        log.warning("CURRENT 는 그대로: 점수 없는 데이터셋 %d개 %s → 다시 돌려 합치기: --resume %s --only \"…\" "
                    "(그래도 이 결과를 쓰려면: python scripts/stage2_row_scores.py set-current %s)", len(probs), probs, out, out)
        return
    log.info("CURRENT → %s (%s)", out, dl.set_current(out))


def cmd_set_current(args):
    s2 = args.folder if args.folder.is_dir() else args.folder.parent
    if not (s2 / "stage2_rows.jsonl").exists():
        raise SystemExit(f"{s2}/stage2_rows.jsonl 이 없습니다")
    probs = dl.stage2_problems(s2)
    if probs:
        print(f"주의: 점수 없는 데이터셋 {len(probs)}개 {probs}")
    print(f"CURRENT → {s2} ({dl.set_current(s2)})")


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
    s.add_argument("--workers", type=int, default=1,
                   help=f"데이터셋 단위로 병렬 처리할 프로세스 수 (기본 1, 최대 {MAX_WORKERS}). 프로세스마다 데이터셋 하나를 통째로 메모리에 올린다")
    s.add_argument("--max-mem-gb", type=float, default=8,
                   help="프로세스당 메모리 상한 GB (기본 8). 넘으면 그 데이터셋만 '메모리 부족' 으로 건너뜀. 가상 메모리는 4배에서 하드 제한. 0 이면 끔")
    s.add_argument("--min-avail-gb", type=float, default=200,
                   help="서버 여유 메모리(MemAvailable)가 이 값(GB)보다 작으면 새 데이터셋을 시작하지 않고 기다림 (기본 200, 0 이면 끔)")
    s.add_argument("--no-generic", action="store_true", help="trajectory 아님 후보에 N 규칙 (N1–N11) 을 걸지 않음")
    s.add_argument("--types", type=Path, help="데이터셋 유형 설정 (기본: scripts/dataset_types.csv)")
    s.add_argument("--no-types", action="store_true", help="유형으로 경로를 고르지 않음 (12/27 까지의 경로: adapter 있으면 B · G, 없으면 자동 추정 · N)")
    s.add_argument("--no-auto", action="store_true", help="adapter 없는 데이터셋의 자동 추정을 끔 (기본: 추정해서 ok 인 것만 씀)")
    s.add_argument("--list", type=Path, help="Stage 1 없이 돌릴 때 데이터셋 목록 (data_loader.py 형식)")
    s.add_argument("--data-root", type=Path)
    s.add_argument("--out", type=Path, help="결과 폴더. 없으면 Stage 1 과 같은 runs/<MMDD-HHMM>/stage2")
    s.add_argument("--runs-dir", type=Path, default=dl.RUNS_DIR)
    s.add_argument("--limit", type=int, help="데이터셋마다 앞 N행만 (시험용)")
    s.add_argument("--label", help="Stage 2 폴더 이름 끝에 붙일 짧은 이름 (예: r9f → stage2/1223-1443-r9f)")
    s.add_argument("--only", help="이 데이터셋만 돌림 (쉼표로). --resume 과 같이 쓰면 그 폴더 결과에 합침")
    s.add_argument("--resume", type=Path, help="이미 있는 Stage 2 폴더. --only 의 데이터셋만 다시 돌려 그 폴더의 rows · summary · verify 에 합친다")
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
    sc = sub.add_parser("set-current", help="runs/<실행>/CURRENT 를 이 Stage 2 폴더로 (--stage2 latest 가 고르는 것)")
    sc.add_argument("folder", type=Path)
    p = sub.add_parser("precision", help="사람이 채운 verify_samples.csv 로 precision 계산")
    p.add_argument("csv", type=Path)
    a = ap.parse_args(argv)
    {"score": cmd_score, "check": cmd_check, "autoconfig": cmd_autoconfig, "set-current": cmd_set_current}.get(a.cmd, cmd_precision)(a)


if __name__ == "__main__":
    main()

"""Stage 2 (규칙) 와 Stage 3 준비 (LLM 요청) 가 같은 원본 · 같은 step 을 쓰는지 (12/28). LLM 은 부르지 않는다."""
import json
import subprocess
import sys

from conftest import MT, ROOT, mt_row, mt_rows_20, write_jsonl

PY = [sys.executable, str(ROOT / "scripts" / "stage2_row_scores.py")]


def _run(args, cwd):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]
    return r


def _setup(tmp_path):
    root = tmp_path / "data" / "browser-use"
    rows = mt_rows_20() + [mt_row("empty", [])]
    write_jsonl(root / "magicgh__MT-Mind2Web" / "data" / "train.jsonl", rows)
    write_jsonl(root / "magicgh__MT-Mind2Web" / "data" / "test.jsonl", [mt_row("TEST", [1])])   # test split 이 섞이면 안 됨
    g = {MT: dict(decision="통과", category="browser-use", path=str(root / "magicgh__MT-Mind2Web"), split="train")}
    s1 = tmp_path / "runs" / "0101-0000" / "stage1" / "stage1_gates.json"
    s1.parent.mkdir(parents=True)
    s1.write_text(json.dumps(g))
    return rows, s1


def test_stage2_step_records_and_stage3_alignment(tmp_path):
    rows, s1 = _setup(tmp_path)
    out = tmp_path / "s2"
    _run(PY + ["score", "--stage1", str(s1), "--out", str(out), "--no-auto"], tmp_path)
    recs = [json.loads(l) for l in (out / "stage2_rows.jsonl").read_text().splitlines()]
    truth = [(i, ti, ai) for i, r in enumerate(rows) for ti, t in enumerate(r["turns"]) for ai in range(len(t["actions"]))]
    real = [r for r in recs if r["grade"] is not None]
    assert len(real) == len(truth)
    assert [(r["row_idx"], r["turn_idx"], r["act_idx"]) for r in real] == truth
    assert len({r["uid"] for r in recs}) == len(recs)                  # uid 중복 없음
    assert len({r["step_uid"] for r in recs}) == len(recs)
    assert all("TEST" not in r["source_uid"] and "test" not in r["src_file"] for r in recs)   # test split 안 섞임
    held = [r for r in recs if r["grade"] is None]
    assert len(held) == 1 and held[0]["row_idx"] == len(rows) - 1 and held[0]["hold_reasons"]
    summ = [json.loads(l) for l in (out / "stage2_summary.jsonl").read_text().splitlines()]
    d = next(x for x in summ if x.get("type") == "dataset")
    assert d["unit"] == "step" and d["source_rows"] == len(rows) and d["units_held"] == 1
    assert sum(d["grades"].values()) == len(truth)

    # Stage 3 v4: pick (모든 trajectory) → prepare → 요청의 STEP i 가 Stage 2 의 같은 step
    s3 = tmp_path / "s3"
    _run([sys.executable, str(ROOT / "scripts" / "stage3_traj.py"), "pick", "--stage2", str(out), "--out", str(s3),
          "--frac", "1", "--min-traj", "1000"], tmp_path)
    _run([sys.executable, str(ROOT / "scripts" / "stage3_traj.py"), "prepare", "--traj", str(s3)], tmp_path)
    T = {t["traj_uid"]: t for t in map(json.loads, (s3 / "traj_sample.jsonl").read_text().splitlines())}
    reqs = [json.loads(l) for l in (s3 / "requests.jsonl").read_text().splitlines()]
    assert reqs and all(r["mode"] == "steps" for r in reqs)
    by_suid = {r["step_uid"]: r for r in recs}
    for q in reqs:
        t = T[q["uid"]]
        assert q["step_uids"] == [x["step_uid"] for x in t["rows"]]
        user = q["messages"][1]["content"]
        assert user.count("### STEP ") == len(t["rows"])
        for i, su in enumerate(q["step_uids"]):
            r = by_suid[su]
            want = f"b{r['act_idx']} -> CLICK"   # 이 step 의 action (원본 turn · action 위치에서)
            seg = user.split(f"### STEP {i}\n", 1)[1].split("### STEP ", 1)[0]
            assert want in seg, (i, su, seg[-200:])
    # 원본 행 하나 = trajectory 하나 (session), 빈 행은 판정에서 빠짐
    assert len(reqs) == len(rows) - 1

"""Phase 4: 교차표 합계 · join 규칙 · Rule 등급 대체 금지 · mock end-to-end."""
import json

import cross_v2 as cx
import rules_v2 as rv
from test_rules_v2 import U, run

CFG = rv.load_config()


def write(d, name, rows):
    (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def test_metrics():
    assert cx.weighted_kappa([("A", "A"), ("B", "B"), ("C", "C")]) == 1.0
    assert cx.spearman([1, 2, 3, 4], [1, 2, 3, 4]) == 1.0


def test_cross_totals_join_and_no_substitution(tmp_path):
    units = [U(i, ep=None, instruction=f"goal {i}") for i in range(4)]
    recs, eps = run(units)
    rd = tmp_path / "rule"
    rd.mkdir()
    write(rd, "units.jsonl", units)
    write(rd, "rule_steps.jsonl", recs)
    write(rd, "rule_episodes.jsonl", eps)
    jd = tmp_path / "judge"
    jd.mkdir()
    J = [dict(step_uid=recs[0]["step_uid"], input_hash=recs[0]["input_hash"], status="graded", grade="C", score=60, q4=3, issues=[]),
         dict(step_uid=recs[1]["step_uid"], input_hash="OTHER", status="graded", grade="A", score=100, issues=[]),   # 다른 입력
         dict(step_uid=recs[2]["step_uid"], input_hash=recs[2]["input_hash"], status="parser_error", grade=None, score=None, issues=[])]
    write(jd, "judge_units.jsonl", J)
    write(jd, "judge_episodes.jsonl", [])
    write(jd, "targets.jsonl", [])
    res = cx.build(rd, jd, CFG)
    o = res["report"]["overall"]
    assert o["n_total"] == 4 and o["n_both"] == 1 and o["table"]["A"]["C"] == 1
    assert sum(sum(r.values()) for r in o["table"].values()) + sum(o["states"].values()) == 4
    st = {r["step_uid"]: r["judge_status"] for r in res["rows"]}
    assert st[recs[1]["step_uid"]] == "join_hash_mismatch" and st[recs[3]["step_uid"]] == "not_requested"
    assert all(r["judge_grade"] is None for r in res["rows"][1:])      # Rule 등급으로 채우지 않음
    assert res["report"]["n_severe"] == 1
    div = res["report"]["diversity"]["platform"]
    assert div[0]["before"] == 4 and div[0]["after"] == 3            # C 하나만 미리보기에서 빠짐


def test_mock_end_to_end(tmp_path):
    import judge_v2 as jv
    units = [U(i, instruction="buy", obs=f"[1] RootWebArea 'x'\n[13] button 'Go'\n[{20+i}] link 'p{i}'") for i in range(3)]
    recs, eps = run(units)
    reqs = []
    for rq in [jv.t_request([dict(u, _scale=None) for u in units], [], True, CFG, {})]:
        rq = jv.finish(rq, CFG)
        rq["dataset"] = "x/web"
        rq["episode_uid"] = "ep1"
        reqs.append(rq)
    jd = tmp_path / "j"
    jd.mkdir()
    write(jd, "requests.jsonl", reqs)
    write(jd, "targets.jsonl", [dict(step_uid=u["step_uid"], dataset="x/web", state="ok") for u in units])
    msg = json.dumps(reqs[0]["messages"], ensure_ascii=False)
    assert "x/web" not in msg and all(k not in msg for k in ("rule_", "grade\": \"", "B2", "issue_id", "eligibility"))   # Rule 결과 · 데이터셋 이름 숨김
    jv.main(["mock", "--judge", str(jd)])
    jv.main(["score", "--judge", str(jd)])
    ju = [json.loads(x) for x in (jd / "judge_units.jsonl").read_text().splitlines()]
    je = [json.loads(x) for x in (jd / "judge_episodes.jsonl").read_text().splitlines()]
    assert [j["grade"] for j in ju] == ["A", "A", "A"] and je[0]["status"] == "graded"
    jv.main(["mock", "--judge", str(jd)])                          # 같은 uid 는 다시 만들지 않음 (중복 과금 없음)
    assert len((jd / "responses.jsonl").read_text().splitlines()) == 1
    import judge_check as jc
    rd = tmp_path / "r"
    rd.mkdir()
    write(rd, "rule_steps.jsonl", [dict(step_uid=u["step_uid"], input_hash=u["input_hash"], status="graded", grade="B", issues=[]) for u in units])
    jc.main(["--judge", str(jd), "--rule", str(rd), "-k", "2", "--out", str(tmp_path / "c.md")])
    md = (tmp_path / "c.md").read_text()
    assert "API 오류 0" in md and "graded 3" in md and "| B | 3 |" in md and "입력 hash 불일치 0" in md and md.count("### `x/web`") == 2


def test_prepare_per_dataset_sample(tmp_path):
    import judge_v2 as jv
    rd = tmp_path / "rule"
    rd.mkdir()
    units = [dict(dataset=f"d/{k}", kind="S", step_uid=f"{k}-{e}-{s}", episode_uid=f"{k}-{e}", source_uid=f"{k}-{e}")
             for k in "ab" for e in range(5) for s in range(2)]
    write(rd, "units.jsonl", units)
    (tmp_path / "s1.json").write_text("{}")
    jv.main(["prepare", "--rule", str(rd), "--stage1", str(tmp_path / "s1.json"), "--out", str(tmp_path / "j"), "--per-dataset", "2"])
    t = [json.loads(x) for x in (tmp_path / "j" / "targets.jsonl").read_text().splitlines()]
    for k in "ab":
        kept = {x["step_uid"].rsplit("-", 1)[0] for x in t if x["dataset"] == f"d/{k}" and x["state"] != "not_sampled"}
        assert len(kept) == 2 and sum(x["dataset"] == f"d/{k}" and x["state"] == "not_sampled" for x in t) == 6   # episode 통째로


def test_invalid_moves_bad_answers_once(tmp_path):
    import judge_v2 as jv
    units = [U(0, instruction="buy", obs="[1] RootWebArea 'x'\n[13] button 'Go'")]
    rq = jv.finish(jv.t_request([dict(u, _scale=None) for u in units], [], True, CFG, {}), CFG)
    rq["dataset"], rq["episode_uid"] = "x/web", "ep1"
    jd = tmp_path / "j"
    jd.mkdir()
    write(jd, "requests.jsonl", [rq])
    bad = dict(uid=rq["uid"], content='{"units":[{"id":"s1","scores":{"q1":[5,"scored","ok","goal","s1.obs"]}}]}')
    write(jd, "responses.jsonl", [bad])
    jv.main(["invalid", "--judge", str(jd)])
    assert (jd / "responses.jsonl").read_text() == "" and len((jd / "responses.invalid.jsonl").read_text().splitlines()) == 1
    write(jd, "responses.jsonl", [bad])                            # 다시 받아도 또 틀리면 확정 (두 번째는 옮기지 않음)
    jv.main(["invalid", "--judge", str(jd)])
    assert len((jd / "responses.jsonl").read_text().splitlines()) == 1


def test_prepare_exclude(tmp_path):
    import judge_v2 as jv
    rd = tmp_path / "rule"
    rd.mkdir()
    write(rd, "units.jsonl", [dict(dataset=d, kind="S", step_uid=d, episode_uid=None, source_uid=d) for d in ("a/x", "b/y")])
    (tmp_path / "s1.json").write_text("{}")
    jv.main(["prepare", "--rule", str(rd), "--stage1", str(tmp_path / "s1.json"), "--out", str(tmp_path / "j"), "--exclude", "a/x"])
    assert [json.loads(x)["dataset"] for x in (tmp_path / "j" / "targets.jsonl").read_text().splitlines()] == ["b/y"]


def test_lenient_format_off_by_default_and_on():
    import judge_v2 as jv
    al = {"goal", "s1.obs", "s1.out"}
    spread = [5, "scored", "n", "goal", "s1.obs"]
    string = [5, "scored", "n", "goal s1.obs, s1.out"]
    ok = [4, "ok", "n", ["goal"]]
    jv.LENIENT["on"] = False
    assert all(jv.check_item(v, al)[1] for v in (spread, string, ok))
    jv.LENIENT["on"] = True
    try:
        assert jv.check_item(spread, al)[0] == [5, "scored", "n", ["goal", "s1.obs"]]
        assert jv.check_item(string, al)[0][3] == ["goal", "s1.obs", "s1.out"]
        v, e, w = jv.check_item(ok, al)
        assert v[:2] == [4, "scored"] and e is None and w == ["lenient:status_ok"]
        assert jv.check_item([None, "ok", "n", []], al)[1]          # 점수 없는 'ok' 는 여전히 오류
    finally:
        jv.LENIENT["on"] = False


def test_e_schema_lists_statuses():
    import judge_v2 as jv
    assert '"scored"|"not_applicable"|"insufficient_evidence"' in jv.SCHEMA_E


def test_invalid_restore(tmp_path):
    import judge_v2 as jv
    jd = tmp_path / "j"
    jd.mkdir()
    write(jd, "requests.jsonl", [])
    write(jd, "responses.jsonl", [dict(uid="a", content="x")])
    write(jd, "responses.invalid.jsonl", [dict(uid="b", content="1", invalid_reason="r"), dict(uid="b", content="2", invalid_reason="r"), dict(uid="a", content="y", invalid_reason="r")])
    jv.main(["invalid", "--judge", str(jd), "--restore"])
    got = [json.loads(x) for x in (jd / "responses.jsonl").read_text().splitlines()]
    assert got == [dict(uid="a", content="x"), dict(uid="b", content="2")] and not (jd / "responses.invalid.jsonl").exists()


def test_call_skips_v2_answers(tmp_path):
    """12/29: call 이 v2 답을 '받음' 으로 못 봐서 재사용 · 이어 받기가 안 되고 전부 다시 보냈다."""
    import stage3_judge as sj
    p = tmp_path / "r.jsonl"
    write(tmp_path, "r.jsonl", [dict(uid="a", content='{"units":[{"id":"s1","scores":{}}],"task":null}'),
                                dict(uid="b", content='```json\n{"units": []}\n```'), dict(uid="c", content="oops")])
    assert sj.done_uids(p) == {"a", "b"}


def test_lenient_hoists_scores_closed_early():
    import judge_v2 as jv
    units = [U(0, instruction="buy", obs="[1] RootWebArea 'x'\n[13] button 'Go'")]
    rq = jv.finish(jv.t_request([dict(u, _scale=None) for u in units], [], True, CFG, {}), CFG)
    sid = rq["units"][0]["id"]
    bad = ('{"units":[{"id":"%s","scores":{"q1":[5,"scored","x","goal","%s.obs"]},"q2":[null,"not_applicable","n",[]],'
           '"q4":[3,"scored","r",["goal"]],"q5":[null,"not_applicable","n",[]]},"issues Berg,"],"recovered_at":null}' % (sid, sid))
    jv.LENIENT["on"] = False
    assert jv.validate(rq, bad)["units"][sid].get("error")
    jv.LENIENT["on"] = True
    try:
        V = jv.validate(rq, bad)
        assert not V["units"][sid].get("error") and V["units"][sid]["scores"]["q4"][0] == 3 and f"{sid}:lenient:scores_hoisted" in V["warnings"]
    finally:
        jv.LENIENT["on"] = False


def test_config_exclude_and_e_codes(tmp_path):
    import judge_v2 as jv
    rd = tmp_path / "rule"
    rd.mkdir()
    write(rd, "units.jsonl", [dict(dataset=d, kind="S", step_uid=d, episode_uid=None, source_uid=d) for d in ("Anish13/web-agent-graph-dataset", "b/y")])
    (tmp_path / "s1.json").write_text("{}")
    jv.main(["prepare", "--rule", str(rd), "--stage1", str(tmp_path / "s1.json"), "--out", str(tmp_path / "j")])
    assert [json.loads(x)["dataset"] for x in (tmp_path / "j" / "targets.jsonl").read_text().splitlines()] == ["b/y"]
    assert "source_truncated|structure_lost" in jv.SCHEMA_E

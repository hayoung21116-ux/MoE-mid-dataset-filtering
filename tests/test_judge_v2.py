"""Phase 3 Judge v2: JUDGE_V2.md 점수 예시 · 응답 검증 · episode 집계. API 호출 없음."""
import json

import judge_v2 as jv
import rules_v2 as rv

CFG = rv.load_config()


def S(v, st="scored"):
    return [v, st, "obs", ["goal"]] if v is not None or st != "scored" else [None, "not_applicable", "", []]


def NA():
    return [None, "not_applicable", "no explanation", []]


def t(q1, q2=None, q5=None, q4=3):
    sc = dict(q1=S(q1), q4=S(q4), q2=S(q2) if q2 is not None else NA(), q5=S(q5) if q5 is not None else NA())
    return jv.unit_score("T", "T", sc, CFG, True, [])


def test_t_examples():
    r = t(5)
    assert (r["score"], r["grade"]) == (100, "A")
    r = t(4)
    assert (r["score"], r["grade"]) == (80, "B")
    r = t(3, 5, 5)
    assert (r["score"], r["grade"]) == (76, "B")
    r = t(2, 5, 5)
    assert (r["score"], r["grade"]) == (64, "C")
    r = t(5, 0, 5)
    assert (r["score"], r["grade"]) == (80, "C")      # 설명 0 → 상한 C
    assert r["action_grade"] == "A"                     # action 과 설명은 따로 남는다


def test_core_caps():
    assert t(3, 5, 5)["cap"] == "B"
    assert t(2, 5, 5)["grades_by_bounds"]["80/60"] == "C"


def test_q4_not_in_quality_score():
    assert t(5, q4=0)["score"] == t(5, q4=5)["score"] == 100


def test_e_examples():
    r = jv.unit_score("E", "E_raw", dict(p1=S(5), p2=S(4), p3=NA(), p4=NA(), q4=S(3)), CFG, True, [])
    assert (r["score"], r["grade"]) == (92, "A")
    r = jv.unit_score("E", "E_qa", dict(p1=S(5), p2=S(5), p3=S(1), p4=S(5), q4=S(3)), CFG, True, [])
    assert r["grade"] == "C"


def test_insufficient_evidence_is_hold_not_c():
    sc = dict(q1=[None, "insufficient_evidence", "target hidden", []], q4=S(3), q2=NA(), q5=NA())
    r = jv.unit_score("T", "T", sc, CFG, True, [])
    assert r["status"] == "hold" and r["grade"] is None


def test_compare_weights_50_25_25():
    r = t(3, 5, 5)
    assert r["compare"]["T_50_25_25"]["score"] == 80.0


RQ = dict(kind="T", units=[dict(id="s1", mask=dict(q1=True, q2=False, q4=True, q5=False)), dict(id="s2", mask=dict(q1=True, q2=False, q4=True, q5=False))],
          context=[], allowed=["goal", "s1.obs", "s1.out", "s2.obs", "s2.out"], episode_requested=True)


def ans(units, task=True, ep=None):
    return json.dumps(dict(units=units, task=dict(q3=S(5)) if task else None, episode=ep))


def U(i, q1=5):
    return dict(id=i, scores=dict(q1=[q1, "scored", "ok", [f"{i}.out"]], q4=[3, "scored", "ok", []]), issues=[])


GOOD_EP = dict(outcome="success", first_wrong_uid=None, recovery_pairs=[], goal_progress=S(5), coherence=S(5))


def test_validate_ok_and_missing_duplicate_extra():
    v = jv.validate(RQ, ans([U("s1"), U("s2")], ep=GOOD_EP))
    assert all("scores" in x for x in v["units"].values()) and not v["episode"].get("error")
    v = jv.validate(RQ, ans([U("s1")], ep=GOOD_EP))
    assert "누락" in v["units"]["s2"]["error"]
    v = jv.validate(RQ, ans([U("s1"), U("s1"), U("s2")], ep=GOOD_EP))
    assert "중복" in v["units"]["s1"]["error"] and "scores" in v["units"]["s2"]
    v = jv.validate(RQ, ans([U("s1"), U("s2"), U("s9")], ep=GOOD_EP))
    assert any("out_of_range_unit:s9" in w for w in v["warnings"])


def test_validate_range_null_mask_and_malformed():
    bad = U("s1")
    bad["scores"]["q1"] = [7, "scored", "x", []]
    assert "parser_error" in jv.validate(RQ, ans([bad, U("s2")]))["units"]["s1"]["error"]
    nul = U("s1")
    nul["scores"]["q1"] = [0, "not_applicable", "x", []]       # null 상태인데 0
    assert "parser_error" in jv.validate(RQ, ans([nul, U("s2")]))["units"]["s1"]["error"]
    over = U("s1")
    over["scores"]["q2"] = [4, "scored", "x", []]              # mask 밖 점수
    v = jv.validate(RQ, ans([over, U("s2")]))
    assert v["units"]["s1"]["scores"]["q2"][0] is None and any("mask_violation" in w for w in v["warnings"])
    v = jv.validate(RQ, "sorry I cannot")
    assert all("parser_error" in x["error"] for x in v["units"].values())


def test_bad_evidence_ref_and_recovery_order():
    x = U("s2")
    x["scores"]["q1"][3] = ["s7.obs"]
    x["recovered_at"] = "s1"                                   # 앞 step 으로 복구 = 순서 오류
    v = jv.validate(RQ, ans([U("s1"), x], ep=dict(GOOD_EP, recovery_pairs=[["s2", "s1"]])))
    assert v["units"]["s2"]["recovered_at"] is None
    assert any("bad_evidence_ref" in w for w in v["warnings"])
    assert "recovery_pairs" in v["episode"]["error"]


def rec(uid, score, grade="A", recovered=None):
    return dict(step_uid=uid, status="graded", score=score, grade=grade, recovered_at=recovered)


def test_episode_70_20_10_and_fail_cap():
    rq = dict(dataset="d", windowed=False)
    parts = [(rq, rec("a", 100), dict(GOOD_EP, goal_progress=S(4), coherence=S(5)), dict(q3=S(5))), (rq, rec("b", 80, "B"), None, {})]
    e = jv.episode_judge("ep", parts, CFG)
    assert e["score"] == 0.7 * 90 + 0.2 * 80 + 0.1 * 100 and e["grade"] == "B"
    parts[0] = (rq, rec("a", 100), dict(GOOD_EP, outcome="fail"), dict(q3=S(5)))
    parts[1] = (rq, rec("b", 100), None, {})
    e = jv.episode_judge("ep", parts, CFG)
    assert e["grade"] == "C"                                    # 실패 · 복구 없음 → 상한 C
    parts[0] = (rq, rec("a", 100), dict(GOOD_EP, outcome="fail", recovery_pairs=[["a", "b"]]), dict(q3=S(5)))
    assert jv.episode_judge("ep", parts, CFG)["grade"] == "A"   # 실패해도 복구가 있으면 상한 없음


def test_windowed_episode_steps_only():
    rq = dict(dataset="d", windowed=True)
    e = jv.episode_judge("ep", [(rq, rec("a", 100), None, {}), (rq, rec("b", 80), None, {})], CFG)
    assert e["status"] == "steps_only" and e["grade"] is None and e["score"] == 90


def test_rescore_with_other_bounds(tmp_path):
    cfg = json.loads(json.dumps({k: v for k, v in CFG.items() if not k.startswith("_")}))
    cfg["grade_bounds"] = {"A": 80, "B": 60}
    p = tmp_path / "c.json"
    p.write_text(json.dumps(cfg))
    c2 = rv.load_config(p)
    sc = dict(q1=S(4), q4=S(3), q2=NA(), q5=NA())
    assert jv.unit_score("T", "T", sc, CFG, True, [])["grade"] == "B"
    assert jv.unit_score("T", "T", sc, c2, True, [])["grade"] == "A"


def test_trim_keeps_target_window():
    obs = "x" * 5000 + "[777] button 'Pay'" + "y" * 5000
    out, cut, seen = jv.trim(obs, 1000, ["777"])
    assert cut and seen and "[777] button 'Pay'" in out

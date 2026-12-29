"""Phase 2 Rule v2 회귀 (RULE_V2.md "필수 회귀 사례"). 실제 데이터 없이 합성 단위로."""
import copy
import json

import pytest
from conftest import MT, mt_rows_20

import action_parse as ap
import dataset_types as dty
import eval_units as eu
import row_rules_sim as rr
import rules_v2 as rv

CFG = rv.load_config()
CTX = dict(dataset="x/web", type="T", target_type="action", e_role=None, platform="browser", supported=True, adapter="config",
           adapter_hash="cfg:x", obs_type_declared=None, action_format=None, obs_complete=False, action_contract=None, value_scale=None)
AX = "[1] RootWebArea 'Shop'\n[12] textbox 'Search'\n[13] button 'Go'\n[14] link 'Next'\n[15] StaticText 'Price'"


def U(i=0, ep="ep1", **kw):
    u = dict(schema=eu.SCHEMA, dataset="x/web", kind="T", unit="step", split="train", source_uid=f"x/web|train|f|{i}",
             step_uid=f"x/web|train|f|{i}", episode_uid=ep, src_file="f", src_pos=i, sub=0, n_sub=1, turn_idx=None, act_idx=None,
             step_index=i, target_type="action", platform="browser", instruction="buy shoes", obs=AX, obs_kind="ax",
             output="click [13]", action_text="click [13]", raw_output="click [13]", explanation="", history=[], result=None,
             meta={}, labels={}, images=[], adapter="config", adapter_hash="cfg:x", hold=None, adapt_error=False, layout="multi",
             obs_repr="axtree", action_repr="bracket", reasoning_form="none")
    u.update(kw)
    u["input_hash"] = eu.sha(u["instruction"], u["obs"], u["output"], u["step_uid"])
    return u


def run(units, ctx=CTX, cfg=CFG):
    return rv.evaluate(ctx, units, cfg)


def by_uid(recs):
    return {r["step_uid"]: r for r in recs}


# --------------------------------------------------------------------------- MT-Mind2Web

def mt_rows_ids(ids_per_step, same_html=False):
    acts, reprs = [], []
    for k, bid in enumerate(ids_per_step):
        html = "<html><body>" + "".join(f'<span backend_node_id="{b}">x</span>' for b in ids_per_step) + \
               ("" if same_html else f"<div>page {k}</div>") + "</body></html>"
        acts.append({"action_uid": f"a{k}", "cleaned_html": html, "pos_candidates": [{"backend_node_id": str(bid)}]})
        reprs.append("[span]   -> CLICK")
    return [{"task_id": "r16", "turns": [{"confirmed_task": "find the deal", "actions": acts, "action_reprs": reprs}]}]


def mt_units(rows):
    rr.load_adapters()
    entry = dict(id=MT, path="/nonexistent", category="browser-use")
    locs = [("data/train.jsonl", i) for i in range(len(rows))]
    return eu.build(entry, "train", rows, locs)


def test_mt_steps_preserved_and_unique():
    rows = mt_rows_20()
    ctx, units = mt_units(rows)
    truth = sum(len(t["actions"]) for r in rows for t in r["turns"])
    assert len(units) == truth and len({u["step_uid"] for u in units}) == truth
    recs, eps = run(units, ctx)
    assert len(recs) == truth and len(eps) == 20     # 행 하나 = episode 하나
    assert all(r["step_uid"].startswith(r["source_uid"]) for r in recs)


def test_mt_same_span_click_different_backend_ids_not_repetition():
    """row 16 step 8: [span] -> CLICK 이 3번이지만 backend_node_id 34146 → 37858 → 41380 → 반복 아님 (예전 B4-e drop)."""
    ctx, units = mt_units(mt_rows_ids([34146, 37858, 41380]))
    assert [u["meta"]["target_id"] for u in units] == ["34146", "37858", "41380"]
    recs, eps = run(units, ctx)
    assert not any(c["rule"] == "B4" and c["status"] == "fail" for r in recs for c in r["checks"])
    assert all(r["grade"] != "drop" for r in recs)


def test_mt_same_id_same_screen_is_span_penalty_not_drop():
    """같은 id 라도 화면이 바뀌면 반복 아님. 같은 id · 같은 화면 3번이면 3번째만 감점 (drop 아님)."""
    _, units = mt_units(mt_rows_ids([5, 5, 5]))   # 화면이 step 마다 다름
    recs, _ = run(units, _[0] if False else eu.context(MT))
    assert not any(c["rule"] == "B4" and c["status"] == "fail" for r in recs for c in r["checks"])
    ctx, units = mt_units(mt_rows_ids([5, 5, 5], same_html=True))
    recs, _ = run(units, ctx)
    pen = [r for r in recs if any(c["rule"] == "B4" and c["status"] == "fail" for c in r["checks"])]
    assert len(pen) == 1 and pen[0]["grade"] in ("B", "C") and pen[0]["grade"] != "drop"


# --------------------------------------------------------------------------- 관찰 · 대상

def test_truncated_html_missing_id_is_missing_evidence():
    html = "<html><body>" + "".join(f'<div id="{k}">x</div>' for k in range(1, 20)) + "<div id=\"20\">tr..."
    recs, _ = run([U(obs=html, obs_kind="html", action_text="click [57]", output="click [57]")])
    r = recs[0]
    link = next(c for c in r["checks"] if c["check"] == "target_link")
    assert link["status"] == "missing_evidence" and r["status"] == "hold" and r["grade"] is None


def test_complete_screen_target_absent_vs_unverified():
    recs, _ = run([U(action_text="click [99]", output="click [99]", obs=AX + "\n[16] link 'More'\n[100] link 'End'")])
    assert recs[0]["grade"] == "B"     # 완전성 미확인 → 중간 (C 로 자동 강등 안 함)
    recs, _ = run([U(action_text="click [99]", output="click [99]", obs=AX + "\n[100] link 'End'")], dict(CTX, obs_complete=True))
    assert recs[0]["grade"] == "C"     # 전체 화면 확인 → 중대


def test_static_text_click_allowed_and_type_role_mismatch_minor():
    recs, _ = run([U(action_text="click [15]", output="click [15]")])
    assert recs[0]["grade"] == "A"
    recs, _ = run([U(action_text="type [13] [shoes]", output="type [13] [shoes]")])
    assert recs[0]["score"] == 95 and recs[0]["grade"] == "A"


def test_screen_only_without_control_list():
    recs, _ = run([U(obs="", images=["shots/0.png"], action_text="tap(0.4, 0.2)", output="tap(0.4, 0.2)")])
    assert recs[0]["status"] == "graded" and recs[0]["grade"] == "A"


def test_one_word_korean_goal():
    recs, _ = run([U(instruction="검색")])
    assert recs[0]["grade"] == "A"


def test_bbox_valid_and_invalid():
    ok, _ = run([U(obs="", images=["a.png"], action_text="[10, 20, 30, 40]", output="[10, 20, 30, 40]", meta=dict(screen_w=100, screen_h=100))])
    bad, _ = run([U(obs="", images=["a.png"], action_text="[30, 20, 10, 40]", output="[30, 20, 10, 40]")])
    assert ok[0]["grade"] == "A" and bad[0]["grade"] == "B"


def test_scroll_three_times_normal_when_screen_changes():
    units = [U(i, obs=AX + f"\n[{20 + i}] link 'item {i}'", action_text="scroll [down]", output="scroll [down]") for i in range(3)]
    recs, eps = run(units)
    assert all(r["grade"] == "A" for r in recs) and eps[0]["grade"] == "A"
    same = [U(i, action_text="scroll [down]", output="scroll [down]") for i in range(3)]
    recs, _ = run(same)
    assert [r["score"] for r in recs] == [100, 100, 95]   # 같은 화면 3번 = 3번째만 경미


def test_input_failure_then_recovery():
    err = "[1] RootWebArea 'Error 500'\n[13] button 'Retry'"
    units = [U(0, obs=AX, action_text="type [12] [shoes]", output="type [12] [shoes]"),
             U(1, obs=err, action_text="click [13]", output="click [13]"),
             U(2, obs=AX + "\n[30] link 'Shoe'", action_text="click [30]", output="click [30]")]
    recs, eps = run(units)
    assert all(r["grade"] == "A" for r in recs)            # 오류 화면 · 계속 조작은 감점 아님
    assert eps[0]["recovery_pairs"] and eps[0]["grade"] == "A"


def test_wrong_candidate_but_fitting_reward_is_fine():
    ctx = dict(CTX, target_type="evaluation", value_scale=[0, 1])
    u = U(target_type="evaluation", action_text="", output="0.05", meta=dict(candidate="click [14] (wrong link)", value=0.05))
    recs, _ = run([u], ctx)
    assert recs[0]["grade"] == "A"
    recs, _ = run([u], dict(ctx, value_scale=None))
    assert recs[0]["status"] == "hold"                    # 척도를 임의로 만들지 않음


def test_same_issue_counted_once():
    C = [rv.chk("B2", "target_link", "fail", "moderate", "obs_cut", required=True),
         rv.chk("B8", "length", "fail", "moderate", "obs_cut"),
         rv.chk("B9", "goal_present", "pass", required=True)]
    s = rv.score_checks(C, CFG)
    assert s["score"] == 85 and len(s["issues"]) == 1


def test_duplicate_high_quality_keeps_grade():
    a, b = U(0, ep=None), U(1, ep=None)
    b["input_hash"] = a["input_hash"]
    recs, _ = run([a, b])
    assert [r["grade"] for r in recs] == ["A", "A"]
    assert recs[1]["eligibility"]["selection"] == "duplicate" and recs[0]["eligibility"]["selection"] == "canonical"
    assert not recs[0]["eligibility"]["approved"]          # 적합성 확정 전 자동 승인 안 함


def test_format_neutral_actions():
    forms = ['{"action": "click", "element_id": "13"}', 'click("13")', 'Click on the "Go" button', "⟦13⟧ ⇒ ⓒ", "do(action=\"Click\", element=\"13\")", "CLICK #13"]
    recs, _ = run([U(i, ep=None, action_text=f, output=f) for i, f in enumerate(forms)])
    assert all(r["grade"] != "drop" for r in recs)
    odd = recs[3]
    assert odd["status"] == "hold" and any(c["status"] == "parser_error" for c in odd["checks"])   # 미지원 표기 = 보류 (감점 아님)
    assert [r["grade"] for i, r in enumerate(recs) if i != 3] == ["A", "A", "A", "A", "A"]


def test_output_missing_vs_parser_unsupported():
    recs, _ = run([U(0, ep=None, action_text="", output=""), U(1, ep=None, action_text="@@##", output="@@##")])
    assert recs[0]["checks"][-1]["status"] == "missing_evidence" or any(c["status"] == "missing_evidence" for c in recs[0]["checks"])
    assert any(c["status"] == "parser_error" for c in recs[1]["checks"])


def test_adapter_error_and_zero_checks_are_hold():
    recs, _ = run([U(hold="adapter 오류: KeyError", adapt_error=True, ep=None)])
    assert recs[0]["status"] == "hold" and recs[0]["grade"] is None
    assert rv.score_checks([rv.chk("B3", "source_labels", "not_applicable")], CFG)["status"] == "hold"


def test_labels_not_scored():
    a, b = U(0, ep=None, labels={"reward": 1.0}), U(1, ep=None, labels={"reward": 0.0})
    recs, _ = run([a, b])
    assert recs[0]["score"] == recs[1]["score"] == 100


def test_action_after_stop_is_episode_link_defect_only():
    units = [U(0, action_text="click [13]", output="click [13]"), U(1, action_text="stop [done]", output="stop [done]"),
             U(2, obs=AX + "\n[40] link 'x'", action_text="click [14]", output="click [14]")]
    recs, eps = run(units)
    assert all(r["grade"] == "A" for r in recs)            # 같은 episode 결함을 step 마다 다시 깎지 않음
    assert eps[0]["score"] == 85 and eps[0]["grade"] == "B"


def test_episode_hold_when_required_step_missing_and_drop_counts_zero():
    units = [U(0), U(1, obs="")]
    recs, eps = run(units)
    assert eps[0]["status"] == "hold"


def test_rescore_from_checks_only(tmp_path):
    units = [U(i, action_text="click [99]", output="click [99]", obs=AX + "\n[100] link 'End'") for i in range(2)]
    recs, eps = run(units)
    d = tmp_path / "run"
    d.mkdir()
    (d / "rule_steps.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    (d / "rule_episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eps))
    (d / "rule_summary.jsonl").write_text(json.dumps({"type": "run"}) + "\n")
    cfg2 = copy.deepcopy({k: v for k, v in CFG.items() if not k.startswith("_")})
    cfg2["rule"]["severity_points"]["moderate"] = 25
    (tmp_path / "c.json").write_text(json.dumps(cfg2))
    rv.main(["rescore", "--run", str(d), "--out", str(tmp_path / "out"), "--config", str(tmp_path / "c.json")])
    new = [json.loads(x) for x in (tmp_path / "out" / "rule_steps.jsonl").read_text().splitlines()]
    assert [r["score"] for r in recs] == [85, 85] and [r["score"] for r in new] == [75, 75]
    assert all(n["checks"] == o["checks"] for n, o in zip(new, recs))   # 검사는 그대로, 집계만


def test_unsupported_t_routes_to_hold():
    rt, why = dty.route("Trelis/qwen-web-agent", False)
    assert rt == "hold_adapter"


def test_e_pair_needs_both_sides():
    ctx = dict(CTX, type="E", target_type="transformation", e_role="pair")
    base = dict(schema=eu.SCHEMA, dataset="x/e", kind="E", unit="record", split="train", source_uid="x/e|train|f|0", step_uid="x/e|train|f|0",
                episode_uid=None, src_file="f", src_pos=0, target_type="transformation", e_role="pair", platform="browser",
                question="", answer="", texts={"html": "<p>a</p>"}, images=[], input_hash="h0")
    one = dict(base, source="<html><p>Price 30</p></html>", output="", fields_found={"source": "html"})
    both = dict(base, source="<html><p>Price 30</p></html>", output='{"price": 30}', fields_found={"source": "html", "output": "json"}, input_hash="h1")
    recs, _ = rv.evaluate(ctx, [one, both], CFG)
    assert recs[0]["status"] == "hold" and recs[1]["grade"] == "A"


def test_parser_formats_equivalent():
    keys = {ap.norm_key(ap.parse(t))[:2] for t in ['click("13")', '{"action": "click", "bid": "13"}', "click [13]", "do(action=\"Click\", element=\"13\")"]}
    assert keys == {("click", "13")}


def test_browser_use_action_list():
    p = ap.parse('[{"input_text": {"index": 5, "text": "shoes"}}, {"send_keys": {"keys": "Enter"}}]')
    assert p["status"] == "parsed" and p["verb"] == "type" and p["target"]["id"] == "5" and p["sequence"] == ["type", "key"]
    p = ap.parse('{"current_state": {"memo": "x"}, "action": [{"click_element": {"index": 12}}]}')
    assert (p["verb"], p["target"]["id"]) == ("click", "12")
    assert ap.parse('{"thought": "only a thought"}')["status"] == "unknown_format"


def test_score_workers_same_output(tmp_path):
    """--workers 2 는 직렬과 같은 줄을 같은 순서로 쓴다 (시간 기록만 다름)."""
    from conftest import mt_rows_20, MT
    root = tmp_path / "data"
    g = {}
    for k in range(3):
        d = root / f"m{k}" / "data"
        d.mkdir(parents=True)
        (d / "train.jsonl").write_text("\n".join(json.dumps(r) for r in mt_rows_20(k)))
        g[MT if k == 0 else f"{MT}{k}"] = dict(decision="통과", category="browser-use", path=str(root / f"m{k}"), split="train")
    s1 = tmp_path / "s1.json"
    s1.write_text(json.dumps(g))
    outs = []
    for w in ("1", "2"):
        o = tmp_path / f"o{w}"
        rv.main(["score", "--stage1", str(s1), "--out", str(o), "--workers", w])
        outs.append(o)
    for n in ("rule_steps.jsonl", "units.jsonl", "rule_episodes.jsonl"):
        assert (outs[0] / n).read_text() == (outs[1] / n).read_text() != ""
    strip = lambda p: [{k: v for k, v in json.loads(x).items() if k not in ("seconds", "at")} for x in (p / "rule_summary.jsonl").read_text().splitlines()]
    assert strip(outs[0]) == strip(outs[1])


def test_obs_ids_big_html_fast():
    """12/29: backend_node_id 마다 앞부분을 다시 훑던 O(n²) 정규식 → 큰 HTML (MT-Mind2Web) 하나에 수 시간이었다."""
    import time
    html = "<html>" + "".join(f'<div backend_node_id="{k}"><button backend_node_id="{k + 10**6}">b</button></div>' for k in range(20000)) + "</html>"
    t = time.time()
    ids = rv.obs_ids(html)
    assert time.time() - t < 5 and ids["5"] == "div" and ids[str(10**6 + 5)] == "button"


def test_rule_check_report(tmp_path):
    from conftest import mt_rows_20, MT
    import rule_check
    d = tmp_path / "m" / "data"
    d.mkdir(parents=True)
    (d / "train.jsonl").write_text("\n".join(json.dumps(r) for r in mt_rows_20(0)))
    g = {MT: dict(decision="통과", category="browser-use", path=str(tmp_path / "m"), split="train"),
         "nobody/missing": dict(decision="통과", category="browser-use", path=str(tmp_path / "none"), split="train")}
    s1 = tmp_path / "s1.json"
    s1.write_text(json.dumps(g))
    rv.main(["score", "--stage1", str(s1), "--out", str(tmp_path / "o")])
    rule_check.main(["--rule", str(tmp_path / "o"), "--out", str(tmp_path / "c.md")])
    t = (tmp_path / "c.md").read_text()
    assert "끝까지 돎: 예" in t and f"`{MT}`" in t and "nobody/missing" in t and "## 5." in t


def test_score_refuses_existing_out(tmp_path):
    import pytest
    o = tmp_path / "o"
    o.mkdir()
    (o / "rule_summary.jsonl").write_text('{"type": "run"}\n')
    (tmp_path / "s1.json").write_text("{}")
    with pytest.raises(SystemExit):
        rv.main(["score", "--stage1", str(tmp_path / "s1.json"), "--out", str(o)])
    rv.main(["score", "--stage1", str(tmp_path / "s1.json"), "--out", str(o), "--overwrite"])


def test_browsergym_alnum_bids_are_ids():
    """12/29 rule-check-1229c: Workarena · webagent-r1-distill 의 bid (a180) 를 AX id 로 못 읽어 Grounding 실패 182 · 178."""
    ids = rv.obs_ids("RootWebArea 'Loaner'\n\t[a180] combobox 'How long'\n\t[31] generic ''")
    assert ids["a180"] == "combobox" and ids["31"] == "generic"

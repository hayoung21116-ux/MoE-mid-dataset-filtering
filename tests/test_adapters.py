"""Task 3 · 6 · 8 (12/28): target 역할 · tool call 보존 · 공통 reader · 후보 adapter."""
import json

import row_rules_sim as rr
import stage2_adapters as sa
import step_readers as sr


def test_no_last_line_action_without_action_spec():
    cfg = {"messages": "messages", "obs_kind": "ax", "instruction": {"msg": "first_user"}, "obs": {"msg": "last_user"}}
    row = {"messages": [{"role": "user", "content": "goal"}, {"role": "assistant", "content": "thinking...\nvalue: 0.83"}]}
    st = sa.adapt_row("x/value", cfg, 0, row)
    assert st["target"] == "" and "0.83" in st["raw_output"]     # 가치 점수 줄을 action 으로 읽지 않음


def test_non_action_target_drops_action_rules():
    cfg = {"instruction": "a", "obs": "b", "action": "c"}
    assert "B1" in sa.rules_of(cfg) and "B1" not in sa.rules_of(cfg, "evaluation")
    assert not set(sa.ACTION_RULES) & set(sa.rules_of(cfg, "next_state"))
    assert not set(sa.ACTION_RULES) & set(sa.rules_of({"instruction": "a", "obs": "b"}))   # action 설정 없음


def test_tool_calls_preserved():
    row = {"messages": [{"role": "user", "content": "go"},
                        {"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "click", "arguments": "{\"ref\": 12}"}}]}]}
    msgs = sa.messages_of(row, "messages")
    assert "click" in msgs[-1][1] and "ref" in msgs[-1][1]


def test_gobrowse_reader_shared():
    row = {"step_data": json.dumps({"prompt": [{"role": "user", "content": "# Goal\nbuy x\n# Current page Accessibility Tree\n[1] button 'Buy'\n# History of past actions\n"}],
                                    "completion": [{"content": "I click.\n```click('1')```"}]})}
    rr.load_adapters()
    st = rr.adapt("apurvaga/go-browse-wa", [row])[0]
    assert st["instruction"] == "buy x" and "button" in st["obs"] and st["target"] == "click('1')"
    import stage3_traj
    assert stage3_traj.JUDGE_READERS == {}          # 판정 전용 reader 없음 → Stage 3 도 rr.adapt


def test_candidate_reader_only_with_flag():
    row = {"id": "1", "content": [{"class_": "text_observation", "content": "find shoes", "source": "user"},
                                  {"class_": "web_observation", "axtree": "[1] button 'Search'"},
                                  {"class_": "api_action", "function": "click", "kwargs": {"bid": "1"}, "description": "click search"},
                                  {"class_": "web_observation", "axtree": "[2] link 'Shoe'"},
                                  {"class_": "message_action", "content": "done"}]}
    ds = "neulab/agent-data-collection"
    rr.load_adapters()
    assert not rr.supported(ds)
    rr.load_adapters(candidates=True)
    steps = rr.build_steps(ds, [row])
    assert [s["target"] for s in steps] == ['click({"bid": "1"})', "done"]
    assert steps[1]["obs"] == "[2] link 'Shoe'" and steps[1]["history"] == ['click({"bid": "1"})']
    rr.load_adapters()
    assert sr.CANDIDATES


def test_agentnet_flat_reader_and_nested_hold():
    rr.load_adapters()
    flat = {"instruction": "open chrome", "action_pyautogui": "pyautogui.click(x=1, y=2)", "action_nl": "click", "before_a11y_txt": "tag\tname\nbutton\tOK"}
    nested = {"user_task_description": "x", "steps": "[{'step_num': 1}]"}
    s1 = rr.build_steps("gui-wm/agentnet-success-v1", [flat, nested])
    assert s1[0]["target"].startswith("pyautogui.click") and not s1[0].get("hold")
    assert s1[1].get("hold")                        # 근거를 못 읽은 행은 A 가 아니라 평가 보류

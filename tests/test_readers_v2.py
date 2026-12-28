"""Phase 1 잔여 (12/28): 공통 reader · AitZ ZIP train 만 · T adapter 없음 → 보류 경로."""
import json
import zipfile

import action_parse as ap
import data_loader as dl
import dataset_types as dty
import step_readers as sr


def test_chat_steps_tool_calls_and_obs():
    row = {"messages": [
        {"role": "system", "content": "you are an agent"},
        {"role": "user", "content": "Find shoes. Page: [12] textbox 'Search'"},
        {"role": "assistant", "content": "I will search", "tool_calls": [{"function": {"name": "browser_type", "arguments": json.dumps({"ref": "e12", "text": "shoes"})}}]},
        {"role": "tool", "content": "[30] link 'Shoe A'"},
        {"role": "assistant", "content": "click [30]"}]}
    st = sr.chat_steps(row, {})
    assert len(st) == 2 and st[1]["obs"] == "[30] link 'Shoe A'" and st[0]["explanation"] == "I will search"
    p = ap.parse(st[0]["target"])
    assert p["status"] == "parsed" and p["verb"] == "type"
    assert st[1]["history"] and ap.parse(st[1]["target"])["verb"] == "click"


def test_aitw_step_yx_to_xy_tap_and_swipe():
    tap = sr.aitw_step({"result_action_type": 4, "result_touch_yx": "[0.8, 0.3]", "result_lift_yx": "[0.8, 0.3]", "instruction": "open settings",
                        "ui_types": "[\"TEXT\"]", "ui_text": "[\"Settings\"]", "ui_positions": "[[0.1,0.2,0.1,0.2]]", "episode_id": "e1", "step_id": 0}, {})
    t = json.loads(tap["target"])
    assert t == {"action": "click", "coordinate": [0.3, 0.8]} and tap["meta"]["coord_system"] == "normalized"
    sw = json.loads(sr.aitw_step({"result_action_type": 4, "result_touch_yx": "[0.8, 0.5]", "result_lift_yx": "[0.2, 0.5]"}, {})["target"])
    assert sw["action"] == "swipe" and sw["coordinate"] == [0.5, 0.8, 0.5, 0.2]
    ty = json.loads(sr.aitw_step({"result_action_type": 3, "result_action_text": "hello"}, {})["target"])
    assert ty == {"action": "type", "text": "hello"}


def test_aitz_zip_train_only(tmp_path):
    z = tmp_path / "android_in_the_zoo.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("android_in_the_zoo/train/general/ep1/ep1.json", json.dumps([{"result_action_type": 5, "episode_id": "ep1"}] * 2))
        f.writestr("android_in_the_zoo/test/general/ep9/ep9.json", json.dumps([{"result_action_type": 5, "episode_id": "ep9"}]))
    got = list(dl.iter_rows_loc([z], None, tmp_path, "archive:.json@**/train/**"))
    assert len(got) == 2 and all("train" in rel for rel, _, _ in got)


def test_t_without_adapter_is_hold_not_n_rules():
    rt, why = dty.route("Trelis/qwen-web-agent", False)
    assert rt == "hold_adapter" and "N 규칙" in why

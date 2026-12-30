"""12/29 사내 peek-1229 에서 본 행 구조로 만든 합성 행: adapter · parser · E 필드 회귀."""
import json

import action_parse as ap
import eval_units as eu
import row_rules_sim as rr


def steps(ds, row):
    rr.load_adapters(candidates=True)
    return rr.build_steps(ds, [row])


def parsed(st, declared=None):
    return ap.parse(st.get("target") or st.get("raw_output") or "", declared)


def test_oumi_tagged_action():
    row = {"task": "Rent a truck", "axtree": "  Role: button - Name: Reservations\n  Role: link - Name: Budget Truck",
           "next_action": "<action> TYPE</action>\n<selector>textbox=US City,State or Zip Code </selector>\n<value> 08817</value>",
           "action_history": [], "annotation_id": "a1"}
    st = steps("shanghong/oumi-web-agent", row)[0]
    p = parsed(st)
    assert (p["status"], p["verb"], p["args"]["text"], p["target"]["role"]) == ("parsed", "type", "08817", "textbox")


def test_workarena_action_tag_and_multi():
    row = {"goal": "find value", "user_prompt": "# Instructions ... <action>\nclick('a324')\n</action>\n",
           "output": "\n<think>\nI need x\n</think>\n\n<action>\nfill('a12', 'x')\nselect_option('a230', 'Network')\n</action>\n",
           "reward": 0.9, "step_idx": 0, "trace_idx": 3}
    p = parsed(steps("Dheeraj46329/Workarena_SFT_version_1", row)[0])
    assert (p["verb"], p["target"]["id"], p["sequence"]) == ("type", "a12", ["type", "select"])


def test_autodroid_script():
    out = '\n{\n    "plan": "Plan: open camera",\n    "script": "# open\\n$main_screen__camera_icon.tap()\\n$camera_interface__shutter_button.tap()"\n}\n'
    row = {"conversations": [{"from": "user", "value": "Your ultimate task is: Capture a photo** Current screen elements: a\n\nYour answer should follow"},
                             {"from": "assistant", "value": out}]}
    st = steps("BlitherBoom/AutoDroid-V2-Dataset", row)[0]
    p = parsed(st)
    assert (p["status"], p["verb"], p["target"]["id"]) == ("parsed", "click", "main_screen__camera_icon")
    assert eu.embedded_explanation(out).startswith("Plan")


def test_webagent_dom_tool_call_tag():
    out = '<thinking>step</thinking> <tool_call>[{"name": "click", "arguments": {"id": "1250"}}]</tool_call>'
    row = {"conversation": [{"role": "system", "content": "sys"}, {"role": "user", "content": "DOM ... rent a car"},
                            {"role": "assistant", "content": out}]}
    p = parsed(steps("isaiahbjork/webagent-dom", row)[0])
    assert (p["verb"], p["target"]["id"]) == ("click", "1250")


def test_neulab_openhands_conversations():
    row = {"id": "webshop_0", "system": "You are OpenHands", "conversations": [
        {"from": "human", "value": "toolkit ... Instruction: buy shoes"},
        {"from": "gpt", "value": "search\n<function=search>\n<parameter=keywords>\nshoes\n</parameter>\n</function>"},
        {"from": "human", "value": "Observation: results [SEP] Buy Now"},
        {"from": "gpt", "value": "done\n<function=finish>\n<parameter=message>\n\n</parameter>\n</function>"}]}
    st = steps("neulab/agent-data-collection", row)
    assert len(st) == 2 and not st[0].get("hold")
    p0 = parsed(st[0])
    assert (p0["verb"], p0["args"]["text"]) == ("type", "shoes") and parsed(st[1])["verb"] == "stop"
    assert st[1]["obs"].startswith("Observation")


def test_rico_sca_bbox_as_json():
    row = {"screenId": 100, "bbox": [0.0, 0.0328, 0.1361, 0.1094], "captions": ["click icon"], "file_name": "rico/100.jpg",
           "view_hierarchy": json.dumps({"activity_name": "x"})}
    p = parsed(steps("bevaya/RICO-SCA", row)[0])
    assert (p["format"], p["coord_system"]) == ("bbox", "normalized")


def test_instruction_and_obs_regex_fixes():
    sk = steps("Skyler215/webshop-agent-cot", {"prompt": "You are a shopping agent.\n\nInstruction:\ni need wall dividers under $330\n\nObservation: ...",
                                               "response": "<think>a</think>\nclick[back to search]"})[0]
    assert sk["instruction"] == "i need wall dividers under $330"
    eto = steps("agent-eto/eto-sft-trajectory", {"conversations": [
        {"from": "human", "value": "Instruction: [SEP] buy hair [SEP] Search"}, {"from": "gpt", "value": "Action: search[hair]"},
        {"from": "human", "value": "Instruction: [SEP] buy hair [SEP] Buy Now"}, {"from": "gpt", "value": "Thought: ok\nAction: click[buy now]"}]})[0]
    assert eto["obs"].endswith("Buy Now") and eto["instruction"] == "buy hair"
    wc = steps("CognitiveKernel/WebCoT", {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "find python spacing"},
                                                       {"role": "assistant", "content": "```python\nCallWeb(query=\"q\", target_url=\"u\")"}]})[0]
    assert wc["instruction"] == "find python spacing"
    th = steps("thuml/webarena-world-model-cot", {"question": "Q", "prompt": [{"role": "user", "content": "current tree [1] RootWebArea"}],
                                                  "answer": "New items: None", "previous_actions": ["click [1]"], "step_idx": 1, "task_id": 0})[0]
    assert th["obs"].startswith("current tree")


def test_langagi_policy_rationale():
    row = {"instruction": "You are an agent",
           "input": "OBSERVATION: \t[1065] heading 'Welcome'\n\t[1250] button 'Find'\nURL: https://u\nOBJECTIVE: rent a car\n PREVIOUS ACTION HISTORY: \n",
           "output": "[Rationale] Let's think. The page is ready. [Action] ```click [1250]```"}
    st = steps("LangAGI-Lab/webagent_policy_rationale_formatted", row)[0]
    assert st["instruction"] == "rent a car" and "[1250] button" in st["obs"] and st["target"] == "click [1250]"
    assert eu.embedded_explanation(row["output"]) == "Let's think. The page is ready."


def test_langagi_html_tao_target_id_from_json_string():
    cand = json.dumps({"tag": "input", "attributes": json.dumps({"backend_node_id": "9947"}), "backend_node_id": "9947"})
    row = {"task_id": "t", "step_idx": 1, "objective": "rent a car", "cur_observation": '<html backend_node_id="1"><input backend_node_id="9947"></html>',
           "prev_actions": ["[heading]  CAR -> CLICK"], "gold_action": "[combobox]  Enter city -> TYPE: Brooklyn", "pos_candidates": [cand],
           "operation": json.dumps({"op": "TYPE", "value": "Brooklyn"})}
    st = steps("LangAGI-Lab/Mind2Web-HTML-cleaned-lite-with-tao", row)[0]
    assert st["meta"]["target_id"] == "9947" and st["history"] == ["[heading]  CAR -> CLICK"]
    assert parsed(st, "mind2web")["verb"] == "type"


def test_web_value_score():
    row = {"messages": [{"role": "system", "content": "[Score] <a value between 0 and 1>"},
                        {"role": "user", "content": "OBJECTIVE: rent a car\nCURRENT ACTION: click [5]\nOBS"},
                        {"role": "assistant", "content": "[Rationale] partial progress.\n\n[Score] 0.14"}]}
    st = steps("jadeleiyu/web-value-sft", row)[0]
    assert st["target"] == "0.14" and st["meta"]["value"] == "0.14" and st["instruction"] == "rent a car"


def test_psai_skips_mouse_moves():
    ev = [{"time_stamp": 1, "action": "move", "x": 1, "y": 2}] * 50 + [{"time_stamp": 2, "action": "click", "x": 3, "y": 4,
                                                                         "accessibility_tree": "[1] button 'Go'"},
                                                                        {"time_stamp": 3, "action": "release", "name": "tab", "accessibility_tree": None}]
    st = steps("anaisleila/computer-use-data-psai", {"task_name": "search privacy", "events": json.dumps(ev), "screenshots": None})
    assert len(st) == 2 and st[0]["obs"] == "[1] button 'Go'" and "accessibility_tree" not in st[0]["target"]


def test_isaiahbjork_coordinate_dict():
    p = ap.parse('{"action": "click", "coordinate": {"x": 0.23, "y": 0.36}}')
    assert p["coords"] == [0.23, 0.36] and p["coord_system"] == "normalized"


def test_e_fields_config():
    ctx = dict(type="E", e_role=None)
    ctx = eu.context("kgmyh/html_to_content_1240_sft_trainset")
    f = eu.e_fields({"prompt": [{"role": "system", "content": "extract"}, {"role": "user", "content": "<body>x</body>"}],
                     "completion": [{"role": "assistant", "content": "x"}]}, ctx, eu.cfg_of("kgmyh/html_to_content_1240_sft_trainset"))
    assert (f["source"], f["output"], ctx["e_role"]) == ("<body>x</body>", "x", "pair")
    ds = "Mozilla/smart-form-fill-e2e"
    fields = json.dumps([{"id": "f1", "label": "Enter a SSN", "placeholder": "SSN", "expected_field_type": "ssn", "expected_kind": "empty"}])
    tabs = json.dumps([{"title": "T", "content": "page", "is_relevant": False}])
    f = eu.e_fields({"title": "SSN checker", "fields": fields, "tabs": tabs, "memory_pool": "[]"}, eu.context(ds), eu.cfg_of(ds))
    assert "Enter a SSN" in f["source"] and '"expected_field_type": "ssn"' in f["output"] and '"is_relevant": false' in f["output"]
    ds = "macpaw-research/Screen2AX-Tree"
    f = eu.e_fields({"accessibility": "{\"role\": \"AXWindow\"}", "image": b"x"}, eu.context(ds), eu.cfg_of(ds))
    assert f["source"] == "" and "AXWindow" in f["output"]
    # 열 이름 추정: expected 를 output 으로
    ds = "Mozilla/smart-form-fill-forms_en-GB"
    f = eu.e_fields({"html": "<form></form>", "fields": "[]", "expected": "{\"f1\": \"email\"}"}, dict(eu.context(ds), e_role="annotation"), {})
    assert f["output"] == "{\"f1\": \"email\"}"


# ---- 12/29 peek-1229b
def test_web_value_score_colon_variant():
    row = {"messages": [{"role": "system", "content": "s"},
                        {"role": "user", "content": "OBJECTIVE: rent a car\nPREVIOUS ACTION: click [1250] where [1250] is 'Car'\nOBS"},
                        {"role": "assistant", "content": "[Rationale] next state ok. ⏎\n\nScore: 0.29"}]}
    st = steps("jadeleiyu/web-value-sft", row)[0]
    assert st["target"] == "0.29" and st["meta"]["value"] == "0.29" and st["meta"]["rationale"] == "next state ok. ⏎"
    assert st["meta"]["candidate"].startswith("click [1250]")


def test_wm_webarena_current_action():
    row = {"messages": [{"role": "system", "content": "predict next state"},
                        {"role": "user", "content": "User objective: top-5 products\nCurrent web page accessibility tree:\n[1] RootWebArea\nCurrent action: scroll [down]\n"},
                        {"role": "assistant", "content": "[Rationale] scrolls.\n[1] RootWebArea"}]}
    st = steps("jadeleiyu/WM-webarena-sft", row)[0]
    assert st["instruction"] == "top-5 products" and st["history"] == ["scroll [down]"]


def test_isaiahbjork_task_only_is_not_observation():
    row = {"conversation": [{"role": "system", "content": "s"}, {"role": "user", "content": "Task: Show reviews."},
                            {"role": "assistant", "content": "<thinking>a</thinking><answer>b</answer>"}],
           "task": "Show reviews.", "action": "click", "coordinates": {"x": 0.2, "y": 0.3}}
    assert steps("isaiahbjork/web-agent-mind2web", row)[0]["obs"] == ""


def test_lenient_script_and_ipython_cell():
    import json as _j
    sc = 'x = $a__b.get_text()\nif x == "on":\n    $sw__toggle.tap()\n$ok_btn.long_tap()\nback()'
    p = ap.parse(_j.dumps({"plan": "p", "script": sc}))
    assert (p["format"], p["verb"], p["sequence"]) == ("script", "click", ["click", "click", "back"])
    p = ap.parse('go\n<function=execute_ipython_cell>\n<parameter=code>\nclick(element="B09")\n</parameter>\n</function>')
    assert (p["verb"], p["target"]["id"]) == ("click", "B09")


def test_join_other_file(tmp_path, monkeypatch):
    import data_loader as dl
    d = tmp_path / "webchain"
    d.mkdir()
    (d / "actions.jsonl").write_text('{"trace_uid": "u1", "action_type": "click", "normalized_x": 1, "normalized_y": 2, "title": "t"}\n')
    (d / "traces.jsonl").write_text('{"uid": "u1", "user_query": "- Find a flight"}\n')
    (d / "windows.jsonl").write_text('{"window_uid": "w"}\n')
    dl._adapter_cfg("")   # 캐시 채움
    real = dict(dl._adapter_cfg("webagentlab/webchain"))
    assert real["files"] == ["actions.parquet"] and real["join"]["file"] == "traces.parquet"
    monkeypatch.setitem(dl._ACFG, "t/join", dict(files=["actions.jsonl"], join=dict(real["join"], file="traces.jsonl")))
    sp, split, spec = dl.data_files(dict(id="t/join", path=str(d)))
    assert [f.name for f in sp[split]] == ["actions.jsonl"]
    rows = [r for _, _, r in dl.iter_rows_loc(sp[split], 5, d, spec["row_filter"])]
    assert rows[0]["join"]["user_query"] == "- Find a flight"
    assert steps("webagentlab/webchain", rows[0])[0]["instruction"] == "Find a flight"


def test_e_config_files_fallback(tmp_path):
    import data_loader as dl
    d = tmp_path / "a11y"
    d.mkdir()
    (d / "pages.jsonl").write_text('{"page_id": "p", "en": "Save", "html": "<b>", "lines": ["- button"], "outcome": ["target"], "target_name": "Save"}\n')
    (d / "agent_choices.csv").write_text("model,reply\nq,4\n")
    sp, split, spec = dl.data_files(dict(id="MHkhan50/a11ybridge-web-agents", path=str(d)))
    assert [f.name for f in sp[split]] == ["pages.jsonl"]


# ---- 12/29 peek-1229c
AUTODROID_OUT = '\n{\n    "plan": "Plan:  \n1. Open the Camera app.  \n2. Check mode.",\n    "script": "# Step 1\\n$main_screen__launchers_grid.match(\'Camera\').tap()\\ncamera_mode = $camera_interface__camera_mode_tab.match(\'Photo\').get_attributes()\\nif camera_mode[\'selected\'] == \'false\':\\n    $camera_interface__camera_mode_tab.match(\'Photo\').tap()\\n\\n# Step 3\\n$camera_interface__shutter_button.tap()\\nback()  # Assume this returns."\n}\n'


def test_autodroid_raw_newlines_and_chained_match():
    p = ap.parse(AUTODROID_OUT)
    assert (p["status"], p["format"], p["verb"]) == ("parsed", "script", "click")
    assert p["target"]["id"] == "main_screen__launchers_grid.match('Camera')" and p["sequence"] == ["click", "click", "click", "back"]


def test_bare_verbs_and_finish_tag():
    assert [ap.parse(x)["verb"] for x in ("goback", "restart", "<finish> </finish>")] == ["back", "restart", "stop"]
    assert ap.parse("hello")["status"] == "unknown_format"


def test_neulab_full_std_task_and_ack():
    row = {"id": "webshop_0", "content": [
        {"class_": "text_observation", "content": "You are web shopping.\nI will give you instructions.", "source": "user"},
        {"class_": "message_action", "content": "Ok."},
        {"class_": "text_observation", "content": "WebShop [SEP] Instruction: [SEP] i need oolong tea [SEP] Search", "source": "user"},
        {"class_": "api_action", "function": "search", "kwargs": {"keywords": "oolong tea"}},
        {"class_": "text_observation", "content": "Your solution has been verified as correct.", "source": "user"},
        {"class_": "message_action", "content": "<finish> </finish>", "description": "done"}]}
    st = steps("neulab/agent-data-collection", row)
    assert len(st) == 2 and st[0]["instruction"] == "i need oolong tea"
    assert [parsed(x)["verb"] for x in st] == ["type", "stop"]


def test_glob_without_folder_matches_basename():
    import dataset_types as dty
    assert dty.match("data/actions.parquet", "actions.parquet") and not dty.match("data/traces.parquet", "actions.parquet")
    assert dty.match("x/full_sft_openhands.jsonl", "*full_sft_*")


def test_sibling_metadata_join(tmp_path):
    import data_loader as dl
    d = tmp_path / "A11y" / "Default" / "1"
    d.mkdir(parents=True)
    (d / "1_explorer.exe.json").write_text('[{"timestamp": 1.0, "event": {"type": "key_press", "key": "Enter"}, "window": {"application": "explorer.exe"}, "cursor_position": [1, 2]}]')
    (d / "1_explorer.exe_17_a11y_tree.json").write_text('{"tree": 1}')
    (d / "metadata_1.json").write_text('{"task": {"instruction": "Search on Chrome", "success": true}, "session": {}}')
    sp, split, spec = dl.data_files(dict(id="berkeley-hci/Reduced-A11y-CUA", path=str(tmp_path / "A11y")))
    assert [f.name for f in sp[split]] == ["1_explorer.exe.json"]
    rows = [r for _, _, r in dl.iter_rows_loc(sp[split], 5, tmp_path / "A11y", spec["row_filter"])]
    st = steps("berkeley-hci/Reduced-A11y-CUA", rows[0])[0]
    assert st["instruction"] == "Search on Chrome" and st["meta"]["success"] is True


def test_websrc_csv_in_zip_with_page_html(tmp_path):
    import zipfile
    import data_loader as dl
    d = tmp_path / "X-LANCE__WebSRC_v1.0"   # 폴더 이름으로 압축 데이터셋을 알아본다 (ARCHIVE_ROWS)
    d.mkdir()
    with zipfile.ZipFile(d / "WebSRC_v1.0_train+dev.zip", "w") as z:
        z.writestr("release/sports/04/dataset.csv", 'question,id,element_id,answer_start,answer\n'
                   "What's the name of this player?,sp040000100000,3,0,Devin Britton\nWhen born?,sp040000200001,18,11,\"March 17, 1991\"\n")
        z.writestr("release/sports/04/processed_data/0400001.html", '<html tid="0"><h1 tid="3">Devin Britton</h1></html>')
        z.writestr("release/sports/04/processed_data/0400001.txt", "Devin Britton - Tennis\nhttp://x")
        z.writestr("release/sports/04/processed_data/0400001.json", "{}")
    sp, split, spec = dl.data_files(dict(id="X-LANCE/WebSRC_v1.0", path=str(d)))
    rows = [r for _, _, r in dl.iter_rows_loc(sp[split], 10, d, spec["row_filter"])]
    assert len(rows) == 2 and rows[0]["join"]["html"].startswith("<html") and "join" not in rows[1]   # 0400002 페이지는 없음
    ds = "X-LANCE/WebSRC_v1.0"
    f = eu.e_fields(rows[0], eu.context(ds), eu.cfg_of(ds))
    assert (f["question"], f["answer"]) == ("What's the name of this player?", "Devin Britton") and 'tid="3"' in f["source"]


def test_psai_path_only_tree_is_not_observation():
    ev = [{"time_stamp": 1, "action": "app_opened", "app_name": "armsvc.exe"},
          {"time_stamp": 2, "action": "scroll", "x": 1, "y": 2, "dy": -1, "accessibility_tree": "C:\\Users\\Admin\\a11y_snaps\\a11y_click_1.json"}]
    st = steps("anaisleila/computer-use-data-psai", {"task_name": "t", "events": json.dumps(ev), "screenshots": None})
    assert len(st) == 1 and st[0]["obs"] == "" and st[0]["meta"]["obs_ref"].endswith("a11y_click_1.json")


def test_mind2web_reward_ignores_score():
    """12/29 하영님: reward/value 점수 (1/n 꼴) 는 무시하고 후보 행동을 판정, rationale 은 설명으로."""
    for ds, col in (("LangAGI-Lab/Mind2Web-cleaned-lite-reward-model", "reward_score"), ("LangAGI-Lab/Mind2Web-cleaned-lite-value-model", "value_score")):
        st = steps(ds, {"confirmed_task": "find x", "cleaned_accessibility_tree": "[1] link 'East Village'", "target_action_reprs": "[link]  East Village -> CLICK",
                        col: "0.03333333333333333", "rationale": "Clicking narrows results.", "action_uid": "u1"})
        assert st[0]["target"] == "[link]  East Village -> CLICK" and st[0]["explanation"] == "Clicking narrows results."
        assert "0.0333" not in json.dumps({k: st[0][k] for k in ("target", "raw_output", "meta")})


def test_reduced_a11y_skips_mouse_move():
    """12/30 하영님: 원본에 화면 트리가 없어 mouse_move 는 판정 근거 없음 → 단위로 만들지 않음."""
    rr.load_adapters(candidates=True)
    base = {"window": {"application": "explorer.exe"}, "element_under_keyboard_focus": {"name": "x"},
            "element_under_cursor": {"name": "Items View"}, "cursor_position": [1, 2], "timestamp": 1.0}
    rows = [{**base, "event": {"type": "mouse_move", "delta": [1, 2]}}, {**base, "event": {"type": "click", "button": "left"}}]
    got = rr.adapt("berkeley-hci/Reduced-A11y-CUA", rows)
    assert len(got) == 1 and "click" in (got[0].get("raw_output") or got[0].get("target") or "")


def test_gui360_controls_carry_rect():
    import gui_rules as g
    s = g.compact_screen({"control_infos": {"uia_controls_info": [
        {"label": 18, "control_type": "Button", "control_text": "File Tab", "control_rect": [20, 60, 58, 82]},
        {"label": 2, "control_type": "Pane", "control_text": "x"}]}})
    assert "[18] Button 'File Tab' @[20,60,58,82]" in s and "[2] Pane 'x'" in s
    assert rr.ax_nodes(s)["18"][0] == "Button"


def test_htmlrag_question_separate():
    cfg = json.load(open(eu.E_CONFIG_PATH, encoding="utf-8"))["zstanjj/HtmlRAG-train"]
    row = {"messages": [{"role": "user", "content": "**HTML**: ```<div>Alabama 45-40</div>```\n**Question**: **Who won?**\n Your task is ..."},
                        {"role": "assistant", "content": "<div>Alabama 45-40</div>"}]}
    f = eu.e_fields(row, {"e_role": "qa"}, cfg)
    assert f["source"] == "<div>Alabama 45-40</div>" and f["question"].startswith("**Question**: **Who won?**") and f["answer"]


def test_rico_sca_view_hierarchy_compact():
    """12/30 하영님: 요소마다 반복 키가 많아 Judge 한도 안에 화면 위쪽만 → 요소당 한 줄 (요소는 그대로)."""
    vh = {"activity_name": "app/.Main", "activity": {"root": {
        "class": "android.widget.FrameLayout", "bounds": [0, 0, 1440, 2392], "ancestors": ["a", "b"], "pressed": "not_pressed",
        "content-desc": [None], "visibility": "visible", "children": [
            {"class": "android.widget.ImageButton", "resource-id": "com.x:id/btnHeaderPrev", "bounds": [914, 84, 1086, 256],
             "clickable": True, "content-desc": [None], "visibility": "visible", "visible-to-user": True},
            {"class": "android.widget.TextView", "text": "Mood", "bounds": [10, 300, 200, 360], "visibility": "invisible"}]}}}
    row = {"captions": "open item next to the mood", "view_hierarchy": json.dumps(vh), "bbox": [0.1, 0.2, 0.3, 0.4]}
    st = steps("bevaya/RICO-SCA", row)[0]
    assert "ancestors" not in st["obs"] and "pressed" not in st["obs"]
    assert "  ImageButton id=btnHeaderPrev bounds=[914,84,1086,256] clickable" in st["obs"]
    assert "TextView 'Mood' bounds=[10,300,200,360] hidden" in st["obs"]


def test_mozilla_field_detection_fields_before_html():
    cfg = json.load(open(eu.E_CONFIG_PATH, encoding="utf-8"))["Mozilla/smart-form-fill-field-detection"]
    row = {"title": "Checkout", "url": "u", "html": "<head>" + "x" * 50000 + "</head>", "fields": '[{"id": "f1"}]', "expected": '{"f1": "email"}'}
    f = eu.e_fields(row, {"e_role": "annotation"}, cfg)
    assert f["source"].index("f1") < f["source"].index("<head>")

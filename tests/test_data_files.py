"""Task 2 (12/28): adapter 전에 올바른 원본 파일을 읽는지 — dataset_types.csv 의 input_files · input_exclude · row_filter."""
import json
import zipfile

import pytest
from conftest import write_jsonl

import data_loader as dl
import dataset_types as dty


@pytest.fixture
def types(tmp_path):
    p = tmp_path / "types.csv"
    p.write_text(
        "dataset,type,status,role,target_type,input_files,input_exclude,row_filter,units,basis,check,next_step\n"
        "a/webgym,S,proposed,과제,none,**/subsets/r4_train/tasks.jsonl,,,,,,\n"
        "a/browser-tasks,S,proposed,과제,none,**/dataset.jsonl,**/candidates.jsonl,,,,,\n"
        "a/websrc,E,proposed,웹 구조,transformation,,*test*,,,,,\n"
        "a/utg,T,proposed,행동,action,**/execution_trace.jsonl,,has:format_version,,,,\n"
        "a/aitz,T,proposed,행동,action,**/*train*.zip,,archive:.json,,,,\n"
        "a/mixed,T,proposed,행동,action,,,,file:*webshop*=T; field:kind~^web=E; *=pending,,,\n", encoding="utf-8")
    dty.load(p)
    yield
    dty.load()   # 기본 설정으로 되돌림


def test_webgym_tasks_not_product_csv(tmp_path, types):
    root = tmp_path / "webgym"
    (root / "products").mkdir(parents=True)
    (root / "products" / "wc-products.csv").write_text("ID,Name\n1,shoe\n")
    write_jsonl(root / "subsets" / "r4_train" / "tasks.jsonl", [{"instruction": "buy a shoe", "start_url": "http://x"}])
    write_jsonl(root / "subsets" / "r4_test" / "tasks.jsonl", [{"instruction": "TEST"}])
    sp, split, spec = dl.data_files(dict(id="a/webgym", path=str(root)))
    assert spec["source"] == "dataset_types.csv"
    rows = [r for _, _, r in dl.iter_rows_loc(sp[split], None, root)]
    assert rows == [{"instruction": "buy a shoe", "start_url": "http://x"}]


def test_browser_tasks_dataset_not_candidates(tmp_path, types):
    root = tmp_path / "bt"
    write_jsonl(root / "dataset.jsonl", [{"task_id": 1}])
    write_jsonl(root / "candidates.jsonl", [{"task_id": "cand"}])
    sp, split, _ = dl.data_files(dict(id="a/browser-tasks", path=str(root)))
    assert [f.name for f in sp[split]] == ["dataset.jsonl"]


def test_test_split_never_mixed(tmp_path, types):
    root = tmp_path / "websrc"
    write_jsonl(root / "train.jsonl", [{"x": 1}])
    write_jsonl(root / "dev.jsonl", [{"x": 2}])
    write_jsonl(root / "test.jsonl", [{"x": 3}])
    sp, split, _ = dl.data_files(dict(id="a/websrc", path=str(root)))
    assert "test" not in sp and split == "train"
    assert [f.name for f in sp["train"]] == ["train.jsonl"]   # dev 는 validation split 으로 따로


def test_row_filter_skips_header_and_keeps_positions(tmp_path, types):
    root = tmp_path / "utg"
    write_jsonl(root / "site1" / "execution_trace.jsonl", [
        {"_type": "header", "site": "s", "format_version": 2},
        {"from_state_id": "a", "action_type": "click", "to_state_id": "b"},
        {"from_state_id": "b", "action_type": "type", "to_state_id": "c"}])
    sp, split, spec = dl.data_files(dict(id="a/utg", path=str(root)))
    got = list(dl.iter_rows_loc(sp[split], None, root, spec["row_filter"]))
    assert [(rel, pos, r["action_type"]) for rel, pos, r in got] == [("site1/execution_trace.jsonl", 1, "click"), ("site1/execution_trace.jsonl", 2, "type")]
    # Stage 3 가 같은 행을 다시 읽음 (row_idx 1 → 원본 2번째 줄)
    assert dl.rows_at(dict(id="a/utg", path=str(root)), split, {1})[1][1] == 2


def test_archive_json_rows(tmp_path, types):
    root = tmp_path / "aitz"
    root.mkdir()
    with zipfile.ZipFile(root / "train_install.zip", "w") as z:
        z.writestr("ep1/ep1.json", json.dumps([{"episode_id": "ep1", "step_id": 0, "image_path": "ep1/0.png"},
                                               {"episode_id": "ep1", "step_id": 1, "image_path": "ep1/1.png"}]))
        z.writestr("ep1/0.png", b"x")
    with zipfile.ZipFile(root / "test_install.zip", "w") as z:
        z.writestr("t.json", json.dumps([{"episode_id": "TEST"}]))
    sp, split, spec = dl.data_files(dict(id="a/aitz", path=str(root)))
    got = list(dl.iter_rows_loc(sp[split], None, root, spec["row_filter"]))
    assert [(rel, pos, r["step_id"]) for rel, pos, r in got] == [("train_install.zip!ep1/ep1.json", "#0", 0), ("train_install.zip!ep1/ep1.json", "#1", 1)]


def test_units_mixed(types):
    assert dty.unit_type("a/mixed", {}, "data/webshop_0.jsonl") == "T"
    assert dty.unit_type("a/mixed", {"kind": "web page"}, "data/other.jsonl") == "E"
    assert dty.unit_type("a/mixed", {"kind": "x"}, "data/other.jsonl") == "pending"


def test_default_csv_is_consistent():
    import csv
    from conftest import ROOT
    rows = dty.load()
    assert len(rows) >= 113
    tesx = {r["dataset"] for r in csv.DictReader(open(ROOT / "docs" / "dataset-review-1228" / "TESX.csv", encoding="utf-8"))}
    assert tesx <= set(rows)                       # TESX 의 113개가 모두 있음
    for ds, e in rows.items():
        assert e["type"] in dty.TYPES
        if e["type"] == "T":
            assert e["target_type"] in ("action", "evaluation", "next_state"), ds
    assert dty.type_of("new/unknown") == dty.UNCLASSIFIED

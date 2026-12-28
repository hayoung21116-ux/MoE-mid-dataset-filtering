"""Task 4 (12/28): 행 하나가 여러 step 으로 펼쳐질 때 규칙 결과가 원본 행에 맞게 붙는지.

예전 score_dataset 은 `steps += adapt(ds, [r]); steps[-1]["idx"] = i` 로 마지막 step 만 원본 행 번호를 받고
나머지 step 은 0, 1, … (펼친 순번) 을 그대로 가졌다 → 다른 행에 귀속 · 범위 밖 · 빈 행이면 앞 행의 step 을 덮어씀."""
import collections

import pytest
from conftest import MT, mt_row, mt_rows_20

import row_rules_sim as rr


@pytest.fixture(autouse=True)
def adapters():
    rr.load_adapters()
    assert MT in rr.ADAPTERS and rr.ADAPTERS[MT].get("expand"), "adapters.json 의 MT-Mind2Web 항목이 expand 를 써야 함"


def old_mapping(ds, rows):
    """12/27 까지의 코드를 그대로 옮긴 것 (버그 재현용)."""
    steps = []
    for i, r in enumerate(rows):
        steps += rr.adapt(ds, [r])
        steps[-1]["idx"] = i
    return [s["idx"] for s in steps]


def test_old_bug_reproduced_on_20_rows():
    rows = mt_rows_20()
    truth = [i for i, r in enumerate(rows) for t in r["turns"] for _ in t["actions"]]
    old = old_mapping(MT, rows)
    assert len(old) == len(truth)
    wrong = sum(a != b for a, b in zip(old, truth))
    out = sum(a >= len(rows) for a in old)
    assert wrong > len(rows)          # 대부분의 step 이 엉뚱한 행으로 감
    assert out > 0                    # 원본 범위 (20행) 를 벗어난 행 번호
    print(f"\n[재현] 원본 {len(rows)}행 → step {len(truth)}개, 예전 매핑: 잘못 귀속 {wrong} · 범위 밖 {out}")


def test_new_mapping_20_rows():
    rows = mt_rows_20()
    truth = [(i, ti, ai) for i, r in enumerate(rows) for ti, t in enumerate(r["turns"]) for ai in range(len(t["actions"]))]
    res, steps = rr.score_steps(MT, rows, rr.Vocab())
    assert [(s["src"], s["turn_idx"], s["act_idx"]) for s in steps] == truth
    b1 = res["B1"]
    assert len(b1) == len(truth)                      # B1 이 모든 step 에 한 번씩
    assert sorted(x[0] for x in b1) == list(range(len(truth)))   # 결과 키 = step 위치, 빠짐 · 중복 없음
    assert all(0 <= steps[x[0]]["src"] < len(rows) for x in b1)  # 범위 밖 0


def test_lengths_2_0_3():
    rows = [mt_row("a", [2]), mt_row("b", []), mt_row("c", [1, 2])]
    res, steps = rr.score_steps(MT, rows, rr.Vocab())
    assert [(s["src"], s["sub"]) for s in steps] == [(0, 0), (0, 1), (1, 0), (2, 0), (2, 1), (2, 2)]
    real = [s for s in steps if not s.get("hold")]
    assert len(real) == 5                              # 고유 step 5개
    held = [s for s in steps if s.get("hold")]
    assert len(held) == 1 and held[0]["src"] == 1      # 빈 원본은 보류 1건 (버리지 않음)
    assert [x for x in res["ADAPT"]] and res["ADAPT"][0][2] == "ADAPT-HOLD"
    # 마지막 원본만 깨뜨려도 첫 원본의 결과는 그대로
    by_src = lambda R, S: collections.defaultdict(list, {k: v for k, v in _group(R, S).items()})
    before = by_src(res, steps)[0]
    rows2 = [rows[0], rows[1], mt_row("c", [1, 2], broken_html=True)]
    res2, steps2 = rr.score_steps(MT, rows2, rr.Vocab())
    assert by_src(res2, steps2)[0] == before


def _group(res, steps):
    out = collections.defaultdict(list)
    for rule, L in res.items():
        for p, _id, case, pts, _note in L:
            out[steps[p]["src"]].append((steps[p]["sub"], rule, case, pts))
    return {k: sorted(v) for k, v in out.items()}


def test_adapter_error_is_hold_not_drop():
    rows = [mt_row("a", [1]), {"task_id": "bad", "turns": "not a list"}]
    res, steps = rr.score_steps(MT, rows, rr.Vocab())
    holds = [x for x in res.get("ADAPT", [])]
    assert holds and all(x[3] == rr.HOLD for x in holds)
    assert not any(x[3] == rr.CRIT and x[2].startswith("ADAPT") for L in res.values() for x in L)

"""tests 공용: scripts/ 를 import 경로에 넣고, MT-Mind2Web 꼴 합성 행을 만든다 (실제 데이터 없이 돌아가게)."""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

MT = "magicgh/MT-Mind2Web"


def mt_row(task_id: str, turn_lens: list[int], broken_html: bool = False) -> dict:
    """MT-Mind2Web 꼴 행: turns[ti].actions[ai] (cleaned_html) · turns[ti].action_reprs[ai] (action 문자열)."""
    turns = []
    for ti, n in enumerate(turn_lens):
        acts = [{"action_uid": f"{task_id}-{ti}-{ai}",
                 "cleaned_html": ("<html><body>" + "".join(f'<button backend_node_id="{k}">b{k}</button>' for k in range(5)) + "</body></html>")
                 if not broken_html else None} for ai in range(n)]
        turns.append({"confirmed_task": f"task {task_id} turn {ti}", "actions": acts,
                      "action_reprs": [f"[button]  b{ai} -> CLICK" for ai in range(n)]})
    return {"task_id": task_id, "website": "example", "domain": "Shopping", "subdomain": "x", "turns": turns}


def mt_rows_20(seed: int = 0) -> list[dict]:
    """원본 20행. 행마다 turn 1–4 개 × action 1–9 개 (실제 MT-Mind2Web 첫 20행처럼 행 하나가 수십 step)."""
    rng = random.Random(seed)
    return [mt_row(f"t{i}", [rng.randint(1, 9) for _ in range(rng.randint(1, 4))]) for i in range(20)]


def write_jsonl(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

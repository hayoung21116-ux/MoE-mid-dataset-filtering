"""Stage 1 · 2 를 이 저장소(클라우드 세션)에서 시험할 가짜 데이터 폴더를 만든다.

사내 폴더 구조(<root>/browser-use/<owner>__<name>/ · <root>/gui-agent/...)를 흉내 낸다.
HF datasets-server 에서 데이터셋마다 앞 N행을 받아 data/train-00000.jsonl 로, 카드를 README.md 로 둔다.
판정을 시험하려고 일부러 넣는 특수 폴더도 만든다:
  - OpenHands eval-output-webarena · HarrytheOrange : 카드만, 데이터 없음 → 보류
  - farama-minari__webagents : .h5 만 있음 → 보류 "있는 파일: .h5"
  - gui-wm__spine            : .cache/huggingface/download/x.incomplete → 받는 중이라 건너뜀
  - fake__shots (pyarrow 있을 때만) : 이미지 struct 열 parquet → text_obs fail, 메모리 확인용

    python scripts/make_test_root.py --out /tmp/<scratch>/moe_root      # 네트워크 필요
    python scripts/stage1_dataset_gates.py --data-root /tmp/<scratch>/moe_root
    # 기대값 (2026-12-11): 통과 4 · 보류 10 · 제외 3 (WebLINX NC, rmems training_policy blocked, Mobile3M 이미지뿐)
    # pyarrow 가 있으면 fake__shots 가 더해져 제외 4
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from row_rules_sim import load_rows  # noqa: E402

DATASETS = {
    "browser-use": [
        "stanfordnlp/nnetnav-live", "weizhepei/WebArena-Lite-SFT", "matbee/web_policy_sft",
        "CognitiveKernel/WebEvolver", "johannhartmann/nnetnav-exploration-browseruse", "apurvaga/go-browse-wa",
        "McGill-NLP/WebLINX", "rmems/browser-tool-use-trajectories", "Trelis/qwen-web-agent",
        "data-for-agents/insta-150k-v3",
    ],
    "gui-agent": [
        "ckg/AndroidControlParsed-20k", "gui-wm/agentnet-success-v1", "gui-wm/agentnet-partial-and-fail-v1",
        "xwk123/Mobile3M",
    ],
}


def card(ds: str) -> str:
    try:
        url = f"https://huggingface.co/datasets/{ds}/raw/main/README.md"
        return urllib.request.urlopen(url, timeout=60).read().decode("utf-8", "replace")
    except Exception as e:
        print(f"  카드 없음 {ds}: {e}")
        return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cache", type=Path, default=Path("/tmp/row_rules_cache"), help="row_rules_sim 과 같은 캐시")
    ap.add_argument("-n", type=int, default=300)
    a = ap.parse_args()
    for cat, names in DATASETS.items():
        for ds in names:
            d = a.out / cat / ds.replace("/", "__")
            (d / "data").mkdir(parents=True, exist_ok=True)
            try:
                rows = load_rows(ds, a.cache, a.n)
            except Exception as e:
                print(f"  행 못 받음 {ds}: {e}")
                continue
            with (d / "data" / "train-00000.jsonl").open("w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            (d / "README.md").write_text(card(ds), encoding="utf-8")
            print(f"{cat}/{d.name}: {len(rows)}행")
    # 특수 폴더
    h5 = a.out / "browser-use" / "farama-minari__webagents" / "data"
    h5.mkdir(parents=True, exist_ok=True)
    for i in range(2):
        (h5 / f"part{i}.h5").write_bytes(b"\x89HDF\r\n")
    for cat, ds in (("browser-use", "OpenHandsCommunity/eval-output-webarena"),
                    ("gui-agent", "HarrytheOrange/parsed_AndroidControl")):  # 데이터 파일 없음 → 보류
        d = a.out / cat / ds.replace("/", "__")
        (d / "data").mkdir(parents=True, exist_ok=True)
        (d / "README.md").write_text(card(ds), encoding="utf-8")
    inc = a.out / "gui-agent" / "gui-wm__spine" / ".cache" / "huggingface" / "download"
    inc.mkdir(parents=True, exist_ok=True)
    (inc / "x.incomplete").write_bytes(b"")
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
        n = 300
        img = pa.array([{"bytes": os.urandom(100_000), "path": None} for _ in range(n)],
                       type=pa.struct([("bytes", pa.binary()), ("path", pa.string())]))
        t = pa.table({"instruction": [f"open settings {i}" for i in range(n)], "action": ["CLICK(3)"] * n,
                      "screenshot": img})
        p = a.out / "gui-agent" / "fake__shots" / "data"
        p.mkdir(parents=True, exist_ok=True)
        pq.write_table(t, p / "train-00000-of-00001.parquet", row_group_size=n)
        print("gui-agent/fake__shots: 이미지 parquet 300행")
    except ImportError:
        print("pyarrow 없음 → fake__shots 생략")


if __name__ == "__main__":
    main()

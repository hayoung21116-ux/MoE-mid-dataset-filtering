"""데이터셋의 유효 토큰 수를 잰다 (점수는 매기지 않고, 아무것도 고쳐 쓰지 않는다).

    # 1) 폴더 안 모든 데이터셋 (Stage 1 · 2 와 상관없이)
    python scripts/count_tokens.py all  --tokenizer <tokenizer 폴더> --data-root /group-volume/lit/data/MoE_mid-training --limit 200
    # 2) Stage 2 에서 점수가 매겨진 모든 데이터셋의, drop 이 아닌 행(A · B · C)
    python scripts/count_tokens.py used --tokenizer <tokenizer 폴더> --stage2 latest --limit 200

**어떤 필드로 쟀나** 는 결과 폴더의 `token_fields.json` (기계용) · `token_fields.md` (사람용) 에 데이터셋마다 남는다.
필드를 고르는 순서: ① `--fields` 파일(사람이 고친 것, source=manual) → ② `adapters.json` 의 설정(source=adapter) →
③ 앞 20행으로 자동 추정(source=auto). 자동 추정이 틀렸으면 `token_fields.json` 의 그 항목을 고쳐 `--fields` 로 다시 준다.

  mode=messages  메시지 열(`messages` · `conversations`) 전체. system · user · assistant 별로 따로 세어 `field_tokens` 에 남긴다.
  mode=columns   열 목록. 문자열은 그대로, list · dict 는 JSON 문자열로 바꿔 센다. 이미지 · bytes 는 세지 않는다.

토큰 수 = tokenizer 로 `add_special_tokens=False` 인코딩한 길이 (BOS · EOS 는 안 넣음).
`--limit N` (기본 200) 이면 앞 N행만 읽고 `tokens_est_total` 을 평균 × 전체 행 수로 추정한다 (`is_estimate=true`). 전체는 `--limit 0`.
used 의 `--limit` 은 선택된 행 중 앞 N개 (idx 순).

`all` 은 끝나면 각 카테고리 폴더(`<data-root>/browser-use` 등)에도 `token_amounts_<시각>.jsonl` 을 쓴다 (`--no-data-dir-file` 로 끔).

결과 (out 폴더):  token_counts.jsonl (데이터셋마다 한 줄) · token_counts.md · token_fields.json · token_fields.md · token_count.log
CPU: 단일 프로세스, 스레드 1, `--nice` 10, 데이터셋별 `--dataset-timeout`, `--resume` 으로 이어 하기.
"""
from __future__ import annotations

import os
for _k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "RAYON_NUM_THREADS"):
    os.environ.setdefault(_k, "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import argparse
import collections
import zipfile
import tarfile
import gc
import itertools
import json
import logging
import re
import shutil
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_loader as dl  # noqa: E402
import row_rules_sim as rr  # noqa: E402
import stage2_adapters as sa  # noqa: E402
from stage2_row_scores import DatasetTimeout, time_limit  # noqa: E402
from text_fields import BLOCK, ROLES, _as_msgs, get, plan_auto, plan_desc, texts_of  # noqa: E402,F401

log = logging.getLogger("tokens")
DEFAULT_ROOT = Path("/group-volume/lit/data/MoE_mid-training")
PLAN_ROWS = 20          # 필드 자동 추정에 쓰는 앞 행 수


# 일부러 세지 않는 데이터셋 (이유는 token_counts.jsonl · token_counts.md 에 그대로 남는다)
SKIP_REASONS = {
    "Lemaqwq/AndroidWorldAvd": "안드로이드 에뮬레이터 디스크 이미지(.img · .qcow2 등 29개)뿐이라 텍스트가 없음",
    "leosltl/Android-in-the-Zoo-mirror": "하영님 결정(12/14)으로 안 셈: zip 안이 PNG 스크린샷 19,097개 + JSON 2,505개 — 스크린샷 중심 GUI 데이터",
}
TEXT_EXTS = (".html", ".htm", ".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml",
             ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".css")
# 압축 · hdf5 로만 들어 있어 따로 읽는 데이터셋. 압축은 디스크에 풀지 않고 안의 파일을 하나씩 메모리로 읽는다 (행 1개 = 파일 1개, 필드 = 확장자).
# hdf5 는 episode × step 마다 행 1개 (문자열 데이터셋이 필드).
ARCHIVE_DATASETS = {
    "X-LANCE/WebSRC_v1.0": dict(
        suffix=(".zip",), exts=(".html", ".csv"),
        excluded={".json": "요소 위치 · 글꼴 같은 레이아웃 메타데이터", ".txt": "페이지 제목 · URL 한두 줄", ".png": "이미지"}),
    "hyungjoochae/webagent-gym-sites": dict(
        suffix=(".tar.gz", ".tgz", ".tar"), exts=TEXT_EXTS,
        excluded={".png/.svg/.db 등": "이미지 · DB 파일", "node_modules/ · .git/": "의존성 · 버전 관리 폴더"}),
    "farama-minari/webagents": dict(suffix=(".hdf5", ".h5"), h5=True),
}
PARTIAL = "시간 초과 (부분 집계)"   # 시간 제한까지 센 만큼만 남기고 전체는 평균 × 전체 행 수로 추정
H5_SKIP = re.compile(r"viewport", re.I)


# --------------------------------------------------------------------------- 진행 표시

def fmt_t(sec: float) -> str:
    sec = int(max(sec, 0))
    return f"{sec // 3600}h{sec % 3600 // 60:02d}m" if sec >= 3600 else f"{sec // 60}m{sec % 60:02d}s"


class Progress:
    """진행률 · 남은 시간. 터미널이면 tqdm 막대, 아니면 (nohup · 로그 파일) 일정 간격으로 로그 한 줄.
    전체 진행률은 데이터셋 파일 크기(바이트) 기준 (--limit 이면 데이터셋 수 기준) — 데이터셋마다 크기 차이가 커서 개수로 세면 남은 시간이 안 맞는다."""

    def __init__(self, weights: dict[str, float], heartbeat: int, use_bar: bool):
        self.w, self.hb = weights, heartbeat
        self.total = sum(weights.values()) or 1.0
        self.done = 0.0
        self.n_done = 0
        self.t0 = self.last = time.time()
        self.cur = None
        self.bar = self.rbar = None
        if use_bar:
            from tqdm import tqdm
            self.tqdm = tqdm
            unit = dict(unit="B", unit_scale=True, unit_divisor=1000) if self.total > 1e6 else dict(unit="ds")
            self.bar = tqdm(total=self.total, desc="전체", position=0, dynamic_ncols=True, **unit)

    def start(self, ds: str):
        self.cur, self.last, self.frac_in = ds, time.time(), 0.0
        self.ds_t0 = time.time()

    def rows(self, n: int, total: int | None, tokens: int):
        if total:
            self.frac_in = min(n / total, 1.0)
            if self.bar:
                if self.rbar is None:
                    self.rbar = self.tqdm(total=total, desc=(self.cur or "")[:40], position=1, leave=False, dynamic_ncols=True, unit="행")
                self.rbar.n = n
                self.rbar.refresh()
        if not self.bar and time.time() - self.last >= self.hb:
            self.last = time.time()
            part = f"행 {n:,}/{total:,} ({100 * n / total:.0f}%)" if total else f"행 {n:,}"
            log.info("    … [%s] %s · 토큰 %s · 이 데이터셋 %s 경과 · %s", self.cur, part, f"{tokens:,}", fmt_t(time.time() - self.ds_t0), self.overall())

    def overall(self) -> str:
        w = self.w.get(self.cur, 0.0)
        frac = (self.done + w * getattr(self, "frac_in", 0.0)) / self.total
        el = time.time() - self.t0
        eta = f", 남은 약 {fmt_t(el / frac - el)}" if frac > 0.0005 and el > 5 else ", 남은 시간은 아직 계산 중"
        return f"전체 {self.n_done}/{len(self.w)}개 · {100 * frac:.1f}% (경과 {fmt_t(el)}{eta})"

    def end(self):
        w = self.w.get(self.cur, 0.0)
        self.done += w
        self.n_done += 1
        if self.rbar is not None:
            self.rbar.close()
            self.rbar = None
        if self.bar:
            self.bar.n = min(self.done, self.total)
            self.bar.refresh()
        self.frac_in = 0.0
        return self.overall()

    def close(self):
        if self.bar:
            self.bar.close()


PROG: Progress | None = None


# --------------------------------------------------------------------------- tokenizer

class Tok:
    def __init__(self, path: str, trust_remote_code: bool = False):
        p = Path(path)
        self.name = str(path)
        has_json = p.is_file() or (p / "tokenizer.json").exists()   # tokenizer.json 이 있으면 transformers 없이 tokenizers 로 (가볍고 의존성 적음)
        if trust_remote_code or not has_json:
            from transformers import AutoTokenizer
            self.t = AutoTokenizer.from_pretrained(str(p), local_files_only=True, trust_remote_code=trust_remote_code)
            self.t.model_max_length = int(1e12)   # 긴 텍스트 경고 끔 (자르지 않음)
            self.kind = "transformers"
        else:
            from tokenizers import Tokenizer
            f = p / "tokenizer.json" if p.is_dir() else p
            self.t = Tokenizer.from_file(str(f))
            self.t.no_truncation()
            self.kind = "tokenizers"

    def count(self, texts: list[str]) -> list[int]:
        if not texts:
            return []
        if self.kind == "tokenizers":
            return [len(e.ids) for e in self.t.encode_batch(texts, add_special_tokens=False)]
        return [len(x) for x in self.t(texts, add_special_tokens=False, verbose=False)["input_ids"]]


# --------------------------------------------------------------------------- 필드 계획 (무엇을 셀까)





def plan_from_adapter(cfg: dict) -> dict | None:
    if cfg.get("messages"):
        return dict(source="adapter", mode="messages", messages=cfg["messages"], excluded={})
    cols, excl = [], {}
    for f in ("instruction", "obs", "action"):
        sp = cfg.get(f)
        path = sp if isinstance(sp, str) else (sp or {}).get("path")
        if path and path not in cols:
            cols.append(path)
    if cfg.get("history"):
        excl["history"] = "obs 와 겹칠 수 있어 뺌 (중복 집계 방지)"
    if cfg.get("expand"):
        excl["_expand"] = f"{cfg['expand']['outer']} × {cfg['expand']['inner']} 마다 step 하나로 펼쳐서 셈"
    return dict(source="adapter", mode="columns", columns=cols, excluded=excl) if cols else None




def make_plan(ds: str, head: list[dict], manual: dict, exclude_roles: list[str]) -> dict:
    arch = ARCHIVE_DATASETS.get(ds, {})
    if ds in manual:
        plan = dict(manual[ds], source="manual")
    elif arch.get("exts"):
        plan = dict(source="builtin", mode="columns", columns=list(arch["exts"]), excluded=dict(arch.get("excluded", {})))
    else:
        plan = plan_from_adapter(rr.ADAPTERS[ds]) if ds in rr.ADAPTERS else None
        if plan and plan["mode"] == "columns" and head and not any(get(r, c) for r in head for c in plan["columns"]):
            plan = None    # adapter 가 가리키는 열이 실제 행에 없음 → 자동 추정으로
        plan = plan or plan_auto(head)
    plan.setdefault("excluded", {})
    if plan["mode"] == "messages" and exclude_roles:
        plan["exclude_roles"] = exclude_roles
    return plan






# --------------------------------------------------------------------------- 읽기 · 세기

class NoData(Exception):
    """읽을 수 있는 형식(parquet · arrow · jsonl · json · csv)의 파일이 없음 (README 만 있거나 zip · tar.gz · hdf5 뿐)."""


ARCH_BYTES = 8_000_000   # 압축 안 파일 하나에서 읽는 최대 바이트 (run 에서 --max-chars 로 정함)


def archive_files(path: Path, suffix: tuple) -> list[Path]:
    return sorted(p for p in path.rglob("*") if p.is_file() and ".cache" not in p.parts and p.name.lower().endswith(suffix))


def _ext(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def _pick_even(ms: list, k: int) -> list:
    return ms if k >= len(ms) else [ms[int(i * len(ms) / k)] for i in range(k)]


def _zip_members(z, exts):
    return [i for i in z.infolist() if not i.is_dir() and _ext(i.filename) in exts and "__MACOSX" not in i.filename]


def _decode(b: bytes) -> str:
    return b.decode("utf-8", errors="replace")


def iter_archive(files: list[Path], exts, limit: int | None):
    """압축 안의 텍스트 파일을 하나씩 {확장자: 텍스트} 로. zip 은 limit 이면 전체에서 고르게 뽑고, tar 는 앞에서부터."""
    zips = [f for f in files if f.name.lower().endswith(".zip")]
    if zips:
        lists = []
        for f in zips:
            with zipfile.ZipFile(f) as z:
                lists.append((f, _zip_members(z, exts)))
        total = sum(len(m) for _, m in lists) or 1
        for f, ms in lists:
            k = max(1, round(limit * len(ms) / total)) if limit else len(ms)
            with zipfile.ZipFile(f) as z:
                for i in _pick_even(ms, k):
                    with z.open(i) as fh:
                        yield {_ext(i.filename): _decode(fh.read(ARCH_BYTES))}
    n = 0
    for f in files:
        if f.name.lower().endswith(".zip"):
            continue
        with tarfile.open(f, "r|*") as tf:   # 스트리밍: 압축을 풀어 저장하지 않고 앞에서부터 읽는다
            for m in tf:
                if not m.isfile() or _ext(m.name) not in exts or "node_modules/" in m.name or "/.git/" in m.name:
                    continue
                fh = tf.extractfile(m)
                if fh is None:
                    continue
                yield {_ext(m.name): _decode(fh.read(ARCH_BYTES))}
                n += 1
                if limit and n >= limit:
                    return


def _h5_episode_cols(g):
    cols = {}

    def visit(name, o):
        if hasattr(o, "dtype") and o.ndim == 1 and o.dtype.kind in "OSU" and not H5_SKIP.search(name):
            cols[name] = o
    g.visititems(visit)
    return cols


def _h5():
    try:
        import h5py
        return h5py
    except ImportError:
        raise NoData("h5py 가 없음 (pip install h5py)")


def iter_h5(files: list[Path], limit: int | None):
    """episode 마다 문자열 데이터셋들을 모아 step 하나 = 행 하나 ({데이터셋 경로: 문자열}). 길이가 다르면 가장 짧은 것에 맞춘다."""
    h5py = _h5()
    n = 0
    for f in files:
        with h5py.File(f, "r") as h:
            for name in sorted(h.keys(), key=lambda x: int(re.sub(r"\D", "", x) or 0)):
                cols = _h5_episode_cols(h[name]) if hasattr(h[name], "keys") else {}
                if not cols:
                    continue
                m = min(len(o) for o in cols.values())
                data = {k: o[:m] for k, o in cols.items()}
                for i in range(m):
                    yield {k: (v[i].decode("utf-8", "replace") if isinstance(v[i], bytes) else str(v[i])) for k, v in data.items()}
                    n += 1
                    if limit and n >= limit:
                        return


def archive_total(files: list[Path], arch: dict) -> int | None:
    """전체 행 수 (zip: 텍스트 파일 수, hdf5: step 수). tar 는 끝까지 풀어야 알 수 있어 None."""
    try:
        if arch.get("h5"):
            h5py, tot = _h5(), 0
            for f in files:
                with h5py.File(f, "r") as h:
                    for name in h.keys():
                        cols = _h5_episode_cols(h[name]) if hasattr(h[name], "keys") else {}
                        tot += min((len(o) for o in cols.values()), default=0)
            return tot
        if all(f.name.lower().endswith(".zip") for f in files):
            tot = 0
            for f in files:
                with zipfile.ZipFile(f) as z:
                    tot += len(_zip_members(z, arch["exts"]))
            return tot
    except NoData:
        raise
    except Exception:
        return None
    return None


def open_rows(entry: dict, max_raw: int | None, ordered: bool = False):
    """(split, files, cfg, 행 generator). 행은 expand 설정이 있으면 step 으로 펼쳐서 (idx, row) 로 돌려준다."""
    path = Path(entry["path"])
    cfg = rr.ADAPTERS.get(entry["id"]) or {}
    arch = ARCHIVE_DATASETS.get(entry["id"])
    if arch:
        files = archive_files(path, arch["suffix"])
        if not files:
            raise NoData(f"{arch['suffix']} 파일이 없음")
        if ordered and not arch.get("h5"):   # used: Stage 2 가 읽은 순서(앞에서부터)와 같아야 row_idx 가 맞는다 (iter_archive 는 zip 을 고르게 뽑아 순서가 다름)
            stream = enumerate(dl.iter_rows(files, limit=max_raw))
        else:
            stream = enumerate(iter_h5(files, max_raw) if arch.get("h5") else iter_archive(files, arch["exts"], max_raw))
        return "archive", {"archive": files}, files, cfg, stream
    sp = dl.splits(path)
    if cfg.get("files"):
        sp = {"train": [path / f for f in cfg["files"]]}
    split = dl.choose_split(entry, sp)
    if not split or split not in sp:
        raise NoData("읽을 수 있는 데이터 파일 없음 (README 만 있거나 zip · tar.gz · hdf5 같은 압축 · 다른 형식)")
    files = sp[split]

    def gen():
        i = 0
        for r in dl.iter_rows(files, limit=max_raw):
            for x in (sa.expand_rows(cfg, [r]) if cfg.get("expand") else [r]):
                yield i, x
                i += 1
    return split, sp, files, cfg, gen()


def count_stream(ds: str, stream, tok: Tok, args, select: dict | None = None, take: int | None = None, total: int | None = None, stride: int = 1) -> dict:
    """stream = (idx, row) 반복. select 가 있으면 그 idx 의 행만 센다 (값 = weight). take 는 셀 행 상한."""
    head_buf = list(itertools.islice(stream, PLAN_ROWS))
    plan = make_plan(ds, [r for _, r in head_buf], args.manual, args.exclude_roles)
    st = dict(rows=0, empty=0, trunc=0, tokens=0, wtokens=0.0, per_row=[], fields=collections.Counter())
    pend: list[tuple[float, dict[str, str]]] = []

    def flush():
        flat = [(i, f, t) for i, (_, tx) in enumerate(pend) for f, t in tx.items()]
        counts = tok.count([t for _, _, t in flat])
        tot = [0] * len(pend)
        for (i, f, _), n in zip(flat, counts):
            tot[i] += n
            st["fields"][f] += n
        for (w, _), n in zip(pend, tot):
            st["rows"] += 1
            st["tokens"] += n
            st["wtokens"] += n * w
            st["per_row"].append(n)
            st["empty"] += n == 0
        pend.clear()

    extra: dict = {}   # 열 구조가 앞 행과 다른 파일(한 split 에 스키마가 다른 파일이 섞인 경우)용 추가 계획

    def plan_for(row):
        if not isinstance(row, dict):
            return plan
        if plan["mode"] == "messages":
            ok = plan["messages"].split(".")[0] in row
        else:
            ok = any(c.split(".")[0].split("[")[0] in row for c in plan["columns"])
        if ok:
            return plan
        sig = frozenset(row)
        if sig not in extra and len(extra) < 20:
            extra[sig] = dict(plan_auto([row]), source="auto(스키마 다름)", exclude_roles=plan.get("exclude_roles", []))
        return extra.get(sig, plan)

    timed_out = False
    scanned = 0
    try:
        for idx, row in itertools.chain(head_buf, stream):
            scanned += 1
            if PROG and scanned % 5000 == 0:
                PROG.rows(scanned, total, st["tokens"])
            if select is not None and idx not in select:
                continue
            if stride > 1 and idx % stride:   # 표본: stride 번째 행만 토큰을 센다 (읽기만 하고 tokenizer 는 안 부름)
                continue
            if take is not None and st["rows"] + len(pend) >= take:
                break
            tx = texts_of(row, plan_for(row))
            for f, t in tx.items():
                if len(t) > args.max_chars:
                    tx[f] = t[:args.max_chars]
                    st["trunc"] += 1
            pend.append((select[idx] if select else 1.0, tx))
            if len(pend) >= args.batch:
                flush()
                if args.max_mem_gb and scanned % 4096 < args.batch and rss_gb() > args.max_mem_gb:
                    raise MemoryError(f"RSS {rss_gb():.1f}GB > --max-mem-gb {args.max_mem_gb:g}")
    except DatasetTimeout:   # 시간 제한: 여기까지 센 것을 버리지 않고 부분 집계로 남긴다 (끝난 행이 앞쪽 일부이므로 추정으로 표시)
        timed_out = True
        pend.clear()
    if pend:
        flush()
    pr = sorted(st["per_row"])
    q = lambda p: pr[min(len(pr) - 1, int(p * len(pr)))] if pr else 0
    if extra:
        plan = dict(plan, extra_plans=[dict(keys=sorted(k)[:8], **{x: v for x, v in p.items() if x in ("mode", "messages", "columns")}) for k, p in extra.items()])
    sd = statistics.pstdev(pr) if len(pr) > 1 else 0.0
    return dict(plan=plan, timed_out=timed_out, rows_scanned=scanned, sample_stride=stride, tokens_per_row_std=round(sd, 1), rows_counted=st["rows"], empty_rows=st["empty"], truncated_texts=st["trunc"],
                tokens_counted=st["tokens"], tokens_weighted_counted=round(st["wtokens"], 1),
                tokens_per_row_mean=round(st["tokens"] / st["rows"], 1) if st["rows"] else 0,
                tokens_per_row_p50=q(0.5), tokens_per_row_p95=q(0.95), tokens_per_row_max=pr[-1] if pr else 0,
                field_tokens=dict(st["fields"].most_common()))


def total_rows(files, ds: str | None = None) -> int | None:
    if ds in ARCHIVE_DATASETS:
        return archive_total(files, ARCHIVE_DATASETS[ds])
    try:
        return dl.count_rows(files)
    except Exception:
        return None


# --------------------------------------------------------------------------- 명령

def do_all(entry: dict, tok: Tok, args) -> dict:
    limit = args.limit or None
    split, sp, files, cfg, stream = open_rows(entry, limit)
    n_raw_total = total_rows(files, entry["id"])
    prog_total = None if cfg.get("expand") or not n_raw_total else (min(limit, n_raw_total) if limit else n_raw_total)
    stride = -(-prog_total // args.sample) if (args.sample and prog_total and prog_total > args.sample) else 1   # 올림 나눗셈
    rec = count_stream(entry["id"], stream, tok, args, total=prog_total, stride=stride)
    rec.update(split=split, other_splits=[s for s in sp if s != split], rows_total=n_raw_total)
    # 추정: 읽은 원본 행 수 기준 평균 × 전체 원본 행 수 (expand 로 step 이 늘어도 원본 행 단위로 환산)
    raw_read = min(limit, n_raw_total) if (limit and n_raw_total) else n_raw_total
    if stride > 1 and not rec.get("timed_out"):   # 균등 표본(systematic sampling): 평균 × 전체 행 수 + 95% 오차 범위
        n = rec["rows_counted"]
        rec["is_estimate"] = True
        rec["tokens_est_total"] = int(rec["tokens_counted"] / n * prog_total) if n else None
        rec["tokens_est_ci95"] = int(1.96 * rec["tokens_per_row_std"] / n ** 0.5 * prog_total) if n else None
    elif rec.get("timed_out"):   # 앞쪽 행만 셌으므로 평균 × 전체 행 수로 추정 (expand 는 행 ↔ step 환산을 못 해 비움)
        rec["is_estimate"] = True
        rec["tokens_est_total"] = int(rec["tokens_counted"] / rec["rows_counted"] * n_raw_total) if (rec["rows_counted"] and n_raw_total and not cfg.get("expand")) else None
    elif not limit:
        rec["is_estimate"], rec["tokens_est_total"] = False, rec["tokens_counted"]
    elif n_raw_total and raw_read:
        rec["is_estimate"] = raw_read < n_raw_total
        rec["tokens_est_total"] = int(rec["tokens_counted"] / raw_read * n_raw_total) if rec["is_estimate"] else rec["tokens_counted"]
    else:
        rec["is_estimate"], rec["tokens_est_total"] = True, None   # 전체 행 수를 몰라 추정 못 함
    return rec


def load_used(stage2: Path, decisions, grades) -> dict:
    """Stage 2 결과에서 점수가 매겨진 데이터셋(decisions 를 주면 그 판정만)과, 그 안에서 grades 에 드는 행(idx → weight)을 읽는다."""
    summ = {}
    with (stage2 / "stage2_summary.jsonl").open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d.get("type") == "dataset" and d.get("grades") and (not decisions or d.get("decision") in decisions):
                summ[d["dataset"]] = d
    sel: dict[str, dict[int, float]] = {ds: {} for ds in summ}
    n_all = collections.Counter()
    with (stage2 / "stage2_rows.jsonl").open(encoding="utf-8") as f:   # 줄 단위로 훑음
        for line in f:
            r = json.loads(line)
            ds = r["dataset"]
            if ds in sel:
                n_all[ds] += 1
                if r["grade"] in grades and r["split"] == summ[ds].get("split", r["split"]):
                    sel[ds][r["row_idx"]] = r.get("weight", 1.0)
    return {ds: dict(entry=dict(id=ds, path=d.get("path"), split=d.get("split"), category=d.get("domain")),
                     summary=d, select=sel[ds], rows_scored=n_all[ds]) for ds, d in summ.items()}


def do_used(item: dict, tok: Tok, args) -> dict:
    sel = item["select"]
    n_sel = len(sel)
    idxs = sorted(sel)
    take = args.limit or None
    use = sel
    if args.sample and len(idxs) > args.sample:   # 선택된 행 중 균등 간격으로 sample 개만 센다 (앞 N개만 보는 --limit 보다 편향이 적음). --limit 은 무시
        pick = [idxs[int(i * len(idxs) / args.sample)] for i in range(args.sample)]
        use, idxs, take = {i: sel[i] for i in pick}, pick, None
    stop = idxs[take - 1] if take and len(idxs) >= take else (idxs[-1] if idxs else -1)
    entry = item["entry"]
    cfg = rr.ADAPTERS.get(entry["id"]) or {}
    # expand 가 없으면 원본 행 번호 = idx 이므로 stop 까지만 읽는다. 있으면 step 이 stop 을 넘을 때 멈춘다
    split, sp, files, cfg, stream = open_rows(entry, None if cfg.get("expand") else stop + 1, ordered=True)
    stream = itertools.takewhile(lambda x: x[0] <= stop, stream)
    rec = count_stream(entry["id"], stream, tok, args, select=use, take=take, total=min(take, len(use)) if take else len(use))
    n_sel = len(sel)
    rec.update(split=split, rows_selected=n_sel, rows_scored=item["rows_scored"], decision=item["summary"]["decision"],
               grades=item["summary"].get("grades"), is_estimate=rec["rows_counted"] < n_sel)
    if rec["rows_counted"]:
        k = n_sel / rec["rows_counted"]
        rec["tokens_est_selected"] = int(rec["tokens_counted"] * k)
        rec["tokens_weighted_est"] = int(rec["tokens_weighted_counted"] * k)
        if rec["is_estimate"] and rec["rows_counted"] > 1:
            rec["tokens_est_ci95"] = int(1.96 * rec["tokens_per_row_std"] / rec["rows_counted"] ** 0.5 * n_sel)
    return rec


# --------------------------------------------------------------------------- 출력

def write_outputs(out: Path, recs: list[dict], mode: str, tok_name: str):
    fields = {r["dataset"]: r["plan"] for r in recs if r.get("plan")}
    (out / "token_fields.json").write_text(json.dumps(fields, ensure_ascii=False, indent=1), encoding="utf-8")
    L = [f"# 토큰을 잰 필드 ({mode})", "", f"tokenizer: `{tok_name}`. 틀린 항목은 `token_fields.json` 에서 고쳐 `--fields` 로 다시 준다 (source → manual).", ""]
    for r in recs:
        p = r.get("plan")
        if not p:
            L += [f"## `{r['dataset']}` — {r['status']}", "", f"- 이유: {r.get('error', '(없음)')}", ""]
            continue
        ft, tot = r.get("field_tokens", {}), (r.get("tokens_counted") or 1)
        L += [f"## `{r['dataset']}`  (source={p['source']}, mode={p['mode']})", ""]
        if p["mode"] == "messages":
            L.append(f"- 메시지 열: `{p['messages']}`" + (f" · 뺀 역할: {p['exclude_roles']}" if p.get("exclude_roles") else ""))
        else:
            L.append("- 센 열: " + (", ".join(f"`{c}`" for c in p["columns"]) or "**없음 — 모든 열이 제외됨, `--fields` 로 지정 필요**"))
        L.append("- 필드별 토큰 비중 (읽은 행 기준): " + (", ".join(f"`{k}` {100 * v / tot:.0f}%" for k, v in ft.items()) or "(없음)"))
        for k, why in p.get("excluded", {}).items():
            L.append(f"- 뺌 `{k}`: {why}")
        for ep in p.get("extra_plans", []):
            cols = f"messages:{ep['messages']}" if ep.get("mode") == "messages" else ", ".join(ep.get("columns", [])) or "(없음)"
            L.append(f"- 열 구조가 다른 행(키 {ep['keys']}…): 센 열 `{cols}`")
        L.append("")
    (out / "token_fields.md").write_text("\n".join(L), encoding="utf-8")

    key = "tokens_est_selected" if mode == "used" else "tokens_est_total"
    ok = [r for r in recs if r.get("status") in ("ok", PARTIAL)]
    M = [f"# 토큰 수 ({mode}) — tokenizer `{tok_name}`", "",
         "`읽은 행` 의 토큰은 실제로 쟀고, `추정 총 토큰` 은 평균 × 전체 행 수 (`추정` 표시가 있으면 `--limit` 로 일부만 읽은 것).", "",
         "| 데이터셋 | split | 읽은 행 / 전체 | 읽은 토큰 | 추정 총 토큰 | 행당 평균 | p95 | 필드 |", "|---|---|---|---|---|---|---|---|"]
    for r in sorted(ok, key=lambda r: -(r.get(key) or 0)):
        n_all = r.get("rows_selected") if mode == "used" else r.get("rows_total")
        est = r.get(key)
        flds = ", ".join(plan_desc(r["plan"])) or "(센 열 없음)"
        ci = r.get("tokens_est_ci95")
        est_txt = ("" if est is None else f"{est:,}") + ((" (추정" + (f" ±{ci:,}" if ci else "") + ")") if r.get("is_estimate") else "")
        mark = " ⏱시간 초과" if r.get("status") == PARTIAL else ""
        M.append(f"| `{r['dataset']}`{mark} | {r['split']} | {r['rows_counted']:,} / {n_all if n_all is not None else '?'} | {r['tokens_counted']:,} | "
                 f"{est_txt} | {r['tokens_per_row_mean']:,} | {r['tokens_per_row_p95']:,} | {flds} |")
    tot = sum(r.get(key) or 0 for r in ok)
    M += ["", f"합계 (추정 총 토큰, 성공한 {len(ok)}개): **{tot:,}**"]
    by_cat: dict = {}
    for r in ok:
        c = by_cat.setdefault(r.get("category") or "?", [0, 0, 0.0])
        c[0] += 1; c[1] += r.get(key) or 0; c[2] += (r.get("tokens_est_ci95") or 0) ** 2
    if len(by_cat) > 1:
        M += ["", "종류별 합계 (추정 총 토큰):", "", "| 종류 | 데이터셋 수 | 추정 총 토큰 | 95% 오차 범위 | 비중 |", "|---|---|---|---|---|"]
        for c, (n, t, v) in sorted(by_cat.items(), key=lambda kv: -kv[1][1]):
            M.append(f"| {c} | {n} | {t:,} | ±{int(v ** 0.5):,} | {100 * t / (tot or 1):.1f}% |")
    if mode == "used":
        M.append(f"가중 합계 (A=1.0 · B=0.5): **{sum(r.get('tokens_weighted_est') or 0 for r in ok):,}**")
    bad = [r for r in recs if r.get("status") != "ok"]
    if bad:
        M += ["", "## 못 잰 · 안 센 데이터셋", ""] + [f"- `{r['dataset']}`: **{r['status']}** — {r.get('error', '')}" for r in bad]
    (out / "token_counts.md").write_text("\n".join(M) + "\n", encoding="utf-8")


def item_weight(item: dict, mode: str, limit: int) -> float:
    """남은 시간 계산용 가중치: --limit 이 없으면 데이터 파일 크기(바이트), 있으면 데이터셋 하나 = 1. 안 세는 것은 0."""
    e = item["entry"]
    if e["id"] in SKIP_REASONS or e.get("downloading") or not e.get("path") or not Path(e["path"]).exists():
        return 0.0
    if limit:
        return 1.0
    if mode == "used":
        return float(len(item["select"])) or 1.0
    try:
        arch = ARCHIVE_DATASETS.get(e["id"])
        if arch:
            files = archive_files(Path(e["path"]), arch["suffix"])
        else:
            sp = dl.splits(Path(e["path"]))
            files = sp.get(dl.pick_split(sp) or "", [])
        return float(dl.size_bytes(files)) or 1.0
    except Exception:
        return 1.0


def write_to_data_dirs(root: Path, recs: list[dict], stamp: str):
    """카테고리 폴더(예: <root>/browser-use) 안에 token_amounts_<시각>.jsonl — 그 카테고리 데이터셋의 토큰 수 기록 (한 줄 = 데이터셋 하나)."""
    by = collections.defaultdict(list)
    for r in recs:
        by[r.get("category")].append(r)
    for cat, L in by.items():
        d = root / cat if cat else None
        if d is None or not d.is_dir():
            continue
        f = d / f"token_amounts_{stamp}.jsonl"
        try:
            with f.open("w", encoding="utf-8") as fh:
                for r in L:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            log.info("토큰 수 기록 %d개 → %s", len(L), f)
        except OSError as ex:
            log.warning("%s 에 못 씀 (%s) — 결과 폴더의 token_counts.jsonl 을 쓰세요", d, ex)


def rss_gb() -> float:
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**30
    except Exception:
        return 0.0


def run(args, mode: str):
    if args.max_mem_gb:   # 공유 서버 보호: 메모리가 넘치면 서버가 아니라 이 프로세스(또는 그 데이터셋)가 먼저 죽게 한다
        import resource
        hard = int(args.max_mem_gb * 4 * 2**30)   # 가상 메모리 상한 (pyarrow · tokenizers 가 가상 주소를 넉넉히 잡아서 여유 4배)
        try:
            resource.setrlimit(resource.RLIMIT_AS, (hard, hard))
        except (ValueError, OSError) as ex:
            log.warning("메모리 상한(RLIMIT_AS)을 못 걸음: %s", ex)
    if args.nice:
        try:
            os.nice(args.nice)
        except OSError:
            pass
    global ARCH_BYTES
    ARCH_BYTES = args.max_chars * 4
    rr.load_adapters(args.adapters)
    args.manual = {k: v for k, v in json.loads(args.fields.read_text(encoding="utf-8")).items() if not k.startswith("_")} if args.fields else {}
    if mode == "all":
        out = args.out or dl.new_run_dir("tokens-all")
    else:
        s2 = dl.latest_run_dir("stage2", "stage2_rows.jsonl", args.runs_dir) if str(args.stage2) == "latest" else args.stage2
        if s2 is None:
            raise SystemExit("--stage2 latest: runs/*/stage2/stage2_rows.jsonl 이 없습니다")
        args.stage2 = Path(s2)
        out = args.out or args.stage2 / "tokens-used"
    out.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    for h in (logging.FileHandler(out / "token_count.log", encoding="utf-8"), logging.StreamHandler()):
        h.setFormatter(fmt)
        logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)

    if mode == "all":
        items = [dict(entry=e) for e in dl.scan_root(args.data_root)]
        if args.only:
            items = [i for i in items if i["entry"]["id"] in args.only]
    else:
        items = list(load_used(args.stage2, args.decisions, set(args.grades)).values())
        if args.only:
            items = [i for i in items if i["entry"]["id"] in args.only]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    jl = out / "token_counts.jsonl"
    recs = [json.loads(x) for x in jl.read_text(encoding="utf-8").splitlines() if x.strip()] if args.resume and jl.exists() else []
    if args.resume and args.only and recs:   # --resume + --only: 이미 기록된 것이라도 지정한 데이터셋은 다시 세어 그 줄을 바꾼다 (오류 · 시간 초과를 고칠 때)
        keep = [r for r in recs if r["dataset"] not in set(args.only)]
        if len(keep) < len(recs):
            bak = jl.with_name(f"token_counts.jsonl.bak-{stamp}")
            shutil.copy2(jl, bak)
            jl.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
            log.info("--only 로 지정한 %d개 기록을 지우고 다시 셈 (원본 백업: %s)", len(recs) - len(keep), bak.name)
            recs = keep
    done = {r["dataset"] for r in recs}
    log.info("%s: 데이터셋 %d개 (이미 끝남 %d) limit=%s 결과 %s", mode, len(items), len(done), args.limit or "전체", out)
    tok = Tok(args.tokenizer, args.trust_remote_code)
    log.info("tokenizer %s (%s)", tok.name, tok.kind)
    global PROG
    log.info("진행률용 파일 크기를 계산합니다 (네트워크 디스크라 1~2분 걸릴 수 있음)")
    t_w = time.time()
    weights = {i["entry"]["id"]: item_weight(i, mode, args.limit) for i in items if i["entry"]["id"] not in done}
    log.info("크기 계산 끝 %.0fs — 전체 %d개, 합계 %.1fGB (압축 · parquet 은 실제 토큰량과 비례하지 않아 남은 시간은 대략치)", time.time() - t_w,
             len(weights), sum(weights.values()) / 1e9 if args.limit == 0 else 0)
    PROG = Progress(weights, args.heartbeat, use_bar=sys.stderr.isatty() and not args.no_bar)
    if PROG.bar:
        from tqdm.contrib.logging import logging_redirect_tqdm
        redirect = logging_redirect_tqdm()
    else:
        import contextlib
        redirect = contextlib.nullcontext()
    with redirect, jl.open("a", encoding="utf-8") as fout:
        for k, item in enumerate(items, 1):
            e = item["entry"]
            ds = e["id"]
            if ds in done:
                continue
            t0 = time.time()
            PROG.start(ds)
            log.info("[%d/%d] [%s] 시작 (가중치 %s)", k, len(items), ds, f"{weights[ds] / 1e6:,.0f}MB" if args.limit == 0 and mode == "all" else "1")
            rec = dict(dataset=ds, category=e.get("category"), mode=mode, tokenizer=tok.name)
            try:
                if ds in SKIP_REASONS:
                    rec.update(status="안 셈", error=SKIP_REASONS[ds])
                elif e.get("downloading"):
                    rec["status"] = "받는 중 (건너뜀)"
                elif not e.get("path") or not Path(e["path"]).exists():
                    rec.update(status="폴더 없음", error=str(e.get("path")))
                else:
                    with time_limit(args.dataset_timeout):
                        res = do_all(e, tok, args) if mode == "all" else do_used(item, tok, args)
                        rec.update(status=PARTIAL if res.get("timed_out") else "ok", **res)
            except DatasetTimeout:
                rec.update(status="시간 초과", error=f"{args.dataset_timeout}초")
            except NoData as ex:
                rec.update(status="읽을 파일 없음", error=str(ex))
            except MemoryError:
                rec.update(status="메모리 부족", error="MemoryError → 건너뜀")
            except Exception as ex:
                log.exception("[%s] 실패", ds)
                rec.update(status="오류", error=repr(ex)[:200])
            rec["seconds"] = round(time.time() - t0, 1)
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()
            recs.append(rec)
            if rec["status"] in ("ok", PARTIAL):
                log.info("[%d/%d] [%s] %s 필드=%s 행 %d · 토큰 %s (행당 %s) %.1fs", k, len(items), ds, rec["plan"]["source"],
                         plan_desc(rec["plan"]) or "(센 열 없음!)", rec["rows_counted"], f"{rec['tokens_counted']:,}",
                         rec["tokens_per_row_mean"], rec["seconds"])
            else:
                log.warning("[%d/%d] [%s] %s %s", k, len(items), ds, rec["status"], rec.get("error", ""))
            log.info("    %s", PROG.end())
            gc.collect()
    PROG.close()
    write_outputs(out, recs, mode, tok.name)
    if mode == "all" and not args.no_data_dir_file:
        write_to_data_dirs(args.data_root, recs, stamp)
    log.info("끝: %s", out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("all", "used"):
        s = sub.add_parser(name)
        s.add_argument("--tokenizer", required=True, help="tokenizer 폴더 (tokenizer.json 또는 tokenizer_config.json 이 있는 곳) 또는 tokenizer.json")
        s.add_argument("--trust-remote-code", action="store_true", help="tokenizer 가 사용자 코드를 요구할 때만")
        s.add_argument("--limit", type=int, default=200, help="데이터셋마다 셀 행 수 (기본 200, 0 이면 전체)")
        s.add_argument("--only", action="append", help="이 데이터셋 id 만 (여러 번 가능)")
        s.add_argument("--fields", type=Path, help="사람이 고친 token_fields.json (그 항목은 source=manual 로 우선 적용)")
        s.add_argument("--exclude-roles", nargs="*", default=[], choices=list(ROLES) + ["other"], help="messages 모드에서 안 셀 역할 (예: system)")
        s.add_argument("--adapters", type=Path, help="adapters.json (기본: scripts/adapters.json)")
        s.add_argument("--out", type=Path)
        s.add_argument("--runs-dir", type=Path, default=dl.RUNS_DIR)
        s.add_argument("--resume", action="store_true", help="--out 의 token_counts.jsonl 에 있는 데이터셋은 건너뜀 (--only 로 지정한 것은 기록이 있어도 다시 세고 그 줄을 바꿈)")
        s.add_argument("--nice", type=int, default=10, help="CPU 우선순위를 낮춤 (기본 10, 0 이면 끔)")
        s.add_argument("--dataset-timeout", type=int, default=300, help="데이터셋 하나당 시간 제한(초)")
        s.add_argument("--max-mem-gb", type=float, default=24, help="메모리 상한 GB (기본 24). 넘으면 그 데이터셋을 '메모리 부족' 으로 건너뜀. 가상 메모리는 4배에서 하드 제한. 0 이면 끔")
        s.add_argument("--heartbeat", type=int, default=60, help="로그로 진행률 · 남은 시간을 찍는 간격(초). 터미널이면 tqdm 막대를 대신 씀")
        s.add_argument("--no-bar", action="store_true", help="터미널이어도 tqdm 막대를 쓰지 않고 로그로만")
        s.add_argument("--batch", type=int, default=64, help="한 번에 tokenizer 에 넘기는 행 수")
        s.add_argument("--max-chars", type=int, default=2_000_000, help="텍스트 하나가 이보다 길면 앞부분만 센다 (truncated_texts 에 기록)")
    a = sub.choices["all"]
    a.add_argument("--data-root", type=Path, default=DEFAULT_ROOT)
    a.add_argument("--sample", type=int, default=0, help="데이터셋마다 이 정도 행만 균등 간격으로 골라 토큰을 세고, 나머지는 평균 × 전체 행 수로 추정 (기본 0 = 끔). "
                   "전체를 다 세는 것보다 훨씬 빠르다 (읽기만 하고 tokenizer 는 표본에만 씀). 예: --limit 0 --sample 2000")
    a.add_argument("--no-data-dir-file", action="store_true", help="카테고리 폴더에 token_amounts_<시각>.jsonl 을 쓰지 않음 (시험 실행용)")
    u = sub.choices["used"]
    u.add_argument("--sample", type=int, default=0, help="데이터셋마다 선택된 행 중 이 정도만 균등 간격으로 골라 세고 나머지는 평균 × 선택된 행 수로 추정 (기본 0 = 끔, --limit 보다 우선). 예: --limit 0 --sample 100")
    u.add_argument("--stage2", default="latest", help="stage2 결과 폴더 (stage2_summary.jsonl · stage2_rows.jsonl) 또는 latest")
    u.add_argument("--decisions", nargs="*", default=[], help="이 데이터셋 판정만 (기본: 판정과 상관없이 점수가 매겨진 모든 데이터셋. 예: 사용)")
    u.add_argument("--grades", nargs="*", default=["A", "B", "C"], help="셀 행 등급 (기본 A B C = drop 이 아닌 행 전부)")
    args = ap.parse_args(argv)
    run(args, args.cmd)


if __name__ == "__main__":
    main()

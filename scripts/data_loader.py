"""이미 받아 둔 데이터셋을 읽는 공통 loader (Stage 1 · Stage 2 가 같이 쓴다).

데이터셋 목록 파일 (datasets.txt), 한 줄에 하나:

    stanfordnlp/nnetnav-live        path=/data/hf/stanfordnlp/nnetnav-live
    ckg/AndroidControlParsed-20k    path=/data/hf/ckg__AndroidControlParsed-20k   family=androidcontrol
    gui-wm/agentnet-success-v1      # path 가 없으면 --data-root/<owner>/<name> 또는 <owner>__<name> 을 찾는다

path 에 올 수 있는 것 (먼저 맞는 것):
1. `datasets.save_to_disk` 폴더 (dataset_dict.json 또는 state.json)        → datasets.load_from_disk
2. parquet 파일들 (HF snapshot 의 data/*.parquet 등)                       → pyarrow (없으면 datasets)
3. arrow 파일들 (HF datasets cache 의 *.arrow)                             → datasets.Dataset.from_file
4. jsonl / json 파일들 (json 은 행 목록, 또는 {"rows": [...]} 형식)
폴더 안의 README.md 는 카드로 읽는다 (Stage 1 권리 · 출처 gate).
split 은 파일 · 폴더 이름에서 읽는다 (train / validation / test). 기본은 train, 없으면 첫 split.
이미지 열은 디코딩하지 않는다 (경로 · bytes 길이만 남김).
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

log = logging.getLogger("data_loader")
SPLIT_NAMES = ("train", "validation", "valid", "dev", "test")
JSON_MAX_BYTES = 1_000_000_000      # 이보다 큰 .json 은 읽지 않는다 (통째로 메모리에 올라감)
COUNT_EXACT_BYTES = 2_000_000_000   # 이보다 큰 jsonl 은 줄 수를 세지 않고 앞부분으로 추정한다


RUNS_DIR = Path("runs")


def new_run_dir(stage: str, runs: Path = RUNS_DIR) -> Path:
    """runs/<MMDD-HHMM>/<stage>. 같은 분에 이미 있으면 -2, -3 … 을 붙인다."""
    import datetime as _dt
    stamp = _dt.datetime.now().strftime("%m%d-%H%M")
    p, i = runs / stamp / stage, 2
    while p.exists():
        p, i = runs / f"{stamp}-{i}" / stage, i + 1
    return p


def latest_run_dir(stage: str, need: str, runs: Path = RUNS_DIR) -> Path | None:
    """runs/*/<stage>/<need> 가 있는 가장 최근 폴더 (수정 시각 기준)."""
    c = [p.parent for p in runs.glob(f"*/{stage}/{need}")]
    return max(c, key=lambda p: (p / need).stat().st_mtime) if c else None

def read_list(path: Path) -> list[dict]:
    out = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        e = dict(id=parts[0])
        for p in parts[1:]:
            if "=" in p:
                k, v = p.split("=", 1)
                e[k] = v
        out.append(e)
    return out


CATEGORIES = ("browser-use", "gui-agent")  # /group-volume/lit/data/MoE_mid-training 아래 폴더


def downloading(path: Path) -> bool:
    """huggingface_hub 가 아직 받는 중이면 .cache/huggingface/download 아래에 *.incomplete 가 남아 있다."""
    return any(path.glob(".cache/huggingface/download/**/*.incomplete"))


def scan_root(root: Path, categories=CATEGORIES) -> list[dict]:
    """<root>/<카테고리>/<owner>__<name> 폴더를 목록으로 만든다 (목록 파일 대신).

    id 는 폴더 이름의 첫 '__' 를 '/' 로 바꾼 것. 받는 중인 폴더는 downloading=True.
    """
    out = []
    for cat in categories:
        d = root / cat
        if not d.is_dir():
            log.warning("카테고리 폴더 없음: %s", d)
            continue
        for p in sorted(d.iterdir(), key=lambda x: x.name.lower()):
            if not p.is_dir() or p.name.startswith("."):
                continue
            owner, sep, name = p.name.partition("__")
            out.append(dict(id=f"{owner}/{name}" if sep else p.name, path=str(p), category=cat,
                            downloading=downloading(p)))
    return out


def ext_summary(path: Path, top: int = 6) -> str:
    """폴더에 어떤 파일이 있는지 (읽을 수 있는 형식이 없을 때 로그용)."""
    import collections
    c = collections.Counter("".join(f.suffixes[-2:]) or f.name for f in path.rglob("*")
                            if f.is_file() and ".cache" not in f.parts)
    return ", ".join(f"{k} {v}" for k, v in c.most_common(top)) or "파일 없음"


def resolve(entry: dict, data_root: Path | None) -> Path | None:
    if entry.get("path"):
        return Path(entry["path"]).expanduser()
    if data_root:
        owner, _, name = entry["id"].partition("/")
        for c in (data_root / owner / name, data_root / entry["id"].replace("/", "__"), data_root / name,
                  data_root / ("datasets--" + entry["id"].replace("/", "--"))):
            if c.exists():
                return c
    return None


def _split_of(p: Path) -> str:
    s = "/".join(p.parts[-3:]).lower()
    for k in SPLIT_NAMES:
        if re.search(rf"(?:^|[/_.-]){k}(?:[/_.-]|$)", s):
            return "validation" if k in ("valid", "dev") else k
    return "train"


def _files(root: Path, exts: tuple[str, ...]) -> list[Path]:
    if root.is_file():
        return [root] if root.suffix in exts else []
    return sorted(p for p in root.rglob("*") if p.suffix in exts and p.is_file() and ".cache" not in p.parts)


def splits(path: Path) -> dict[str, list[Path]]:
    """split 이름 → 파일 목록. save_to_disk 폴더는 {"<split>": [폴더]}."""
    if (path / "dataset_dict.json").exists():
        names = json.loads((path / "dataset_dict.json").read_text())["splits"]
        return {n: [path / n] for n in names}
    if (path / "state.json").exists():
        return {"train": [path]}
    for exts in ((".parquet",), (".arrow",), (".jsonl", ".json", ".csv", ".tsv")):
        fs = [f for f in _files(path, exts) if f.name not in ("dataset_info.json", "state.json", "dataset_dict.json")]
        if fs:
            out: dict[str, list[Path]] = {}
            for f in fs:
                out.setdefault(_split_of(f), []).append(f)
            return out
    return {}


ALT_EXTS = (".jsonl", ".json", ".csv", ".tsv", ".parquet", ".xml", ".html")
SKIP_NAMES = {"dataset_info.json", "state.json", "dataset_dict.json", "dataset_manifest.json", "config.json"}


def alt_files(path: Path, used: list[Path], per_ext: int = 3, max_walk: int = 20000) -> list[Path]:
    """주 파일 묶음(splits 가 고른 것) 말고 폴더에 있는 다른 형식의 파일 표본. 확장자마다 앞 per_ext 개.
    png 수천 개가 있는 폴더에서도 오래 걸리지 않게 max_walk 개까지만 훑는다."""
    import os
    used_s = {str(u) for u in used}
    found: dict[str, list[Path]] = {}
    seen = 0
    for root, dirs, names in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d != ".cache" and not d.startswith("."))
        for nm in sorted(names):
            seen += 1
            if seen > max_walk:
                break
            f = Path(root) / nm
            ext = f.suffix.lower()
            if ext in ALT_EXTS and nm not in SKIP_NAMES and str(f) not in used_s and len(found.setdefault(ext, [])) < per_ext:
                found[ext].append(f)
        if seen > max_walk:
            break
    return [f for e in ALT_EXTS for f in found.get(e, [])]


def read_alt_rows(files: list[Path], per_file: int = 5, max_rows: int = 15, text_chars: int = 20000) -> tuple[list, list[str]]:
    """alt_files 에서 몇 행씩 읽는다. xml · html 은 앞 text_chars 글자를 한 행으로. (행, 읽은 파일 이름들)"""
    rows, names = [], []
    for f in files:
        if len(rows) >= max_rows:
            break
        try:
            if f.suffix.lower() in (".xml", ".html"):
                rows.append({"file": f.name, "text": f.read_text(encoding="utf-8", errors="replace")[:text_chars]})
            else:
                rows.extend(iter_rows([f], limit=per_file))
            names.append(f.name)
        except Exception as e:  # 읽을 수 없는 파일은 건너뜀
            log.debug("alt 파일 %s 건너뜀: %s", f, e)
    return rows, names


def pick_split(sp: dict, want: str | None = None) -> str | None:
    if not sp:
        return None
    if want and want in sp:
        return want
    return "train" if "train" in sp else next(iter(sp))


def _undecode(ds):
    """datasets.Dataset 의 Image · Audio 열을 디코딩하지 않게 바꾼다."""
    try:
        from datasets import Audio, Image
        for col, f in ds.features.items():
            if isinstance(f, (Image, Audio)):
                ds = ds.cast_column(col, type(f)(decode=False))
    except Exception as e:  # 오래된 datasets 버전
        log.debug("이미지 디코딩 끄기 실패: %s", e)
    return ds


def _slim(v):
    """이미지 bytes 같은 큰 binary 는 길이만 남긴다."""
    if isinstance(v, (bytes, bytearray)):
        return f"<bytes {len(v)}>"
    if isinstance(v, dict):
        return {k: _slim(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_slim(x) for x in v]
    return v


HEAVY_MARK = "<bytes skipped>"  # stage1 g_text_obs 가 이미지로 센다 (<bytes N> 과 같은 꼴)


def _is_heavy(t) -> bool:
    """binary 이거나 binary 를 품은 열 (HF Image = struct{bytes, path})."""
    import pyarrow as pa
    if pa.types.is_binary(t) or pa.types.is_large_binary(t) or pa.types.is_fixed_size_binary(t):
        return True
    if pa.types.is_struct(t):
        return any(_is_heavy(t.field(i).type) for i in range(t.num_fields))
    if pa.types.is_list(t) or pa.types.is_large_list(t) or pa.types.is_fixed_size_list(t):
        return _is_heavy(t.value_type)
    return False


def _parquet_cols(schema) -> tuple[list[str], list[str]]:
    light = [f.name for f in schema if not _is_heavy(f.type)]
    heavy = [f.name for f in schema if _is_heavy(f.type)]
    return light, heavy


def iter_rows(files: list[Path], limit: int | None = None):
    """행을 dict 로 하나씩 돌려준다 (파일 순서 · 파일 안 순서 그대로 → row_idx 가 안정적)."""
    n = 0
    for f in files:
        if limit is not None and n >= limit:
            return
        if f.is_dir() or f.suffix == ".arrow":
            import datasets
            ds = datasets.load_from_disk(str(f)) if f.is_dir() else datasets.Dataset.from_file(str(f))
            if limit is not None:  # 이미지 열 cast 는 전체 표를 다시 쓰므로, 필요한 행만 먼저 고른다
                ds = ds.select(range(min(limit - n, len(ds))))
            ds = _undecode(ds)
            for r in ds:
                yield _slim(r)
                n += 1
                if limit is not None and n >= limit:
                    return
        elif f.suffix == ".parquet":
            try:
                import pyarrow.parquet as pq
            except ImportError:
                pq = None
            if pq is not None:
                pf = pq.ParquetFile(str(f))
                light, heavy = _parquet_cols(pf.schema_arrow)
                bs = max(1, min(64, (limit - n) if limit is not None else 64))
                # 이미지 · binary 열은 읽지 않는다 (parquet 은 열 단위라 디스크에서 아예 안 읽힘)
                for b in pf.iter_batches(batch_size=bs, columns=light):
                    for r in b.to_pylist():
                        for c in heavy:
                            r[c] = HEAVY_MARK
                        yield _slim(r)
                        n += 1
                        if limit is not None and n >= limit:
                            return
            else:
                import datasets  # streaming: 전체를 arrow 캐시로 바꾸지 않는다
                ds = datasets.load_dataset("parquet", data_files=str(f), split="train", streaming=True)
                for r in ds:
                    yield _slim(r)
                    n += 1
                    if limit is not None and n >= limit:
                        return
        elif f.suffix == ".jsonl":
            with f.open(encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        yield json.loads(line)
                        n += 1
                        if limit is not None and n >= limit:
                            return
        elif f.suffix in (".csv", ".tsv"):
            import csv
            csv.field_size_limit(1 << 28)
            with f.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
                for r in csv.DictReader(fh, delimiter="\t" if f.suffix == ".tsv" else ","):
                    yield dict(r)
                    n += 1
                    if limit is not None and n >= limit:
                        return
        elif f.suffix == ".json":
            if f.stat().st_size > JSON_MAX_BYTES:  # 큰 .json: 통째로 읽지 않고 앞쪽 원소만 읽는다 (limit 필요)
                if limit is None:
                    raise ValueError(f"{f.name} 가 {f.stat().st_size / 1e9:.1f}GB 인 .json → 전체는 못 읽음")
                yield from _json_head(f, limit)
                return
            d = json.loads(f.read_text(encoding="utf-8"))
            rows = d["rows"] if isinstance(d, dict) and "rows" in d else d if isinstance(d, list) else []
            for r in rows:
                yield r.get("row", r) if isinstance(r, dict) and set(r) >= {"row", "row_idx"} else r
                n += 1
                if limit is not None and n >= limit:
                    return


def _json_head(f: Path, limit: int, chunk: int = 64_000_000):
    """큰 .json (최상위가 list 또는 {"rows": [...]}) 의 앞 limit 개 원소만 읽는다. 앞 chunk 바이트만 메모리에 올림."""
    with f.open(encoding="utf-8", errors="replace") as fh:
        head = fh.read(chunk)
    i = head.find("[")
    if i < 0:
        raise ValueError(f"{f.name}: 최상위가 list 가 아님")
    dec, pos, n = json.JSONDecoder(), i + 1, 0
    while n < limit:
        m = re.compile(r"[\s,]*").match(head, pos)
        pos = m.end()
        if pos >= len(head) or head[pos] == "]":
            return
        try:
            obj, pos = dec.raw_decode(head, pos)
        except json.JSONDecodeError:
            if n == 0:
                raise ValueError(f"{f.name}: 첫 원소가 앞 {chunk // 10**6}MB 안에 끝나지 않음")
            return
        yield obj
        n += 1


def count_rows(files: list[Path]) -> int | None:
    """메타데이터로 셀 수 있으면 센다 (parquet · jsonl). 못 세면 None."""
    total = 0
    for f in files:
        if f.suffix == ".parquet":
            try:
                import pyarrow.parquet as pq
                total += pq.ParquetFile(str(f)).metadata.num_rows
            except ImportError:
                return None
        elif f.suffix == ".jsonl":
            size = f.stat().st_size
            with f.open("rb") as fh:
                if size <= COUNT_EXACT_BYTES:
                    total += sum(1 for line in fh if line.strip())
                else:  # 큰 파일: 앞 64MB 의 평균 줄 길이로 추정 (디스크를 끝까지 읽지 않음)
                    head = fh.read(64_000_000)
                    k = head.count(b"\n") or 1
                    total += int(size / (len(head) / k))
        elif f.is_dir() or f.suffix == ".arrow":
            try:
                import datasets
                total += len(datasets.load_from_disk(str(f)) if f.is_dir() else datasets.Dataset.from_file(str(f)))
            except Exception:
                return None
        else:
            return None
    return total


def read_card(path: Path) -> str:
    for c in (path / "README.md", path.parent / "README.md") if path.is_dir() else (path.parent / "README.md",):
        if c.exists():
            return c.read_text(encoding="utf-8", errors="replace")
    return ""


def size_bytes(files: list[Path]) -> int:
    tot = 0
    for f in files:
        tot += sum(p.stat().st_size for p in f.rglob("*") if p.is_file()) if f.is_dir() else f.stat().st_size
    return tot

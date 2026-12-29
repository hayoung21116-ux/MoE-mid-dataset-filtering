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

import io
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger("data_loader")
SPLIT_NAMES = ("train", "validation", "valid", "dev", "test")
JSON_MAX_BYTES = 1_000_000_000      # 이보다 큰 .json 은 통째로 올리지 않고 흘려 읽는다 (_json_stream)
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
    """runs/*/<stage>/<need> 가 있는 가장 최근 폴더 (수정 시각 기준).
    같은 실행 폴더에 다시 돌려 생긴 <stage>-MMDD-HHMMSS 도 찾는다 (<stage>-draft* 는 제외)."""
    c = [p.parent for pat in (f"*/{stage}/{need}", f"*/{stage}-[0-9]*/{need}") for p in runs.glob(pat)]
    return max(c, key=lambda p: (p / need).stat().st_mtime) if c else None

# --------------------------------------------------------------------------- runs 폴더 구조 (12/23, 하영님 결정)
# runs/<Stage 1 실행>/
#   stage1/
#   stage2/<MMDD-HHMM>[-<label>]/      Stage 2 실행마다 하나 (stage2_rows.jsonl · stage2_summary.jsonl …)
#     stage3/traj-v4-<MMDD-HHMM>/      Stage 3 는 그 표본을 뽑은 Stage 2 아래
#     stage3/pick-v3-<MMDD-HHMM>/judge-…/
#   CURRENT -> stage2/<…>              "--stage2 latest" 가 고르는 Stage 2. 깨끗이 끝난 실행만 자동으로 가리킨다
# 예전 구조(runs/<실행>/stage2/ 에 바로 파일, stage2-MMDD-HHMMSS/, stage3/)도 읽는다. 옮기기: scripts/runs_layout.py
CURRENT = "CURRENT"
STAGE2_BAD = ("시간 초과", "메모리 부족", "오류")   # 이 decision 이 있는 Stage 2 는 자동으로 CURRENT 가 되지 않는다


def new_stage2_dir(run_dir: Path, label: str | None = None) -> Path:
    """runs/<실행>/stage2/<MMDD-HHMM>[-label]. 이미 있으면 -2, -3 …"""
    import datetime as _dt
    name = _dt.datetime.now().strftime("%m%d-%H%M") + (f"-{label}" if label else "")
    p, i = run_dir / "stage2" / name, 2
    while p.exists():
        p, i = run_dir / "stage2" / f"{name}-{i}", i + 1
    return p


def run_dir_of_stage2(s2: Path) -> Path:
    """Stage 2 폴더 → 그 Stage 1 실행 폴더. 새 구조 runs/X/stage2/<이름>, 예전 runs/X/stage2(-…)"""
    s2 = Path(s2).resolve()
    return s2.parent.parent if s2.parent.name == "stage2" else s2.parent


def set_current(s2: Path) -> Path:
    """runs/<실행>/CURRENT 를 이 Stage 2 폴더로 (상대 symlink, 바꿔치기)."""
    s2 = Path(s2).resolve()
    run = run_dir_of_stage2(s2)
    link, tmp = run / CURRENT, run / f".{CURRENT}.tmp"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(os.path.relpath(s2, run), tmp)
    os.replace(tmp, link)
    return link


def stage2_problems(s2: Path) -> list[str]:
    """summary 에서 시간 초과 · 메모리 부족 · 오류로 점수가 없는 데이터셋."""
    import json as _json
    f = Path(s2) / "stage2_summary.jsonl"
    if not f.exists():
        return ["stage2_summary.jsonl 없음"]
    last = {}
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            d = _json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "dataset" and d.get("dataset"):   # case 줄에도 dataset 이 있으므로 dataset 줄만
            last[d["dataset"]] = d.get("decision")
    return [f"{ds} ({dec})" for ds, dec in sorted(last.items()) if dec in STAGE2_BAD]


def current_stage2(runs: Path = RUNS_DIR) -> Path | None:
    """--stage2 latest: CURRENT 가 있으면 가장 최근에 정한 것, 없으면 예전처럼 가장 최근 Stage 2 (새 · 예전 구조 둘 다)."""
    cur = [l for l in runs.glob(f"*/{CURRENT}") if l.is_symlink() and (l.resolve() / "stage2_rows.jsonl").exists()]
    if cur:
        return max(cur, key=lambda l: l.lstat().st_mtime).resolve()
    need = "stage2_rows.jsonl"
    c = [p.parent for pat in (f"*/stage2/{need}", f"*/stage2-[0-9]*/{need}", f"*/stage2/[0-9]*/{need}") for p in runs.glob(pat)]
    c = [d for d in c if "draft" not in d.name]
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
    """huggingface_hub 가 아직 받는 중이면 .cache/huggingface/download 아래에 *.incomplete 가 남아 있다.
    단 `.complete` 가 있으면 다 받은 것이다 (남은 .incomplete 는 예전 찌꺼기)."""
    if (path / ".complete").exists():
        return False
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


# 압축으로만 들어 있는 데이터셋 (폴더 이름 → (압축 확장자, 읽을 파일 확장자)). 디스크에 풀지 않고 압축 안의 파일을 앞에서부터 하나씩 읽는다.
# 행 1개 = 압축 안 파일 1개, 열 = 파일 확장자 ({".html": 텍스트}). N 규칙 (N1–N11) 점수 · 토큰 수가 이 행을 쓴다.
_TEXT_EXTS = (".html", ".htm", ".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml",
              ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".css")
ARCHIVE_ROWS = {
    "X-LANCE__WebSRC_v1.0": ((".zip",), (".html", ".csv")),
    "hyungjoochae__webagent-gym-sites": ((".tar.gz", ".tgz", ".tar"), _TEXT_EXTS),
}
ARCHIVE_READ_BYTES = 8_000_000   # 압축 안 파일 하나에서 읽는 최대 바이트


def _archive_cfg(f: Path):
    for d in f.parents:
        if d.name in ARCHIVE_ROWS:
            suffix, exts = ARCHIVE_ROWS[d.name]
            return exts if f.name.lower().endswith(suffix) else None
    return None


def iter_archive_rows(f: Path, exts: tuple[str, ...], limit: int | None = None):
    """압축(zip · tar 계열) 안의 텍스트 파일을 앞에서부터 {확장자: 텍스트} 로. node_modules · .git · __MACOSX 는 건너뜀. 압축은 풀어 저장하지 않는다."""
    for _name, row in iter_archive_named(f, exts, limit):
        yield row


def iter_archive_named(f: Path, exts: tuple[str, ...], limit: int | None = None):
    """iter_archive_rows 와 같고 (압축 안 파일 이름, 행) 을 돌려준다 (12/28: 원본 위치 기록용)."""
    def ok(name: str) -> bool:
        return Path(name).suffix.lower() in exts and "node_modules/" not in name and "/.git/" not in name and "__MACOSX" not in name
    n = 0
    if f.name.lower().endswith(".zip"):
        import zipfile
        with zipfile.ZipFile(f) as z:
            for i in z.infolist():
                if i.is_dir() or not ok(i.filename):
                    continue
                with z.open(i) as fh:
                    yield i.filename, {Path(i.filename).suffix.lower(): fh.read(ARCHIVE_READ_BYTES).decode("utf-8", errors="replace")}
                n += 1
                if limit is not None and n >= limit:
                    return
        return
    import tarfile
    with tarfile.open(f, "r|*") as tf:   # 스트리밍: 앞에서부터 읽으며 limit 에서 멈춘다
        for m in tf:
            if not m.isfile() or not ok(m.name):
                continue
            fh = tf.extractfile(m)
            if fh is None:
                continue
            yield m.name, {Path(m.name).suffix.lower(): fh.read(ARCHIVE_READ_BYTES).decode("utf-8", errors="replace")}
            n += 1
            if limit is not None and n >= limit:
                return


def _files(root: Path, exts: tuple[str, ...]) -> list[Path]:
    if root.is_file():
        return [root] if root.suffix in exts else []
    return sorted(p for p in root.rglob("*") if p.suffix in exts and p.is_file() and ".cache" not in p.parts)


EMPTY_PARQUET_BYTES = 1024


def splits(path: Path) -> dict[str, list[Path]]:
    """split 이름 → 파일 목록. save_to_disk 폴더는 {"<split>": [폴더]}."""
    if path.name in ARCHIVE_ROWS:   # 압축으로만 읽는 데이터셋: 같은 폴더의 *_answers.json 같은 메타 파일은 데이터가 아님
        arch = sorted(p for p in path.rglob("*") if p.is_file() and ".cache" not in p.parts and p.name.lower().endswith(ARCHIVE_ROWS[path.name][0]))
        if arch:
            return {"train": arch}
    if (path / "dataset_dict.json").exists():
        names = json.loads((path / "dataset_dict.json").read_text())["splits"]
        return {n: [path / n] for n in names}
    if (path / "state.json").exists():
        return {"train": [path]}
    for exts in ((".parquet",), (".arrow",), (".jsonl", ".json", ".csv", ".tsv")):
        fs = [f for f in _files(path, exts) if f.name not in ("dataset_info.json", "state.json", "dataset_dict.json") and not f.name.endswith(".stats.json")]
        if exts == (".parquet",):  # 행이 0개인 껍데기 parquet (수백 바이트, 예: Anish13/web-agent-graph-dataset) 이면 다음 형식으로 넘어간다
            fs = [f for f in fs if f.stat().st_size >= EMPTY_PARQUET_BYTES]
        if fs:
            out: dict[str, list[Path]] = {}
            for f in fs:
                out.setdefault(_split_of(f), []).append(f)
            return {k: _one_config(v) for k, v in out.items()}
    return {}


def _one_variant(fs: list[Path]) -> list[Path]:
    """같은 폴더에 같은 내용을 형식만 달리 저장한 파일들 (예: x.chat.jsonl 과 x.prompt_completion.jsonl) 은 하나만 읽는다.
    둘 다 읽으면 행이 두 번 세어지고 열 구조도 섞인다. 이름에 숫자가 없는 (= shard 가 아닌) 변형만 묶고, 있으면 `chat` · `messages` 우선."""
    groups: dict = {}
    for f in fs:
        parts = f.name.split(".")
        if len(parts) >= 3 and not any(ch.isdigit() for ch in ".".join(parts[1:-1])):
            groups.setdefault((f.parent, parts[0], parts[-1]), []).append(f)
    drop = set()
    for g in groups.values():
        if len(g) > 1:
            keep = sorted(g, key=lambda f: (not any(k in f.name for k in ("chat", "messages")), f.name))[0]
            drop.update(f for f in g if f != keep)
    return [f for f in fs if f not in drop]


def _one_config(fs: list[Path]) -> list[Path]:
    """같은 split 에 같은 파일 이름이 폴더 여러 곳에 있으면 (예: data/train.parquet 와 browsergym_states/train.parquet,
    HF 의 config 폴더들) 서로 다른 열 구조라 섞으면 안 된다. 한 폴더만 고른다: `data` 가 있으면 그것, 없으면 경로가 짧은 것 순."""
    fs = _one_variant(fs)
    names = [f.name for f in fs]
    if len(set(names)) == len(names):
        return fs
    dirs = sorted({f.parent for f in fs}, key=lambda d: (d.name != "data", len(d.parts), str(d)))
    return [f for f in fs if f.parent == dirs[0]]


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


def choose_split(entry: dict, sp: dict) -> str | None:
    """Stage 1 이 적어 둔 split(entry["split"])을 쓰되, 압축으로만 읽는 데이터셋(ARCHIVE_ROWS)은 무시한다 —
    Stage 1 이 폴더의 *_test_answers.json 을 읽어 'test' 로 적은 것이라 압축에는 그 split 이 없다.
    12/28: 그 split 이 파일 목록에 없으면 (입력 파일을 dataset_types.csv 로 바꾼 경우) train 우선으로 다시 고른다."""
    if Path(entry.get("path") or "").name in ARCHIVE_ROWS:
        return pick_split(sp)
    want = entry.get("split")
    return want if want in sp else pick_split(sp)


# --------------------------------------------------------------------------- 입력 파일 · 원본 위치 (12/28)
# Stage 2 (규칙) · Stage 3 (LLM 판정) · adapter 검증이 모두 이 함수로 파일을 고른다 → 같은 파일 · split · 행 번호.
DATA_EXTS = (".parquet", ".arrow", ".jsonl", ".json", ".csv", ".tsv", ".zip", ".tar", ".tgz", ".gz")


def data_files(entry: dict, adapter_files: list[str] | None = None) -> tuple[dict[str, list[Path]], str | None, dict]:
    """(split → 파일 목록, 고른 split, 입력 지정). 입력 지정 = dataset_types.csv 의 input_files · input_exclude · row_filter,
    없으면 adapters.json 의 "files" (예전 방식). 지정한 파일도 이름으로 split 을 나눠 train · test 가 섞이지 않게 한다."""
    import dataset_types as dty
    path = Path(entry["path"])
    spec = dty.input_spec(entry["id"]) if entry.get("id") else dict(include=[], exclude=[], row_filter="")
    acfg = _adapter_cfg(entry.get("id") or "")
    if acfg.get("row_filter") and not spec.get("row_filter"):   # 12/29: CSV 에 없으면 adapter · E 설정의 row_filter (WebSRC archive:.csv)
        spec = dict(spec, row_filter=acfg["row_filter"])
    adapter_files = adapter_files or acfg.get("files")   # 12/29: E 설정 (e_fields.json) 의 files 도
    if acfg.get("join"):   # 12/29: 다른 파일의 열을 key 로 붙임 (webchain: actions 행 + traces 의 user_query) → row_filter 로 실어 모든 읽기 경로에 같게
        j = acfg["join"]
        tok = (f"join:sibling:{j['sibling']}:{','.join(j['cols'])}" if j.get("sibling")   # 12/29: 같은 폴더의 json (Reduced-A11y metadata_N.json)
               else "join:json:" + json.dumps(j, ensure_ascii=False) if j.get("member")       # 12/29: 압축 안 다른 파일 (WebSRC 질문 → 페이지 html)
               else f"join:{j['file']}:{j['left']}={j['right']}:{','.join(j['cols'])}")
        spec = dict(spec, row_filter=tok + (JOIN_SEP + spec["row_filter"] if spec.get("row_filter") else ""))
    inc = spec["include"] or list(adapter_files or [])
    spec = dict(spec, include=inc, source="dataset_types.csv" if spec["include"] else "adapters.json files" if inc else "자동")
    if not inc and not spec["exclude"]:
        sp = splits(path)
    else:
        rel = lambda f: f.relative_to(path).as_posix()
        if inc:
            fs = [f for f in path.rglob("*") if f.is_file() and ".cache" not in f.parts and not f.name.startswith(".")
                  and any(dty.match(rel(f), g) for g in inc)]
            fs = [f for f in fs if f.suffix.lower() in DATA_EXTS or f.name.lower().endswith((".tar.gz",))]
        else:
            fs = [f for v in splits(path).values() for f in v]
        fs = [f for f in fs if not any(dty.match(rel(f), g) for g in spec["exclude"])]
        sp = {}
        for f in sorted(fs):
            sp.setdefault(_split_of(f), []).append(f)
    return sp, choose_split(entry, sp), spec


JOIN_SEP = " && "
_ACFG: dict | None = None
_JOINS: dict = {}


def _adapter_cfg(ds: str) -> dict:
    """adapters.json · e_fields.json 의 원래 설정 (files · join 만 쓴다). row_rules_sim 을 import 하지 않으려고 직접 읽는다."""
    global _ACFG
    if _ACFG is None:
        _ACFG = {}
        for name in ("e_fields.json", "adapters.json"):
            f = Path(__file__).with_name(name)
            if f.exists():
                _ACFG.update({k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items() if isinstance(v, dict)})
    return _ACFG.get(ds) or {}


def _split_join(row_filter: str):
    if not (row_filter or "").startswith("join:"):
        return row_filter or "", None
    tok, _, rest = row_filter.partition(JOIN_SEP)
    if tok.startswith("join:json:"):
        return rest, json.loads(tok[len("join:json:"):])
    _, fname, keys, cols = tok.split(":", 3)
    if fname == "sibling":
        return rest, dict(sibling=keys, cols=cols.split(","))
    left, _, right = keys.partition("=")
    return rest, dict(file=fname, left=left, right=right, cols=cols.split(","))


def _joiner(j: dict | None, root: Path | None):
    """행에 다른 파일 (같은 데이터셋 폴더) 의 열을 붙인다. 원본 열은 바꾸지 않고, 붙인 열은 `join` 아래에 둔다 (경로 `join.user_query`)."""
    if not j or root is None:
        return lambda r: r
    key = (str(root), j["file"], j["right"], tuple(j["cols"]))
    if key not in _JOINS:
        fs = sorted(Path(root).rglob(j["file"]))
        table = {}
        for r in iter_rows(fs[:1], None) if fs else []:
            if isinstance(r, dict) and r.get(j["right"]) is not None:
                table.setdefault(str(r[j["right"]]), {c: r.get(c) for c in j["cols"]})
        _JOINS[key] = table
    table = _JOINS[key]
    def f(r):
        if not isinstance(r, dict):
            return r
        got = table.get(str(r.get(j["left"])), {})
        return {**r, "join": got} if got else r
    return f


def _sibling(j: dict | None, f: Path):
    """파일 f 와 같은 폴더의 json (glob) 에서 cols (최상위 key) 를 읽어 행마다 `join` 아래 붙인다. 없으면 그대로."""
    if not j or not j.get("sibling"):
        return None
    key = (str(f.parent), j["sibling"], tuple(j["cols"]))
    if key not in _JOINS:
        got = {}
        for g in sorted(f.parent.glob(j["sibling"]))[:1]:
            try:
                d = json.loads(g.read_text(encoding="utf-8"))
                got = {c: d.get(c) for c in j["cols"] if isinstance(d, dict) and c in d}
            except (OSError, ValueError):
                got = {}
        _JOINS[key] = got
    got = _JOINS[key]
    return (lambda r: {**r, "join": got} if isinstance(r, dict) and got else r)


class _Members:
    """압축 안 다른 파일을 행에 붙인다 (member join). 설정: key (행 열) · regex (key 에서 뽑을 부분, group 1) ·
    member (`{dir}` = 행이 나온 압축 안 파일의 폴더, `{m}` = 뽑은 값) · exts (붙일 확장자들, join[확장자] 로)."""
    def __init__(self, f: Path, j: dict | None):
        self.j, self.z, self.cache = j, None, {}
        if j and j.get("member") and f.name.lower().endswith(".zip"):
            import zipfile
            self.z = zipfile.ZipFile(f)
            self.names = set(self.z.namelist())

    def __call__(self, name: str, r):
        if not self.z or not isinstance(r, dict):
            return r
        m = re.search(self.j.get("regex", "(.*)"), str(r.get(self.j["key"]) or ""))
        if not m:
            return r
        base = self.j["member"].format(dir=name.rsplit("/", 1)[0] if "/" in name else "", m=m.group(1) if m.groups() else m.group(0))
        got = {}
        for ext in self.j.get("exts", ["html"]):
            mem = f"{base}.{ext}"
            if mem not in self.cache:
                self.cache.clear() if len(self.cache) > 256 else None
                self.cache[mem] = self.z.read(mem)[:ARCHIVE_READ_BYTES].decode("utf-8", errors="replace") if mem in self.names else None
            if self.cache[mem] is not None:
                got[ext] = self.cache[mem]
        return {**r, "join": got} if got else r


def _row_skip(rf: str):
    m = re.match(r"has:(.+)$", rf or "")
    if not m:
        return lambda r: False
    cols = [c.strip() for c in m.group(1).split(",")]
    return lambda r: isinstance(r, dict) and any(c in r for c in cols)


def iter_rows_loc(files: list[Path], limit: int | None = None, root: Path | None = None, row_filter: str = ""):
    """(상대 파일 이름, 파일 안 위치, 행). iter_rows 와 같은 순서 · 같은 행 (row_filter 로 뺀 행은 빼고 셈).
    압축 안 json (row_filter `archive:.json`) 은 json 을 풀어 list 면 원소마다 한 행, 위치는 `<압축 안 파일>#<원소>`."""
    row_filter, join = _split_join(row_filter)
    add0 = _joiner(join if (join or {}).get("file") else None, root)   # 키 join 만 (sibling · member 는 파일마다)
    skip = _row_skip(row_filter)
    n = 0
    for f in files:
        if limit is not None and n >= limit:
            return
        rel = f.relative_to(root).as_posix() if root and f.is_relative_to(root) else f.name
        if row_filter.startswith("archive:") and f.is_file():
            # `archive:.json` 또는 `archive:.json@**/train/**` (12/28: 압축 안 파일 이름 glob — AitZ 는 한 ZIP 안에 train · test 가 있다)
            ext_part, _, member = row_filter.split(":", 1)[1].partition("@")
            exts = tuple(x.strip() for x in ext_part.split(","))
            import dataset_types as _dty
            mj = _Members(f, join)
            for name, r in iter_archive_named(f, exts):
                if member and not any(_dty.match(name, g.strip()) for g in member.split(";")):
                    continue
                txt = next(iter(r.values()), "")
                if name.lower().endswith((".csv", ".tsv")):   # 12/29: 압축 안 csv = 줄마다 한 행 (WebSRC dataset.csv)
                    import csv as _csv
                    v = list(_csv.DictReader(io.StringIO(txt), delimiter="\t" if name.lower().endswith(".tsv") else ","))
                    v = [mj(name, x) for x in v]
                else:
                    try:
                        v = json.loads(txt)
                    except ValueError:
                        v = r
                items = v if isinstance(v, list) else [v]
                for j, x in enumerate(items):
                    yield f"{rel}!{name}", (f"#{j}" if isinstance(v, list) else 0), (x if isinstance(x, dict) else {"value": x})
                    n += 1
                    if limit is not None and n >= limit:
                        return
            continue
        add = _sibling(join, f) or add0
        k = 0
        for r in iter_rows([f], None if (limit is None or row_filter) else limit - n):   # 행을 빼는 설정이 있으면 끝까지 (그 파일 안에서)
            pos = k
            k += 1
            if skip(r):
                continue
            yield rel, pos, add(r)
            n += 1
            if limit is not None and n >= limit:
                return


def rows_at(entry: dict, split: str, wanted: set[int], adapter_files: list[str] | None = None) -> dict[int, tuple]:
    """Stage 2 의 row_idx (고른 파일 순서의 행 위치) → (상대 파일, 파일 안 위치, 행). Stage 3 · viewer 가 Stage 2 와 같은 행을 다시 읽을 때."""
    sp, _, spec = data_files(entry, adapter_files)
    if split not in sp:
        raise RuntimeError(f"split {split} 이 없음 ({', '.join(sp)})")
    out, top = {}, max(wanted) if wanted else -1
    for i, (rel, pos, r) in enumerate(iter_rows_loc(sp[split], top + 1, Path(entry["path"]), spec.get("row_filter", ""))):
        if i in wanted:
            out[i] = (rel, pos, r)
        if i >= top:
            break
    return out


def source_uid(ds: str, split: str | None, rel: str, pos) -> str:
    """원본 행 하나의 id: 데이터셋 | split | 데이터셋 폴더 기준 파일 (config 폴더 포함) | 파일 안 위치."""
    return f"{ds}|{split or ''}|{rel}|{pos}"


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
        a_exts = _archive_cfg(f) if f.is_file() else None
        if a_exts:
            for r in iter_archive_rows(f, a_exts, None if limit is None else limit - n):
                yield r
                n += 1
            continue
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
            if _json_lines_like(f):   # 확장자는 .json 인데 실제로는 한 줄에 객체 하나(jsonl) — 줄 단위로 읽는다 (메모리 · 크기 제한도 없음)
                with f.open(encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if line.strip():
                            yield json.loads(line)
                            n += 1
                            if limit is not None and n >= limit:
                                return
                continue
            if f.stat().st_size > JSON_MAX_BYTES:  # 큰 .json: 통째로 올리지 않고 원소 하나씩 (limit 이 없으면 끝까지 흘려 읽음 — 메모리는 원소 크기 + 32MB)
                yield from (_json_head(f, limit) if limit is not None else _json_stream(f))
                return
            d = json.loads(f.read_text(encoding="utf-8"))
            rows = d["rows"] if isinstance(d, dict) and "rows" in d else d if isinstance(d, list) else []
            for r in rows:
                yield r.get("row", r) if isinstance(r, dict) and set(r) >= {"row", "row_idx"} else r
                n += 1
                if limit is not None and n >= limit:
                    return


def _json_lines_like(f: Path) -> bool:
    """첫 줄만 따로 JSON 객체로 읽히고 그 뒤에 줄이 더 있으면 jsonl 형식으로 본다 (들여쓴 일반 .json 은 첫 줄이 `{` · `[` 라 아님)."""
    try:
        with f.open(encoding="utf-8", errors="replace") as fh:
            first, second = fh.readline(), fh.readline()
        return bool(second.strip()) and isinstance(json.loads(first), dict)
    except (ValueError, OSError):
        return False


def _json_stream(f: Path, chunk: int = 32_000_000):
    """큰 .json (최상위가 list 또는 {"rows": [...]}) 의 원소를 처음부터 끝까지 하나씩. 파일을 chunk 바이트씩 읽고, 원소가 chunk 경계에서 잘리면 이어 붙인다."""
    dec, ws = json.JSONDecoder(), re.compile(r"[\s,]*")
    with f.open(encoding="utf-8", errors="replace") as fh:
        buf = fh.read(chunk)
        i = buf.find("[")
        if i < 0:
            raise ValueError(f"{f.name}: 최상위가 list 가 아님")
        pos = i + 1
        while True:
            pos = ws.match(buf, pos).end()
            if pos >= len(buf):
                more = fh.read(chunk)
                if not more:
                    return
                buf, pos = more, 0
                continue
            if buf[pos] == "]":
                return
            try:
                obj, end = dec.raw_decode(buf, pos)
            except json.JSONDecodeError:   # 원소가 chunk 끝에서 잘렸다 → 더 읽어 이어 붙임 (끝까지 읽어도 안 되면 진짜 오류)
                more = fh.read(chunk)
                if not more:
                    raise
                buf, pos = buf[pos:] + more, 0
                continue
            yield obj
            pos = end


def _json_est_count(f: Path, chunk: int = 64_000_000) -> int | None:
    """큰 .json 의 원소 수 추정: 앞 chunk 바이트에 온전히 든 원소 수와 그 바이트로 평균 원소 크기를 잡아 파일 크기에 곱한다 (끝까지 읽지 않음)."""
    with f.open(encoding="utf-8", errors="replace") as fh:
        head = fh.read(chunk)
    i = head.find("[")
    if i < 0:
        return None
    dec, ws, pos, n = json.JSONDecoder(), re.compile(r"[\s,]*"), i + 1, 0
    while True:
        pos = ws.match(head, pos).end()
        if pos >= len(head) or head[pos] == "]":
            break
        try:
            _, pos = dec.raw_decode(head, pos)
        except json.JSONDecodeError:
            break
        n += 1
    if n == 0:
        return None
    if pos >= len(head) and len(head) < chunk:   # 파일 전체가 chunk 안에 들어옴 → 정확
        return n
    return int(f.stat().st_size / (len(head[i + 1:pos].encode("utf-8")) / n))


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
        elif f.suffix == ".json" and f.stat().st_size > JSON_MAX_BYTES and not _json_lines_like(f):   # 큰 .json: 앞부분으로 추정
            n = _json_est_count(f)
            if n is None:
                return None
            total += n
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

"""Stage 1: 데이터셋 단위 gate (권리 · 벤치마크 · 텍스트 관찰 · 출처 · 중복).

이미 받아 둔 데이터셋 폴더를 읽어 데이터셋마다 gate 다섯 개에 pass / note / hold / fail 을 매기고,
통과한 데이터셋을 Stage 2 (`stage2_row_scores.py`)에 넘긴다. 규칙 설명은 docs/row-filter-rules.md 1절.
네트워크는 쓰지 않는다 (--online 을 주면 카드 · 라이선스를 HF 에서 보충).

    # 기본: 폴더를 훑어서 (<data-root>/browser-use/<owner>__<name>, <data-root>/gui-agent/...)
    python scripts/stage1_dataset_gates.py --data-root /group-volume/lit/data/MoE_mid-training
    # → runs/<MMDD-HHMM>/stage1/ (예: runs/1211-1105/stage1). 죽으면 같은 명령에 --resume (가장 최근 폴더를 이어 감)
    # 목록 파일로 고를 때
    python scripts/stage1_dataset_gates.py --list datasets.txt --data-root /data/hf

- datasets.txt 형식은 data_loader.py 맨 위. `family=` 로 중복 묶음을 직접 줄 수 있다.
  같은 묶음 안에서는 **목록에 먼저 적은 데이터셋**만 통과하고 나머지는 보류한다.
- --overrides overrides.json: 사람이 내린 결정 (법무 확인 등). gate 결과를 덮어쓴다.
    {"rmems/browser-tool-use-trajectories": {"rights": {"status": "fail", "reason": "법무: 학습 불가 (12/11)"}}}
- 결과 (out 폴더):
    stage1_gates.json   데이터셋마다 판정 · gate 별 상태 · 이유 · 근거 문자열 · 경로 (Stage 2 입력)
    stage1_gates.md     사람이 보는 표
    stage1_passed.txt   통과한 id
    stage1.log          무엇을 읽었고 어떤 문자열 때문에 걸렸는지

판정: gate 하나라도 fail → 제외, fail 없이 hold 가 있으면 → 보류, 나머지 → 통과.
note 는 통과지만 사람이 한 번 볼 것 (예: 생성 모델 약관, 평가에 안 쓰는 벤치마크).
자동 판정은 출발점일 뿐이다. 보류는 사람이 보고 overrides 로 정한다.
"""
from __future__ import annotations

import argparse
import gc
import os
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_loader as dl  # noqa: E402
from row_rules_sim import EVAL_BENCHMARKS  # noqa: E402  평가 벤치 목록은 Stage 2 R10 과 같은 것을 쓴다

log = logging.getLogger("stage1")
PASS, NOTE, HOLD, FAIL = "pass", "note", "hold", "fail"
GATES = ["rights", "benchmark", "text_obs", "provenance", "duplicate"]
GATE_KO = {"rights": "권리", "benchmark": "벤치마크", "text_obs": "텍스트 관찰", "provenance": "출처", "duplicate": "중복"}
MIN_TOKENS = 1_000_000

# --------------------------------------------------------------------------- 받기


def _get(url: str, cache: Path | None, as_json: bool = True, tries: int = 4):
    f = cache / (re.sub(r"[^A-Za-z0-9._-]+", "_", url)[-180:] + (".json" if as_json else ".txt")) if cache else None
    if f and f.exists():
        t = f.read_text()
        return json.loads(t) if as_json else t
    last = None
    for k in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                t = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                return None
            last = e
        except Exception as e:  # 네트워크 오류는 몇 번 다시
            last = e
        time.sleep(2 ** k)
    else:
        raise RuntimeError(f"{url}: {last}")
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t)
    return json.loads(t) if as_json else t


def fetch(ds: str, cache: Path | None, n_rows: int = 50) -> dict:
    q = urllib.parse.quote(ds, safe="")
    errors = []

    def get(url, default, as_json=True):
        try:
            return _get(url, cache, as_json) or default
        except Exception as e:  # 한 부분을 못 받아도 나머지로 판정한다
            errors.append(f"{url.split('?')[0].rsplit('/', 1)[-1]}: {str(e)[-80:]}")
            return default

    api = get(f"https://huggingface.co/api/datasets/{ds}", {})
    readme = get(f"https://huggingface.co/datasets/{ds}/raw/main/README.md", "", as_json=False)
    info = get(f"https://datasets-server.huggingface.co/info?dataset={q}", {})
    size = get(f"https://datasets-server.huggingface.co/size?dataset={q}", {})
    splits = get(f"https://datasets-server.huggingface.co/splits?dataset={q}", {}).get("splits", [])
    rows = []
    if splits:
        s = ([x for x in splits if x["split"] == "train"] or splits)[0]
        p = urllib.parse.urlencode(dict(dataset=ds, config=s["config"], split=s["split"], offset=0, length=n_rows))
        rows = [r["row"] for r in get("https://datasets-server.huggingface.co/rows?" + p, {}).get("rows", [])]
    return dict(api=api, readme=readme, info=info, size=size, splits=splits, rows=rows, errors=errors)


def _has_obs(rows: list) -> bool:
    long_txt = [x for x in flat_strings(rows[:20]) if len(x) >= 300]
    return any(re.search(pat, x) for pat in OBS_MARK.values() for x in long_txt[:400])


def local_meta(entry: dict, data_root: Path | None, n_rows: int = 50) -> dict:
    """받아 둔 폴더에서 카드 · 첫 행 · 크기를 읽는다. fetch() 와 같은 모양의 dict."""
    path = dl.resolve(entry, data_root)
    m = dict(api={}, readme="", info={}, size={}, splits=[], rows=[], errors=[], path=str(path) if path else None)
    if not path or not path.exists():
        m["error"] = f"폴더를 못 찾음 ({entry.get('path') or data_root})"
        return m
    m["readme"] = dl.read_card(path)
    sp = dl.splits(path)
    m["splits"] = [dict(split=k, files=len(v)) for k, v in sp.items()]
    name = dl.pick_split(sp)
    if not name:
        m["error"] = f"읽을 수 있는 데이터 파일이 없음 (있는 파일: {dl.ext_summary(path)})"
        return m
    m["split"] = name
    try:
        m["rows"] = list(dl.iter_rows(sp[name], limit=n_rows))
    except Exception as e:
        m["errors"].append(f"행 읽기 실패: {e!r}"[:200])
    m["alt_rows"], m["alt_files"] = [], []
    if not _has_obs(m["rows"]):  # 주 파일에 텍스트 관찰이 없으면 같은 폴더의 다른 형식 파일도 본다
        try:
            m["alt_rows"], m["alt_files"] = dl.read_alt_rows(dl.alt_files(path, sp[name]))
        except Exception as e:
            m["errors"].append(f"다른 형식 파일 읽기 실패: {e!r}"[:200])
    n = dl.count_rows(sp[name])
    m["num_rows"] = n
    if m["rows"] and n:
        avg = sum(len(re.sub(r"<bytes [^>]+>", "", json.dumps(r, ensure_ascii=False, default=str))) for r in m["rows"]) / len(m["rows"])
        m["size"] = {"size": {"dataset": {"num_bytes_memory": int(avg * n)}}}  # 텍스트 글자 수 추정 (/4 = token)
    m["bytes_on_disk"] = dl.size_bytes(sp[name])
    log.info("  읽음: %s split=%s 행=%s 디스크=%.1fMB 카드=%d자 첫 행 %d개",
             path, name, n, m["bytes_on_disk"] / 1e6, len(m["readme"]), len(m["rows"]))
    return m


# --------------------------------------------------------------------------- 도구


def card_body(readme: str) -> str:
    """YAML 머리말을 뺀 카드 본문."""
    return re.sub(r"\A---\n.*?\n---\n", "", readme, flags=re.S).strip()


def flat_strings(x, out=None, depth=0):
    out = [] if out is None else out
    if depth > 8:
        return out
    if isinstance(x, str):
        out.append(x)
    elif isinstance(x, dict):
        for v in x.values():
            flat_strings(v, out, depth + 1)
    elif isinstance(x, list):
        for v in x[:200]:
            flat_strings(v, out, depth + 1)
    return out


def features_have_image(info: dict) -> bool:
    return '"_type": "Image"' in json.dumps(info) or '"_type": "Video"' in json.dumps(info)


def license_of(api: dict, readme: str) -> str:
    lic = (api.get("cardData") or {}).get("license")
    if isinstance(lic, list):
        lic = ",".join(lic)
    if not lic:
        tags = [t.split(":", 1)[1] for t in api.get("tags", []) if t.startswith("license:")]
        lic = ",".join(tags)
    if not lic:  # 카드 YAML 머리말: `license: mit` 또는 `license:\n  - mit` (list), 따옴표 허용
        head = re.match(r"\ufeff?\s*---\s*\n(.*?)\n---", readme, re.S)
        m = re.search(r"(?im)^license[ \t]*:[ \t]*(.*)$", head.group(1) if head else readme)
        if m:
            v = m.group(1).strip().strip("'\"")
            if v.startswith("["):
                v = ",".join(x.strip(" '\"") for x in v.strip("[]").split(","))
            elif not v and head:
                rest = head.group(1)[m.end():]
                items = []
                for ln in rest.lstrip("\n").split("\n"):
                    mm = re.match(r"\s*-\s*['\"]?([^'\"]+?)['\"]?\s*$", ln)
                    if not mm:
                        break
                    items.append(mm.group(1))
                v = ",".join(items)
            lic = v
    return (lic or "").lower()


def est_tokens(size: dict) -> int | None:
    d = (size.get("size") or {}).get("dataset") or {}
    b = d.get("num_bytes_memory") or d.get("num_bytes_parquet_files")
    return int(b) // 4 if b else None  # 대략 4 bytes = 1 token


# --------------------------------------------------------------------------- gate

OK_LICENSES = {"mit", "apache-2.0", "cc-by-4.0", "cc-by-3.0", "cc0-1.0", "odc-by", "odc-by-1.0", "pddl", "bsd",
               "bsd-2-clause", "bsd-3-clause", "unlicense", "cdla-permissive-2.0", "cdla-permissive-1.0", "wtfpl", "isc"}
SA_LICENSES = {"cc-by-sa-4.0", "cc-by-sa-3.0", "odbl", "gpl-3.0", "lgpl-3.0", "agpl-3.0", "cdla-sharing-1.0"}
NC = re.compile(r"(?:^|[-_,\s])nc(?:[-_,\s]|$)|noncommercial|non-commercial", re.I)
TRAIN_BAN = re.compile(r"(?i)not\s+(?:a\s+)?training\s+(?:data|corpus)|training[_ ]policy:?\s*`?blocked|"
                       r"not\s+(?:be\s+)?eligible\s+for\s+(?:model[- ]?)?(?:weight\s+updates?|training)|"
                       r"do\s+not\s+treat\s+this\s+\w+\s+as\s+a\s+training|"
                       r"(?:not|never)\s+(?:be\s+)?(?:used\s+)?(?:for|to)\s+(?:the\s+)?(?:train|training|fine-?tun)|"
                       r"no\s+(?:model\s+)?training|must not be used to train|prohibit\w*\s+(?:the\s+)?(?:use\s+)?(?:for\s+)?train|"
                       r"(?:train|training)\s+(?:of\s+)?(?:model|ai)\s+(?:weights?\s+)?(?:is\s+)?(?:not\s+allowed|prohibited|forbidden)")
RESEARCH_ONLY = re.compile(r"(?i)research\s+(?:use|purposes?)\s+only|for\s+(?:academic|non-commercial)\s+research\s+only|"
                           r"for\s+research\s+only")
CLOSED_GEN = re.compile(r"(?i)\b(gpt-?4o?(?:-mini)?|gpt-?4\.1|gpt-?5|o1-|o3-|o4-mini|claude[- ]?\d|claude[- ](?:3|sonnet|opus|haiku)|gemini[- ]?\d)")


def g_rights(ds, m) -> tuple[str, str]:
    lic = license_of(m["api"], m["readme"])
    body = card_body(m["readme"])
    if NC.search(lic):
        return FAIL, f"NC 라이선스 ({lic})"
    if TRAIN_BAN.search(body):
        return FAIL, "카드에 학습 금지 문구: " + TRAIN_BAN.search(body).group(0)[:60]
    if RESEARCH_ONLY.search(body):
        return HOLD, f"카드에 연구 전용 문구 ({lic or '라이선스 없음'}) → 법무 확인"
    if not lic:
        return HOLD, "라이선스 표시 없음 → 출처 · 원본 라이선스 확인"
    if lic in ("other", "unknown"):
        return HOLD, f"라이선스 '{lic}' → 카드 본문 확인"
    gen = sorted({g.lower() for g in CLOSED_GEN.findall(body)})
    if lic in SA_LICENSES:
        return NOTE, f"{lic} (share-alike) → 법무 확인" + (f", 생성 모델 {gen}" if gen else "")
    if lic not in OK_LICENSES and not any(lic.startswith(x) for x in OK_LICENSES):
        return HOLD, f"모르는 라이선스 '{lic}'"
    if gen:
        return NOTE, f"{lic}, 카드에 생성 모델 {', '.join(gen[:4])} → 약관 법무 확인 목록"
    return PASS, lic


BENCH = {
    "webarena": r"(?<!visual)web-?arena(?!-?lite-?sft)",
    "visualwebarena": r"visual-?web-?arena",
    "workarena": r"work-?arena",
    "mind2web": r"(?<!online-)mind-?2-?web",
    "online-mind2web": r"online-?mind-?2-?web",
    "webvoyager": r"web-?voyager",
    "osworld": r"os-?world",
    "androidworld": r"android-?world",
    "miniwob": r"mini-?wob",
    "webshop": r"web-?shop",
}
EVAL_RUN = re.compile(r"(?i)eval_output|evaluation/|eval[-_]output|\beval(?:uation)?[-_ ]?(?:run|log|result)s?\b|test[-_ ]?split")


def g_benchmark(ds, m) -> tuple[str, str]:
    text = " ".join([ds, card_body(m["readme"])[:20000]] + flat_strings(m["rows"][:5])[:200]).lower()
    hits = [k for k, pat in BENCH.items() if re.search(pat, text)]
    in_eval = [k for k in hits if k in EVAL_BENCHMARKS]
    run = EVAL_RUN.search(ds) or EVAL_RUN.search(" ".join(flat_strings(m["rows"][:3]))[:20000])
    if in_eval and run:
        return FAIL, f"평가 벤치({', '.join(in_eval)})의 eval 실행 기록"
    if in_eval:
        return HOLD, f"평가 벤치({', '.join(in_eval)})를 언급 → 태스크를 그대로 썼는지 확인"
    if run:
        return NOTE, "eval 실행 기록으로 보임 (평가에 안 쓰는 벤치" + (f": {', '.join(hits)})" if hits else ")")
    if hits:
        return NOTE, f"벤치 언급 {', '.join(hits)} (평가 목록 EVAL_BENCHMARKS 에 없어 기록만)"
    return PASS, ""


OBS_MARK = {
    "AXTree": r"\[\d+\]\s+[A-Za-z]+\s+'|RootWebArea",
    "HTML": r"<(?:html|body|div|button|input|a)\b[^>]*>",
    "Android VH": r"bounds_in_screen|class_name:\s*\"android\.|resource-id=|android\.widget\.",
    "a11y XML": r"<(?:desktop-frame|node|window|application|hierarchy)\b",
    "Element list": r"Interactive Elements|\[\d+\]\s+\w+\s+label='",
}


def g_text_obs(ds, m) -> tuple[str, str]:
    st, why = _g_text_obs_main(ds, m)
    if st in (FAIL, HOLD) and m.get("alt_rows"):
        long_txt = [x for x in flat_strings(m["alt_rows"]) if len(x) >= 300]
        found = [k for k, pat in OBS_MARK.items() if any(re.search(pat, x) for x in long_txt[:400])]
        if found:
            files = ", ".join(m["alt_files"][:4])
            return NOTE, f"주 파일은 '{why}' 이지만 다른 형식 파일({files})에 텍스트 관찰 있음: {', '.join(found)} → Stage 2 는 그 파일을 읽도록 확인 필요"
    return st, why


def _g_text_obs_main(ds, m) -> tuple[str, str]:
    if not m["rows"]:
        if m.get("error"):
            return HOLD, f"행을 읽지 못함: {m['error']} → 받기가 끝났는지, 지원하지 않는 형식인지 확인"
        if m.get("errors"):
            return HOLD, f"행을 읽지 못함: {m['errors'][0]} → 파일 형식 · 크기 확인"
        return HOLD, "파일은 읽었지만 행이 0개 → 빈 데이터셋이거나 데이터가 다른 파일에 있음, 직접 확인"
    s = flat_strings(m["rows"][:20])
    long_txt = [x for x in s if len(x) >= 300 and not re.match(r"\s*https?://\S+\s*$", x)]
    found = [k for k, pat in OBS_MARK.items() if any(re.search(pat, x) for x in long_txt[:400])]
    img = features_have_image(m["info"]) or any(re.fullmatch(r"<bytes [^>]+>", x) for x in s[:2000]) or any(
        re.match(r"\s*(?:data:image/|iVBORw0K|/9j/)", x) or re.fullmatch(r"\S+\.(?:png|jpe?g|webp)(?:\?\S*)?", x.strip())
        for x in s[:2000])
    if found:
        return (NOTE, f"{', '.join(found)} (이미지도 있음, 텍스트만 씀)") if img else (PASS, ", ".join(found))
    if img and not long_txt:
        return FAIL, "관찰이 이미지뿐 (텍스트 관찰 없음)"
    if img:
        return HOLD, "화면은 이미지(경로)이고 텍스트 관찰 형식을 못 찾음 → 텍스트 관찰이 있는지 확인"
    return HOLD, "관찰 형식(AXTree · HTML · VH)을 못 찾음 → 눈으로 확인"


def g_provenance(ds, m) -> tuple[str, str]:
    body = card_body(m["readme"])
    tok = est_tokens(m["size"])
    paper = re.search(r"arxiv\.org/(?:abs|pdf)/\d|@(?:article|inproceedings|misc)\{", m["readme"], re.I) or \
        any(t.startswith("arxiv:") for t in m["api"].get("tags", []))
    size = f"≈{tok:,} token" if tok else "크기 모름"
    if tok is not None and tok < MIN_TOKENS:
        return HOLD, f"{size} (< 1M)" + (" · 논문 있음" if paper else " · 논문 없음") + " → 고유한 데이터인지 확인"
    if len(body) < 300 and not paper:
        return NOTE, f"{size} · 카드 거의 없음 ({len(body)}자) · 논문 없음 → 만든 곳 확인"
    return PASS, size + (" · 논문 있음" if paper else "")


FAMILY = {
    "mind2web": r"mind-?2-?web",
    "androidcontrol": r"android[-_ ]?control",
    "aitw": r"\baitw\b|android[-_ ]in[-_ ]the[-_ ]wild",
    "aitz": r"\baitz\b",
    "weblinx": r"web-?linx",
    "gui-odyssey": r"gui-?odyssey",
    "amex": r"\bamex\b",
}
DERIVED = r"(?i)(?:derived|converted|parsed|processed|reformatted|adapted|built|extracted|subset|sampled)\s+(?:\w+\s+){0,3}from\s+(?:the\s+)?"


def family_of(ds: str, readme: str) -> str | None:
    for fam, pat in FAMILY.items():
        if re.search(pat, ds, re.I) or re.search(DERIVED + r"[^.\n]{0,40}" + pat, card_body(readme), re.I):
            return fam
    return None


INSTR_KEYS = ("instruction", "task", "objective", "goal", "intent", "problem", "query", "question",
              "user_task_description", "confirmed_task")


def instructions(rows: list[dict]) -> set[str]:
    out = set()
    for r in rows:
        if isinstance(r, str) and r.strip():  # 행이 문자열 하나뿐인 데이터셋 (예: 과제 문장 목록)
            out.add(re.sub(r"\W+", " ", r.lower()).strip()[:200])
            continue
        if not isinstance(r, dict):
            continue
        for k in INSTR_KEYS:
            if isinstance(r.get(k), str) and r[k].strip():
                out.add(re.sub(r"\W+", " ", r[k].lower()).strip()[:200])
                break
    return out


def g_duplicate(order: list[str], ins: dict[str, set], fam: dict[str, str | None]) -> dict[str, tuple[str, str, dict]]:
    res = {}
    first_of = {}
    for k, ds in enumerate(order):
        dup = None
        for prev in order[:k]:
            a, b = ins[ds], ins[prev]
            if len(a) >= 5 and len(b) >= 5 and len(a & b) / min(len(a), len(b)) >= 0.3:
                dup = (prev, f"첫 행 instruction {len(a & b)}개가 {prev} 와 같음",
                       {"같은 데이터셋": prev, "겹친 instruction 수": len(a & b), "겹친 예": sorted(a & b)[:8]})
                break
        if not dup and fam[ds]:
            if fam[ds] in first_of:
                dup = (first_of[fam[ds]], f"같은 원본 묶음 '{fam[ds]}'", {"원본 묶음": fam[ds], "대표 데이터셋": first_of[fam[ds]]})
            else:
                first_of[fam[ds]] = ds
        if dup:
            res[ds] = (HOLD, f"중복 후보: {dup[1]} → {dup[0]} 를 남김 (다르면 overrides 로 통과)", dup[2])
        else:
            res[ds] = (PASS, f"원본 묶음 '{fam[ds]}' 의 대표" if fam[ds] else "", {})
    return res


# --------------------------------------------------------------------------- 실행


def decide(gates: dict) -> str:
    st = [g["status"] for g in gates.values()]
    return "제외" if FAIL in st else "보류" if HOLD in st else "통과"


MAX_STR = 50_000  # 첫 행의 긴 문자열은 이만큼만 남긴다 (형식 표시는 앞부분에 있다. 메모리 절약)


def _trim(x, depth=0):
    if isinstance(x, str):
        return x[:MAX_STR]
    if depth > 8:
        return None
    if isinstance(x, dict):
        return {k: _trim(v, depth + 1) for k, v in x.items()}
    if isinstance(x, list):
        return [_trim(v, depth + 1) for v in x[:200]]
    return x


def rss_mb() -> float:
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # Linux: KB
    except Exception:
        return -1


EV_MAX = 400      # gate 근거 문장 하나의 최대 글자 수
ROW_MAX = 3000    # 첫 행 표본 최대 글자 수


def _ctx(text: str, mt, w: int = 150) -> str:
    """정규식 match 앞뒤 w 글자를 잘라 보여 준다."""
    return ("…" if mt.start() > w else "") + text[max(0, mt.start() - w): mt.end() + w].replace("\n", " ⏎ ") + "…"


def evidence(g: str, status: str, ds: str, m: dict) -> dict:
    """fail · hold · note 일 때 사람이 눈으로 확인할 근거 (카드 문구, 찾은 표식, 첫 행 일부)를 모은다."""
    body, ev = card_body(m["readme"]), {}
    if g == "rights":
        ev["license"] = license_of(m["api"], m["readme"]) or "(없음)"
        for name, pat in (("학습 금지 문구", TRAIN_BAN), ("연구 전용 문구", RESEARCH_ONLY)):
            mt = pat.search(body)
            if mt:
                ev[name] = _ctx(body, mt)[:EV_MAX]
        ev["카드 앞부분"] = (m["readme"][:300] or "(README 없음)")
    elif g == "benchmark":
        hit = {}
        for k, pat in BENCH.items():
            mt = re.search(pat, body, re.I)
            if mt:
                hit[k] = _ctx(body, mt, 100)[:EV_MAX]
        ev["카드에서 찾은 벤치"] = hit
        mt = EVAL_RUN.search(body)
        if mt:
            ev["eval 실행 표식"] = _ctx(body, mt, 100)[:EV_MAX]
    elif g == "text_obs":
        s = flat_strings(m["rows"][:20])
        long_txt = [x for x in s if len(x) >= 300]
        ev["첫 행 수"] = len(m["rows"])
        ev["300자 이상 문자열 수"] = len(long_txt)
        imgs = [x[:80] for x in s[:2000] if re.fullmatch(r"<bytes [^>]+>", x) or re.match(r"\s*(?:data:image/|iVBORw0K|/9j/)", x)
                or re.fullmatch(r"\S+\.(?:png|jpe?g|webp)(?:\?\S*)?", x.strip())]
        ev["이미지로 센 값"] = {"개수": len(imgs), "예": imgs[:3]}
        ev["찾은 관찰 표식"] = {k: sum(bool(re.search(pat, x)) for x in long_txt[:400]) for k, pat in OBS_MARK.items()}
        if m.get("alt_files"):
            alt = [x for x in flat_strings(m.get("alt_rows", [])) if len(x) >= 300]
            ev["다른 형식 파일 (주 파일 말고 따로 읽음)"] = {
                "파일": m["alt_files"][:8], "행/조각 수": len(m.get("alt_rows", [])),
                "찾은 관찰 표식": {k: sum(bool(re.search(pat, x)) for x in alt[:400]) for k, pat in OBS_MARK.items()},
                "가장 긴 문자열 앞부분": (max(alt, key=len)[:EV_MAX] if alt else "")}
        if long_txt:
            ev["가장 긴 문자열 앞부분"] = max(long_txt, key=len)[:EV_MAX]
    elif g == "provenance":
        ev["est_tokens"] = est_tokens(m["size"])
        ev["카드 길이(자)"] = len(body)
        ev["논문 링크"] = re.findall(r"arxiv\.org/(?:abs|pdf)/[\d.]+", m["readme"])[:3]
    return ev


def first_row_sample(rows: list) -> dict:
    """첫 행 하나를 JSON 으로 보여 준다 (긴 값은 잘림). 열 이름 목록과 같이 저장."""
    if not rows:
        return {}
    r = rows[0]
    txt = json.dumps(r, ensure_ascii=False, default=str)
    return dict(keys=list(r)[:60] if isinstance(r, dict) else type(r).__name__, json=txt[:ROW_MAX],
                truncated=len(txt) > ROW_MAX)


def gate_one(e: dict, data_root, online, cache, n_rows) -> dict:
    """데이터셋 하나: 읽고 → gate 4개 → 작은 결과만 돌려준다 (행은 버림)."""
    ds = e["id"]
    t0 = time.time()
    m = local_meta(e, data_root, n_rows)
    m["rows"] = [_trim(r) for r in m["rows"]]
    m["alt_rows"] = [_trim(r) for r in m.get("alt_rows", [])]
    if online:
        try:
            o = fetch(ds, cache, n_rows=0)
            m["api"], m["info"] = o["api"], o["info"]
            m["readme"] = m["readme"] or o["readme"]
            m["size"] = m["size"] or o["size"]
        except Exception as ex:
            m["errors"].append(f"online: {ex!r}"[:200])
    if m.get("error"):
        log.warning("[%s] %s", ds, m["error"])
    gates = {}
    for g, fn in (("rights", g_rights), ("benchmark", g_benchmark), ("text_obs", g_text_obs), ("provenance", g_provenance)):
        try:
            st, why = fn(ds, m)
        except Exception as ex:  # gate 코드 오류는 보류로 남기고 계속
            log.exception("[%s] gate %s 오류", ds, g)
            st, why = HOLD, f"gate 오류: {ex!r}"[:120]
        gates[g] = dict(status=st, reason=why)
        if st in (FAIL, HOLD, NOTE):
            try:
                gates[g]["evidence"] = evidence(g, st, ds, m)
            except Exception as ex:
                gates[g]["evidence"] = {"근거 수집 오류": repr(ex)[:120]}
    rec = dict(id=ds, category=e.get("category"), path=m.get("path"), split=m.get("split"), num_rows=m.get("num_rows"),
               license=license_of(m["api"], m["readme"]), est_tokens=est_tokens(m["size"]),
               family=e.get("family") or family_of(ds, m["readme"]), gates=gates,
               first_row=first_row_sample(m["rows"]),
               error=m.get("error"), errors=m.get("errors"), instructions=sorted(instructions(m["rows"])),
               seconds=round(time.time() - t0, 1))
    log.info("[%s] gate 4개 끝 %.1fs, 최대 메모리 %.0fMB", ds, rec["seconds"], rss_mb())
    return rec


def run(entries, overrides, data_root=None, online=False, cache=None, n_rows=50, partial: Path | None = None):
    """데이터셋을 하나씩 처리하고 곧바로 partial 파일에 적는다. 중간에 죽어도 --resume 으로 이어 간다."""
    done = {}
    if partial and partial.exists():
        for line in partial.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["id"]] = r
        log.info("이어 하기: 이미 끝난 데이터셋 %d개 (%s)", len(done), partial)
    recs = {}
    for k, e in enumerate(entries, 1):
        ds = e["id"]
        if ds in done:
            recs[ds] = done[ds]
            continue
        log.info("[%d/%d] [%s] 읽기", k, len(entries), ds)
        try:
            recs[ds] = gate_one(e, data_root, online, cache, n_rows)
        except MemoryError:
            log.error("[%s] 메모리 부족 → 보류로 두고 계속 (--rows 를 줄여 다시)", ds)
            recs[ds] = dict(id=ds, category=e.get("category"), path=e.get("path"), gates={
                g: dict(status=HOLD, reason="메모리 부족으로 읽지 못함") for g in GATES[:4]}, instructions=[], family=None,
                error="MemoryError", errors=[])
        if partial:
            with partial.open("a", encoding="utf-8") as f:
                f.write(json.dumps(recs[ds], ensure_ascii=False) + "\n")
        gc.collect()
    order = [e["id"] for e in entries]
    dup = g_duplicate(order, {ds: set(recs[ds]["instructions"]) for ds in order}, {ds: recs[ds]["family"] for ds in order})
    out = {}
    for ds in order:
        r = recs[ds]
        gates = dict(r["gates"])
        st, why, dev = dup[ds]
        gates["duplicate"] = dict(status=st, reason=why, **({"evidence": dev} if dev else {}))
        if r.get("error"):
            for g in gates.values():
                if g["status"] == PASS:
                    g.update(status=HOLD, reason="데이터를 읽지 못함: " + r["error"][:80])
        if r.get("errors"):
            gates["provenance"] = dict(gates["provenance"])
            gates["provenance"]["reason"] += " (읽기 문제: " + "; ".join(r["errors"])[:160] + ")"
        for g, v in (overrides.get(ds) or {}).items():
            gates[g] = dict(status=v["status"], reason="(사람) " + v.get("reason", ""), auto=gates.get(g))
        out[ds] = dict(decision=decide(gates), category=r.get("category"), path=r.get("path"), split=r.get("split"),
                       num_rows=r.get("num_rows"), license=r.get("license"), est_tokens=r.get("est_tokens"),
                       family=r.get("family"), gates=gates, first_row=r.get("first_row"),
                       error=r.get("error"), errors=r.get("errors"))
        log.info("[%s] → %s", ds, out[ds]["decision"])
        for g in GATES:
            x = gates[g]
            (log.info if x["status"] in (PASS, NOTE) else log.warning)("    %-10s %-4s %s", g, x["status"], x["reason"])
    return out


def to_md(res: dict) -> str:
    icon = {PASS: "✅", NOTE: "📝", HOLD: "⏸", FAIL: "❌"}
    L = ["# Stage 1 데이터셋 gate 결과", "",
         f"평가 벤치(EVAL_BENCHMARKS): {', '.join(sorted(EVAL_BENCHMARKS)) or '없음'}", "",
         "| 데이터셋 | 폴더 | 판정 | " + " | ".join(GATE_KO[g] for g in GATES) + " |",
         "|---|---|---|" + "---|" * len(GATES)]
    for ds, v in res.items():
        cells = []
        for g in GATES:
            x = v["gates"][g]
            cells.append(icon[x["status"]] + (" " + x["reason"].replace("|", "\\|") if x["reason"] else ""))
        L.append(f"| `{ds}` | {v.get('category') or ''} | **{v['decision']}** | " + " | ".join(cells) + " |")
    c = {k: sum(v["decision"] == k for v in res.values()) for k in ("통과", "보류", "제외")}
    L += ["", f"통과 {c['통과']} · 보류 {c['보류']} · 제외 {c['제외']}",
          "", "✅ 통과 · 📝 통과지만 볼 것 · ⏸ 보류 (사람이 보고 overrides 로 정함) · ❌ 제외"]
    return "\n".join(L) + "\n"


def setup_logging(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in (logging.FileHandler(path, encoding="utf-8"), logging.StreamHandler()):
        h.setFormatter(fmt)
        root.addHandler(h)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", type=Path, help="데이터셋 목록 파일 (data_loader.py 형식). 없으면 --data-root 를 훑는다")
    ap.add_argument("--data-root", type=Path, help="데이터 폴더. --list 가 없으면 그 아래 browser-use/ · gui-agent/ 를 훑는다")
    ap.add_argument("--category", action="append", help="훑을 카테고리 폴더 (기본 browser-use, gui-agent)")
    ap.add_argument("--only", action="append", help="id 일부가 맞는 것만 (여러 번 가능)")
    ap.add_argument("--include-downloading", action="store_true", help="아직 받는 중(*.incomplete)인 폴더도 검사")
    ap.add_argument("--overrides", type=Path, help="사람이 내린 gate 결정 JSON")
    ap.add_argument("--out", type=Path, help="결과 폴더. 없으면 runs/<MMDD-HHMM>/stage1 (--resume 이면 가장 최근 것)")
    ap.add_argument("--runs-dir", type=Path, default=dl.RUNS_DIR, help="--out 이 없을 때 만들 위치 (기본 runs)")
    ap.add_argument("--rows", type=int, default=50, help="형식 · 중복 확인에 읽을 첫 행 수")
    ap.add_argument("--online", action="store_true", help="HF 에서 카드 · 라이선스를 보충 (네트워크 필요)")
    ap.add_argument("--resume", action="store_true", help="<out>/stage1_partial.jsonl 에 있는 데이터셋은 다시 읽지 않음")
    ap.add_argument("--nice", type=int, default=10, help="CPU 우선순위를 낮춤 (0 이면 그대로, 기본 10)")
    a = ap.parse_args(argv)
    if a.out is None and a.resume:
        a.out = dl.latest_run_dir("stage1", "stage1_partial.jsonl", a.runs_dir)
        if a.out is None:
            ap.error(f"--resume: {a.runs_dir}/*/stage1/stage1_partial.jsonl 이 없습니다. --out 을 주세요")
    if a.out is None:
        a.out = dl.new_run_dir("stage1", a.runs_dir)
    a.out.mkdir(parents=True, exist_ok=True)
    setup_logging(a.out / "stage1.log")
    log.info("결과 폴더: %s%s", a.out, " (이어 하기)" if a.resume else "")
    if a.nice:
        try:
            os.nice(a.nice)  # 같은 서버의 다른 작업에 CPU 를 양보
        except OSError:
            pass
    partial = a.out / "stage1_partial.jsonl"
    if partial.exists() and not a.resume:
        partial.rename(partial.with_suffix(f".{int(time.time())}.jsonl"))  # 지난 결과는 이름을 바꿔 남김
    if a.list:
        entries = dl.read_list(a.list)
    elif a.data_root:
        entries = dl.scan_root(a.data_root, tuple(a.category) if a.category else dl.CATEGORIES)
        busy = [e for e in entries if e["downloading"]]
        for e in busy:
            log.warning("[%s] 받는 중 (*.incomplete 있음) → %s", e["id"], "그래도 검사" if a.include_downloading else "건너뜀")
        if not a.include_downloading:
            entries = [e for e in entries if not e["downloading"]]
        a.out.mkdir(parents=True, exist_ok=True)  # 무엇을 검사했는지 목록으로 남김 (--list 로 다시 쓸 수 있음)
        (a.out / "datasets_scanned.txt").write_text("".join(
            f"{e['id']}  path={e['path']}  category={e['category']}\n" for e in entries))
        for cat in sorted({e["category"] for e in entries}):
            log.info("  %s: %d개", cat, sum(e["category"] == cat for e in entries))
    else:
        ap.error("--list 나 --data-root 가 필요합니다")
    if a.only:
        entries = [e for e in entries if any(o.lower() in e["id"].lower() for o in a.only)]
    overrides = json.loads(a.overrides.read_text()) if a.overrides else {}
    log.info("Stage 1 시작: 데이터셋 %d개, 평가 벤치 %s, overrides %d개", len(entries), sorted(EVAL_BENCHMARKS), len(overrides))
    res = run(entries, overrides, a.data_root, a.online, a.out / "cache", a.rows, partial)
    (a.out / "stage1_gates.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    (a.out / "stage1_gates.md").write_text(to_md(res))
    (a.out / "stage1_passed.txt").write_text("".join(ds + "\n" for ds, v in res.items() if v["decision"] == "통과"))
    c = {k: sum(v["decision"] == k for v in res.values()) for k in ("통과", "보류", "제외")}
    log.info("Stage 1 끝: 통과 %d · 보류 %d · 제외 %d → %s", c["통과"], c["보류"], c["제외"], a.out)


if __name__ == "__main__":
    main()

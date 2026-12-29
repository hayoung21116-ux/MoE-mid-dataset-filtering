"""데이터셋 유형 (T · E · S · X) 과 입력 파일 지정 — 사람이 관리하는 단일 설정 `dataset_types.csv` 를 읽는다 (12/28).

유형 (하영님 12/28 합의, docs/dataset-types.md):
  T  Trajectory      환경 + 행동 (단일 step grounding, multi-step, reasoning+action, recovery, 상태 전이, 보상 · 가치 예측)
  E  Environment     환경 자체 (HTML · DOM · AX tree · view hierarchy · 화면 설명 · UI 주석 · HTML 변환 · 환경 근거 QA)
  S  Supplementary   보조 (browser tool call · 계획 · 과제 분해 · 구체적 UI 조건이 있는 과제 · 탐색 과정이 남은 조사)
  X  Out of scope    범위 밖 (일반 QA · 환경과 무관 · 실행 자산 · 일반 코드). 품질 drop 이 아니다. 원본은 지우지 않는다
  pending            분류 보류 (파일 미확보 · 내용 분리 필요). 품질 등급이 아니다
  (csv 에 없음)      unclassified — 새 데이터셋. 예전처럼 adapter 유무로 경로를 고른다

csv 열:
  dataset · type · status (proposed 잠정 | checked 코드 · 표본으로 확인 | confirmed 하영님 확정)
  role          세부 (행동 · 행동 평가 · 상태 전이 · 웹 구조 · UI 이해 · 호출·계획 · 과제 · 조사 · 일반 QA …)
  target_type   T 의 출력 역할: action | evaluation (가치 · 보상 점수) | next_state (다음 화면) |
                transformation (E 변환 결과) | annotation (E 주석) | none.  action 이 아니면 B1 · Q1 을 걸지 않는다
  input_files   읽을 파일 (데이터셋 폴더 기준 glob, `;` 로 여러 개). 비우면 data_loader 가 고른다
  input_exclude 뺄 파일 glob (`;`)
  row_filter    `has:<열>` = 그 열이 있는 행은 데이터가 아님 (헤더 · 메타 행) / `archive:.json` = 압축 안 json 을 행으로
  units         혼합 데이터셋의 단위별 유형: `file:<glob>=T; field:<열>~<regex>=T; *=pending` (앞에서부터 처음 맞는 것)
  basis · check · next_step   근거 · 검증 조건 · 후속 조치

도메인 (browser-use · gui-agent) 과 Stage 1 판정 (라이선스 · 오염) 은 여기 두지 않는다 — Stage 1 결과가 원본이다.
"""
from __future__ import annotations

import csv
import fnmatch
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = HERE / "dataset_types.csv"
TYPES = ("T", "E", "S", "X", "pending")
TARGET_TYPES = ("action", "evaluation", "next_state", "transformation", "annotation", "none", "")
NOT_ACTION_TARGETS = {"evaluation", "next_state", "transformation", "annotation", "none"}
UNCLASSIFIED = "unclassified"

_CACHE: dict[str, dict] = {}
_PATH: Path | None = None


def load(path: Path | None = None) -> dict[str, dict]:
    """csv → {dataset: 항목}. 같은 dataset 이 두 번 있거나 type 이 틀리면 멈춘다 (한 곳에서만 관리)."""
    global _PATH
    path = Path(path) if path else DEFAULT
    out: dict[str, dict] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            ds = (r.get("dataset") or "").strip()
            if not ds:
                continue
            if ds in out:
                raise ValueError(f"{path.name}:{i}: {ds} 가 두 번 있음")
            if r.get("type") not in TYPES:
                raise ValueError(f"{path.name}:{i}: {ds} type={r.get('type')!r} (T E S X pending 중 하나)")
            if (r.get("target_type") or "") not in TARGET_TYPES:
                raise ValueError(f"{path.name}:{i}: {ds} target_type={r.get('target_type')!r}")
            out[ds] = {k: (v or "").strip() for k, v in r.items()}
    _CACHE.clear()
    _CACHE.update(out)
    _PATH = path
    return out


def _ensure():
    if not _CACHE and _PATH is None:
        load()


def get(ds: str) -> dict:
    """항목. 없으면 type=unclassified."""
    _ensure()
    return _CACHE.get(ds) or dict(dataset=ds, type=UNCLASSIFIED, status="", role="", target_type="", input_files="",
                                  input_exclude="", row_filter="", units="", basis="", check="", next_step="")


def type_of(ds: str) -> str:
    return get(ds)["type"]


def target_type(ds: str) -> str:
    return get(ds).get("target_type") or ""


def action_target(ds: str) -> bool:
    """행동 정확성 (B1 · LLM Q1) 을 볼 수 있는 출력인가. 미분류 · 빈 값은 예전처럼 action 으로 본다."""
    return target_type(ds) not in NOT_ACTION_TARGETS


def _globs(s: str) -> list[str]:
    return [x.strip() for x in (s or "").split(";") if x.strip()]


def match(rel: str, pat: str) -> bool:
    """폴더 기준 상대 경로 rel 이 glob pat 에 맞나. `**/x` 는 깊이와 상관없이 x."""
    rel = rel.replace("\\", "/")
    if fnmatch.fnmatch(rel, pat):
        return True
    if "/" not in pat and fnmatch.fnmatch(rel.rsplit("/", 1)[-1], pat):   # 12/29: 폴더 없는 이름 (actions.parquet) 은 하위 폴더 안 파일 이름에도
        return True
    if pat.startswith("**/") and (fnmatch.fnmatch(rel, pat[3:]) or fnmatch.fnmatch(rel.rsplit("/", 1)[-1], pat[3:])):
        return True
    if pat.endswith("/**"):
        return match(rel, pat[:-3]) or any(match("/".join(rel.split("/")[:k]), pat[:-3]) for k in range(1, rel.count("/") + 1))
    return False


def input_spec(ds: str) -> dict:
    e = get(ds)
    return dict(include=_globs(e.get("input_files")), exclude=_globs(e.get("input_exclude")), row_filter=e.get("row_filter") or "")


def route(ds: str, has_adapter: bool) -> tuple[str, str]:
    """Stage 2 경로: (path, 이유). path = traj (B · G) | generic (N) | generic_s (N, N6 뺌) | skip_x | skip_pending | hold_adapter (T, adapter 없음)
    미분류는 예전처럼: adapter 가 있으면 traj, 없으면 호출한 쪽이 정한다 ("auto")."""
    t = type_of(ds)
    if t == "X":
        return "skip_x", "범위 밖 (X): " + (get(ds).get("role") or "")
    if t == "pending":
        return "skip_pending", "분류 보류: " + (get(ds).get("role") or "") + (" — " + get(ds)["next_step"] if get(ds).get("next_step") else "")
    if t == "E":
        return "generic", "E (환경): N 규칙"
    if t == "S":
        return "generic_s", "S (보조): N 규칙 중 무결성만 (N6 환경 없음 감점 안 씀)"
    if t == "T":
        # 12/28 Phase 2 (RULE_V2): 미지원 T 에 N 등급을 대신 주지 않는다 → 평가 보류 (adapter 필요). 품질 drop 아님
        return ("traj", "T: adapter") if has_adapter else ("hold_adapter", "T 인데 adapter 없음 → 평가 보류 (adapter 필요). N 규칙으로 대신 채점하지 않음")
    return ("traj", "미분류: adapter 있음") if has_adapter else ("auto", "미분류: 예전 경로 (자동 추정)")


_UNIT = re.compile(r"^(file|field):(.+?)=(T|E|S|X|pending)$")


def unit_type(ds: str, row: dict | None = None, rel_file: str = "") -> str:
    """혼합 데이터셋: 행 · 파일 단위 유형. units 가 없으면 데이터셋 유형."""
    e = get(ds)
    for part in [x.strip() for x in (e.get("units") or "").split(";") if x.strip()]:
        if part.startswith("*="):
            return part[2:]
        m = _UNIT.match(part)
        if not m:
            continue
        kind, cond, t = m.groups()
        if kind == "file" and any(match(rel_file, g) for g in cond.split("|")):
            return t
        if kind == "field" and isinstance(row, dict) and "~" in cond:
            col, rx = cond.split("~", 1)
            v = row.get(col)
            if v is not None and re.search(rx, v if isinstance(v, str) else str(v)):
                return t
    return e["type"]

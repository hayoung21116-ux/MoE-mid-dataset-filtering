"""Rule v2 (Phase 2, 12/28 RULE_V2.md): 객관적으로 확인되는 구조적 학습 오류만 검사한다. 의미 판단은 Judge v2 로 넘긴다.

검사 하나 = check 레코드 (rule · check · aspect · status · severity · issue_id · evidence · required · delegated).
  status    pass | fail | not_applicable | missing_evidence | parser_error
  severity  warning (0점) | minor | moderate | major | critical (critical = drop, 복구 불가능이 확인될 때만)
  aspect    Integrity · Validity · Grounding · Consistency · Repetition · Usability (사람이 보는 상위 관점 6개)
점수 = start − Σ (issue_id 마다 가장 큰 감점 한 번). 0 아래로 안 내려간다. 필수 검사가 모두 끝나야 등급 (A/B/C), 하나라도
missing_evidence · parser_error 면 grade=null · status=hold · 사유. 적용 가능한 필수 검사가 0개면 hold (근거 없이 A 를 만들지 않음).
출처 성공 · 실패 · reward 는 labels (metadata) 로만 남기고 점수에 쓰지 않는다. 개인정보 · 중복 · 오염은 eligibility 로 따로.

점수 · 경계는 eval_config.json 에서만 바꾼다. `rescore` 는 저장된 check 로 다시 집계한다 (검사를 다시 돌리지 않음).

    python scripts/rules_v2.py score --stage1 runs/1218-0900/stage1/stage1_gates.json --out runs/rule-v2-1228 --sample 200
    python scripts/rules_v2.py score --stage1 ... --out ... --only magicgh/MT-Mind2Web --limit 20
    python scripts/rules_v2.py rescore --run runs/rule-v2-1228 --config my_config.json --out runs/rule-v2-1228-alt
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import logging
import random
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import action_parse as ap  # noqa: E402
import data_loader as dl  # noqa: E402
import dataset_types as dty  # noqa: E402
import eval_units as eu  # noqa: E402
import row_rules_sim as rr  # noqa: E402

log = logging.getLogger("rules_v2")
SCHEMA = "rule.v2"
CONFIG = Path(__file__).with_name("eval_config.json")
ASPECTS = ("Integrity", "Validity", "Grounding", "Consistency", "Repetition", "Usability")
GRADES = ("A", "B", "C", "drop")

# 규칙 대장: 예전 ID 를 유지해 예전 로그와 비교한다. status = active | metadata | eligibility | diagnostic | moved | deprecated
REGISTRY = {
    "B1": dict(g="G1", aspect="Validity", status="active", v2="형식별 parser (JSON · 함수 · bracket · Mind2Web · 좌표 · 자연어 · tool call) 로 동사 · 필수 인자. 미지원 형식 = parser_error (보류). 실행 계약이 선언된 경우만 형식 위반 감점", v1="정해진 정규식 하나에 안 맞으면 치명"),
    "B2": dict(g="G2", aspect="Grounding", status="active", v2="같은 ID 체계 · 시점에서 대상 확인. 잘린 관찰의 ID 없음 = 근거 부족. 체계가 없으면 Judge 위임. 대상 부재는 obs_complete 일 때만 중대", v1="ID 없음 = 치명, 닫는 html 태그로 잘림 판단"),
    "B2-b": dict(g="G3", aspect="Grounding", status="active", v2="역할 · 행동 호환 (StaticText · 아이콘 · 부모 click 허용). 불일치는 경미", v1="-20"),
    "G4": dict(aspect="Grounding", status="active", v2="pixel · normalized · bbox 구분, 반열린 경계, swipe. 체계 불명 = 보류. 작은 버튼은 결함 아님"),
    "B3": dict(g="G8", aspect="Usability", status="metadata", v2="성공 · 실패 · reward · 재라벨은 labels 로. 점수 없음", v1="실패 -20, 무작위 행동 치명"),
    "B4": dict(g="G9", aspect="Repetition", status="active", v2="(동사, 대상 id, 대상 글, 인자) 와 상태 (관찰) 가 같은 무진행 반복만 그 구간 감점. 같은 표기 · 다른 대상은 반복 아님", v1="같은 action 문자열 3번 = 치명"),
    "B5": dict(g="G10", aspect="Consistency", status="active", v2="episode 경계 · 순서 · 종료 뒤 행동 · history 연결. 발췌 · 단일 step 은 전체 연결성 요구 안 함"),
    "B6": dict(g="G11", aspect="Consistency", status="diagnostic", v2="오류 · 팝업 화면과 복구 후보 기록 (감점 없음). 객관적 루프는 B4 에서 한 번만"),
    "B7": dict(g="G5", aspect="Usability", status="active", v2="관찰 있음 (UI tree · 글 · 이미지 참조 · inline). placeholder 만이면 근거 부족"),
    "B8": dict(g="G6", aspect="Usability", status="diagnostic", v2="길이는 통계만 (tokenizer 통계는 분석 단계). 길이 단독 감점 없음", alias=["N3", "N11"]),
    "G7": dict(aspect="Consistency", status="moved", v2="좌표 history 복원은 adapter 검증으로 이동 (원형 좌표 보존)"),
    "B9": dict(g="G12", aspect="Usability", status="active", v2="목표 손상 · placeholder · 스팸 · 문자 손상만. 단어 수 · 영어 사전 · 고유명사로 감점 안 함", v1="모르는 단어 비율 · 기호 수로 감점"),
    "B10": dict(aspect="Usability", status="eligibility", v2="평가 오염 → eligibility (contamination). 품질 점수 아님"),
    "B11": dict(aspect="Integrity", status="eligibility", v2="템플릿 token 누출 → 처리 단계 표시 (template_token). 품질 점수 아님"),
    "B12": dict(aspect="Usability", status="eligibility", v2="개인정보 후보 → eligibility (pii_candidate). 품질 점수 아님"),
    "B13": dict(g="G13", aspect="Usability", status="eligibility", v2="완전 중복 · 파생본 묶음 → selection (canonical/duplicate). 품질은 유지", alias=["N5", "N9"]),
    "N1": dict(aspect="Usability", status="active", v2="E 역할별 필수 근거 (raw 원문 · pair 양쪽 · annotation 원자료+주석 · qa 화면+질문+답). 추출 실패 = 근거 부족", alias=["N2", "N4"]),
    "N2": dict(aspect="Integrity", status="active", v2="문자 손상 (대체 문자 · mojibake) 이 정보를 파괴한 정도"),
    "N4": dict(aspect="Integrity", status="active", v2="제어 문자 · 바이너리 쓰레기"),
    "N6": dict(aspect="Usability", status="deprecated", v2="일괄 환경 부재 감점 폐지 (12/28). E 역할별 필수 근거 (N1) 로 대체", v1="환경 없음 -20"),
    "N7": dict(aspect="Integrity", status="diagnostic", v2="의도적 fragment · 축약 · SVG · script 는 손상 아님. 비율은 진단용", alias=["N8"]),
    "N10": dict(aspect="Validity", status="active", v2="추출 · 보존 목적 (preserve_check) 에만: 원문에 없는 숫자 → 검토 표식 (경미). 번역 · 요약 · 추론 QA 에는 안 씀"),
    "V1": dict(aspect="Validity", status="active", v2="T/evaluation: 후보 · 평가값 · 척도. 후보 행동이 틀린 것은 오류 아님. 척도 미상 = 근거 부족"),
    "V2": dict(aspect="Consistency", status="active", v2="T/next_state: 상태 · 행동 · 결과가 모두 있는지 (의미 대응은 Judge)"),
}
TEXT_INPUT = rr.TEXT_INPUT | {"input", "textarea", "edittext", "autocompletetextview", "searchbox", "combobox", "textfield", "text field"}
GOAL_PLACEHOLDER = re.compile(r"(?i)^\s*(\{[\w .-]*\}|<[\w .-]*>|\[[\w .-]*\]|todo|tbd|n/?a|none|null|undefined|lorem ipsum.*|x{3,}|\?+|-+)\s*$")
TRUNC_MARK = re.compile(r"(\.\.\.|…|\[truncated\]|<\|im_omitted\|>|\(truncated\)|\[\.\.\.\])\s*$|truncated", re.I)
MOJI = re.compile(r"\ufffd|Ã.|â€|Â[\s\xa0]")
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
REF_ID = re.compile(r"\[ref=(e\d+)\]|\bref=['\"]?(e\d+)")
TAG_OPEN = re.compile(r"<(\w+)")
BACKEND_ID = re.compile(r"backend_node_id=['\"]?(\d+)")
NEEDS_TARGET = {"click", "type", "select", "hover", "long_press"}


def load_config(path: Path | None = None) -> dict:
    cfg = json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    cfg["_hash"] = hashlib.sha1(json.dumps({k: v for k, v in cfg.items() if not k.startswith("_")}, sort_keys=True).encode()).hexdigest()[:10]
    return cfg


def rid(base: str, ctx: dict) -> str:
    """browser 는 B, GUI (android · desktop) 는 대응하는 G ID (같은 검사)."""
    g = REGISTRY.get(base, {}).get("g")
    return g if g and ctx.get("platform") in ("android", "desktop") else base


def chk(rule, check, status, severity=None, issue=None, evidence="", required=False, delegated=None, scope="step"):
    aspect = REGISTRY.get(rule, REGISTRY.get(_base(rule), {})).get("aspect", "Usability")
    return dict(rule=rule, check=check, aspect=aspect, status=status, severity=severity if status == "fail" or severity == "warning" else None,
                issue_id=issue, evidence=str(evidence)[:240], required=required, delegated=delegated, scope=scope)


def _base(rule: str) -> str:
    for k, v in REGISTRY.items():
        if v.get("g") == rule:
            return k
    return rule


# --------------------------------------------------------------------------- 공통 검사 함수

def text_damage(text: str, cfg: dict) -> tuple[str | None, str]:
    """(severity | None, 근거). 대체 문자 · mojibake 비율. 짧은 정상 글 · 다국어 · 코드는 그대로 통과."""
    t = text or ""
    if len(t) < 20:
        return None, ""
    bad = len(MOJI.findall(t))
    ctrl = len(CTRL.findall(t))
    th = cfg["rule"]["mojibake"]
    r = bad / max(1, len(t) / 10)   # 10자당 손상 표식
    if ctrl / len(t) > 0.3:
        return "major", f"제어 문자 {ctrl}/{len(t)}"
    if r >= th["major"]:
        return "major", f"문자 손상 표식 {bad}개 ({len(t)}자)"
    if r >= th["moderate"]:
        return "moderate", f"문자 손상 표식 {bad}개 ({len(t)}자)"
    return None, ""


def goal_check(u: dict, ctx: dict, cfg: dict) -> list[dict]:
    R = rid("B9", ctx)
    g = (u.get("instruction") or "").strip()
    if not g:
        return [chk(R, "goal_present", "missing_evidence", evidence="목표 글 없음 (원본이 비었는지 추출 실패인지는 adapter 검증에서)", required=True)]
    out = []
    if GOAL_PLACEHOLDER.match(g):
        out.append(chk(R, "goal_placeholder", "fail", "major", "goal_placeholder", g[:80], required=True))
    elif re.search(r"(\b\S+\b)(?:\s+\1){%d,}" % (cfg["rule"]["spam_repeat"] - 1), g):
        out.append(chk(R, "goal_spam", "fail", "major", "goal_spam", g[:80], required=True))
    else:
        out.append(chk(R, "goal_present", "pass", required=True))
    sev, why = text_damage(g, cfg)
    if sev:
        out.append(chk("N2", "goal_text_damage", "fail", sev, "text_damage:goal", why))
    if rr.FOREIGN_TOKEN.search(g):
        out.append(chk("B11", "template_token", "pass", "warning", "template_token", rr.FOREIGN_TOKEN.search(g).group(0)))
    return out


def obs_check(u: dict, ctx: dict) -> list[dict]:
    R = rid("B7", ctx)
    o = (u.get("obs") or "").strip()
    if o and not rr.PLACEHOLDER.match(o):
        return [chk(R, "observation_present", "pass", required=True)]
    if u.get("images"):
        return [chk(R, "observation_present", "pass", evidence="이미지 참조: " + str(u["images"][0])[:80], required=True)]
    why = "관찰이 placeholder 뿐 (" + o[:40] + ")" if o else "관찰 없음 (화면 · 트리 · 이미지 참조 모두 없음)"
    return [chk(R, "observation_present", "missing_evidence", evidence=why, required=True)]


JSON_ID = re.compile(r'\{\s*"id"\s*:\s*"?([\w-]+)"?\s*,\s*"(?:type|role|tag)"\s*:\s*"([^"]*)"')


def obs_ids(obs: str) -> dict[str, str]:
    """관찰 안의 대상 ID → 역할. AX [12] · HTML id="12" · backend_node_id · Playwright ref=e5 · view hierarchy index."""
    ids = {k: v[0] for k, v in rr.ax_nodes(obs).items()}
    ids.update({k: v[0] for k, v in rr.html_nodes(obs).items()})
    for m in BACKEND_ID.finditer(obs):
        # 12/29: 예전엔 id 마다 앞부분 전체를 정규식으로 다시 훑어 (O(n²) 이상) 큰 HTML (MT-Mind2Web) 하나에 수 시간. 마지막 '<' 만 본다
        lt = obs.rfind("<", 0, m.start())
        tag = TAG_OPEN.match(obs, lt) if lt >= 0 and obs.find(">", lt, m.start()) < 0 else None
        ids.setdefault(m.group(1), tag.group(1) if tag else "")
    for m in REF_ID.finditer(obs):
        ids.setdefault(m.group(1) or m.group(2), "")
    for m in re.finditer(r"(?m)^\s*(\d+)\t(\w+)", obs):   # 탭 표 (a11y 표 · AitZ ui 목록)
        ids.setdefault(m.group(1), m.group(2))
    for m in JSON_ID.finditer(obs):   # 12/30 webagent-dom: DOM 이 JSON 목록 {"id": 24792, "type": "combobox", ...}
        ids.setdefault(m.group(1), m.group(2))
    return ids


def truncated(obs: str, aid: str, ids: dict) -> bool:
    tail = obs.rstrip()[-200:]
    if TRUNC_MARK.search(tail):
        return True
    nums = [int(k) for k in ids if k.isdigit()]
    return bool(nums) and aid.isdigit() and int(aid) > max(nums)


def coord_check(p: dict, u: dict, ctx: dict) -> dict:
    co = p.get("coords") or []
    meta = u.get("meta") or {}
    system = meta.get("coord_system") or p.get("coord_system")
    if system not in ("normalized", "pixel"):
        system = p.get("coord_system")
    if system == "unknown" or not co:
        return chk("G4", "coordinate_system", "missing_evidence", evidence=f"좌표 체계 불명: {co}", required=True)
    if p.get("format") == "bbox" or (len(co) == 4 and p.get("verb") not in ("swipe", "drag")):
        if not (co[0] < co[2] and co[1] < co[3]):
            return chk("G4", "bbox_valid", "fail", "moderate", "bbox_invalid", f"bbox {co}", required=True)
    pts = [co[i:i + 2] for i in range(0, len(co) - 1, 2)]
    if system == "normalized":
        bad = [q for q in pts if not all(0 <= x <= 1 for x in q)]
        if bad:
            return chk("G4", "coordinate_range", "fail", "moderate", "coord_out_of_range", f"정규화 좌표 범위 밖 {bad[0]}", required=True)
        return chk("G4", "coordinate_range", "pass", required=True, delegated="judge")
    w, h = meta.get("screen_w"), meta.get("screen_h")
    try:
        w, h = float(w), float(h)
    except (TypeError, ValueError):
        return chk("G4", "coordinate_range", "not_applicable", evidence="화면 크기 미상: 범위는 확인 못 함, 대상 의미는 Judge", delegated="judge")
    bad = [q for q in pts if not (0 <= q[0] < w and 0 <= q[1] < h)]   # 반열린 경계
    if bad:
        return chk("G4", "coordinate_range", "fail", "moderate", "coord_out_of_range", f"{bad[0]} (화면 {w:.0f}×{h:.0f})", required=True)
    return chk("G4", "coordinate_range", "pass", required=True, delegated="judge")


def action_checks(u: dict, ctx: dict) -> tuple[list[dict], dict | None]:
    R1, R2, R3 = rid("B1", ctx), rid("B2", ctx), rid("B2-b", ctx)
    text = u.get("action_text") or ""
    if not text.strip():
        return [chk(R1, "action_present", "missing_evidence", evidence="출력 (action) 없음", required=True)], None
    p = ap.parse(text, ctx.get("action_format"))
    if p["status"] != "parsed":
        return [chk(R1, "action_parse", "parser_error", evidence="미지원 형식 (보류, 감점 아님): " + text.strip()[-100:], required=True)], p
    out = []
    verb, tgt, args = p["verb"], p.get("target") or {}, p.get("args") or {}
    if tgt.get("choice"):   # 12/30 객관식: 보기 글자 → 관찰의 보기 목록에서 요소 (`E. <a id=3> Men's …`)
        line = re.search(rf"(?m)^\s*{re.escape(tgt['choice'])}\.\s*(.+?)\s*$", u.get("obs") or "")
        if line and re.match(r"(?i)none of the above", line.group(1)):
            return [chk(R1, "action_parse", "pass", evidence=f"choice:{tgt['choice']} = None of the above", required=True),
                    chk(R2, "target_link", "not_applicable", evidence="'None of the above' 선택: 대상 없는 답")], p
        if line:
            idm = re.search(r"\bid=[\"']?(\w+)", line.group(1))
            tgt = dict(tgt, id=idm.group(1) if idm else None, text=re.sub(r"<[^>]+>", " ", line.group(1)).strip()[:120])
        else:
            return [chk(R1, "action_args", "fail", "moderate", "choice_absent", f"보기 {tgt['choice']} 가 관찰의 보기 목록에 없음", required=True)], p
    contract = ctx.get("action_contract")
    if contract and not re.fullmatch(contract, text.strip(), re.S):
        out.append(chk(R1, "action_contract", "fail", "minor", "contract_violation", "선언된 실행 계약과 다름: " + text.strip()[-80:], required=True))
    has_target = bool(tgt.get("id") or tgt.get("text") or tgt.get("role") or p.get("coords") or (u.get("meta") or {}).get("target_id"))
    if verb in NEEDS_TARGET and not has_target:
        out.append(chk(R1, "action_args", "fail", "moderate", "missing_target", f"{verb} 의 대상 없음: {text.strip()[-80:]}", required=True))
    elif verb == "type" and not (args.get("text") or args.get("value") or args.get("keys")):
        out.append(chk(R1, "action_args", "fail", "moderate", "missing_arg_text", f"type 의 입력값 없음: {text.strip()[-80:]}", required=True))
    elif verb == "goto" and not (args.get("url") or args.get("value") or args.get("text")):
        out.append(chk(R1, "action_args", "fail", "moderate", "missing_arg_url", text.strip()[-80:], required=True))
    else:
        out.append(chk(R1, "action_parse", "pass", evidence=f"{p['format']}:{verb}", required=True))
    # 대상 연결 (완료 · 대기 · 이동 · 키 · scroll 은 생략)
    if verb not in NEEDS_TARGET:
        out.append(chk(R2, "target_link", "not_applicable", evidence=f"{verb}: 대상 없는 행동"))
        return out, p
    obs = u.get("obs") or ""
    aid = str(tgt.get("id") or (u.get("meta") or {}).get("target_id") or "").strip()
    if aid:
        ids = obs_ids(obs)
        if not ids:
            out.append(chk(R2, "target_link", "not_applicable", evidence="관찰에 같은 ID 체계가 없음 → 의미 연결은 Judge", delegated="judge"))
        elif aid in ids:
            role = (ids[aid] or "").lower()
            if verb == "type" and role and role not in {r.lower() for r in TEXT_INPUT} and role not in ("div", "span", "generic", "p", "td", ""):
                out.append(chk(R3, "role_compat", "fail", "minor", "role_mismatch", f"type → [{aid}] {ids[aid]}", required=True))
            else:
                out.append(chk(R2, "target_link", "pass", evidence=f"[{aid}] {ids[aid]}", required=True))
        elif truncated(obs, aid, ids):
            out.append(chk(R2, "target_link", "missing_evidence", evidence=f"[{aid}] 없음, 관찰이 잘림 → 근거 부족", required=True))
        elif ctx.get("obs_complete"):
            out.append(chk(R2, "target_link", "fail", "major", "target_absent", f"[{aid}] 없음 (전체 화면으로 확인된 관찰)", required=True))
        else:
            out.append(chk(R2, "target_link", "fail", "moderate", "target_absent_unverified", f"[{aid}] 없음 (관찰 완전성 미확인)", required=True))
        return out, p
    if p.get("coords"):
        out.append(coord_check(p, u, ctx))
        return out, p
    txt = (tgt.get("text") or "").strip()
    if txt and obs and txt.lower() in obs.lower():
        out.append(chk(R2, "target_link", "pass", evidence=f"대상 글 '{txt[:40]}' 이 관찰에 있음", required=True))
    else:
        out.append(chk(R2, "target_link", "not_applicable", evidence=f"대상 글 '{txt[:40]}' — 의미 연결은 Judge", delegated="judge"))
    return out, p


def evaluation_checks(u: dict, ctx: dict) -> list[dict]:
    meta = u.get("meta") or {}
    out = []
    cand = meta.get("candidate")
    out.append(chk("V1", "candidate_present", "pass" if cand not in (None, "", []) else "missing_evidence",
                   evidence="" if cand not in (None, "", []) else "평가 대상 후보 행동 없음", required=True))
    val = meta.get("value", u.get("output"))
    if val in (None, "", []):
        out.append(chk("V1", "value_present", "missing_evidence", evidence="평가값 없음", required=True))
        return out
    scale = ctx.get("value_scale") or meta.get("scale")
    if not scale:
        out.append(chk("V1", "value_scale", "missing_evidence", evidence="척도 미상 (adapters.json value_scale 필요) — 임의로 만들지 않음", required=True))
        return out
    try:
        x = float(val)
        lo, hi = float(scale[0]), float(scale[1])
        ok = lo <= x <= hi
        out.append(chk("V1", "value_in_scale", "pass" if ok else "fail", None if ok else "major", None if ok else "value_out_of_scale",
                       f"{x} ∉ [{lo}, {hi}]" if not ok else "", required=True))
    except (TypeError, ValueError, IndexError):
        labels = scale if isinstance(scale, list) else []
        ok = str(val) in map(str, labels)
        out.append(chk("V1", "value_in_scale", "pass" if ok else "fail", None if ok else "major", None if ok else "value_out_of_scale",
                       f"{val} ∉ {labels}" if not ok else "", required=True))
    return out


def next_state_checks(u: dict) -> list[dict]:
    meta = u.get("meta") or {}
    act = (u.get("action_text") or "").strip() or (u.get("history") or [""])[-1] or meta.get("prev_actions")
    out = [chk("V2", "action_present", "pass" if act else "missing_evidence", evidence="" if act else "전이의 행동 없음", required=True),
           chk("V2", "result_present", "pass" if (u.get("output") or "").strip() else "missing_evidence",
               evidence="" if (u.get("output") or "").strip() else "예측된 다음 상태 (출력) 없음", required=True)]
    return out


def step_checks(u: dict, ctx: dict, cfg: dict) -> tuple[list[dict], dict | None]:
    if u.get("hold"):
        st = "parser_error" if u.get("adapt_error") else "missing_evidence"
        return [chk("B7", "adapter", st, evidence=u["hold"], required=True)], None
    tt = ctx["target_type"]
    C = goal_check(u, ctx, cfg) if tt in ("action", "evaluation") else []
    C += obs_check(u, ctx)
    parsed = None
    if tt == "action":
        A, parsed = action_checks(u, ctx)
        C += A
    elif tt == "evaluation":
        C += evaluation_checks(u, ctx)
    elif tt == "next_state":
        C += next_state_checks(u)
    else:
        C.append(chk("B1", "target_role", "not_applicable", evidence=f"target_type={tt}: action 검사 안 함"))
    sev, why = text_damage(u.get("obs") or "", cfg)
    if sev:
        C.append(chk("N2", "obs_text_damage", "fail", sev, "text_damage:obs", why))
    if rr.ERROR_PAT.search((u.get("obs") or "")[:5000]):
        C.append(chk(rid("B6", ctx), "error_screen", "pass", "warning", "error_screen", rr.ERROR_PAT.search(u["obs"][:5000]).group(0)[:80]))
    if u.get("labels"):
        C.append(chk(rid("B3", ctx), "source_labels", "not_applicable", evidence="출처 라벨은 metadata: " + json.dumps(u["labels"], ensure_ascii=False)[:120]))
    return C, parsed


def e_checks(u: dict, ctx: dict, cfg: dict) -> list[dict]:
    role = u.get("e_role") or "raw"
    has_img = bool(u.get("images"))
    src, outp, q, a = [(u.get(k) or "").strip() for k in ("source", "output", "question", "answer")]
    need = {"raw": [("source", src or "\n".join(u.get("texts", {}).values()).strip())],
            "pair": [("source", src), ("output", outp)],
            "annotation": [("source", src or ("<image>" if has_img else "")), ("output", outp)],
            "qa": [("source", src or ("<image>" if has_img else "")), ("question", q), ("answer", a)]}[role]
    C = []
    for name, v in need:
        if v:
            C.append(chk("N1", f"{role}:{name}", "pass", required=True))
        else:
            how = (u.get("fields_found") or {}).get(name)
            C.append(chk("N1", f"{role}:{name}", "missing_evidence", required=True,
                         evidence=f"{role} 의 {name} 없음" + ("" if how else " (열 역할 미확인 → adapters.json e_fields 필요)")))
    for name, v in need:
        sev, why = text_damage(v, cfg)
        if sev:
            C.append(chk("N2", f"{name}_text_damage", "fail", sev, f"text_damage:{name}", why))
    if role in ("pair",) and (rr.ADAPTERS.get(u["dataset"]) or {}).get("preserve_check") and src and outp:
        nums = set(re.findall(r"\d{2,}(?:[.,]\d+)?", outp)) - set(re.findall(r"\d{2,}(?:[.,]\d+)?", src))
        C.append(chk("N10", "numbers_preserved", "fail" if nums else "pass", "minor" if nums else None, "number_not_in_source" if nums else None,
                     ", ".join(sorted(nums)[:5])))
    return C


# --------------------------------------------------------------------------- 점수

def score_checks(C: list[dict], cfg: dict) -> dict:
    pts = cfg["rule"]["severity_points"]
    req = [c for c in C if c["required"]]
    applicable = [c for c in req if c["status"] != "not_applicable"]
    missing = [c for c in applicable if c["status"] in ("missing_evidence", "parser_error")]
    worst = {}
    crit = []
    for c in C:
        if c["status"] != "fail" or not c.get("severity"):
            continue
        if c["severity"] == "critical":
            crit.append(c)
            continue
        key = c.get("issue_id") or f"{c['rule']}:{c['check']}"
        worst[key] = max(worst.get(key, 0), pts.get(c["severity"], 0))
    score = max(0, cfg["rule"]["start"] - sum(worst.values()))
    reasons = [f"{c['rule']}.{c['check']}: {c['evidence']}" for c in missing]
    if not applicable:
        reasons.append("적용 가능한 필수 검사가 없음 (근거 없이 A 를 주지 않음)")
    res = dict(required=dict(applicable=len(applicable), done=len(applicable) - len(missing), missing=reasons),
               issues=[dict(issue_id=k, points=v) for k, v in sorted(worst.items())], score_raw=score)
    if missing or not applicable:
        res.update(status="hold", grade=None, score=None, hold_reasons=reasons)
    elif crit:
        res.update(status="graded", grade="drop", score=0, drop_reason="; ".join(c["evidence"] for c in crit))
    else:
        res.update(status="graded", grade=grade_of(score, cfg["grade_bounds"]), score=score)
    return res


def grade_of(score: float, bounds: dict) -> str:
    return "A" if score >= bounds["A"] else "B" if score >= bounds["B"] else "C"


# --------------------------------------------------------------------------- episode

def episode_eval(L: list[dict], parsed: dict, ctx: dict, cfg: dict, complete: bool) -> tuple[dict, dict]:
    """L = 한 episode 의 step 레코드 (순서대로). 반환: (step 별 추가 check, episode 레코드)."""
    extra = collections.defaultdict(list)
    ep_checks = []
    keys, states = [], []
    for r in L:
        p = parsed.get(r["step_uid"])
        keys.append(ap.norm_key(p) if p else None)
        states.append(hashlib.sha1((r.get("_obs") or "").encode()).hexdigest() if r.get("_obs") else None)
    # B4/G9 무진행 반복: 같은 행동 key + 같은 상태가 연속 repeat_min_run 번 이상일 때 2번째 뒤부터 그 구간만
    R4 = rid("B4", ctx)
    k = 0
    while k < len(L):
        j = k
        while j + 1 < len(L) and keys[j + 1] is not None and keys[j + 1] == keys[k] and states[j + 1] is not None and states[j + 1] == states[k]:
            j += 1
        run = j - k + 1
        if keys[k] is not None and run >= cfg["rule"]["repeat_min_run"] and keys[k][0] not in ("wait",):
            sev = "minor" if keys[k][0] == "scroll" else "moderate"
            for t in range(k + 2, j + 1):
                extra[L[t]["step_uid"]].append(chk(R4, "no_progress_repeat", "fail", sev, f"repeat:{L[k]['step_uid']}",
                                                   f"같은 행동 · 같은 화면 {run}번: {str(keys[k])[:80]}", scope="span"))
        elif keys[k] is not None and run == 2:
            extra[L[j]["step_uid"]].append(chk(R4, "retry", "pass", "warning", f"retry:{L[k]['step_uid']}", "같은 행동 · 같은 화면 2번 (재시도)", scope="span"))
        k = j + 1
    # B5/G10: 종료 뒤 행동, 순서 중복
    R5 = rid("B5", ctx)
    stop_at = next((i for i, key in enumerate(keys) if key and key[0] == "stop"), None)
    if stop_at is not None and stop_at < len(L) - 1:
        ep_checks.append(chk(R5, "action_after_stop", "fail", "moderate", "action_after_stop",
                             f"종료 (step {stop_at}) 뒤 행동 {len(L) - 1 - stop_at}개", scope="episode"))
    idxs = [r.get("step_index") for r in L if r.get("step_index") is not None]
    if len(idxs) != len(set(idxs)):
        ep_checks.append(chk(R5, "duplicate_step_index", "pass", "warning", "duplicate_step_index", "같은 step 번호가 두 번 이상 (대안 후보 · 변형일 수 있음, 연결하지 않음)", scope="episode"))
    # history 연결 (history 가 있는 경우만, 발췌 허용: 다른 비율이 절반 넘을 때만 경미)
    mism = tot = 0
    for i in range(1, len(L)):
        h, prev = L[i].get("_history") or [], (L[i - 1].get("_action") or "").strip()
        if h and prev:
            tot += 1
            mism += ap.norm_key(ap.parse(h[-1])) != ap.norm_key(ap.parse(prev)) and h[-1].strip() != prev
    if tot >= 2 and mism / tot > 0.5:
        ep_checks.append(chk(R5, "history_link", "fail", "minor", "history_mismatch", f"history 의 마지막 행동이 직전 step 과 다름 {mism}/{tot}", scope="episode"))
    # 복구 후보 (B6): 오류 화면 뒤 다른 행동
    rec = []
    for i, r in enumerate(L[:-1]):
        if any(c["check"] == "error_screen" for c in r["checks"]) and keys[i + 1] != keys[i]:
            rec.append([r["step_uid"], L[i + 1]["step_uid"]])
    return extra, dict(ep_checks=ep_checks, recovery_pairs=rec, complete=complete)


def episode_record(ep_uid: str, L: list[dict], info: dict, cfg: dict) -> dict:
    n = len(L)
    held = [r for r in L if r["status"] == "hold"]
    base = dict(schema=SCHEMA, unit="episode", episode_uid=ep_uid, dataset=L[0]["dataset"], kind="T", n_steps=n,
                step_uids=[r["step_uid"] for r in L], step_grades=dict(collections.Counter(r["grade"] or "hold" for r in L)),
                checks=info["ep_checks"], recovery_pairs=info["recovery_pairs"], complete=info["complete"],
                defect_steps=[r["step_uid"] for r in L if r.get("issues")], rule_version=cfg["rule"]["version"], config_hash=cfg["_hash"])
    return dict(base, **episode_score(L, info["ep_checks"], info["complete"], cfg))


def episode_score(L: list[dict], ep_checks: list[dict], complete: bool, cfg: dict) -> dict:
    held = [r for r in L if r["status"] == "hold"]
    if not complete:
        return dict(status="excerpt", grade=None, score=None, hold_reasons=["발췌 (episode 전체가 표본에 없음): step 만 확정"])
    if held:
        return dict(status="hold", grade=None, score=None, hold_reasons=[f"필수 step {len(held)}개 보류"])
    pts = cfg["rule"]["episode_link_points"]
    worst = {}
    for c in ep_checks:
        if c["status"] == "fail" and c.get("severity") in pts:
            worst[c["issue_id"]] = max(worst.get(c["issue_id"], 0), pts[c["severity"]])
    vals = [0 if r["grade"] == "drop" else r["score"] for r in L]
    if all(r["grade"] == "drop" for r in L):
        return dict(status="graded", grade="drop", score=0)
    sc = max(0.0, statistics.mean(vals) - sum(worst.values()))
    return dict(status="graded", grade=grade_of(sc, cfg["grade_bounds"]), score=round(sc, 2), link_points=sum(worst.values()))


# --------------------------------------------------------------------------- eligibility (품질과 분리)

def pii_reasons(text: str) -> list[str]:
    out = []
    for m in rr.EMAIL.finditer(text[:20000]):
        e = m.group(0)
        if not rr.FAKE_EMAIL.search(e) and not rr.ROLE_EMAIL.search(e):
            out.append("pii_candidate:email")
            break
    m = rr.PASSWORD.search(text[:20000])
    if m and m.group(1).lower() not in rr.PW_STOP:
        out.append("pii_candidate:password")
    if any(rr.luhn(c.group(0)) for c in rr.CARD.finditer(text[:20000])):
        out.append("pii_candidate:card")
    return out


def eligibility(units: list[dict], state: dict | None = None) -> dict[str, dict]:
    """state: 데이터셋 하나를 조각으로 나눠 볼 때 (12/30) 앞 조각의 중복 기록을 이어받는다. near 키는 hash 로 줄여 둔다 (메모리)."""
    state = {} if state is None else state
    seen, near = state.setdefault("seen", {}), state.setdefault("near", {})
    out = {}
    for u in units:
        text = " ".join(str(u.get(k) or "") for k in ("instruction", "obs", "output", "source", "question", "answer"))
        reasons = pii_reasons(text)
        if rr.FOREIGN_TOKEN.search(text):
            reasons.append("template_token")
        sel = "canonical"
        h = u["input_hash"]
        if h in seen:
            sel = "duplicate"
            reasons.append("duplicate_of:" + seen[h])
        else:
            seen[h] = u["step_uid"]
            nk_ = re.sub(r"\d+", "#", (u.get("instruction") or u.get("source") or "")[:500] + "|" + (u.get("output") or "")[:500]).lower()
            nk = hashlib.blake2b(nk_.encode(), digest_size=12).digest() if nk_.strip("|# ") else None
            if nk is not None and nk in near:
                reasons.append("near_duplicate_candidate:" + near[nk])   # 숫자만 다른 묶음 = 검토 후보 (가격 · 좌표 · ID 차이는 보존)
            if nk is not None:
                near.setdefault(nk, u["step_uid"])
        out[u["step_uid"]] = dict(status="flagged" if reasons else "pending_review", reasons=reasons, selection=sel,
                                  contamination="not_checked", approved=False)
    return out


# --------------------------------------------------------------------------- 데이터셋 하나

def evaluate(ctx: dict, units: list[dict], cfg: dict, complete_episodes: bool = True, elig_state: dict | None = None) -> tuple[list[dict], list[dict]]:
    elig = eligibility(units, elig_state)
    recs, parsed = [], {}
    for u in units:
        if u["kind"] in ("E",):
            C = e_checks(u, ctx, cfg)
        elif u["kind"] == "S":
            C = [c for c in e_checks(dict(u, e_role="raw"), ctx, cfg) if c["rule"] == "N2"]
        else:
            C, p = step_checks(u, ctx, cfg)
            if p:
                parsed[u["step_uid"]] = p
        r = dict(schema=SCHEMA, unit=u["unit"], kind=u["kind"], dataset=u["dataset"], source_uid=u["source_uid"], step_uid=u["step_uid"],
                 episode_uid=u.get("episode_uid"), src_file=u["src_file"], src_pos=u["src_pos"], row_idx=u.get("row_idx"),
                 sub=u.get("sub"), n_sub=u.get("n_sub"), turn_idx=u.get("turn_idx"), act_idx=u.get("act_idx"), step_index=u.get("step_index"),
                 target_type=u.get("target_type"), e_role=u.get("e_role"), input_hash=u["input_hash"], adapter=u.get("adapter"),
                 adapter_hash=u.get("adapter_hash"), rule_version=cfg["rule"]["version"], config_hash=cfg["_hash"],
                 labels=u.get("labels") or {}, eligibility=elig[u["step_uid"]], checks=C,
                 repr=dict(platform=u.get("platform"), obs=u.get("obs_repr"), action=u.get("action_repr"), reasoning=u.get("reasoning_form"),
                           layout=u.get("layout"), target_type=u.get("target_type"), e_role=u.get("e_role")),
                 _obs=u.get("obs") if u["kind"] == "T" else None, _history=u.get("history"), _action=u.get("action_text"))
        recs.append(r)
    eps = collections.defaultdict(list)
    for r in recs:
        if r["episode_uid"]:
            eps[r["episode_uid"]].append(r)
    ep_info = {}
    for ep, L in eps.items():
        if len(L) < 2:
            continue
        L.sort(key=lambda r: (r["step_index"] if r["step_index"] is not None else 1e9, r["sub"] or 0))
        idx = [r["step_index"] for r in L]
        complete = (L[0]["n_sub"] or 1) > 1 or (complete_episodes and all(i is not None for i in idx)
                                                 and sorted(idx) == [idx[0] + k for k in range(len(idx))] and idx[0] in (0, 1))
        extra, info = episode_eval(L, parsed, ctx, cfg, complete)
        for r in L:
            r["checks"] += extra.get(r["step_uid"], [])
        ep_info[ep] = info
    for r in recs:
        if r["kind"] == "S":
            r.update(status="deferred", grade=None, score=None, hold_reasons=["S: 보존 · 평가 유예"],
                     required=dict(applicable=0, done=0, missing=[]), issues=[])
        else:
            r.update(score_checks(r["checks"], cfg))
        r["recovery"] = any(r["step_uid"] in pair for info in ep_info.values() for pair in info["recovery_pairs"])
    ep_recs = [episode_record(ep, eps[ep], info, cfg) for ep, info in ep_info.items()]
    for r in recs:
        for k in ("_obs", "_history", "_action"):
            r.pop(k, None)
    return recs, ep_recs


# --------------------------------------------------------------------------- 읽기 · 표본

def load_rows(entry: dict, limit: int | None, sample: int | None, seed: int, scan_cap: int) -> dict:
    """limit = 앞 N행, sample = 고른 파일 전체에서 reservoir 표본 N행 (scan_cap 행까지 훑음, 앞부분 편향 줄임)."""
    path = Path(entry["path"])
    sp, split, spec = dl.data_files(entry, (rr.ADAPTERS.get(entry["id"]) or {}).get("files"))
    if not split:
        raise RuntimeError("읽을 데이터 파일이 없음 (파일 미확보 또는 형식 미지원)")
    rows, locs, ridx = [], [], []
    rf = spec.get("row_filter", "")
    if sample:
        rng = random.Random(f"{seed}:{entry['id']}")
        res = []
        for i, (rel, pos, r) in enumerate(dl.iter_rows_loc(sp[split], scan_cap, path, rf)):
            item = (i, rel, pos, rr.slim_row(entry["id"], r))
            if len(res) < sample:
                res.append(item)
            else:
                j = rng.randint(0, i)
                if j < sample:
                    res[j] = item
        res.sort(key=lambda x: x[0])
        for i, rel, pos, r in res:
            rows.append(r)
            locs.append((rel, pos))
            ridx.append(i)
        mode = f"reservoir {len(rows)} (seed {seed}, 최대 {scan_cap:,}행 훑음)"
    else:
        for i, (rel, pos, r) in enumerate(dl.iter_rows_loc(sp[split], limit, path, rf)):
            rows.append(rr.slim_row(entry["id"], r))
            locs.append((rel, pos))
            ridx.append(i)
        mode = f"first {limit}" if limit else "all"
    return dict(split=split, rows=rows, locs=locs, row_idx=ridx, mode=mode, input=spec.get("source"))


class SummaryAcc:
    """데이터셋 요약을 조각마다 더해 간다 (12/30: 전체 실행에서 단위를 메모리에 다 들고 있지 않게)."""

    def __init__(self):
        self.g, self.st, self.hold, self.asp, self.elig, self.eps = (collections.Counter() for _ in range(6))
        self.units = self.n_eps = 0

    def add(self, recs, eps):
        self.units += len(recs)
        self.n_eps += len(eps)
        self.g.update(r["grade"] for r in recs if r["status"] == "graded")
        self.st.update(r["status"] for r in recs)
        self.hold.update(re.split(r"[:\s]", h.strip(), maxsplit=1)[0] for r in recs for h in (r.get("hold_reasons") or []))
        self.asp.update(c["aspect"] for r in recs for c in r["checks"] if c["status"] == "fail" and c.get("severity") not in (None, "warning"))
        self.elig.update(x.split(":")[0] for r in recs for x in r["eligibility"]["reasons"])
        self.eps.update(e["status"] for e in eps)

    def summary(self, ctx, extra=None) -> dict:
        return dict(type="dataset", schema=SCHEMA, dataset=ctx["dataset"], dataset_type=ctx["type"], target_type=ctx["target_type"],
                    e_role=ctx.get("e_role"), platform=ctx["platform"], adapter=ctx.get("adapter"), adapter_hash=ctx.get("adapter_hash"),
                    units=self.units, status=dict(self.st), grades={k: self.g.get(k, 0) for k in GRADES}, hold_reasons=dict(self.hold.most_common(8)),
                    fail_aspects=dict(self.asp), eligibility=dict(self.elig), episodes=self.n_eps, episode_status=dict(self.eps), **(extra or {}))


def dataset_summary(ctx, recs, eps, extra=None) -> dict:
    acc = SummaryAcc()
    acc.add(recs, eps)
    return acc.summary(ctx, extra)


_W: dict = {}
PART_NAMES = ("rule_steps.jsonl", "rule_episodes.jsonl", "units.jsonl")


def _row_stream(entry: dict, a):
    """(split, 입력 설명, mode, 행 iterator[(row_idx, rel, pos, row)]). --sample 은 표본을 먼저 다 고른다 (작음).
    전체 · --limit 은 흘려 읽는다 (12/30: 전체를 메모리에 올려 사내 CPU 서버가 멈췄다)."""
    if a.sample:
        LD = load_rows(entry, a.limit, a.sample, a.seed, a.scan_cap)
        return LD["split"], LD["input"], LD["mode"], zip(LD["row_idx"], (l[0] for l in LD["locs"]), (l[1] for l in LD["locs"]), LD["rows"])
    path = Path(entry["path"])
    sp, split, spec = dl.data_files(entry, (rr.ADAPTERS.get(entry["id"]) or {}).get("files"))
    if not split:
        raise RuntimeError("읽을 데이터 파일이 없음 (파일 미확보 또는 형식 미지원)")
    it = ((i, rel, pos, rr.slim_row(entry["id"], r)) for i, (rel, pos, r) in enumerate(dl.iter_rows_loc(sp[split], a.limit, path, spec.get("row_filter", ""))))
    return split, spec.get("source"), (f"first {a.limit}" if a.limit else "all"), it


def _text_size(x, cap: int) -> int:
    """행의 대략 크기 (문자열 길이 합). cap 을 넘으면 멈춘다 (조각 크기 상한용 — 정확할 필요 없음)."""
    n, st = 0, [x]
    while st and n < cap:
        v = st.pop()
        if isinstance(v, str):
            n += len(v)
        elif isinstance(v, dict):
            st.extend(v.values())
        elif isinstance(v, (list, tuple)):
            st.extend(v)
        else:
            n += 8
    return n


def _io_bytes() -> tuple[int, int]:
    """이 프로세스가 지금까지 읽고 쓴 바이트 (/proc/self/io 의 rchar · wchar: 네트워크 볼륨 포함, mmap 읽기는 빠짐). 없으면 (0, 0)."""
    try:
        d = dict(x.split(": ") for x in Path("/proc/self/io").read_text().splitlines())
        return int(d["rchar"]), int(d["wchar"])
    except Exception:
        return 0, 0


def _rss_mb() -> float:
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024   # Linux: KB


def _score_one(item):
    """데이터셋 하나 → (ds, (part 폴더, summary 줄), Judge 결과, 로그). 병렬 (--workers) 일 때 자식 프로세스에서 돈다.
    12/30: 행을 --chunk-rows 씩 읽어 단위 · 규칙 · (파이프라인이면) Judge 요청을 만들고 바로 part 파일에 쓴 뒤 버린다.
    조각은 episode 경계에서 자른다 (마지막 행의 episode 를 다음 조각으로 넘김) — 행이 episode 순서로 붙어 있으면 한 번에 본 것과 같다."""
    ds, v, part = item
    a, cfg = _W["a"], _W["cfg"]
    M = []
    dumps = lambda x: json.dumps(x, ensure_ascii=False, default=str)
    entry = dict(id=ds, path=v.get("path"), split=v.get("split"), category=v.get("category"))
    ctx = eu.context(ds, entry)
    t0 = time.time()
    io0 = _io_bytes()
    if ds in (cfg["rule"].get("exclude_datasets") or []):
        M.append(dumps(dict(type="dataset", dataset=ds, dataset_type=ctx["type"], status={"excluded_rule": 1}, route="excluded_rule",
                            note="eval_config rule.exclude_datasets (원본을 읽지 않음)")))
        return ds, (None, M), None, None
    if ctx["type"] in ("X", "pending"):
        M.append(dumps(dict(type="dataset", dataset=ds, dataset_type=ctx["type"], status={"not_scored": 1}, route=ctx["type"],
                            note="범위 밖 (X)" if ctx["type"] == "X" else "분류 보류")))
        return ds, (None, M), None, None
    if ctx["type"] in ("T", dty.UNCLASSIFIED) and not ctx["supported"]:
        M.append(dumps(dict(type="dataset", dataset=ds, dataset_type=ctx["type"], status={"hold_adapter": 1}, route="hold_adapter",
                            note="T 인데 adapter 없음 → 평가 보류 (N 규칙으로 대신 채점하지 않음)")))
        return ds, (None, M), None, None
    if not entry["path"] or not Path(entry["path"]).exists():
        M.append(dumps(dict(type="dataset", dataset=ds, dataset_type=ctx["type"], status={"missing_files": 1}, note="폴더 없음")))
        return ds, (None, M), None, None
    part.mkdir(parents=True, exist_ok=True)
    F = {n: open(part / n, "w", encoding="utf-8") for n in PART_NAMES}
    acc, est = SummaryAcc(), {}
    tm = collections.Counter()
    n_rows = [0]
    n_chunks = [0]
    split_eps = [0]
    past_eps: set = set()      # 앞 조각에서 끝난 여러 행 episode (뒤에서 또 나오면 원본 행이 episode 순서가 아님)
    scattered = set()
    extra = None
    hook = _W.get("judge_hook")
    if hook:
        extra = hook(ds, entry, None, part)          # 시작 (제외 데이터셋이면 excluded)
    chunk = max(1, a.chunk_rows or 10 ** 12)
    chunk_chars = int((getattr(a, "chunk_mb", 0) or 0) * 1e6) or 10 ** 15

    def process(rows, locs, ridx, final, grow_ok=True):
        """조각 하나. 넘길 (episode 가 이어지는) 행의 수를 돌려준다."""
        t1 = time.time()
        _, units = eu.build(entry, split, rows, locs)
        keep = len(rows)
        if not final and not a.sample:
            row_ep = {}
            for u in units:
                ep = u.get("episode_uid")
                if ep and ep != u["source_uid"]:          # 여러 행에 걸친 episode (한 행 안 episode 는 넘길 필요 없음)
                    row_ep.setdefault((u["src_file"], u["src_pos"]), ep)
            last = row_ep.get(locs[-1])
            if last:
                k = len(rows)
                while k > 0 and row_ep.get(locs[k - 1]) == last:
                    k -= 1
                if k == 0 and grow_ok:                   # 조각 전체가 한 episode: 더 읽는다 (최대 8번)
                    return len(rows)
                if k > 0:
                    keep = k
                else:
                    split_eps[0] += 1                      # episode 가 너무 길어 나눔 (드묾)
        if keep < len(rows):
            kept = set(locs[:keep])
            units = [u for u in units if (u["src_file"], u["src_pos"]) in kept]
        if not a.sample and (n_chunks[0] or not final):
            eps_here = {u["episode_uid"] for u in units if u.get("episode_uid") and u["episode_uid"] != u["source_uid"]}
            scattered.update(eps_here & past_eps)
            past_eps.update(eps_here)
        loc_ix = {l: ridx[i] for i, l in enumerate(locs[:keep])}
        for u in units:
            u["row_idx"] = loc_ix.get((u["src_file"], u["src_pos"]))
        t2 = time.time()
        if hook and not (extra or {}).get("excluded"):   # 12/30 run_pipeline: 같은 단위로 Judge 요청도 (규칙보다 먼저 = prepare 가 다시 만든 단위와 같은 상태)
            hook(ds, entry, units, part)
        recs, eps = evaluate(ctx, units, cfg, complete_episodes=not a.sample, elig_state=est)
        t3 = time.time()
        for r in recs:
            F["rule_steps.jsonl"].write(dumps(r) + "\n")
        for e in eps:
            F["rule_episodes.jsonl"].write(dumps(e) + "\n")
        for u in units:
            F["units.jsonl"].write(dumps(eu.strip_heavy(u)) + "\n")
        acc.add(recs, eps)
        n_rows[0] += keep
        n_chunks[0] += 1
        tm.update(build=t2 - t1, rules=t3 - t2)
        return len(rows) - keep

    try:
        split, inp, mode, stream = _row_stream(entry, a)
        rows, locs, ridx = [], [], []
        at = chunk                                   # 이 행 수가 되면 조각을 처리 (넘긴 행 + chunk)
        size = 0                                     # 이번 조각에 새로 읽은 행의 글자 수
        grows = 0
        tr = time.time()
        for i, rel, pos, r in stream:
            rows.append(r)
            locs.append((rel, pos))
            ridx.append(i)
            if not a.sample:
                size += _text_size(r, chunk_chars)
            if (len(rows) >= at or size >= chunk_chars) and not a.sample:
                tm["read"] += time.time() - tr
                carry = process(rows, locs, ridx, final=False, grow_ok=grows < 8)
                grows = grows + 1 if carry == len(rows) else 0
                rows, locs, ridx = rows[len(rows) - carry:], locs[len(locs) - carry:], ridx[len(ridx) - carry:]
                at = len(rows) + chunk
                size = 0
                tr = time.time()
        tm["read"] += time.time() - tr
        if rows:
            process(rows, locs, ridx, final=True)
    except Exception as e:
        for f in F.values():
            f.close()
        M.append(dumps(dict(type="dataset", dataset=ds, dataset_type=ctx["type"], status={"read_error": 1}, note=f"{type(e).__name__}: {e}"[:300])))
        return ds, (part, M), (hook(ds, entry, "close", part) if hook else None), (logging.WARNING, "[%s] 읽기 실패: %s", ds, e)
    for f in F.values():
        f.close()
    if hook:
        extra = hook(ds, entry, "close", part)
    secs = {k: round(tm[k], 1) for k in ("read", "build", "rules")}
    io1 = _io_bytes()
    io_gb = dict(read=round((io1[0] - io0[0]) / 1e9, 2), write=round((io1[1] - io0[1]) / 1e9, 2))
    sm = acc.summary(ctx, dict(split=split, mode=mode, input=inp, source_rows=n_rows[0], seconds=secs, chunks=n_chunks[0],
                               max_rss_mb=round(_rss_mb()), io_gb=io_gb, **({"episodes_split_by_chunk": split_eps[0]} if split_eps[0] else {}),
                               **({"episodes_not_contiguous": len(scattered)} if scattered else {})))
    M.append(json.dumps(sm, ensure_ascii=False))
    warn = None
    if split_eps[0] or scattered:
        warn = (logging.WARNING, "[%s] 조각 경계에 걸린 episode: 너무 길어 나눔 %d · 원본 행이 episode 순서가 아님 %d — 이 episode 들은 episode 판정이 나뉨 (--chunk-rows · --chunk-mb 를 키우면 줄어듦)",
                ds, split_eps[0], len(scattered))
    info = (logging.INFO, "[%s] %s · 원본 %d → 단위 %d · %s · 보류 %d · episode %d · %.1fs (읽기 %.0f · 단위 %.0f · 규칙 %.0f) · 조각 %d · 메모리 최대 %.0fMB · 입출력 읽기 %.1fGB 쓰기 %.1fGB",
                                  ds, ctx["type"], n_rows[0], acc.units, " ".join(f"{k}{v}" for k, v in sm["grades"].items()), sm["status"].get("hold", 0),
                                  acc.n_eps, time.time() - t0, secs["read"], secs["build"], secs["rules"], n_chunks[0], sm["max_rss_mb"], io_gb["read"], io_gb["write"])
    return ds, (part, M), extra, [info] + ([warn] if warn else [])


def dataset_bytes(entry: dict) -> int:
    """고른 split 의 원본 파일 크기 합 (폴더면 안의 파일 전부). 못 구하면 0."""
    try:
        sp, split, _ = dl.data_files(entry, (rr.ADAPTERS.get(entry["id"]) or {}).get("files"))
        n = 0
        for f in sp.get(split) or []:
            n += sum(x.stat().st_size for x in f.rglob("*") if x.is_file()) if f.is_dir() else f.stat().st_size
        return n
    except Exception:
        return 0


def heavy_datasets(todo, a) -> set:
    """원본 파일 합이 --heavy-gb 이상인 데이터셋 (제외 · 경로 없는 것은 안 셈)."""
    lim = getattr(a, "heavy_gb", 0) or 0
    if lim <= 0:
        return set()
    t0 = time.time()
    out = {}
    for ds, v, _ in todo:
        if not v.get("path") or not Path(v["path"]).exists():
            continue
        gb = dataset_bytes(dict(id=ds, path=v.get("path"), split=v.get("split"), category=v.get("category"))) / 1e9
        if gb >= lim:
            out[ds] = gb
    log.info("큰 데이터셋 (원본 %.0fGB 이상, 하나씩): %d개 %s (크기 재는 데 %.0f초)", lim, len(out),
             " · ".join(f"{k} {v:.0f}GB" for k, v in sorted(out.items(), key=lambda t: -t[1])) or "-", time.time() - t0)
    return set(out)


def cmd_score(a):
    cfg = load_config(a.config)
    rr.load_adapters(candidates=a.candidates)
    if a.types:
        dty.load(a.types)
    g = json.loads(a.stage1.read_text())
    only = set(x.strip() for x in (a.only or "").split(",") if x.strip())
    out = a.out
    if (out / "rule_summary.jsonl").exists() and (out / "rule_summary.jsonl").stat().st_size and not a.overwrite:
        # 12/29: 같은 --out 으로 다시 돌리면 끝난 결과 (rule-v2-1229b, 96 데이터셋) 가 시작하자마자 비워졌다
        raise SystemExit(f"{out} 에 이미 결과가 있음 — 새 폴더를 주거나 --overwrite")
    out.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.FileHandler(out / "rule_v2.log", encoding="utf-8"), logging.StreamHandler()], force=True)
    meta = dict(type="run", schema=SCHEMA, rule_version=cfg["rule"]["version"], config_hash=cfg["_hash"], config=str(a.config or CONFIG),
                stage1=str(a.stage1), at=dt.datetime.now().isoformat(timespec="seconds"), limit=a.limit, sample=a.sample, seed=a.seed,
                candidates=a.candidates)
    (out / "eval_config.snapshot.json").write_text(json.dumps({k: v for k, v in cfg.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
    fs, fe, fu, fsum = (open(out / n, "w", encoding="utf-8") for n in ("rule_steps.jsonl", "rule_episodes.jsonl", "units.jsonl", "rule_summary.jsonl"))
    fsum.write(json.dumps(meta, ensure_ascii=False) + "\n")
    # 12/30: worker 가 데이터셋마다 여기에 직접 쓰고, 부모는 순서대로 이어 붙인 뒤 지운다 (결과를 프로세스 사이로 복사하지 않음).
    # 임시 조각은 로컬 디스크 (TMPDIR) 에 둔다 — 출력 폴더가 공유 볼륨이면 쓰기 · 읽기가 두 번 가지 않게
    import tempfile
    parts = Path(tempfile.mkdtemp(prefix="rules_v2_parts_", dir=getattr(a, "tmp_dir", None)))
    todo = [(ds, v, parts / f"{k:04d}") for k, (ds, v) in enumerate(g.items())
            if not (only and ds not in only) and not (v.get("decision") == "제외" and not a.include_excluded)]
    _W.update(a=a, cfg=cfg)
    pools = []
    if a.workers > 1 and len(todo) > 1:
        import multiprocessing as mp
        # fork: 부모가 읽어 둔 adapter · 분류표를 자식이 그대로 쓴다. 결과는 원래 데이터셋 순서대로 쓴다.
        # 12/30: 큰 데이터셋 (원본 파일 합 --heavy-gb 이상) 은 따로 worker 하나에서 하나씩 (사내 컨테이너는 입출력이 크면 내려간다).
        heavy = heavy_datasets(todo, a)
        ctx_mp = mp.get_context("fork")
        light_pool = ctx_mp.Pool(max(1, a.workers - (1 if heavy else 0)), maxtasksperchild=1)
        heavy_pool = ctx_mp.Pool(1, maxtasksperchild=1) if heavy else None
        pools = [p for p in (light_pool, heavy_pool) if p]
        jobs = [(heavy_pool if it[0] in heavy else light_pool).apply_async(_score_one, (it,)) for it in todo]
        results = (j.get() for j in jobs)
    else:
        results = map(_score_one, todo)
    import shutil
    for ds, (part, summ), extra, msg in results:
        if part and part.exists():
            for f, n in zip((fs, fe, fu), PART_NAMES):
                if (part / n).exists():
                    with open(part / n, encoding="utf-8") as src:
                        shutil.copyfileobj(src, f, 1 << 20)
                    (part / n).unlink()
        for x in summ:
            fsum.write(x + "\n")
        for f in (fs, fe, fu, fsum):
            f.flush()
        for m in ([msg] if msg and not isinstance(msg, list) else msg or []):
            log.log(m[0], *m[1:])
        if _W.get("on_dataset"):   # 12/30 run_pipeline: 데이터셋이 끝날 때마다 (Rule 파일을 쓴 뒤) Judge 요청을 넘긴다
            _W["on_dataset"](ds, extra)
        if part and part.exists():
            shutil.rmtree(part, ignore_errors=True)
    for p in pools:
        p.close()
        p.join()
    for f in (fs, fe, fu, fsum):
        f.close()
    shutil.rmtree(parts, ignore_errors=True)
    log.info("끝: %s (rule_steps · rule_episodes · units · rule_summary)", out)


def read_jsonl(p: Path):
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def cmd_rescore(a):
    """저장된 check 로 다시 집계 (설정만 바꿔서). 검사 · 원본 읽기는 다시 하지 않는다."""
    cfg = load_config(a.config)
    a.out.mkdir(parents=True, exist_ok=True)
    steps = list(read_jsonl(a.run / "rule_steps.jsonl"))
    by = {}
    for r in steps:
        if r["status"] != "deferred":
            r.update(score_checks(r["checks"], cfg))
        r["config_hash"] = cfg["_hash"]
        by[r["step_uid"]] = r
    with open(a.out / "rule_steps.jsonl", "w", encoding="utf-8") as f:
        for r in steps:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    with open(a.out / "rule_episodes.jsonl", "w", encoding="utf-8") as f:
        for e in read_jsonl(a.run / "rule_episodes.jsonl"):
            L = [by[u] for u in e["step_uids"] if u in by]
            e.update(episode_score(L, e["checks"], e["complete"], cfg), config_hash=cfg["_hash"],
                     step_grades=dict(collections.Counter(r["grade"] or "hold" for r in L)))
            f.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
    for name in ("units.jsonl",):
        if (a.run / name).exists() and a.out != a.run:
            (a.out / name).write_text((a.run / name).read_text(encoding="utf-8"), encoding="utf-8")
    old = [x for x in read_jsonl(a.run / "rule_summary.jsonl")]
    with open(a.out / "rule_summary.jsonl", "w", encoding="utf-8") as f:
        for x in old:
            if x.get("type") == "run":
                x = dict(x, config_hash=cfg["_hash"], rescored_from=str(a.run), config=str(a.config or CONFIG))
            elif x.get("type") == "dataset" and x.get("units"):
                R = [r for r in steps if r["dataset"] == x["dataset"]]
                g = collections.Counter(r["grade"] for r in R if r["status"] == "graded")
                x = dict(x, grades={k: g.get(k, 0) for k in GRADES}, status=dict(collections.Counter(r["status"] for r in R)))
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    (a.out / "eval_config.snapshot.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {a.out} (설정 {cfg['_hash']}, step {len(steps)})")


def main(argv=None):
    ap_ = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap_.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    s.add_argument("--stage1", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True, help="새 폴더 (예전 runs 는 건드리지 않음)")
    s.add_argument("--config", type=Path)
    s.add_argument("--types", type=Path)
    s.add_argument("--only")
    s.add_argument("--limit", type=int, help="데이터셋마다 앞 N행")
    s.add_argument("--sample", type=int, help="데이터셋마다 reservoir 표본 N행 (앞부분 편향 없이)")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--scan-cap", type=int, default=200_000, help="--sample 이 훑는 최대 행 수")
    s.add_argument("--candidates", action="store_true", help="검증 전 후보 adapter 도 씀 (시험용)")
    s.add_argument("--include-excluded", action="store_true")
    s.add_argument("--overwrite", action="store_true", help="결과가 있는 --out 폴더를 덮어씀")
    s.add_argument("--workers", type=int, default=1, help="데이터셋을 동시에 몇 개 (프로세스). 공유 서버면 코어의 절반 이하 권장")
    s.add_argument("--chunk-rows", type=int, default=1000, help="전체 · --limit 실행에서 한 번에 메모리에 올릴 원본 행 수 (episode 경계에서 자름). --sample 은 표본 전체가 한 조각")
    s.add_argument("--heavy-gb", type=float, default=5, help="원본 파일 합이 이 GB 이상인 데이터셋은 따로 worker 하나에서 하나씩 (--workers 2 이상일 때). 0 = 끔")
    s.add_argument("--tmp-dir", help="데이터셋별 임시 조각을 둘 로컬 폴더 (기본: TMPDIR · /tmp). 끝나면 지운다")
    s.add_argument("--chunk-mb", type=float, default=100, help="조각 하나의 원본 글자 수 상한 (백만 자). 행 수 · 글자 수 중 먼저 닿는 쪽에서 자름")
    r = sub.add_parser("rescore")
    r.add_argument("--run", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--config", type=Path)
    a = ap_.parse_args(argv)
    {"score": cmd_score, "rescore": cmd_rescore}[a.cmd](a)


if __name__ == "__main__":
    main()

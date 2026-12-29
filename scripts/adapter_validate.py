"""Adapter 검증 (12/28): 데이터 품질과 adapter 추출 성능을 나눠 본다. 점수 · LLM 호출 없음.

데이터셋마다 여러 파일 (shard) 에서 고정 seed 로 최대 K 행을 골라 Stage 2 와 같은 adapter (rr.build_steps) 로 읽고:
  - instruction · 관찰 · action · reasoning (action 밖의 출력 글) 추출률
  - episode 복원율 (episode 열 값이 있는 행), 행 하나가 여러 step 이면 step 연결 (turn · action 위치) 확인
  - target 역할: action 같은가 (click(…) · [12] · pyautogui …) / 숫자 하나 (가치 점수) / 긴 페이지 (다음 화면) 처럼 보이나
  - 이미지 · 외부 참조: 행 안의 이미지 경로 · URL 이 실제 파일 (폴더 또는 같은 압축 안) 로 있나
  - parser 오류 (adapter 오류) · 평가 보류 (근거 없음 · 빈 확장)
  - 걸릴 규칙과 실제로 판단 가능한 step 비율
상태 = valid | partial | failed | n/a (X · 분류 보류). 품질 등급 (A/B/C/drop) 과 따로다.
유형마다 필요한 필드가 다르다: T(action) = instruction · 관찰 · action, T(평가 · 다음 화면) = 관찰 · 출력,
E = 관찰 (action 은 없는 게 정상), S = instruction 또는 출력.

출력 (--out 폴더):
  adapter_validation.jsonl   데이터셋마다 수치 · 상태 · 사유
  adapter_validation.md      표 (사람이 읽는 요약)
  samples/<데이터셋>.md      표본 행의 원문 (잘라서) 과 adapter 가 꺼낸 값 나란히 — 사람이 대조

    python scripts/adapter_validate.py --stage1 runs/1218-0900/stage1/stage1_gates.json --out runs/adapter-check-1228
    python scripts/adapter_validate.py --stage1 ... --only magicgh/MT-Mind2Web,shanghong/oumi-web-agent --candidates
    python scripts/adapter_validate.py --stage1 ... --auto runs/1218-0900/stage2/1228-1307-s200   # 자동 adapter 도 같이 검증
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_loader as dl  # noqa: E402
import action_parse as ap  # noqa: E402
import dataset_types as dty  # noqa: E402
import row_rules_sim as rr  # noqa: E402
import stage2_adapters as sa  # noqa: E402

FILES_MAX, ROWS_PER_FILE, SCAN_PER_FILE = 6, 300, 20_000
ACTION_LIKE = re.compile(r"(?i)(\b(click|type|fill|press|scroll|hover|select|goto|go_back|go_forward|new_tab|tab_focus|close_tab|stop|"
                         r"answer|send_msg_to_user|noop|drag|keyboard|tap|swipe|long_press|open_app|navigate|wait|finish|terminate|"
                         r"search|input_text|key)\b|pyautogui\.|\[\d+\]|^\s*\w+\(.*\)\s*$|->\s*[A-Z]+|\"(name|function)\"\s*:)")
NUMBER_ONLY = re.compile(r"^\s*[-+]?\d+(\.\d+)?\s*$")
IMG = re.compile(r"(?i)[\w./-]+\.(png|jpe?g|webp|gif|bmp)\b")
URL = re.compile(r"https?://\S+")
OK, PART = 0.8, 0.3


def need_of(typ: str, tt: str) -> list[str]:
    if typ == "T":
        return ["instruction", "obs", "target"] if tt in ("", "action") else ["obs", "output"]
    if typ == "E":
        return ["obs"]
    if typ == "S":
        return ["instruction_or_output"]
    return ["instruction", "obs", "target"]   # 미분류: T 로 본다 (adapter 가 있는 데이터셋)


def sample_rows(entry: dict, k: int, seed: int) -> tuple[list, dict]:
    """여러 파일에서 고정 seed 로 최대 k 행. 파일이 많으면 최대 FILES_MAX 개를 무작위로 고르고, 파일마다 SCAN_PER_FILE 행까지
    훑으며 reservoir 로 ROWS_PER_FILE 행을 고른다 (12/28: 예전엔 파일 앞 300행만 봐서 앞부분에 치우쳤다)."""
    path = Path(entry["path"])
    sp, split, spec = dl.data_files(entry, (rr.ADAPTERS.get(entry["id"]) or {}).get("files"))
    if not split:
        raise RuntimeError("읽을 데이터 파일이 없음 (파일 미확보 또는 형식 미지원)")
    files = list(sp[split])
    rng = random.Random(f"{seed}:{entry['id']}")
    pick = sorted(rng.sample(files, min(FILES_MAX, len(files))), key=files.index)
    pool = []
    scanned = 0
    for f in pick:
        res = []
        for i, (rel, pos, r) in enumerate(dl.iter_rows_loc([f], SCAN_PER_FILE, path, spec.get("row_filter", ""))):
            scanned += 1
            if len(res) < ROWS_PER_FILE:
                res.append((i, rel, pos, rr.slim_row(entry["id"], r)))
            else:
                j = rng.randint(0, i)
                if j < ROWS_PER_FILE:
                    res[j] = (i, rel, pos, rr.slim_row(entry["id"], r))
        pool += [(rel, pos, r) for _, rel, pos, r in sorted(res, key=lambda x: x[0])]
    got = sorted(rng.sample(range(len(pool)), min(k, len(pool))))
    info = dict(split=split, splits={s: len(v) for s, v in sp.items()}, files_total=len(files), files_read=len(pick),
                input=spec.get("source"), row_filter=spec.get("row_filter") or None, pool=len(pool), scanned=scanned,
                sampling=f"reservoir {ROWS_PER_FILE}/파일 (최대 {SCAN_PER_FILE:,}행 훑음)")
    return [pool[i] for i in got], info


def _strings(v, depth=0):
    if depth > 4:
        return
    if isinstance(v, str):
        yield v[:2000]
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x, depth + 1)
    elif isinstance(v, list):
        for x in v[:50]:
            yield from _strings(x, depth + 1)


def refs(row, root: Path, rel: str) -> tuple[int, int, int]:
    """(이미지 참조 수, 그중 실제로 있는 것, 이미지가 행 안에 바이트로 들어 있음)."""
    n = ok = inline = 0
    names = None
    if "!" in rel:   # 압축 안 행: 같은 압축 안 파일 이름으로 확인
        try:
            with zipfile.ZipFile(root / rel.split("!", 1)[0]) as z:
                names = {Path(x).name for x in z.namelist()}
        except Exception:
            names = set()
    for s in _strings(row):
        if s == dl.HEAVY_MARK or s.startswith("iVBORw0KGgo") or s.startswith("/9j/") or s.startswith("data:image"):
            inline += 1
            continue
        for m in IMG.finditer(s if len(s) < 400 else s[:400]):
            p = m.group(0)
            n += 1
            if names is not None:
                ok += Path(p).name in names
            else:
                ok += any(q.exists() for q in (root / p, root / Path(rel).parent / p))
    return n, ok, inline


def target_role(t: str, declared=None) -> str:
    """12/28: 정규식 하나 (ACTION_LIKE) 대신 형식 중립 parser 로 판단한다. 미지원 형식은 'unknown_format' (나쁜 형식이 아님)."""
    t = (t or "").strip()
    if not t:
        return "empty"
    if NUMBER_ONLY.match(t):
        return "number"   # 가치 · 보상 점수
    p = ap.parse(t, declared)
    if p["status"] == "parsed":
        return "action"
    if len(t) > 600 or t.count("\n") > 15:
        return "long"     # 다음 화면 · 페이지
    return "unknown_format"


def validate(entry: dict, k: int, seed: int) -> tuple[dict, list]:
    ds = entry["id"]
    typ, tt = dty.type_of(ds), dty.target_type(ds) or (rr.ADAPTERS.get(ds) or {}).get("target_type", "")
    src = rr.adapter_source(ds) or ("none" if not rr.supported(ds) else "?")
    base = dict(dataset=ds, type=typ, target_type=tt or None, adapter=src, status_note=dty.get(ds).get("status"))
    if typ in ("X", "pending"):
        return dict(base, status="n/a", why=f"{typ}: 평가 경로 없음 ({dty.get(ds).get('role')})"), []
    try:
        rows, info = sample_rows(entry, k, seed)
    except Exception as e:
        return dict(base, status="failed", why=f"읽기 실패 (파일 미확보 · 형식): {type(e).__name__}: {e}"[:300]), []
    base.update(info)
    if not rows:
        return dict(base, status="failed", why="행 0개"), []
    if typ == "E":   # 12/28: E 는 역할별 필수 근거 (raw 원문 · pair 양쪽 · annotation · qa) 를 읽었는지로 본다
        import eval_units as eu
        ctx = eu.context(ds, entry)
        locs = [(rel, pos) for rel, pos, _ in rows]
        _, units = eu.build(entry, base.get("split") or "train", [rr.slim_row(ds, r) for _, _, r in rows], locs)
        role = ctx["e_role"]
        need = {"raw": ["source"], "pair": ["source", "output"], "annotation": ["source", "output"], "qa": ["source", "question", "answer"]}[role]
        rate = {f: round(sum(bool((u.get(f) or "").strip()) or (f == "source" and bool(u.get("images"))) for u in units) / max(1, len(units)), 3) for f in need}
        worst = min(rate.values())
        found = collections.Counter(f"{k}<-{v}" for u in units for k, v in (u.get("fields_found") or {}).items())
        st = "valid" if worst >= OK else "partial" if worst >= PART else "failed"
        return dict(base, status=st, rows=len(rows), e_role=role, role_rates=rate, evaluable_rate=worst, fields=dict(found.most_common(6)),
                    why=f"E/{role} 필수 근거 " + ", ".join(f"{k} {v:.0%}" for k, v in rate.items())), [(rel, pos, r, []) for rel, pos, r in rows[:5]]
    if not rr.supported(ds):
        if typ in ("E", "S"):   # adapter 없이 N 규칙 (text_fields) 으로 읽는다
            import text_fields as tf
            plan = tf.plan_auto([r for _, _, r in rows if isinstance(r, dict)][:20])
            got = sum(bool("".join(tf.texts_of(r, plan).values()).strip()) for _, _, r in rows if isinstance(r, dict))
            st = "valid" if got / len(rows) >= OK else "partial" if got else "failed"
            return dict(base, status=st, rows=len(rows), text_rate=round(got / len(rows), 3), fields=tf.plan_desc(plan),
                        why="adapter 없이 N 규칙이 텍스트 열을 읽음"), [(rel, pos, r, []) for rel, pos, r in rows[:5]]
        return dict(base, status="failed", rows=len(rows), why="adapter 없음 (T 인데 읽을 방법이 없음)"), [(rel, pos, r, []) for rel, pos, r in rows[:5]]
    c = collections.Counter()
    roles = collections.Counter()
    fmts = collections.Counter()
    declared = (rr.ADAPTERS.get(ds) or {}).get("action_format")
    ep_key = None
    try:
        import stage2_row_scores as s2
        ep_key = s2.EPISODE.get(ds)
    except Exception:
        pass
    samples = []
    root = Path(entry["path"])
    for rel, pos, r in rows:
        steps = rr.build_steps(ds, [rr.slim_row(ds, r)])
        c["rows"] += 1
        c["steps"] += len(steps)
        c["multi_rows"] += len(steps) > 1
        if ep_key and isinstance(r, dict) and r.get(ep_key) not in (None, ""):
            c["episode"] += 1
        n, ok, inline = refs(r, root, rel)
        c["img_refs"] += n
        c["img_found"] += ok
        c["img_inline"] += inline
        c["urls"] += sum(len(URL.findall(s[:400])) for s in _strings(r))
        for st in steps:
            if st.get("adapt_error"):
                c["adapt_error"] += 1
                continue
            if st.get("hold"):
                c["hold"] += 1
                continue
            ins, obs, tgt, raw = (st.get("instruction") or "").strip(), (st.get("obs") or "").strip(), (st.get("target") or "").strip(), (st.get("raw_output") or "").strip()
            if not tgt and raw and src == "builtin" and ds in rr.PLAN.get("B1", []):
                # 내장 adapter 는 target 을 안 채우고 B1 이 raw_output 을 직접 파싱한다 → B1 이 action 을 읽었으면 action 있음
                v = rr._safe("B1", rr.r1, st)
                if v and v[0] in ("B1-a", "B1-b"):
                    tgt = sa.last_block_or_line(raw)
            elif not tgt and raw and src == "builtin":
                tgt = sa.last_block_or_line(raw)   # 내장 · B1 없음 (exploration 등): 출력 마지막 줄을 action 표시로만 (규칙에는 안 씀)
            c["instruction"] += bool(ins)
            meta_ = st.get("meta") or {}
            img_obs = any(isinstance(meta_.get(k), str) and meta_.get(k) for k in ("image", "screenshot", "image_path", "img")) or st.get("obs_kind") == "image_ref"
            c["obs"] += bool(obs) or img_obs   # 12/29: 화면 이미지 참조도 관찰이다 (예전엔 글만 셈 — Rule v2 B7 과 같게)
            c["obs_image_only"] += (not obs) and img_obs
            c["target"] += bool(tgt)
            c["output"] += bool(raw or tgt)
            c["instruction_or_output"] += bool(ins or raw or tgt)
            c["reasoning"] += bool(raw and tgt and len(raw.replace(tgt, "").strip()) > 20)
            role_ = target_role(tgt or (raw if tt in ("", "action") else ""), declared)
            used = tgt or raw
            if role_ == "unknown_format" and tgt and raw and tt in ("", "action") and target_role(raw, declared) == "action":
                role_, used = "action", raw   # 마지막 줄 추정이 틀렸을 뿐 출력 전체는 읽힘 (Rule v2 도 출력 전체를 parser 에 준다)
            roles[role_] += 1
            if role_ == "action":
                fmts[ap.parse(used, declared)["format"]] += 1
            if st.get("n_sub", 1) > 1:
                c["linked"] += st.get("turn_idx") is not None or st.get("sub") is not None
        if len(samples) < 5:
            samples.append((rel, pos, r, steps))
    live = max(1, c["steps"] - c["adapt_error"] - c["hold"])
    evaluable = round((c["steps"] - c["adapt_error"] - c["hold"]) / max(1, c["steps"]), 3)   # 전체 step 중 평가 가능 비율 (아래 rates 는 그 안에서의 추출률)
    rate = {f: round(c[f] / live, 3) for f in ("instruction", "obs", "target", "output", "instruction_or_output", "reasoning")}
    need = need_of(typ, tt)
    worst = min(rate[f] for f in need)
    why = []
    if c["adapt_error"]:
        why.append(f"adapter 오류 {c['adapt_error']}/{c['steps']} step")
    if c["hold"]:
        why.append(f"근거 없음 · 빈 확장 {c['hold']}")
    low = [f"{f} {rate[f]:.0%}" for f in need if rate[f] < OK]
    if low:
        why.append("추출률 낮음: " + ", ".join(low))
    act_share = roles["action"] / max(1, sum(v for k_, v in roles.items() if k_ != "empty"))
    if tt in ("", "action") and typ in ("T", dty.UNCLASSIFIED) and rate["target"] >= PART and act_share < 0.5:
        why.append(f"target 이 action 같지 않음 (action 꼴 {act_share:.0%}, {dict(roles)})")
    if tt in ("evaluation", "next_state") and roles["action"] > roles["number"] + roles["long"]:
        why.append(f"target_type={tt} 인데 target 이 action 꼴 ({dict(roles)})")
    err_rate = (c["adapt_error"] + c["hold"]) / max(1, c["steps"])
    status = "valid" if worst >= OK and err_rate < 0.05 and not any("같지 않음" in w or "action 꼴" in w for w in why) else \
        "partial" if worst >= PART or rate["instruction_or_output"] >= OK else "failed"
    rules = sorted(set(sa.rules_of(rr.ADAPTERS[ds], tt)) if ds in rr.ADAPTERS else
                   {r_ for r_, L in rr.PLAN.items() if ds in L} | ({"B3"} if ds in rr.B3_DATASETS else set()))
    return dict(base, status=status, why="; ".join(why) or "필요한 필드를 모두 읽음", rows=c["rows"], steps=c["steps"],
                multi_rows=c["multi_rows"], evaluable_rate=evaluable, rates=rate, target_roles=dict(roles), action_formats=dict(fmts.most_common()),
                episode_rate=round(c["episode"] / c["rows"], 3) if ep_key else None, episode_key=ep_key,
                step_link=round(c["linked"] / max(1, sum(1 for _ in range(c["linked"]))), 3) if c["multi_rows"] else None,
                images=dict(refs=c["img_refs"], found=c["img_found"], inline=c["img_inline"]), url_refs=c["urls"],
                adapt_errors=c["adapt_error"], held=c["hold"], rules=rules), samples


def cut(v, n=600):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + f" … (+{len(s) - n:,}자)"


def sample_md(res: dict, samples: list) -> str:
    L = [f"# {res['dataset']} — adapter 표본 대조", "", f"- 유형 {res['type']} · target_type {res.get('target_type')} · adapter {res['adapter']} · 상태 **{res['status']}**",
         f"- {res.get('why')}", "", "왼쪽 = 원문 (잘라서), 오른쪽 = adapter 가 꺼낸 값. 다르면 adapter 를 고친다.", ""]
    for rel, pos, r, steps in samples:
        L += [f"## `{rel}` #{pos}", "", "**원문**", "", "```", cut(r, 1500), "```", ""]
        for st in steps[:4]:
            tag = f"step {st.get('sub', 0)}/{st.get('n_sub', 1)}" + (f" (turn {st.get('turn_idx')} · action {st.get('act_idx')})" if st.get("turn_idx") is not None else "")
            if st.get("adapt_error") or st.get("hold"):
                L += [f"- {tag}: **보류** — {st.get('adapt_error') or st.get('hold')}", ""]
                continue
            L += [f"**{tag}**", "", f"- instruction: `{cut(st.get('instruction') or '', 200)}`",
                  f"- obs ({st.get('obs_kind')}, {len(st.get('obs') or ''):,}자): `{cut((st.get('obs') or '').replace(chr(10), ' ⏎ '), 300)}`",
                  f"- target ({target_role(st.get('target') or '')}): `{cut(st.get('target') or '', 200)}`",
                  f"- raw_output: `{cut((st.get('raw_output') or '').replace(chr(10), ' ⏎ '), 300)}`",
                  f"- history {len(st.get('history') or [])}개", ""]
        if len(steps) > 4:
            L += [f"(… step {len(steps) - 4}개 더)", ""]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage1", type=Path, required=True, help="stage1_gates.json (데이터셋 경로 · 폴더 종류)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", help="이 데이터셋만 (쉼표)")
    ap.add_argument("-k", type=int, default=30, help="데이터셋마다 최대 행 수 (기본 30)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--candidates", action="store_true", help="검증 전 후보 adapter (status=candidate) 도 씀")
    ap.add_argument("--auto", type=Path, help="Stage 2 폴더: 그 실행의 adapters.auto.json (자동 추정) 도 등록해 검증")
    ap.add_argument("--include-excluded", action="store_true", help="Stage 1 제외 데이터셋도")
    a = ap.parse_args(argv)
    rr.load_adapters(candidates=a.candidates)
    if a.auto and (a.auto / "adapters.auto.json").exists():
        for ds, cfg in json.loads((a.auto / "adapters.auto.json").read_text(encoding="utf-8")).items():
            if cfg and not rr.supported(ds) and (cfg.get("_auto") or {}).get("status") == "ok":
                rr.register_adapter(ds, cfg, "auto")
    g = json.loads(a.stage1.read_text())
    only = set(x.strip() for x in (a.only or "").split(",") if x.strip())
    entries = [dict(id=ds, path=v.get("path"), split=v.get("split"), category=v.get("category"), stage1=v.get("decision"))
               for ds, v in g.items() if (a.include_excluded or v.get("decision") != "제외") and (not only or ds in only)]
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "samples").mkdir(exist_ok=True)
    res_all = []
    with (a.out / "adapter_validation.jsonl").open("w", encoding="utf-8") as f:
        for e in entries:
            if not e.get("path") or not Path(e["path"]).exists():
                r, samples = dict(dataset=e["id"], type=dty.type_of(e["id"]), status="failed", why="폴더 없음 (파일 미확보)"), []
            else:
                r, samples = validate(e, a.k, a.seed)
            r["stage1"] = e.get("stage1")
            r["domain"] = e.get("category")
            res_all.append(r)
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            if samples:
                (a.out / "samples" / (e["id"].replace("/", "__") + ".md")).write_text(sample_md(r, samples), encoding="utf-8")
            print(f"[{r['status']:7}] {e['id']}  ({r.get('type')}, {r.get('adapter', '')}) {r.get('why', '')[:150]}")
    c = collections.Counter((r.get("type"), r["status"]) for r in res_all)
    L = ["# Adapter 검증", "", f"- Stage 1: `{a.stage1}` · 데이터셋 {len(res_all)}개 · 데이터셋마다 최대 {a.k}행 (여러 파일에서 seed {a.seed})"
         + (" · 후보 adapter 포함" if a.candidates else ""),
         "- 상태는 adapter 가 필요한 값을 읽었나이다 (품질 등급과 다름). valid ≥ 80% · partial ≥ 30% · failed. X · 분류 보류 = n/a.", "",
         "| 유형 | valid | partial | failed | n/a |", "|---|---:|---:|---:|---:|"]
    for t in ("T", "E", "S", dty.UNCLASSIFIED, "X", "pending"):
        if any(k[0] == t for k in c):
            L.append(f"| {t} | " + " | ".join(str(c[(t, s)]) for s in ("valid", "partial", "failed", "n/a")) + " |")
    L += ["", "| 데이터셋 | 유형 | target | adapter | 상태 | 행 · step | instruction | 관찰 | action | reasoning | episode | 이미지 (있음/참조) | 사유 |",
          "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    pc = lambda v: "" if v is None else f"{v:.0%}"
    for r in sorted(res_all, key=lambda r: (str(r.get("type")), r["status"], r["dataset"])):
        rt = r.get("rates") or {}
        im = r.get("images") or {}
        L.append(f"| `{r['dataset']}` | {r.get('type')} | {r.get('target_type') or ''} | {r.get('adapter', '')} | **{r['status']}** | "
                 f"{r.get('rows', '')}{' · ' + str(r['steps']) if r.get('steps') else ''} | {pc(rt.get('instruction'))} | {pc(rt.get('obs'))} | "
                 f"{pc(rt.get('target'))} | {pc(rt.get('reasoning'))} | {pc(r.get('episode_rate'))} | "
                 f"{(str(im.get('found', 0)) + '/' + str(im.get('refs', 0))) if im.get('refs') else ('행 안 ' + str(im['inline']) if im.get('inline') else '')} | "
                 f"{(r.get('why') or '').replace('|', '/')[:200]} |")
    (a.out / "adapter_validation.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"→ {a.out / 'adapter_validation.md'} · 표본 대조 {a.out / 'samples'}")


if __name__ == "__main__":
    main()

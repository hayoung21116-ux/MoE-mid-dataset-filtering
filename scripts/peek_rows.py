"""원본 행 구조 + adapter 가 꺼낸 값을 짧게 찍는다 (12/29). 클라우드 세션은 데이터를 볼 수 없어서, 열 이름 · 형식을
확인해야 고칠 수 있는 adapter 를 사내에서 이걸로 확인한다. 점수 · LLM 호출 없음. 결과는 붙여 넣기 좋게 짧다.

    python scripts/peek_rows.py --stage1 runs/<날짜>/stage1/stage1_gates.json --preset v2-check --out runs/peek-1229.md
    python scripts/peek_rows.py --stage1 ... --only bevaya/RICO-SCA,cloot2/browser-use-text -k 2

데이터셋마다:
  1. 열 구조 (첫 행): 경로 · 형식 · 길이 · 값 앞부분 (긴 글은 앞 · 뒤만, 이미지 · 바이너리는 표시만)
  2. adapter 가 만든 step (앞 몇 개): instruction · 관찰 · 출력의 앞 · 뒤, action parser 결과, 보류 사유
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import action_parse as ap  # noqa: E402
import data_loader as dl  # noqa: E402
import dataset_types as dty  # noqa: E402
import row_rules_sim as rr  # noqa: E402

# 12/29 adapter-check-v2 에서 failed · partial 이고 원인 확인에 원본 형식이 필요한 것
PRESETS = {"v2-check": [
    # E: output (주석 · 변환 결과) 열을 못 찾음
    "Mozilla/smart-form-fill-e2e", "Mozilla/smart-form-fill-field-detection", "X-LANCE/WebSRC_v1.0", "creative-graphic-design/Rico",
    "kgmyh/html_to_content_1240_sft_trainset", "macpaw-research/Screen2AX-Tree", "MHkhan50/a11ybridge-web-agents",
    "VeduisWeb/wcag-2-2-html-fail-pass-pairs",
    # T: adapter 없음
    "LangAGI-Lab/Mind2Web-HTML-cleaned-lite-with-tao", "LangAGI-Lab/webagent_policy_rationale_formatted", "jadeleiyu/WM-webarena-sft",
    "jadeleiyu/web-value-sft", "lamshiu/gui-world-model-data",
    # T: 후보 · config 가 일부만 읽음
    "WPRM/checklist_dataset_sharegpt_for_offline_ppo_axtree", "BlitherBoom/AutoDroid-V2-Dataset", "CognitiveKernel/WebCoT",
    "CognitiveKernel/WebEvolver", "Dheeraj46329/Workarena_SFT_version_1", "Skyler215/webshop-agent-cot", "agent-eto/eto-sft-trajectory",
    "anaisleila/computer-use-data-psai", "berkeley-hci/Reduced-A11y-CUA", "bevaya/RICO-SCA", "isaiahbjork/web-agent-mind2web",
    "isaiahbjork/webagent-dom", "mlfoundations-utg-dev/mind2web-utg-crawl-outputs", "neulab/agent-data-collection",
    "shanghong/oumi-web-agent", "thuml/webarena-world-model-cot", "webagentlab/webchain"],
    # 12/29 peek-1229 뒤: user 글 (messages[1]) · 다른 파일을 봐야 하는 것 (--all-files 와 같이)
    "v2-check2": [
    "jadeleiyu/WM-webarena-sft", "jadeleiyu/web-value-sft", "isaiahbjork/web-agent-mind2web", "isaiahbjork/webagent-dom",
    "webagentlab/webchain", "MHkhan50/a11ybridge-web-agents", "CognitiveKernel/WebEvolver", "neulab/agent-data-collection",
    "Mozilla/smart-form-fill-forms_en-GB", "Mozilla/smart-form-fill-non-standard-field-detection", "Mozilla/smart-form-fill-relevant-tabs",
    "berkeley-hci/Reduced-A11y-CUA", "lamshiu/gui-world-model-data", "X-LANCE/WebSRC_v1.0"],
    # 12/29 v2-check2 뒤: 못 읽은 step 의 출력 (--fail-only -k 50) 확인용
    "v2-check3": ["BlitherBoom/AutoDroid-V2-Dataset", "VeduisWeb/wcag-2-2-html-fail-pass-pairs", "webagentlab/webchain",
                  "neulab/agent-data-collection", "CognitiveKernel/WebEvolver", "CognitiveKernel/WebCoT", "jadeleiyu/web-value-sft"]}
MAX_LINES = 45
MSG_KEYS = ("messages", "conversations", "conversation", "prompt", "dialog", "turns", "chat")


def short(v, n=140) -> str:
    if isinstance(v, (bytes, bytearray)):
        return f"<bytes {len(v):,}>"
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    if s == dl.HEAVY_MARK or s.startswith(("iVBORw0KGgo", "/9j/", "data:image")):
        return f"<image {len(s):,}자>"
    s = s.replace("\n", "⏎")
    return s if len(s) <= n else s[: n * 2 // 3] + f" …(+{len(s) - n:,})… " + s[-n // 3:]


def tree(v, path="", depth=0, out=None):
    """(경로, 형식, 길이, 값 앞부분). list 는 첫 원소만 따라간다. dict 의 글 안 JSON 도 한 번 풀어 본다."""
    out = [] if out is None else out
    if len(out) >= MAX_LINES:
        return out
    if isinstance(v, str) and depth < 3 and v[:1] in "{[" and len(v) < 2_000_000:
        try:
            j = json.loads(v)
            if isinstance(j, (dict, list)):
                out.append((path, "str(json)", len(v), ""))
                return tree(j, path + "»", depth + 1, out)
        except ValueError:
            pass
    if isinstance(v, dict) and depth < 4:
        if not v:
            out.append((path, "dict", 0, "{}"))
        for k, x in list(v.items())[:30]:
            tree(x, f"{path}.{k}" if path else str(k), depth + 1, out)
    elif isinstance(v, list) and depth < 4:
        out.append((path, f"list[{type(v[0]).__name__ if v else ''}]", len(v), "" if v and isinstance(v[0], (dict, list)) else short(v, 100)))
        if v and isinstance(v[0], (dict, list)):
            tree(v[0], path + "[0]", depth + 1, out)
            if isinstance(v[0], dict) and len(v) > 2 and isinstance(v[1], dict) and path.split(".")[-1].lower() in MSG_KEYS:
                tree(v[1], path + "[1]", depth + 1, out)    # 12/29: 대화는 두 번째 (보통 user) 도
            if isinstance(v[0], dict) and len(v) > 1 and isinstance(v[-1], dict):
                tree(v[-1], path + "[-1]", depth + 1, out)   # 대화 목록은 마지막 원소 (assistant 출력) 도
    else:
        out.append((path, type(v).__name__, len(v) if isinstance(v, (str, bytes)) else "", short(v)))
    return out


def peek(entry: dict, k: int, steps_max: int, all_files: bool = False, fail_only: bool = False, show: list | None = None,
         tail: int = 1500) -> list[str]:
    ds = entry["id"]
    typ = dty.type_of(ds)
    cfg = rr.ADAPTERS.get(ds)
    L = [f"## {ds}", f"- 유형 {typ} · target {dty.target_type(ds) or (cfg or {}).get('target_type') or '-'} · adapter "
         f"{rr.adapter_source(ds) or 'none'}" + (f" · 설정 `{short({x: y for x, y in cfg.items() if not x.startswith('_')}, 300)}`" if cfg else "")]
    try:
        sp, split, spec = dl.data_files(entry, (cfg or {}).get("files"))
    except Exception as e:
        return L + [f"- 파일 고르기 실패: {type(e).__name__}: {e}", ""]
    if not split:
        return L + ["- 읽을 파일 없음", ""]
    files = sp[split]
    L.append(f"- split {split} · 파일 {len(files)}개 (예: `{Path(str(files[0])).name}`) · 입력 {spec.get('source')} · row_filter {spec.get('row_filter') or '-'}")
    if all_files:   # 12/29: 파일마다 첫 행 구조 (과제 글 · 정답이 다른 파일에 있는지)
        allf = [f for fs in sp.values() for f in fs]
        L.append("- 모든 split 파일: " + ", ".join(f"`{Path(str(f)).name}`" for f in allf[:12]) + (f" … (+{len(allf) - 12})" if len(allf) > 12 else ""))
        seen = set()
        for f in allf:
            name = Path(str(f)).name
            if len([x for x in seen]) >= 6 or name in seen:
                continue
            seen.add(name)
            try:
                first = next(iter(dl.iter_rows_loc([f], 1, Path(entry["path"]), "")), None)
            except Exception as e:
                L.append(f"- `{name}` 읽기 실패: {type(e).__name__}: {e}")
                continue
            if first is None:
                L.append(f"- `{name}`: 행으로 읽히지 않음 (빈 파일 · 최상위가 dict 인 json 등). 직접 `head -c 2000` 으로 확인")
                continue
            L += ["", f"파일 `{name}` 첫 행:", "```"]
            L += [f"{p or '(행)'} : {t}{f' {n:,}' if isinstance(n, int) and n != '' else ''}  {val}" for p, t, n, val in tree(first[2])[:25]]
            L.append("```")
    rows = []
    try:
        for rel, pos, r in dl.iter_rows_loc(files, k, Path(entry["path"]), spec.get("row_filter", "")):
            rows.append((rel, pos, r))
    except Exception as e:
        return L + [f"- 읽기 실패: {type(e).__name__}: {e}", ""]
    if not rows:
        return L + ["- 행 0개", ""]
    L += ["", "열 구조 (첫 행):", "```"]
    for p, t, n, val in tree(rows[0][2]):
        L.append(f"{p or '(행)'} : {t}{f' {n:,}' if isinstance(n, int) and n != '' else ''}  {val}")
    L.append("```")
    import stage2_adapters as sa
    for path in show or []:   # 12/29: 긴 글의 앞 300자 + 끝 tail 자 (과제 글이 DOM 뒤에 붙은 경우 등)
        for j, (_, _, r) in enumerate(rows[:2]):
            try:
                v = sa._text(sa.get_path(r, path))
            except (KeyError, IndexError, TypeError):
                v = "(없음)"
            body = v if len(v) <= 300 + tail else v[:300] + f"\n…(중략 {len(v) - 300 - tail:,}자)…\n" + v[-tail:]
            L += ["", f"`{path}` 행 {j} 원문 ({len(v):,}자):", "```", body, "```"]
    if not rr.supported(ds):
        return L + [""]
    steps = rr.build_steps(ds, [rr.slim_row(ds, r) for _, _, r in rows])
    if fail_only:   # 12/29: action 으로 못 읽은 step 만 (형식 확인용)
        tt = (cfg or {}).get("target_type") or dty.target_type(ds) or "action"
        def bad(st):
            out = st.get("target") or st.get("raw_output") or ""
            if tt != "action" and not (st.get("adapt_error") or st.get("hold")):   # 평가값 · 다음 화면은 action 꼴이 아니어도 정상
                return not out
            return st.get("adapt_error") or st.get("hold") or not out or ap.parse(out, (cfg or {}).get("action_format"))["status"] != "parsed"
        shown = [st for st in steps if bad(st)]
        L += ["", f"adapter 결과 — action 으로 못 읽은 step (행 {len(rows)}개 · step {len(steps)}개 중 {len(shown)}개, 앞 {steps_max}개):", "```"]
    else:
        shown = steps
        L += ["", f"adapter 결과 (행 {len(rows)}개 중 step 앞 {steps_max}개):", "```"]
    for st in shown[:steps_max]:
        if st.get("adapt_error") or st.get("hold"):
            L.append(f"#{st.get('src')}/{st.get('sub')}: 보류 · {short(st.get('adapt_error') or st.get('hold'), 160)}")
            continue
        out = (st.get("target") or st.get("raw_output") or "")
        p = ap.parse(out, (cfg or {}).get("action_format")) if out else {"status": "empty"}
        L.append(f"#{st.get('src')}/{st.get('sub')}: instr {short(st.get('instruction'), 90)}")
        L.append(f"   obs[{st.get('obs_kind')}] {short(st.get('obs'), 110)}")
        L.append(f"   out {short(out, 600 if fail_only else 130)}")
        L.append(f"   parse {p['status']}" + (f" {p.get('format')}:{p.get('verb')} {p.get('target') or ''}" if p["status"] == "parsed" else ""))
        if st.get("meta"):
            L.append(f"   meta {short(st['meta'], 110)}")
    L += [f"(step 총 {len(steps)}개)", "```", ""]
    return L


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stage1", type=Path, required=True)
    p.add_argument("--only", help="데이터셋 (쉼표)")
    p.add_argument("--preset", choices=sorted(PRESETS))
    p.add_argument("-k", type=int, default=3, help="데이터셋마다 읽을 행 수 (기본 3)")
    p.add_argument("--steps", type=int, default=3, help="데이터셋마다 보일 step 수 (기본 3)")
    p.add_argument("--out", type=Path, help="md 로 저장 (없으면 화면)")
    p.add_argument("--all-files", action="store_true", help="모든 split 의 파일마다 첫 행 구조도 (최대 6개, 각 25줄)")
    p.add_argument("--fail-only", action="store_true", help="action 으로 못 읽은 step 만 (출력 600자까지)")
    p.add_argument("--show", action="append", help="이 열 (경로, 예: conversation[1].content) 의 앞 300자 + 끝 --tail 자, 앞 2행")
    p.add_argument("--tail", type=int, default=1500)
    a = p.parse_args(argv)
    rr.load_adapters(candidates=True)
    g = json.loads(a.stage1.read_text())
    want = [x.strip() for x in (a.only or "").split(",") if x.strip()] + PRESETS.get(a.preset, [])
    if not want:
        p.error("--only 또는 --preset 이 필요")
    L = ["# 원본 행 · adapter 결과 (peek_rows.py)", ""]
    for ds in dict.fromkeys(want):
        v = g.get(ds)
        if not v or not v.get("path") or not Path(v["path"]).exists():
            L += [f"## {ds}", "- Stage 1 에 없거나 폴더 없음", ""]
            continue
        try:
            L += peek(dict(id=ds, path=v.get("path"), split=v.get("split"), category=v.get("category")), a.k, a.steps, a.all_files, a.fail_only, a.show, a.tail)
        except Exception as e:
            L += [f"## {ds}", f"- 오류: {type(e).__name__}: {e}", ""]
        print(f"· {ds}", file=sys.stderr)
    text = "\n".join(L) + "\n"
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text, encoding="utf-8")
        print(f"→ {a.out} ({len(text):,}자)", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()

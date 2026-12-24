#!/usr/bin/env python3
"""cross table 한 칸 (규칙 등급 × LLM 점수 등급) 의 step 이 어떤 모양인지 데이터셋마다 센다 (12/24 하영님: "A × C 칸은
action 없는 웹 파일뿐 아닌가?" 확인용).

  python scripts/stage3_cell_check.py <stage3 traj 폴더> [규칙 등급 A] [LLM 점수 등급 C] > cell_A_C.txt

데이터셋마다: raw 모드 (원본 레코드를 그대로 보내 step 구분이 없음) 비율 · LLM 이 본 step 에 AGENT OUTPUT 이 없거나 빈 비율 ·
agent output 에 action 모양이 안 보이는 비율 · q1 ≤ 1 · q2 와 q5 가 모두 null (추론 없음) · 흔한 problem. 그 뒤 표본.
requests.jsonl 은 한 번 훑으며 이 칸의 trajectory 줄만 푼다.
"""
import json, re, sys, collections, random
D = sys.argv[1]; R, L = (sys.argv[2] if len(sys.argv) > 2 else "A"), (sys.argv[3] if len(sys.argv) > 3 else "C")
cell = [s for s in map(json.loads, open(f"{D}/judgments_steps.jsonl")) if s["rule_grade"] == R and s["llm_score_grade"] == L]
need = collections.defaultdict(set)
for s in cell: need[s["traj_uid"]].add(s["step"])
uid_re = re.compile(rb'"uid":\s*"((?:[^"\\]|\\.)*)"')
mode = {}
out = {}   # (traj_uid, step) -> agent output text (None = 그 step 에 AGENT OUTPUT 없음)
with open(f"{D}/requests.jsonl", "rb") as f:
    for ln in f:
        m = uid_re.search(ln, 0, 400)
        u = m and m.group(1).decode()
        if u not in need: continue
        r = json.loads(ln); txt = next((x["content"] for x in reversed(r["messages"]) if x["role"] == "user"), "")
        mode[u] = r.get("mode")
        if r.get("mode") == "raw":   # 원본 레코드 그대로 보낸 trajectory: step 구분이 없다 → 레코드 앞부분을 남김
            for n in need[u]: out[(u, n)] = ("RAW", txt.split("### RECORD 0", 1)[-1][:400])
            continue
        for p in re.split(r"\n(?=### STEP \d+)", txt)[1:]:
            n = int(re.match(r"### STEP (\d+)", p).group(1))
            if n in need[u]:
                k = p.find("AGENT OUTPUT:")
                out[(u, n)] = p[k + 13:].strip() if k >= 0 else None
ACT = re.compile(r"(?i)\b(click|type|fill|scroll|goto|go_back|press|select|hover|stop|answer|navigate|do\(|key_press|tab_focus|wait)\b|\[\d+\]|'\d+'")
def kind(o):
    if isinstance(o, tuple): return "raw 모드"
    if o is None: return "AGENT OUTPUT 없음"
    if len(o) < 5: return "빈 출력"
    return "action 있음" if ACT.search(o) else "action 안 보임"
print(f"칸 규칙 {R} × LLM {L}: step {len(cell):,} · 원문 찾음 {len(out):,} · trajectory 모드 {dict(collections.Counter(mode.values()))}")
byds = collections.defaultdict(list)
for s in cell: byds[s["dataset"]].append(s)
print(f"\n{'데이터셋':<52}{'step':>7}  {'raw 모드':>8}  {'AGENT OUTPUT 없음/빈':>18}  {'action 안 보임':>12}  {'q1≤1':>6}  {'q2·q5 null':>10}  흔한 problem")
for ds, ss in sorted(byds.items(), key=lambda x: -len(x[1])):
    k = collections.Counter(kind(out.get((s["traj_uid"], s["step"]), None)) for s in ss)
    n = len(ss); pc = lambda v: f"{100 * v / n:.0f}%"
    print(f"{ds:<52}{n:>7}  {pc(k['raw 모드']):>8}  {pc(k['AGENT OUTPUT 없음'] + k['빈 출력']):>18}  {pc(k['action 안 보임']):>12}  "
          f"{pc(sum((s['q1_action_correct'] or 0) <= 1 for s in ss)):>6}  {pc(sum(s['q2_reasoning_matches_page'] is None and s['q5_reasoning_quality'] is None for s in ss)):>10}  "
          + ", ".join(f"{p} {v}" for p, v in collections.Counter(s["problem"] for s in ss).most_common(3)))
print("\n표본 (데이터셋마다 2개, agent output 앞 200자):")
rnd = random.Random(0)
for ds, ss in sorted(byds.items(), key=lambda x: -len(x[1]))[:10]:
    for s in rnd.sample(ss, min(2, len(ss))):
        o = out.get((s["traj_uid"], s["step"]))
        print(f"- {ds} {s['traj_uid'].split(':', 1)[1][:40]} step {s['step']} | q1 {s['q1_action_correct']} {s['problem']} | {kind(o)}\n    {('(없음)' if o is None else ('[raw] ' + o[1][:300]) if isinstance(o, tuple) else o[:200]).replace(chr(10), ' ')}\n    q1_why: {s['q1_why'][:160]}")

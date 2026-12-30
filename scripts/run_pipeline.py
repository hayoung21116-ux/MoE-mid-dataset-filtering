"""한 명령으로 Rule v2 → Judge v2 (12/30 하영님 요청: Stage 2 · 3 을 따로 돌리는 것이 비효율적이고 설명하기 어려움).

데이터셋마다:
  1. 원본을 한 번 읽어 단위를 만든다 (rules_v2 와 같은 코드, --workers 로 데이터셋 병렬).
  2. 같은 단위로 Judge 요청을 만든다. 예전처럼 judge_v2 prepare 가 원본을 다시 읽지 않으니 hash 가 어긋날 일이 없다.
  3. Rule 결과를 쓰고, 요청은 바로 API 로 보낸다 (--judge-workers). 그동안 다른 데이터셋의 Rule 은 계속 돈다.
끝나면 Judge 점수 (judge_v2 score) · rule_check.md · judge_check.md 까지 만든다.

출력 (--out 하나에 모두):
  <out>/rule/   rule_steps · rule_episodes · units · rule_summary · rule_v2.log   (rules_v2 score 와 같은 형식)
  <out>/judge/  requests · targets · responses · prepare_coverage · judge_units · judge_episodes   (judge_v2 와 같은 형식)
  <out>/rule_check.md · judge_check.md · pipeline.log

예산: 요청은 Rule 과 함께 만들어지므로 시작할 때 전체 수를 모른다. 그래서 --max-requests (API 로 보낼 최대 요청 수) 가
반드시 있어야 보낸다. 다 쓰면 보내기만 멈추고 Rule · 요청 만들기는 끝까지 간다. 남은 요청은
`stage3_judge.py call --requests <out>/judge/requests.jsonl` 로 이어서 보낸다 (이미 받은 uid 는 건너뜀).

  python scripts/run_pipeline.py --stage1 <stage1_gates.json> --out runs/<이름> --candidates --workers 6 \\
      --api-type azure --judge-workers 4 --max-tokens 8000 --max-requests 5000 [--reuse <예전 responses.jsonl>]
  --no-judge   Rule 만 (rules_v2 score 와 같음)
  --no-call    요청까지만 만들고 보내지 않음 (수 · token 을 먼저 보고 싶을 때)
  --mock good  API 대신 가짜 답 (시험용, 과금 없음)
  --resume     같은 --out 으로 다시: Rule 은 다시 돌리고, 이미 받은 Judge 답은 다시 보내지 않는다
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import json
import logging
import os
import random
import threading
import time
from pathlib import Path

import judge_check
import judge_v2 as jv
import rule_check
import rules_v2 as rv
import stage3_judge as s3

plog = logging.getLogger("pipeline")


_WS: dict = {}     # Rule 자식 프로세스 안의 데이터셋별 Judge part 파일 상태


class JudgeRun:
    """Judge 쪽. hook 은 Rule worker (자식 프로세스) 에서 돌며 요청을 part 파일에 바로 쓴다.
    부모는 데이터셋이 끝날 때 part 를 requests.jsonl 에 이어 붙이고 (uid 중복 제거), feeder 스레드가 그 파일을 따라 읽으며 API 로 보낸다.
    12/30: 요청 · 단위를 메모리에 모아 두지 않는다 (전체 실행에서 사내 서버 메모리가 터짐). 동시에 들고 있는 요청은 --judge-workers × 2."""

    def __init__(self, a, cfg, jdir: Path):
        self.a, self.cfg, self.dir = a, cfg, jdir
        jdir.mkdir(parents=True, exist_ok=True)
        self.excl = set(cfg["judge"].get("exclude_datasets") or []) | {x.strip() for x in (a.judge_exclude or "").split(",") if x.strip()}
        self.resp_path = jdir / "responses.jsonl"
        self.req_path = jdir / "requests.jsonl"
        self.done = s3.done_uids(self.resp_path)          # --resume: 이미 받은 답
        self.reuse = {}                                   # uid → (파일, 위치): 응답 본문은 쓸 때 읽는다
        self.reuse_files = list(a.reuse or [])
        for k, p in enumerate(self.reuse_files):
            with open(p, "rb") as f:
                while True:
                    off = f.tell()
                    line = f.readline()
                    if not line:
                        break
                    if line.strip():
                        r = json.loads(line)
                        if r.get("content") and not r.get("error"):
                            self.reuse[r["uid"]] = (k, off)
        self.fr = open(self.req_path, "w", encoding="utf-8")
        self.ft = open(jdir / "targets.jsonl", "w", encoding="utf-8")
        self.fo = open(self.resp_path, "a", encoding="utf-8")
        self.lock = threading.Lock()
        self.seen: set = set()
        self.cov: list = []
        self.n = collections.Counter()      # requests · reused · already · sent · ok · err · unsent · datasets
        self.usage = collections.Counter()
        self.t0 = self.last_log = time.time()
        self.calling = not (a.no_call or a.no_judge)
        self.one = None
        self.rule_done = threading.Event()
        self.feeder = None
        if self.calling and not a.mock:
            s3.apply_api_env(a)
            key = os.environ.get(a.key_env)
            if not key:
                raise SystemExit(f"환경 변수 {a.key_env} 에 API 키가 없습니다 (키는 인자 · 파일에 쓰지 않는다)")
            gw = s3.Gateway(a, key)
            self.one = s3.make_one(a, gw)
            plog.info("Judge API: %s model=%s workers=%d 상한 %d 요청", gw.shown(), a.model, a.judge_workers, a.max_requests)
        elif self.calling:
            rng = random.Random(0)
            self.one = lambda rq: dict(uid=rq["uid"], content=jv.mock_answer(rq, a.mock, rng), finish="stop", model="mock")

    # ---- Rule 자식 프로세스에서 (fork 로 받은 상태만 읽는다). units: None = 시작 · list = 조각 · "close" = 끝
    def hook(self, ds: str, entry: dict, units, part: Path):
        if ds in self.excl:
            return dict(excluded=True)
        if units is None:
            _WS[ds] = dict(fr=open(part / "requests.part.jsonl", "w", encoding="utf-8"), ft=open(part / "targets.part.jsonl", "w", encoding="utf-8"),
                           cov=collections.Counter(), kind=None)
            return None
        W = _WS[ds]
        if units == "close":
            W["fr"].close()
            W["ft"].close()
            _WS.pop(ds, None)
            cov = dict(dataset=ds, kind=W["kind"], **{k: v for k, v in W["cov"].items()})
            return dict(cov=cov, req_part=str(part / "requests.part.jsonl"), tgt_part=str(part / "targets.part.jsonl"))
        reqs, tg, cov = jv.dataset_requests(ds, units, entry, self.cfg, self.a.judge_per_dataset, self.a.judge_seed,
                                             fresh=[dict(u) for u in units])   # 얕은 복사: Judge 가 붙이는 _scale 이 Rule 의 units.jsonl 에 새지 않게
        for t in tg:
            W["ft"].write(json.dumps(t, ensure_ascii=False) + "\n")
        for rq in reqs:
            if not self.calling:        # --no-call: 본문은 쓰지 않는다 (쓰기 줄이기)
                rq.pop("messages", None)
                rq["body_dropped"] = True
            W["fr"].write(json.dumps(rq, ensure_ascii=False) + "\n")
        W["kind"] = W["kind"] or cov.get("kind")
        W["cov"].update({k: v for k, v in cov.items() if isinstance(v, int)})
        return None

    # ---- 부모 프로세스: 데이터셋 하나가 끝날 때마다
    def on_dataset(self, ds: str, extra):
        if not extra or extra.get("excluded"):
            return
        cov = extra["cov"]
        if Path(extra["tgt_part"]).exists():
            with open(extra["tgt_part"], encoding="utf-8") as f:
                for line in f:
                    self.ft.write(line)
            self.ft.flush()
        n_new = 0
        if Path(extra["req_part"]).exists():
            with open(extra["req_part"], encoding="utf-8") as f:
                for line in f:
                    rq = json.loads(line)
                    if not self.calling:          # 12/30: --no-call 은 수 · 글자 수만 본다 → 본문 (messages) 은 쓰지 않는다 (사내 컨테이너는 쓰기가 크면 내려감)
                        rq.pop("messages", None)
                        rq["body_dropped"] = True
                        line = json.dumps(rq, ensure_ascii=False) + "\n"
                    if rq["uid"] in self.seen:            # 같은 uid (같은 입력 · prompt) 는 한 번만
                        continue
                    self.seen.add(rq["uid"])
                    cov["requests"] = cov.get("requests", 0) + 1
                    cov["units_requested"] = cov.get("units_requested", 0) + len(rq["units"])
                    self.fr.write(line if line.endswith("\n") else line + "\n")
                    n_new += 1
        self.fr.flush()
        self.cov.append(cov)
        with self.lock:
            self.n["datasets"] += 1
            self.n["requests"] += n_new
        if self.calling and self.feeder is None:
            self.feeder = threading.Thread(target=self.feed, name="judge-feeder", daemon=True)
            self.feeder.start()
        if not self.calling:
            with self.lock:
                for _ in range(n_new):
                    self.n["unsent"] += 1
        self.progress()

    def feed(self):
        """requests.jsonl 을 따라 읽으며 보낸다 (Rule 이 끝날 때까지 기다리며). 동시에 들고 있는 요청은 workers × 2."""
        sem = threading.Semaphore(self.a.judge_workers * 2)
        ex = cf.ThreadPoolExecutor(self.a.judge_workers)
        with open(self.req_path, encoding="utf-8") as f:
            while True:
                pos = f.tell()
                line = f.readline()
                if not line or not line.endswith("\n"):
                    if self.rule_done.is_set() and not line:
                        break
                    f.seek(pos)
                    time.sleep(0.5)
                    continue
                rq = json.loads(line)
                uid = rq["uid"]
                if uid in self.done:
                    with self.lock:
                        self.n["already"] += 1
                    continue
                if uid in self.reuse:
                    k, off = self.reuse[uid]
                    with open(self.reuse_files[k], "rb") as rf:
                        rf.seek(off)
                        self.write(dict(json.loads(rf.readline()), reused=True))
                    self.done.add(uid)
                    with self.lock:
                        self.n["reused"] += 1
                    continue
                if not self.a.mock and self.n["sent"] >= self.a.max_requests:
                    with self.lock:
                        if not self.n["unsent"]:
                            plog.warning("Judge: 상한 %d 요청에 닿음 — 이제부터 요청은 만들기만 하고 보내지 않는다", self.a.max_requests)
                        self.n["unsent"] += 1
                    continue
                sem.acquire()
                with self.lock:
                    self.n["sent"] += 1
                fu = ex.submit(self.send, rq)
                fu.add_done_callback(lambda fu_: (sem.release(), self.failed(fu_)))
        ex.shutdown(wait=True)

    def send(self, rq):
        res = self.one(rq)
        res.update(prompt_version=rq.get("prompt_version"), at=time.strftime("%Y-%m-%dT%H:%M:%S"))
        self.write(res)
        with self.lock:
            if res.get("error"):
                self.n["err"] += 1
                if self.n["err"] <= 5:
                    plog.warning("%s: %s", res["uid"], res["error"])
            else:
                self.n["ok"] += 1
                self.usage.update({k: v for k, v in (res.get("usage") or {}).items() if isinstance(v, int)})
        self.progress()

    @staticmethod
    def failed(fu):
        if fu.exception():
            plog.error("Judge 보내기 오류: %r", fu.exception())

    def write(self, r: dict):
        with self.lock:
            self.fo.write(json.dumps(r, ensure_ascii=False) + "\n")
            self.fo.flush()

    def progress(self, final=False):
        if not final and time.time() - self.last_log < self.a.progress:
            return
        self.last_log = time.time()
        n = self.n
        plog.info("Judge: 데이터셋 %d · 요청 %d (재사용 %d · 이미 받음 %d · 보냄 %d%s · 안 보냄 %d) · 응답 성공 %d · 실패 %d · token 입력 %s 출력 %s · 경과 %.0f분",
                  n["datasets"], n["requests"], n["reused"], n["already"], n["sent"],
                  f"/{self.a.max_requests}" if self.calling and not self.a.mock else "", n["unsent"], n["ok"], n["err"],
                  f"{self.usage['prompt_tokens']:,}", f"{self.usage['completion_tokens']:,}", (time.time() - self.t0) / 60)

    def close(self):
        self.fr.flush()
        self.rule_done.set()
        if self.feeder:
            plog.info("Rule 끝. 남은 Judge 응답을 기다림 …")
            self.feeder.join()
        for f in (self.fr, self.ft, self.fo):
            f.close()
        with open(self.dir / "prepare_coverage.jsonl", "w", encoding="utf-8") as f:
            for x in self.cov:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        (self.dir / "eval_config.snapshot.json").write_text(json.dumps(self.cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        self.progress(final=True)
        if self.n["unsent"] and not self.calling:
            plog.warning("요청 %d개를 만들기만 함 (--no-call: 본문 없이 수 · 글자 수만 기록). 보내려면 같은 명령을 --resume 과 --max-requests 로 다시", self.n["unsent"])
        elif self.n["unsent"]:
            plog.warning("보내지 않은 요청 %d개 → 이어서: python scripts/stage3_judge.py call --requests %s --api-type %s --workers %d --max-tokens %d",
                         self.n["unsent"], self.req_path, self.a.api_type, self.a.judge_workers, self.a.max_tokens)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stage1", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="새 폴더 (rule/ · judge/ · 점검 md 가 여기에)")
    p.add_argument("--resume", action="store_true", help="같은 --out 으로 다시: Rule 은 다시, 이미 받은 Judge 답은 다시 보내지 않음")
    p.add_argument("--config", type=Path)
    p.add_argument("--types", type=Path)
    p.add_argument("--only", help="이 데이터셋만 (쉼표)")
    p.add_argument("--candidates", action="store_true", help="검증 전 후보 adapter 도 씀")
    p.add_argument("--include-excluded", action="store_true")
    p.add_argument("--workers", type=int, default=1, help="Rule: 데이터셋을 동시에 몇 개 (프로세스)")
    p.add_argument("--limit", type=int, help="Rule: 데이터셋마다 앞 N행 (시험용)")
    p.add_argument("--sample", type=int, help="Rule: 데이터셋마다 표본 N행 (없으면 전체)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--scan-cap", type=int, default=200_000)
    p.add_argument("--chunk-rows", type=int, default=1000, help="한 번에 메모리에 올릴 원본 행 수 (episode 경계에서 자름). 메모리가 모자라면 줄인다")
    p.add_argument("--heavy-gb", type=float, default=5, help="원본 파일 합이 이 GB 이상인 데이터셋은 따로 worker 하나에서 하나씩 (입출력 겹침 방지). 0 = 끔")
    p.add_argument("--tmp-dir", help="Rule 이 데이터셋별 임시 조각을 둘 로컬 폴더 (기본: TMPDIR · /tmp). 끝나면 지운다")
    p.add_argument("--chunk-mb", type=float, default=100, help="조각 하나의 원본 글자 수 상한 (백만 자). 행 수 · 글자 수 중 먼저 닿는 쪽에서 자름")
    g = p.add_argument_group("Judge")
    g.add_argument("--no-judge", action="store_true", help="Rule 만")
    g.add_argument("--no-call", action="store_true", help="요청까지만 만들고 보내지 않음")
    g.add_argument("--mock", choices=("good", "random", "malformed"), help="API 대신 가짜 답 (시험용, 과금 없음)")
    g.add_argument("--max-requests", type=int, help="API 로 보낼 최대 요청 수 (보낼 때 필수). 재사용 · 이미 받은 답은 세지 않음")
    g.add_argument("--judge-workers", type=int, default=4, help="동시 API 요청 수")
    g.add_argument("--judge-per-dataset", type=int, help="데이터셋마다 trajectory N개만 판정 (없으면 전체)")
    g.add_argument("--judge-seed", type=int, default=0)
    g.add_argument("--judge-exclude", help="eval_config exclude_datasets 에 더해 뺄 데이터셋 (쉼표)")
    g.add_argument("--reuse", type=Path, action="append", help="예전 responses.jsonl (같은 요청 uid 면 다시 보내지 않고 씀)")
    g.add_argument("--progress", type=int, default=60, help="진행 로그 간격 (초)")
    s3.add_api_args(g)
    s3.add_gw_args(g)
    g.add_argument("--rpm", type=float, default=0, help="분당 요청 상한 (0 이면 없음)")
    g.add_argument("--retries", type=int, default=5)
    a = p.parse_args(argv)
    calling = not (a.no_judge or a.no_call or a.mock)
    if calling and not a.max_requests:
        raise SystemExit("API 로 보내려면 --max-requests 가 필요합니다 (예산 상한). 요청 수만 보려면 --no-call")
    out = a.out
    if out.exists() and any(out.iterdir()) and not a.resume:
        raise SystemExit(f"{out} 에 이미 결과가 있음 — 새 폴더를 주거나, 이어서 하려면 --resume")
    out.mkdir(parents=True, exist_ok=True)
    plog.setLevel(logging.INFO)
    plog.propagate = False
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    for h in (logging.FileHandler(out / "pipeline.log", encoding="utf-8"), logging.StreamHandler()):
        h.setFormatter(fmt)
        plog.addHandler(h)
    cfg = rv.load_config(a.config)
    if a.judge_per_dataset and not a.sample:
        plog.warning("--judge-per-dataset %d 은 원본 조각 (--chunk-rows %d 행) 마다 적용된다 — 표본 시험이면 --sample 과 함께 쓴다", a.judge_per_dataset, a.chunk_rows)
    plog.info("시작: Rule → %s%s", out / "rule", "" if a.no_judge else f" · Judge → {out / 'judge'} ({'mock ' + a.mock if a.mock else '요청만' if a.no_call else f'상한 {a.max_requests} 요청'})")

    J = None if a.no_judge else JudgeRun(a, cfg, out / "judge")
    if J:
        rv._W["judge_hook"] = J.hook
        rv._W["on_dataset"] = J.on_dataset
    ra = argparse.Namespace(stage1=a.stage1, out=out / "rule", config=a.config, types=a.types, only=a.only, limit=a.limit, sample=a.sample,
                            seed=a.seed, scan_cap=a.scan_cap, candidates=a.candidates, include_excluded=a.include_excluded,
                            overwrite=a.resume, workers=a.workers, chunk_rows=a.chunk_rows, chunk_mb=a.chunk_mb, tmp_dir=a.tmp_dir, heavy_gb=a.heavy_gb)
    try:
        rv.cmd_score(ra)
    finally:
        rv._W.pop("judge_hook", None)
        rv._W.pop("on_dataset", None)
        if J:
            J.close()
    rule_check.main(["--rule", str(out / "rule"), "--out", str(out / "rule_check.md")])
    if J and (out / "judge" / "responses.jsonl").stat().st_size:
        jv.cmd_score(argparse.Namespace(judge=out / "judge", out=None, config=a.config))
        judge_check.main(["--judge", str(out / "judge"), "--rule", str(out / "rule"), "--out", str(out / "judge_check.md")])
    plog.info("끝: %s (rule_check.md%s)", out, " · judge_check.md" if J else "")


if __name__ == "__main__":
    main()

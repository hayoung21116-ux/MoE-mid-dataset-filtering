"""Judge API 호출: requests.jsonl → (OpenAI 호환 · Azure gateway) → responses.jsonl.

요청은 judge_v2.py prepare (또는 run_pipeline.py) 가 만든다. 이 파일은 보내고 받기만 한다.
이미 성공한 uid 는 건너뛰므로 같은 명령을 다시 돌리면 이어서 보낸다.

    python scripts/stage3_judge.py ping  [--api-type azure | --base-url http://<서버>/v1 --model <이름>]
    python scripts/stage3_judge.py call --requests <judge>/requests.jsonl [--workers 8] [--limit 20]

- 사내 Azure gateway: ~/.bashrc 의 AZURE_GPT4o_API_KEY · AZURE_API_MODEL · AZURE_API_VERSION · AZURE_GPT4o_API_BASE 를 쓴다 (--api-type azure).
  proxy 는 기본 http://127.0.0.1:9090 (portforward_gpt.sh). 셸의 https_proxy 보다 먼저 쓴다. 끄려면 --no-proxy.
- OpenAI 호환 서버 (vLLM · SGLang 으로 띄운 DeepSeek 등): --api-type openai --base-url http://<host>:<port>/v1 --model <served name>
  --key-env 로 키 환경 변수 (키가 없는 서버면 빈 값으로 둬도 됨) · 사내 망이면 --no-proxy.
- 키는 환경 변수로만. 인자 · 파일에 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import datetime as dt
import json
import logging
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("stage3_judge")


def setup_logging(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in (logging.FileHandler(path, encoding="utf-8"), logging.StreamHandler()):
        h.setFormatter(fmt)
        root.addHandler(h)


def done_uids(p: Path) -> set[str]:
    """이미 받은 uid (오류 없이 읽히는 Judge v2 답). JSON 이 깨진 답은 다시 보낸다."""
    if not p.exists():
        return set()
    import judge_v2
    out = set()
    for r in read_jsonl(p):
        d = None if r.get("error") else judge_v2.parse_json(r.get("content"))
        if isinstance(d, dict) and isinstance(d.get("units"), list):
            out.add(r["uid"])
    return out


def read_jsonl(p: Path):
    with p.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


AZURE_ENV = dict(key="AZURE_GPT4o_API_KEY", model="AZURE_API_MODEL", version="AZURE_API_VERSION", base="AZURE_GPT4o_API_BASE")


def apply_api_env(a):
    """인자로 안 준 값을 환경 변수로 채운다. azure: 사내 ~/.bashrc 의 AZURE_* (값은 저장소에 쓰지 않는다)."""
    az = a.api_type == "azure"
    env = os.environ.get
    if a.model is None:
        a.model = env(AZURE_ENV["model"]) if az else "gpt-6"
        if not a.model:
            raise SystemExit(f"--model 도 ${AZURE_ENV['model']} 도 없습니다")
    if not hasattr(a, "key_env"):           # export-batch 는 주소가 필요 없다
        return
    a.key_env = a.key_env or (AZURE_ENV["key"] if az else "OPENAI_API_KEY")
    a.auth_header = a.auth_header or ("api-key" if az else "Authorization")
    a.auth_prefix = ("" if az else "Bearer") if a.auth_prefix is None else a.auth_prefix
    if az:
        a.api_version = a.api_version or env(AZURE_ENV["version"])
        if not a.url:
            base = a.base_url or env(AZURE_ENV["base"])
            if not base:
                raise SystemExit(f"--base-url 도 ${AZURE_ENV['base']} 도 없습니다")
            a.url = base.rstrip("/") + f"/openai/deployments/{a.model}/chat/completions"
    else:
        a.base_url = a.base_url or env("OPENAI_BASE_URL", "https://api.openai.com/v1")


def _check_proxy(px: str):
    """proxy 가 이 컴퓨터 (127.0.0.1 · localhost) 인데 포트가 닫혀 있으면 바로 멈춘다 (요청마다 연결 거부가 나지 않게)."""
    import socket
    u = urllib.parse.urlparse(px)
    if u.hostname not in ("127.0.0.1", "localhost") or not u.port:
        return
    try:
        socket.create_connection((u.hostname, u.port), timeout=3).close()
    except OSError:
        raise SystemExit(f"proxy {px} 에 연결할 수 없습니다 — 사내에서는 portforward_gpt.sh 로 {u.port} 포트를 먼저 연다 (proxy 없이 부르려면 --no-proxy)")


class Gateway:
    """API 를 부르는 곳. 사내 gateway 는 OpenAI 와 주소 · 키 헤더 · 인증서가 다를 수 있어 인자로 맞춘다 (값은 하영님이 사내에서 확인)."""

    def __init__(self, a, key: str | None):
        self.url = a.url or a.base_url.rstrip("/") + "/chat/completions"
        if a.api_version:                                  # Azure 식 gateway: ?api-version=...
            self.url += ("&" if "?" in self.url else "?") + "api-version=" + a.api_version
        self.headers = {"Content-Type": "application/json"}
        if key:
            self.headers[a.auth_header] = (a.auth_prefix + " " + key).strip() if a.auth_prefix else key
        for h in a.header or []:                           # 비밀이 아닌 헤더만 (예: X-Team: moe)
            k, _, v = h.partition(":")
            self.headers[k.strip()] = v.strip()
        ctx = None
        if a.insecure:                                     # 사내 망이 TLS 를 중간에서 다시 서명할 때, 인증서 파일이 없으면 마지막 수단
            import ssl
            ctx = ssl._create_unverified_context()
            print("주의 --insecure: TLS 인증서를 확인하지 않습니다 (사내 망에서만. 가능하면 --ca-bundle 로)", file=sys.stderr)
        elif a.ca_bundle:                                  # 사내 인증서
            import ssl
            ctx = ssl.create_default_context(cafile=a.ca_bundle)
            if hasattr(ssl, "VERIFY_X509_STRICT"):
                ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT   # Python 3.13+ 기본값. 사내 proxy CA 는 이 엄격 검사에 걸리는 일이 많다 (확인은 그대로 함)
        handlers = [urllib.request.HTTPSHandler(context=ctx)] if ctx else []
        self.proxy = None
        if a.no_proxy:                                     # 사내 주소인데 환경의 proxy 를 타면 막힌다
            handlers.append(urllib.request.ProxyHandler({}))
        else:
            # 12/30 하영님: 사내에서는 portforward_gpt.sh 가 연 127.0.0.1:9090 proxy 로 불러야 한다. 셸의 일반 https_proxy (사내 웹 필터) 는
            # Azure 주소를 차단 정책 (HTTP 403) 으로 막으므로 Judge 호출에는 쓰지 않는다 → --proxy 가 언제나 먼저 (환경 proxy 를 쓰려면 --proxy "$https_proxy")
            px = getattr(a, "proxy", None) or os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
            if px:
                self.proxy = px
                handlers.append(urllib.request.ProxyHandler({"http": px, "https": px}))
                _check_proxy(px)
        self.opener = urllib.request.build_opener(*handlers)
        self.timeout = a.timeout

    def post(self, body: dict) -> dict:
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST", headers=self.headers)
        with self.opener.open(req, timeout=self.timeout) as r:
            return json.load(r)

    def shown(self) -> str:                                 # 로그용: 키는 가린다
        return f"{self.url} headers={[k for k in self.headers]}" + (f" proxy={self.proxy}" if self.proxy else "")


def body_of(req: dict, a) -> dict:
    # trajectory 판정(v4) 요청은 step 수에 맞춘 max_tokens 를 들고 온다. --max-tokens 가 더 크면 그것
    b = dict(model=a.model, messages=req["messages"], max_completion_tokens=max(a.max_tokens, req.get("max_tokens") or 0))
    if a.json_mode:
        b["response_format"] = {"type": "json_object"}
    if a.temperature is not None:
        b["temperature"] = a.temperature
    if a.reasoning_effort:
        b["reasoning_effort"] = a.reasoning_effort
    if a.extra_body:
        b.update(json.loads(a.extra_body))
    return b


def make_one(a, gw):
    """요청 하나를 보내는 함수 (재시도 · --rpm 간격 포함). cmd_call 과 run_pipeline 이 같이 쓴다 (12/30)."""
    lock, gap, last = threading.Lock(), (60.0 / a.rpm if a.rpm else 0.0), [0.0]

    def one(req):
        for attempt in range(a.retries + 1):
            if gap:
                with lock:
                    wait = last[0] + gap - time.time()
                    last[0] = max(time.time(), last[0] + gap)
                if wait > 0:
                    time.sleep(wait)
            t0 = time.time()
            try:
                r = gw.post(body_of(req, a))
                ch = (r.get("choices") or [{}])[0]
                return dict(uid=req["uid"], content=(ch.get("message") or {}).get("content"), finish=ch.get("finish_reason"),
                            usage=r.get("usage"), model=r.get("model") or a.model, seconds=round(time.time() - t0, 1))
            except urllib.error.HTTPError as e:
                msg = f"HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}"
                if e.code not in (408, 409, 429) and e.code < 500:
                    return dict(uid=req["uid"], error=msg)
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"[:300]
            time.sleep(min(60, 2 ** attempt + random.random()))
        return dict(uid=req["uid"], error=msg)

    return one


def cmd_call(a):
    setup_logging(a.requests.parent / "call.log")
    key = os.environ.get(a.key_env)
    if not key and not a.dry_run:
        raise SystemExit(f"환경 변수 {a.key_env} 에 API 키가 없습니다 (키는 인자 · 파일에 쓰지 않는다)")
    out = a.out or a.requests.parent / "responses.jsonl"
    skip = done_uids(out)
    # 12/30: 요청 본문을 다 올리지 않는다 (전체 실행의 requests.jsonl 은 수십 GB, 컨테이너 메모리 28GB). 줄 위치만 모아 두고 보낼 때 읽는다
    offs = []
    with open(a.requests, "rb") as f:
        while True:
            off = f.tell()
            line = f.readline()
            if not line:
                break
            if line.strip() and json.loads(line)["uid"] not in skip:
                offs.append(off)
    n_left_all = len(offs)                               # --limit 밖까지 포함한 남은 행
    if a.shuffle:
        random.Random(0).shuffle(offs)
    if a.limit:
        offs = offs[:a.limit]

    def iter_reqs():
        with open(a.requests, "rb") as f:
            for off in offs:
                f.seek(off)
                yield json.loads(f.readline())

    n_send = len(offs)
    gw = Gateway(a, key)
    log.info("call: %s → %s (%d행, 이미 받음 %d) model=%s workers=%d rpm=%s", a.requests, gw.shown(), n_send, len(skip), a.model, a.workers, a.rpm or "-")
    if a.dry_run:
        if offs:
            print(json.dumps(body_of(next(iter_reqs()), a), ensure_ascii=False, indent=1)[:6000])
        return
    n_ok, n_err, usage = [0], [0], collections.Counter()
    fout = out.open("a", encoding="utf-8")
    one = make_one(a, gw)

    t0 = last_log = time.time()

    def progress(k: int, final=False):
        el = time.time() - t0
        rate = k / el if el else 0.0                     # 행/초 (동시 요청 포함한 실제 속도)
        left = (n_send - k) / rate if rate else 0
        eta = (dt.datetime.now() + dt.timedelta(seconds=left)).strftime("%H:%M")
        log.info("%d/%d (%.0f%%) 성공 %d · 실패 %d · 경과 %s · %.1f행/분 · 남은 약 %s (끝 %s 예상) · token 입력 %s 출력 %s",
                 k, n_send, 100 * k / max(1, n_send), n_ok[0], n_err[0], hms(el), rate * 60, hms(left), eta,
                 f"{usage['prompt_tokens']:,}", f"{usage['completion_tokens']:,}")
        rest = n_left_all - k
        if final and rest > 0 and rate:
            log.info("이 속도(workers %d)면 %s 의 남은 %d행은 약 %s 걸림 · 입력 token 약 %s", a.workers, a.requests.name, rest, hms(rest / rate),
                     f"{usage['prompt_tokens'] // max(1, n_ok[0]) * rest:,}" if n_ok[0] else "?")

    def bounded(ex):
        """동시에 들고 있는 요청은 workers × 2 (12/30). 끝난 순서대로 (fu, 요청의 prompt_version)."""
        pend = {}
        for r in iter_reqs():
            pend[ex.submit(one, r)] = r.get("prompt_version")
            if len(pend) >= a.workers * 2:
                done, _ = cf.wait(pend, return_when=cf.FIRST_COMPLETED)
                for fu in done:
                    yield fu, pend.pop(fu)
        for fu in cf.as_completed(list(pend)):
            yield fu, pend.pop(fu)

    with cf.ThreadPoolExecutor(a.workers) as ex:
        for k, (fu, pv) in enumerate(bounded(ex), 1):  # 끝난 순서대로 (느린 요청 하나가 진행 표시를 막지 않게)
            res = fu.result()
            res.update(prompt_version=pv, at=dt.datetime.now().isoformat(timespec="seconds"))
            fout.write(json.dumps(res, ensure_ascii=False) + "\n")
            fout.flush()
            if res.get("error"):
                n_err[0] += 1
                if n_err[0] <= 5:
                    log.warning("%s: %s", res["uid"], res["error"])
            else:
                n_ok[0] += 1
                usage.update({k2: v for k2, v in (res.get("usage") or {}).items() if isinstance(v, int)})
            if k == n_send:
                progress(k, final=True)
            elif k == 5 or time.time() - last_log >= a.progress:   # 처음 5행에서 한 번 (첫 예상), 그 뒤 --progress 초마다
                progress(k)
                last_log = time.time()
    fout.close()
    log.info("끝: 성공 %d · 실패 %d → %s (실패한 행은 다시 돌리면 다시 보낸다)", n_ok[0], n_err[0], out)


def hms(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def cmd_ping(a):
    """gateway 에 짧은 요청 하나를 보내 주소 · 키 · 모델 · JSON 모드가 되는지 본다 (데이터 없이)."""
    key = os.environ.get(a.key_env)
    if not key:
        print(f"주의: 환경 변수 {a.key_env} 가 비어 있음 (키 없이 보냄)")
    gw = Gateway(a, key)
    req = dict(messages=[dict(role="system", content="You are a JSON API. Reply with JSON only."),
                         dict(role="user", content='Reply in JSON only: {"units": [], "ping": "ok"}')])
    import ssl
    from urllib.request import getproxies
    px = {} if a.no_proxy else getproxies()
    mask = lambda u: re.sub(r"//[^/@]*@", "//***@", u)
    print(f"Python {sys.version.split()[0]} · {ssl.OPENSSL_VERSION}")
    print("proxy:", "안 씀 (--no-proxy)" if a.no_proxy else mask(gw.proxy or px.get("https", "없음")))
    if a.insecure:
        print("CA: 확인 안 함 (--insecure)")
    elif a.ca_bundle:
        ok = os.path.isfile(a.ca_bundle) and os.access(a.ca_bundle, os.R_OK)
        n = open(a.ca_bundle, encoding="utf-8", errors="replace").read().count("BEGIN CERTIFICATE") if ok else 0
        print(f"CA: {a.ca_bundle} ({'인증서 ' + str(n) + '개' if ok else '없거나 읽을 수 없음'})")
    else:
        print("CA: Python 기본 (", ssl.get_default_verify_paths().cafile, ")")
    print("보냄:", gw.shown(), "model", a.model)
    t0 = time.time()
    try:
        r = gw.post(body_of(req, a))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code}: {e.read()[:800].decode('utf-8', 'replace')}")
    except Exception as e:
        raise SystemExit(f"{type(e).__name__}: {e}")
    ch = (r.get("choices") or [{}])[0]
    content = (ch.get("message") or {}).get("content")
    try:
        q, err = json.loads(content or ""), None
    except ValueError as e:
        q, err = None, str(e)
    print(f"{time.time() - t0:.1f}s · model {r.get('model')} · finish {ch.get('finish_reason')} · usage {r.get('usage')}")
    print("답:", (content or "")[:500])
    print("JSON 읽기:", "OK" if q else f"실패 ({err})")


def add_api_args(p):
    p.add_argument("--model", default=None, help="모델 이름. Azure 면 deployment 이름 (기본: Azure 는 $AZURE_API_MODEL, 아니면 gpt-6)")
    p.add_argument("--api-type", default=os.environ.get("API_TYPE", "openai"), choices=["openai", "azure"],
                   help="azure 면 ~/.bashrc 의 AZURE_* 환경 변수를 쓴다 (기본: 환경 변수 API_TYPE)")
    p.add_argument("--max-tokens", type=int, default=4000, help="max_completion_tokens (추론 모델은 생각 token 도 여기서 씀)")
    p.add_argument("--temperature", type=float, default=None, help="안 주면 보내지 않음 (모델 기본값)")
    p.add_argument("--reasoning-effort", default=None, help="안 주면 보내지 않음 (low · medium · high)")
    p.add_argument("--no-json-mode", dest="json_mode", action="store_false", help="response_format=json_object 를 보내지 않음")
    p.add_argument("--extra-body", default=None, help="요청 body 에 더할 JSON (예: '{\"seed\": 1}')")


def add_gw_args(p):
    p.add_argument("--base-url", default=None,
                   help="openai: <base-url>/chat/completions (기본 $OPENAI_BASE_URL). azure: <base-url>/openai/deployments/<model>/chat/completions (기본 $AZURE_GPT4o_API_BASE)")
    p.add_argument("--url", default=os.environ.get("JUDGE_URL"), help="전체 주소를 그대로 쓸 때 (--base-url 무시). 환경 변수 JUDGE_URL 로도")
    p.add_argument("--api-version", default=None, help="?api-version= 값 (azure 기본 $AZURE_API_VERSION)")
    p.add_argument("--key-env", default=None, help="API 키가 든 환경 변수 이름 (기본: azure 는 AZURE_GPT4o_API_KEY, 아니면 OPENAI_API_KEY)")
    p.add_argument("--auth-header", default=None, help="키를 넣는 헤더 (기본: azure 는 api-key, 아니면 Authorization)")
    p.add_argument("--auth-prefix", default=None, help="키 앞 글자 (기본: azure 는 없음, 아니면 Bearer)")
    p.add_argument("--header", action="append", help="더 보낼 헤더 'Name: value' (비밀이 아닌 것만, 여러 번)")
    p.add_argument("--ca-bundle", default=os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE"), help="사내 인증서 파일")
    p.add_argument("--no-proxy", action="store_true", help="proxy 를 쓰지 않음 (환경 변수 · --proxy 모두)")
    p.add_argument("--proxy", default="http://127.0.0.1:9090", help="Judge 호출에 쓸 proxy. 셸의 https_proxy 보다 먼저 (사내 기본: portforward_gpt.sh 의 127.0.0.1:9090 — 셸의 일반 proxy 는 Azure 를 403 으로 막음). 끄려면 --no-proxy")
    p.add_argument("--insecure", action="store_true", help="TLS 인증서를 확인하지 않음 (self-signed certificate 오류가 나고 사내 인증서 파일이 없을 때만)")
    p.add_argument("--timeout", type=int, default=300)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    api_args, gw_args = add_api_args, add_gw_args

    p = sub.add_parser("ping", help="gateway 에 짧은 요청 하나 (주소 · 키 · 모델 확인)")
    gw_args(p)
    api_args(p)

    p = sub.add_parser("call", help="requests.jsonl → API → responses.jsonl (이미 받은 uid 는 건너뜀)")
    p.add_argument("--requests", type=Path, required=True)
    p.add_argument("--out", type=Path, help="기본: requests 옆 responses.jsonl (이어 쓰기)")
    gw_args(p)
    api_args(p)
    p.add_argument("--workers", type=int, default=4, help="동시 요청 수")
    p.add_argument("--rpm", type=float, default=0, help="분당 요청 상한 (0 이면 없음)")
    p.add_argument("--retries", type=int, default=5, help="429 · 5xx · 네트워크 오류 재시도")
    p.add_argument("--limit", type=int, default=0, help="이번에 보낼 최대 행 (시험용)")
    p.add_argument("--shuffle", action="store_true", help="섞어서 보냄 (--limit 시험을 데이터셋 여러 개에 퍼뜨림)")
    p.add_argument("--dry-run", action="store_true", help="보내지 않고 첫 요청 body 만 출력")
    p.add_argument("--progress", type=int, default=30, help="진행 · 남은 시간을 몇 초마다 로그에 쓸지 (기본 30)")


    a = ap.parse_args(argv)
    if not a.cmd:                       # 명령 없이 부르면 순서 안내(이 파일 맨 위 설명)를 보여 준다
        ap.print_help()
        raise SystemExit(2)
    if hasattr(a, "api_type"):
        apply_api_env(a)
    {"ping": cmd_ping, "call": cmd_call}[a.cmd](a)


if __name__ == "__main__":
    main()

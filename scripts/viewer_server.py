#!/usr/bin/env python3
"""Stage 1/2 viewer 서버. 브라우저에서 파일 경로를 입력하면 이 서버가 읽어 준다.

  python scripts/viewer_server.py [--port 8765] [--host 127.0.0.1]
  → http://localhost:8765/stage1_viewer.html , /stage2_viewer.html , /stage3_viewer.html

/row?path=<데이터셋 폴더>&dataset=<id>&split=<split>&idx=<row_idx> 는 원본 행 하나를 읽어
Stage 2 adapter 로 푼 step(instruction · history · 관찰 · action)과 원본 레코드를 JSON 으로 준다 (stage3_viewer 용).
앞에서부터 idx 번째까지 읽으므로 큰 데이터셋의 뒤쪽 행은 몇십 초 걸릴 수 있다.

서버를 띄운 사용자 권한으로 읽을 수 있는 파일은 무엇이든 /file 로 나간다.
그래서 기본은 127.0.0.1 만 받는다 (원격 PC 에서는 ssh -L 8765:localhost:8765 로 접속).
"""
import argparse, itertools, json, os, sys, urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=HERE, **k)

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/row":
            return self.send_row(urllib.parse.parse_qs(u.query), head)
        if u.path != "/file":
            return super().do_HEAD() if head else super().do_GET()
        p = os.path.expanduser(urllib.parse.parse_qs(u.query).get("path", [""])[0].strip())
        if not os.path.isfile(p):
            return self.send_error(404, "file not found")
        try:
            f = open(p, "rb")
        except OSError as e:
            return self.send_error(403, "cannot read")
        with f:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
            self.end_headers()
            while not head and (chunk := f.read(1 << 20)):
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break

    def send_row(self, q, head=False):
        g = lambda k, d="": q.get(k, [d])[0].strip()
        try:
            body = json.dumps(read_row(g("path"), g("dataset"), g("split"), int(g("idx", "-1")), int(g("max", "20000"))),
                              ensure_ascii=False, default=str).encode()
            code = 200
        except Exception as e:  # 화면에 이유를 보여 준다
            body, code = json.dumps(dict(error=f"{type(e).__name__}: {e}"), ensure_ascii=False).encode(), 500
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)


def _cut(v, n):
    """긴 문자열 · list 는 잘라서 보낸다 (브라우저가 버벅이지 않게)."""
    if isinstance(v, str):
        return v if len(v) <= n else v[:n] + f" …(+{len(v) - n:,}자)"
    if isinstance(v, dict):
        return {k: _cut(x, n) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_cut(x, n) for x in v[:200]] + ([f"…(+{len(v) - 200}개)"] if len(v) > 200 else [])
    return v


def read_row(path: str, ds: str, split: str, idx: int, n: int) -> dict:
    """Stage 2 와 같은 방법으로 split 파일을 골라 idx 번째 행을 읽는다 (row_idx 가 같은 행을 가리키도록)."""
    sys.path.insert(0, HERE)
    from pathlib import Path
    import data_loader as dl
    import row_rules_sim as rr
    p = Path(os.path.expanduser(path))
    if not p.is_dir() or idx < 0:
        raise ValueError(f"path 가 폴더가 아니거나 idx 가 없음: {path} {idx}")
    sp = dl.splits(p)
    only = (rr.ADAPTERS.get(ds) or {}).get("files")
    if only:
        sp = {"train": [p / f for f in only]}
    if split not in sp:
        raise ValueError(f"split {split!r} 이 없음 (있는 것: {', '.join(sp)})")
    r = next(itertools.islice(dl.iter_rows(sp[split], limit=idx + 1), idx, None), None)
    if r is None:
        raise ValueError(f"{split} 에 {idx} 번째 행이 없음")
    steps, err = [], None
    try:
        for s in rr.adapt(ds, [r]):
            d = {k: s.get(k) for k in ("instruction", "history", "obs_kind", "obs", "raw_output", "target", "prev_obs") if s.get(k) not in (None, "", [])}
            if set(d) - {"obs_kind"}:   # go-browse · GUI 데이터셋처럼 adapt 가 아닌 다른 길로 규칙을 거는 데이터셋은 빈 step 이 나온다 → 원본만 보여 줌
                steps.append(_cut(d, n))
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    return dict(dataset=ds, split=split, row_idx=idx, steps=steps, adapt_error=err, raw=_cut(r, 3000))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    print(f"http://{a.host}:{a.port}/stage1_viewer.html   /stage2_viewer.html   /stage3_viewer.html")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()

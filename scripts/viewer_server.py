#!/usr/bin/env python3
"""Stage 1/2 viewer 서버. 브라우저에서 파일 경로를 입력하면 이 서버가 읽어 준다.

  python scripts/viewer_server.py [--port 8765] [--host 127.0.0.1]
  → http://localhost:8765/stage1_viewer.html , /stage2_viewer.html

서버를 띄운 사용자 권한으로 읽을 수 있는 파일은 무엇이든 /file 로 나간다.
그래서 기본은 127.0.0.1 만 받는다 (원격 PC 에서는 ssh -L 8765:localhost:8765 로 접속).
"""
import argparse, os, urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=HERE, **k)

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        u = urllib.parse.urlparse(self.path)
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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    print(f"http://{a.host}:{a.port}/stage1_viewer.html   /stage2_viewer.html")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()

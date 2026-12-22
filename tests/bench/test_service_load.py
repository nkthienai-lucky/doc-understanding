import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from bench.service_load import first_hit_rank, report, run


def test_first_hit_rank():
    assert first_hit_rank(["abc", "Thử Việc 60"], ["thử việc"]) == 2
    assert first_hit_rank(["abc"], ["xyz"]) is None
    assert first_hit_rank(["abc"], []) is None


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["query"] == "boom":
            self.send_response(500)
            self.end_headers()
            return
        payload = json.dumps({"hits": [{"text": "noi dung " + body["query"]}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def test_run_counts_errors_and_quality():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        qs = [
            {"text": "nghi phep", "gold_spans": ["nghi phep"]},
            {"text": "luong", "gold_spans": ["khong co"]},
            {"text": "boom", "gold_spans": ["x"]},
        ]
        stats, wall = run(url, "k", qs, concurrency=2, rounds=2)
    finally:
        server.shutdown()
    row = report(stats, wall, 2)
    assert row["errors"] == 2 and row["requests"] == 6
    assert row["hit_at_5"] == 0.5 and row["mrr_at_5"] == 0.5
    assert row["p95_ms"] >= row["p50_ms"] > 0

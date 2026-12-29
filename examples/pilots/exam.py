"""Single-student synthetic exam on an ephemeral loopback port. Never use real data."""
import argparse
import json
import os
import sqlite3
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Exam:
    def __init__(self, path, deadline, clock=time.time):
        self.path, self.clock = path, clock
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS exam(id INTEGER PRIMARY KEY, deadline REAL)")
            db.execute("INSERT OR IGNORE INTO exam VALUES (1,?)", (deadline,))
            db.execute("""CREATE TABLE IF NOT EXISTS submission(
                attempt INTEGER PRIMARY KEY, answer TEXT, outcome TEXT)""")

    def submit(self, answer):
        if not isinstance(answer, str) or not 0 < len(answer) <= 1500:
            raise ValueError("Invalid answer")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            deadline, = db.execute("SELECT deadline FROM exam WHERE id=1").fetchone()
            outcome = "late-review" if self.clock() >= deadline else "accepted"
            db.execute("INSERT OR IGNORE INTO submission VALUES (1,?,?)", (answer, outcome))
            previous, status = db.execute("SELECT answer,outcome FROM submission WHERE attempt=1").fetchone()
            if previous != answer:
                raise ValueError("Attempt already submitted")
            return {"receipt": 1, "status": status}

    def status(self):
        with closing(sqlite3.connect(self.path)) as db:
            deadline, = db.execute("SELECT deadline FROM exam WHERE id=1").fetchone()
            row = db.execute("SELECT outcome FROM submission WHERE attempt=1").fetchone()
        return {"deadline": deadline, "closed": self.clock() >= deadline,
                "outcome": row[0] if row else None}


class Handler(BaseHTTPRequestHandler):
    def respond(self, body, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.server.exam.status()
            return self.respond(json.dumps(dict(app="exam", pid=os.getpid(),
                                digest=os.getenv("AGENTC_DEMO_DIGEST"))).encode(), "application/json")
        if self.path == "/status":
            return self.respond(json.dumps(self.server.exam.status()).encode(), "application/json")
        routes = {"/": ("exam.html", "text/html"), "/sw.js": ("sw.js", "text/javascript")}
        if self.path not in routes:
            return self.send_error(404)
        name, mime = routes[self.path]
        self.respond(Path(__file__).with_name(name).read_bytes(), mime)

    def do_POST(self):
        if (self.path != "/submit" or self.headers.get("Origin") != self.server.origin
                or self.headers.get("Content-Type") != "application/json"):
            return self.send_error(403)
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 16384:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            receipt = self.server.exam.submit(payload["answer"])
        except (KeyError, ValueError, TypeError):
            return self.send_error(409)
        self.respond(json.dumps(receipt).encode(), "application/json")

    def log_message(self, *_):
        pass


def serve(exam, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.exam = exam
    server.origin = "http://127.0.0.1:" + str(server.server_port)
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--minutes", type=int, default=60)
    args = parser.parse_args()
    if args.minutes < 1:
        parser.error("Expected a positive exam duration")
    with serve(Exam(args.db, time.time() + args.minutes * 60), args.port) as server:
        print(server.origin, flush=True)
        server.serve_forever()

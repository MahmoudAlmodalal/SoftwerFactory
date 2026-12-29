"""Standalone local records service. Run with python3 -I server.py."""
import argparse
from contextlib import closing
from datetime import date
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
import time

BASE = Path(__file__).resolve().parent
ROLES = ("admin", "editor", "viewer")


def identifier(value):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", value):
        raise ValueError("Invalid SQL identifier")
    return '"' + value + '"'


def table(name):
    return "records_" + identifier(name).strip('"')


def ddl(schema):
    statements = []
    for entity in schema["entities"]:
        columns = ["id INTEGER PRIMARY KEY AUTOINCREMENT"]
        for field in entity["fields"]:
            kind = {"number": "REAL", "reference": "INTEGER",
                    "text": "TEXT", "date": "TEXT"}[field["type"]]
            definition = identifier(field["name"]) + " " + kind
            if field["required"]:
                definition += " NOT NULL"
            if field["type"] == "reference":
                definition += " REFERENCES " + table(field["ref"]) + "(id) ON DELETE RESTRICT"
            columns.append(definition)
        for group in entity["unique"]:
            columns.append("UNIQUE (" + ", ".join(map(identifier, group)) + ")")
        statements.append("CREATE TABLE IF NOT EXISTS " + table(entity["id"])
                          + " (\n  " + ",\n  ".join(columns) + "\n);")
    return "\n".join(statements) + "\n"


def normalize(field, value):
    if value is None or value == "":
        if field["required"]:
            raise ValueError("أكمل الحقول المطلوبة")
        return None
    kind = field["type"]
    if kind == "text" and isinstance(value, str) and 0 < len(value.strip()) <= 512:
        return value.strip()
    if kind == "number" and type(value) in (int, float) and abs(value) <= 1e12 and math.isfinite(value):
        return value
    if kind == "reference" and type(value) is int and 0 < value < 2**53:
        return value
    if kind == "date" and isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        return date.fromisoformat(value).isoformat()
    raise ValueError("قيمة غير صالحة في أحد الحقول")


class Store:
    def __init__(self, schema, path):
        self.path = path
        self.schema = schema
        self.entities = {item["id"]: item for item in schema["entities"]}
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Expected a regular database")
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS app_version (id INTEGER PRIMARY KEY, spec TEXT)")
            spec = json.dumps(schema["entities"], sort_keys=True)
            db.execute("INSERT OR IGNORE INTO app_version VALUES (1, ?)", (spec,))
            if db.execute("SELECT spec FROM app_version WHERE id=1").fetchone()[0] != spec:
                raise ValueError("Schema changed. Back up the old data and migrate before restarting.")
            for statement in ddl(schema).split(";"):
                if statement.strip():
                    db.execute(statement)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        return db

    def request(self, role, method, path, data):
        if role not in ROLES:
            return 401, {"error": "سجّل الدخول"}
        if method != "GET" and (role == "viewer" or (method == "DELETE" and role != "admin")):
            return 403, {"error": "لا تملك صلاحية هذه العملية"}
        if path == "/api/schema" and method == "GET":
            return 200, self.schema
        with closing(self.connect()) as db, db:
            if path == "/api/reports" and method == "GET":
                db.execute("BEGIN")
                reports = []
                for item in self.schema["reports"]:
                    name = table(item["entity"])
                    count = db.execute("SELECT COUNT(*) FROM " + name).fetchone()[0]
                    metrics = []
                    for field in self.entities[item["entity"]]["fields"]:
                        if field["type"] == "number":
                            column = identifier(field["name"])
                            row = db.execute(f"SELECT COUNT({column}), AVG({column}), SUM({column}) "
                                             f"FROM {name}").fetchone()
                            metrics.append(dict(label=field["label"], count=row[0], average=row[1], total=row[2]))
                    reports.append(dict(item, count=count, metrics=metrics))
                return 200, {"reports": reports}
            match = re.fullmatch(r"/api/records/([a-z0-9_]+)(?:/([1-9][0-9]{0,15}))?", path)
            if not match or match[1] not in self.entities:
                return 404, {"error": "غير موجود"}
            key, raw_id = match.groups()
            name = table(key)
            if not raw_id and method == "GET":
                return 200, {"rows": [dict(row) for row in db.execute("SELECT * FROM " + name + " ORDER BY id")]}
            if raw_id and method == "DELETE":
                changed = db.execute("DELETE FROM " + name + " WHERE id=?", (int(raw_id),))
            elif (raw_id and method == "PUT") or (not raw_id and method == "POST"):
                fields = self.entities[key]["fields"]
                if not set(data) <= {f["name"] for f in fields}:
                    raise ValueError("Unknown field")
                values = [normalize(f, data.get(f["name"])) for f in fields]
                columns = [identifier(f["name"]) for f in fields]
                if not raw_id:
                    changed = db.execute("INSERT INTO " + name + " (" + ",".join(columns)
                                         + ") VALUES (" + ",".join(["?"] * len(fields)) + ")", values)
                    return 201, {"id": changed.lastrowid}
                changed = db.execute("UPDATE " + name + " SET " + ",".join(c + "=?" for c in columns)
                                     + " WHERE id=?", [*values, int(raw_id)])
            else:
                return 405, {"error": "عملية غير متاحة"}
            if not changed.rowcount:
                return 404, {"error": "لم يعد السجل موجوداً"}
            return 200, {"id": int(raw_id)}


def server(store, port=0):
    tokens = {role: secrets.token_urlsafe(24) for role in ROLES}
    sessions = {}
    lock = Lock()
    cookie = "session_" + secrets.token_hex(8)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, value, mime="application/json", session=None):
            body = value if isinstance(value, bytes) else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            if session is not None:
                self.send_header("Set-Cookie", f"{cookie}={session}; Path=/api/; HttpOnly; SameSite=Strict; "
                                 + ("Max-Age=28800" if session else "Max-Age=0"))
            self.end_headers()
            self.wfile.write(body)

        def handle_request(self):
            if self.headers.get("Host") != address or self.headers.get("Origin", url) != url:
                return self.respond(403, {"error": "طلب مرفوض"})
            path = self.path
            method = self.command
            data = {}
            if method == "GET":
                static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript")}
                if path in static:
                    file, mime = static[path]
                    return self.respond(200, (BASE / file).read_bytes(), mime)
            else:
                if (self.headers.get("Origin") != url or self.headers.get("X-Factory") != "1"
                        or self.headers.get_content_type() != "application/json"):
                    return self.respond(403, {"error": "طلب مرفوض"})
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 65536:
                    raise ValueError("Expected a bounded JSON request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object")
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
            sid = cookies[cookie].value if cookie in cookies else ""
            with lock:
                now = time.monotonic()
                for expired in [s for s, (_, end) in sessions.items() if end <= now]:
                    del sessions[expired]
                role = sessions.get(sid, (None,))[0]
                if method == "POST" and path == "/api/login":
                    token = data.get("token")
                    if not isinstance(token, str) or not token.isascii():
                        raise ValueError("Invalid token")
                    role = next((r for r, t in tokens.items() if secrets.compare_digest(t, token)), None)
                    if not role:
                        return self.respond(401, {"error": "رمز الدخول غير صحيح"})
                    sessions.pop(sid, None)
                    if len(sessions) >= 100:
                        sessions.pop(next(iter(sessions)))
                    sid = secrets.token_urlsafe()
                    sessions[sid] = (role, now + 28800)
                    return self.respond(200, {"role": role}, session=sid)
                if method == "POST" and path == "/api/logout":
                    sessions.pop(sid, None)
                    return self.respond(200, {"role": None}, session="")
            if method == "GET" and path == "/api/session":
                return self.respond(200, {"role": role})
            return self.respond(*store.request(role, method, path, data))

        def dispatch(self):
            self.connection.settimeout(10)
            try:
                self.handle_request()
            except (ValueError, TypeError, RecursionError, CookieError):
                self.respond(400, {"error": "تحقق من الحقول المطلوبة وتنسيق القيم"})
            except sqlite3.IntegrityError:
                self.respond(409, {"error": "سجل مكرر أو علاقة غير صالحة أو سجل مرتبط ببيانات أخرى"})
            except sqlite3.Error:
                self.respond(503, {"error": "تعذّر حفظ البيانات. أعد المحاولة."})

        do_GET = do_POST = do_PUT = do_DELETE = dispatch

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    address = "127.0.0.1:" + str(httpd.server_port)
    url = "http://" + address
    return httpd, {"url": url, "tokens": tokens}


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    schema = json.loads((BASE / "schema.json").read_text(encoding="utf-8"))
    service, access = server(Store(schema, BASE / "data.sqlite3"), args.port)
    with service:
        if args.json:
            print(json.dumps(access), flush=True)
        else:
            print("افتح", access["url"], "\nرموز الجلسة للاستخدام المحلي فقط")
            for role, token in access["tokens"].items():
                print(role, token, flush=True)
        try:
            service.serve_forever()
        except KeyboardInterrupt:
            pass

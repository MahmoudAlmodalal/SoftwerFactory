"""Single-day, loopback-only demo clinic with anonymous browser sessions."""
import argparse
import json
import os
import secrets
import sqlite3
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


SLOTS = tuple(f"{hour:02d}:{minute:02d}" for hour in range(9, 17) for minute in (0, 30))
INDEX = Path(__file__).with_name("index.html")
COOKIE = "clinic_session"


def state(db, owner):
    taken = {slot for slot, in db.execute("SELECT slot FROM bookings")}
    bookings, reminders = [], []
    for number, slot, sent in db.execute(
        "SELECT id, slot, reminded FROM bookings WHERE owner = ? ORDER BY slot", (owner,)
    ):
        item = {"id": number, "slot": slot}
        bookings.append(item)
        if sent:
            reminders.append(item)
    return dict(slots=[slot for slot in SLOTS if slot not in taken],
                bookings=bookings, reminders=reminders)


def change(db, owner, route, data):
    if route == "/api/book":
        if set(data) != {"slot"} or data["slot"] not in SLOTS:
            return 400
        added = db.execute(
            "INSERT INTO bookings(slot,owner) VALUES(?,?) ON CONFLICT(slot) DO NOTHING",
            (data["slot"], owner),
        )
        return 200 if added.rowcount else 409
    if route == "/api/reschedule":
        number, slot = data.get("id"), data.get("slot")
        if (set(data) != {"id", "slot"} or type(number) is not int
                or not 0 < number < 2**63 or slot not in SLOTS):
            return 400
        previous = db.execute("SELECT slot FROM bookings WHERE id=? AND owner=?",
                              (number, owner)).fetchone()
        if previous is None:
            return 403
        if previous[0] == slot:
            return 200
        # The unique slot constraint keeps the original reservation intact on conflict.
        moved = db.execute("UPDATE OR IGNORE bookings SET slot=?, reminded=0 WHERE id=? AND owner=?",
                           (slot, number, owner))
        return 200 if moved.rowcount else 409
    if route == "/api/cancel":
        number = data.get("id")
        if set(data) != {"id"} or type(number) is not int or not 0 < number < 2**63:
            return 400
        deleted = db.execute(
            "DELETE FROM bookings WHERE id = ? AND owner = ?", (number, owner)
        )
        return 200 if deleted.rowcount else 403
    if data:
        return 400
    # The flag is the in-app notification. No external delivery is attempted.
    db.execute("UPDATE bookings SET reminded = 1 WHERE owner = ? AND reminded = 0", (owner,))
    return 200


class ClinicHandler(BaseHTTPRequestHandler):
    def reply(self, status, payload, cookie=None):
        page = isinstance(payload, bytes)
        body = payload if page else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if cookie:
            self.send_header("Set-Cookie", f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/health":
            with closing(sqlite3.connect(self.server.database)) as db:
                db.execute("SELECT id FROM bookings LIMIT 0")
            return self.reply(200, {"app": "clinic", "pid": os.getpid(),
                                    "digest": os.getenv("AGENTC_DEMO_DIGEST")})
        if route == "/":
            self.reply(200, INDEX.read_bytes())
        elif route == "/api/state":
            self.api(route)
        else:
            self.reply(404, {"error": "not_found"})

    def do_POST(self):
        route = urlsplit(self.path).path
        if route not in ("/api/book", "/api/cancel", "/api/retry", "/api/reschedule"):
            return self.reply(404, {"error": "not_found"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "expected_json"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                raise ValueError
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "invalid_request"})
        self.api(route, data)

    def api(self, route, data=None):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            cookies.clear()
        owner = cookies[COOKIE].value if COOKIE in cookies else ""
        new_cookie = None
        try:
            with closing(sqlite3.connect(self.server.database, timeout=5)) as db, db:
                # Serialize changes and read back the same snapshot for the response.
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM sessions WHERE token = ?", (owner,)).fetchone():
                    new_cookie = owner = secrets.token_urlsafe(32)
                    db.execute("INSERT INTO sessions VALUES (?)", (owner,))
                code = 200 if data is None else change(db, owner, route, data)
                payload = state(db, owner)
                if code != 200:
                    payload["error"] = {400: "invalid_request", 409: "slot_taken",
                                        403: "not_owner"}[code]
        except sqlite3.Error:
            return self.reply(503, {"error": "temporarily_unavailable"})
        self.reply(code, payload, new_cookie)


def make_server(port, database):
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS bookings(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slot TEXT NOT NULL UNIQUE,
                owner TEXT NOT NULL REFERENCES sessions(token),
                reminded INTEGER NOT NULL DEFAULT 0
            );
        """)
    server = ThreadingHTTPServer(("127.0.0.1", port), ClinicHandler)
    server.database = database
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", type=Path, default=Path("clinic.sqlite3"))
    args = parser.parse_args()
    with make_server(args.port, args.db) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

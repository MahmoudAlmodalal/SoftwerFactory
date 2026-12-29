"""Exercise the public API with independent, disposable browser sessions."""
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from server import make_server


class Browser:
    def __init__(self, address):
        self.address = address
        self.cookie = ""

    def request(self, route="state", data=None):
        client = HTTPConnection(*self.address, timeout=10)
        try:
            headers = {"Content-Type": "application/json", "Cookie": self.cookie}
            client.request("GET" if data is None else "POST", "/api/" + route,
                           None if data is None else json.dumps(data), headers)
            response = client.getresponse()
            if response.getheader("Set-Cookie"):
                self.cookie = response.getheader("Set-Cookie").split(";")[0]
            return response.status, json.loads(response.read())
        finally:
            client.close()


class ClinicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = make_server(0, Path(tmp.name) / "demo.db")
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.a, self.b = Browser(server.server_address), Browser(server.server_address)
        for browser in (self.a, self.b):
            code, initial = browser.request()
            self.assertEqual(code, 200)
            self.assertEqual(len(initial["slots"]), 16)
            self.assertEqual(initial["slots"][::15], ["09:00", "16:30"])
        self.assertNotEqual(self.a.cookie, self.b.cookie)

    def test_competing_requests(self):
        start = threading.Barrier(2)
        def book(browser):
            start.wait(timeout=5)
            return browser.request("book", {"slot": "10:30"})
        with ThreadPoolExecutor(2) as pool:
            results = sorted(pool.map(book, (self.a, self.b)))
        self.assertEqual([code for code, _ in results], [200, 409])
        self.assertEqual(len(results[0][1]["bookings"]), 1)
        self.assertEqual(results[1][1]["bookings"], [])
        for _, state in results:
            self.assertNotIn("10:30", state["slots"])

    def test_private_reminders_and_owner_cancel(self):
        code, result = self.a.request("book", {"slot": "09:00"})
        self.assertEqual(code, 200)
        booking = result["bookings"][0]
        self.assertEqual(result["reminders"], [])
        self.assertEqual(self.b.request("retry", {})[1]["reminders"], [])
        self.assertEqual(self.a.request()[1]["reminders"], [])
        for _ in range(2):
            self.assertEqual(self.a.request("retry", {})[1]["reminders"], [booking])
        key = {"id": booking["id"]}
        denied, other = self.b.request("cancel", key)
        self.assertEqual(denied, 403)
        self.assertEqual(other["bookings"], [])
        self.assertEqual(other["reminders"], [])
        self.assertNotIn("09:00", other["slots"])
        code, cleared = self.a.request("cancel", key)
        self.assertEqual(code, 200)
        self.assertEqual(cleared["reminders"], [])
        self.assertIn("09:00", cleared["slots"])
        self.assertEqual(self.b.request("book", {"slot": "09:00"})[0], 200)

    def test_invalid_inputs(self):
        for slot in ("9:00", "09:01", "17:00", None, []):
            self.assertEqual(self.a.request("book", {"slot": slot})[0], 400)
        self.assertEqual(self.a.request("cancel", {"id": True})[0], 400)
        self.assertEqual(self.a.request("retry", {"owner": "other"})[0], 400)
        self.assertEqual(len(self.a.request()[1]["slots"]), 16)

    def test_reschedule_is_atomic_private_and_idempotent(self):
        original = self.a.request("book", {"slot": "09:00"})[1]["bookings"][0]
        self.a.request("retry", {})
        self.b.request("book", {"slot": "10:00"})
        change = dict(original, slot="10:00")
        self.assertEqual(self.b.request("reschedule", change)[0], 403)
        self.assertEqual(self.a.request("reschedule", dict(change, id=True))[0], 400)
        code, same = self.a.request("reschedule", change)
        self.assertEqual((code, same["reminders"]), (409, [original]))
        change["slot"] = "10:30"
        code, moved = self.a.request("reschedule", change)
        self.assertEqual((code, moved["bookings"], moved["reminders"]), (200, [change], []))
        self.assertIn("09:00", moved["slots"])
        self.a.request("retry", {})
        self.assertEqual(self.a.request("reschedule", change)[1]["reminders"], [change])

    def test_competing_moves_preserve_losing_booking(self):
        def move(browser, old):
            booking = browser.request("book", {"slot": old})[1]["bookings"][0]
            start.wait(timeout=5)
            status, result = browser.request("reschedule", dict(booking, slot="11:00"))
            self.assertEqual(result["bookings"][0]["slot"], "11:00" if status == 200 else old)
            return status
        start = threading.Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(move, [self.a, self.b], ["09:00", "09:30"]), [200, 409])

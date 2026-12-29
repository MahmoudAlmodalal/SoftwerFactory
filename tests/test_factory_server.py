import json
import http.client
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import factory_server as app


class Service(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        field = {"name": "name", "label": "Name", "type": "text", "required": True}
        self.schema = {"entities": [{"id": "clubs", "fields": [field], "unique": [["name"]]}],
                       "reports": [{"entity": "clubs", "title": "Clubs", "id": "total"}]}
        self.path = Path(temp.name) / "records.db"
        self.store = app.Store(self.schema, self.path)

    def test_database_constraints_and_restart(self):
        path = "/api/records/clubs"
        self.assertEqual(self.store.request("editor", "POST", path, {"name": "Blue"})[0], 201)
        db = app.Store(self.schema, self.path)
        self.assertEqual(db.request("viewer", "GET", path, {})[1]["rows"][0]["name"], "Blue")
        with self.assertRaises(ValueError):
            db.request("admin", "POST", path, {"name": "Red", "unknown": True})
        with self.assertRaises(ValueError):
            app.Store({"entities": []}, self.path)

    def test_http_session_and_role_changes(self):
        httpd, access = app.server(self.store)
        self.addCleanup(httpd.server_close)
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(httpd.shutdown)
        url = access["url"]
        headers = {"X-Factory": "1", "Content-Type": "application/json", "Origin": url}

        def request(method, path, data=None, **extra):
            client = http.client.HTTPConnection(*httpd.server_address, timeout=5)
            try:
                client.request(method, "/api/" + path, json.dumps(data or {}), {**headers, **extra})
                response = client.getresponse()
                if response.getheader("Set-Cookie"):
                    headers["Cookie"] = response.getheader("Set-Cookie").split(";")[0]
                return response.status, json.loads(response.read())
            finally:
                client.close()

        def login(role):
            self.assertEqual(request("POST", "login", {"token": access["tokens"][role]}),
                             (200, {"role": role}))

        path = "records/clubs"
        self.assertEqual(request("GET", path)[0], 401)
        self.assertEqual(request("POST", "login", {"token": "bad"})[0], 401)
        self.assertEqual(request("GET", "schema", Host="invalid")[0], 403)
        login("viewer")
        self.assertEqual(request("POST", path, {"name": "Blue"})[0], 403)
        login("editor")
        self.assertEqual(request("POST", path, {"name": "Blue"}, Origin="https://example.org")[0], 403)
        self.assertEqual(request("POST", path, {"name": "Blue"})[0], 201)
        self.assertEqual(request("POST", path, {"name": "Blue"})[0], 409)
        self.assertEqual(request("PUT", path + "/1", {"name": "Red"})[0], 200)
        self.assertEqual(request("DELETE", path + "/1")[0], 403)
        login("admin")
        self.assertEqual(request("GET", "reports")[1]["reports"][0]["count"], 1)
        self.assertEqual(request("DELETE", path + "/1")[0], 200)
        previous = headers["Cookie"]
        self.assertEqual(request("POST", "logout")[0], 200)
        self.assertEqual(request("GET", path, Cookie=previous)[0], 401)

"""The password login: what is closed without it, and what must keep working."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import app as budget
import auth

GOOD = "correct horse"


class Login(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.old = budget.DB_PATH, budget.SEED_DB_PATH
        budget.DB_PATH = os.path.join(self.tmp.name, "data", "budget.db")
        budget.SEED_DB_PATH = os.path.join(self.tmp.name, "no-seed.db")
        budget.init_db()
        auth._tries.clear()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("BUDGET_APP_HOST", None)

    def tearDown(self):
        budget.DB_PATH, budget.SEED_DB_PATH = self.old
        self.tmp.cleanup()

    def device(self, addr="192.0.2.10"):
        client = budget.app.test_client()
        client.environ_base["REMOTE_ADDR"] = addr
        return client

    def with_password(self):
        client = self.device()
        r = client.post("/setup", data={"password": GOOD, "again": GOOD})
        self.assertEqual((r.status_code, r.location), (302, "/"))
        return client

    def test_everything_is_closed_without_signing_in(self):
        for state in ("no password yet", "password set"):
            client = self.device()
            for rule in budget.app.url_map.iter_rules():
                if rule.endpoint in ("static", "login", "setup", "logout"):
                    continue
                path = rule.rule.replace("<int:", "<").split("<")[0] + ("1" if "<" in rule.rule else "")
                path += rule.rule.split(">")[-1] if ">" in rule.rule else ""
                for method in rule.methods - {"OPTIONS", "HEAD"}:
                    with self.subTest(state=state, path=path, method=method):
                        r = client.open(path, method=method, json={} if method != "GET" else None)
                        self.assertEqual(r.status_code, 401 if path.startswith("/api/") else 302)
            if state == "no password yet":
                self.with_password()

    def test_own_pc_works_without_a_password_until_one_is_set(self):
        pc = self.device("127.0.0.1")
        self.assertEqual(pc.get("/").status_code, 200)
        self.assertEqual(pc.get("/api/calendar.ics").status_code, 200)
        self.assertEqual(pc.post("/api/password", json={"new": GOOD}).status_code, 200)
        self.assertEqual(pc.get("/api/bills").status_code, 200)
        self.assertEqual(self.device("127.0.0.1").get("/api/bills").status_code, 401)

    def test_copy_open_to_the_network_always_needs_a_password(self):
        os.environ["BUDGET_APP_HOST"] = "0.0.0.0"
        self.assertEqual(self.device("127.0.0.1").get("/api/bills").status_code, 401)

    def test_first_password_is_checked_and_can_be_set_once(self):
        client = self.device()
        self.assertIn(b"Choose a password", client.get("/login").data)
        self.assertEqual(client.post("/setup", data={"password": "short", "again": "short"}).status_code, 400)
        self.assertEqual(client.post("/setup", data={"password": GOOD, "again": "other one"}).status_code, 400)
        self.with_password()
        self.assertEqual(client.post("/setup", data={"password": "taken over", "again": "taken over"}).location, "/login")
        self.assertEqual(client.post("/login", data={"password": "taken over"}).status_code, 403)

    def test_sign_in_and_out(self):
        self.with_password()
        client = self.device()
        r = client.post("/login", data={"password": GOOD})
        self.assertEqual(r.location, "/")
        cookie = r.headers["Set-Cookie"]
        self.assertTrue(cookie.startswith("budget_login=") and "HttpOnly" in cookie and "SameSite=Lax" in cookie)
        page = client.get("/")
        self.assertEqual((page.status_code, page.headers["Cache-Control"]), (200, "no-store"))
        client.post("/logout")
        self.assertEqual(client.get("/api/bills").status_code, 401)
        client.set_cookie("budget_login", "ok")
        self.assertEqual(client.get("/api/bills").status_code, 401)

    def test_old_cookie_stops_working(self):
        client = self.with_password()
        with mock.patch.object(auth, "COOKIE_DAYS", -1):
            self.assertEqual(client.get("/api/bills").status_code, 401)

    def test_guessing_is_stopped(self):
        self.with_password()
        client = self.device()
        for _ in range(auth.MAX_TRIES):
            self.assertEqual(client.post("/login", data={"password": "wrong one"}).status_code, 403)
        self.assertEqual(client.post("/login", data={"password": GOOD}).status_code, 429)
        self.assertEqual(self.device("192.0.2.99").post("/login", data={"password": GOOD}).status_code, 302)

    def test_changing_the_password(self):
        here, phone = self.with_password(), self.device()
        phone.post("/login", data={"password": GOOD})
        key = auth.load(budget.auth_path())["calendar_key"]
        change = lambda current, new: here.post("/api/password", json={"current": current, "new": new}).status_code
        self.assertEqual(change("wrong one", "brand new one"), 403)
        self.assertEqual(change(GOOD, "short"), 400)
        self.assertEqual(change(GOOD, "brand new one"), 200)
        self.assertEqual(here.get("/api/bills").status_code, 200)
        self.assertEqual(phone.get("/api/bills").status_code, 401)
        self.assertEqual(phone.post("/login", data={"password": GOOD}).status_code, 403)
        self.assertEqual(phone.post("/login", data={"password": "brand new one"}).status_code, 302)
        self.assertEqual(self.device().get("/api/calendar.ics?key=" + key).status_code, 200)

    def test_calendar_link_opens_only_the_calendar(self):
        client = self.with_password()
        key = auth.load(budget.auth_path())["calendar_key"]
        self.assertIn(f'data-path="/api/calendar.ics?key={key}"', client.get("/").get_data(as_text=True))
        app = self.device()
        self.assertEqual(app.get("/api/calendar.ics?key=" + key).status_code, 200)
        self.assertEqual(app.get("/api/calendar.ics?key=wrong\u00e9").status_code, 401)
        self.assertEqual(app.get("/api/export?key=" + key).status_code, 401)

    def test_password_is_hashed_and_not_in_backup_or_reset(self):
        client = self.with_password()
        with open(budget.auth_path(), encoding="utf-8") as f:
            saved = f.read()
        self.assertNotIn(GOOD, saved)
        data = json.loads(saved)
        for path in ("/api/export", "/api/settings"):
            body = client.get(path).get_data(as_text=True)
            for value in data.values():
                self.assertNotIn(value, body)
        self.assertEqual(client.post("/api/reset", json={"confirm": "RESET"}).status_code, 200)
        self.assertEqual(self.device().get("/api/bills").status_code, 401)
        self.assertEqual(client.get("/api/bills").status_code, 200)

    def test_damaged_login_file_does_not_open_the_app(self):
        self.with_password()
        for text in ("", "{}"):
            with open(budget.auth_path(), "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(self.device("127.0.0.1").get("/api/bills").status_code, 500)

    def test_other_sites_cannot_sign_in_or_set_a_password(self):
        evil = {"Origin": "http://evil.example"}
        r = self.device().post("/setup", data={"password": GOOD, "again": GOOD}, headers=evil)
        self.assertEqual(r.status_code, 403)
        self.assertIsNone(auth.load(budget.auth_path()))


if __name__ == "__main__":
    unittest.main()

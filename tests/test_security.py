"""Changes sent by another website must be refused (CSRF); normal use must still work."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import app as budget


class CrossSiteWrites(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.old = budget.DB_PATH, budget.SEED_DB_PATH
        budget.DB_PATH = os.path.join(self.tmp.name, "data", "budget.db")
        budget.SEED_DB_PATH = os.path.join(self.tmp.name, "no-seed.db")
        os.makedirs(os.path.dirname(budget.DB_PATH))
        budget.init_db()
        self.client = budget.app.test_client()

    def tearDown(self):
        budget.DB_PATH, budget.SEED_DB_PATH = self.old
        self.tmp.cleanup()

    def save(self, **headers):
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        return self.client.post("/api/settings", json={"current_balance": "5"}, headers=headers).status_code

    def test_other_sites_are_refused(self):
        self.assertEqual(self.save(Origin="http://evil.example"), 403)
        self.assertEqual(self.save(Origin="null"), 403)
        self.assertEqual(self.save(Sec_Fetch_Site="cross-site"), 403)
        self.assertEqual(self.save(Sec_Fetch_Site="same-site"), 403)
        self.assertEqual(self.save(Origin="http://localhost:9999"), 403)
        self.assertEqual(self.client.post("/api/reset", headers={"Origin": "http://evil.example"}).status_code, 403)

    def test_own_page_and_scripts_still_work(self):
        self.assertEqual(self.save(), 200)
        self.assertEqual(self.save(Origin="http://localhost"), 200)
        self.assertEqual(self.save(Sec_Fetch_Site="same-origin", Origin="https://budget.example"), 200)
        self.assertEqual(self.save(Origin="https://budget.example", X_Forwarded_Host="budget.example"), 200)

    def test_reading_is_not_blocked(self):
        r = self.client.get("/api/settings", headers={"Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)


if __name__ == "__main__":
    unittest.main()

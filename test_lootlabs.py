"""Check our redirects and browser session handling without completing ads."""
import importlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

web = importlib.import_module("web.app")


class LootLabsFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path_patch = patch.object(web.db, "db_path", Path(self.temp.name) / "test.sqlite")
        self.mode_patch = patch.object(web, "LOOTLABS_TEST_MODE", False)
        self.link_patch = patch.object(web, "LOOTLABS_LINK_URL", "https://loot-link.com/s?ZotyY8T2")
        for item in [self.path_patch, self.mode_patch, self.link_patch]:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.temp.cleanup)
        self.client = self.enterContext(TestClient(web.app, base_url="https://keyhub.test"))

    def test_redirect_and_return_in_same_browser(self):
        response = self.client.get("/getkey", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "https://loot-link.com/s?ZotyY8T2")
        cookie = response.headers["set-cookie"]
        for flag in ["HttpOnly", "Secure", "SameSite=lax", "Path=/lootlab-callback"]:
            self.assertIn(flag, cookie)
        # Simulate the provider returning the browser; no external ads are run.
        claim = self.client.get("/lootlab-callback", follow_redirects=False)
        self.assertEqual(claim.status_code, 303)
        self.assertTrue(claim.headers["location"].startswith("/claim?key="))
        self.assertEqual(self.client.get(claim.headers["location"]).status_code, 200)
        repeated = self.client.get("/lootlab-callback", follow_redirects=False)
        self.assertEqual(repeated.headers["location"], claim.headers["location"])
        self.assertEqual(self.client.get("/api/stats").json()["total_keys"], 1)

    def test_return_requires_browser_cookie(self):
        self.client.get("/getkey", follow_redirects=False)
        sid = self.client.cookies.get(web.LOOTLABS_COOKIE)
        self.client.cookies.clear()
        response = self.client.get("/lootlab-callback", params={"session": sid}, follow_redirects=False)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/stats").json()["total_keys"], 0)

    def test_expired_session_does_not_generate_key(self):
        self.client.get("/getkey", follow_redirects=False)
        with closing(sqlite3.connect(web.db.db_path)) as connection:
            connection.execute("UPDATE lootlabs_sessions SET created_at = 0")
            connection.commit()
        self.assertEqual(self.client.get("/lootlab-callback").status_code, 400)
        self.assertEqual(self.client.get("/api/stats").json()["total_keys"], 0)

    def test_legacy_gateway_still_opens_live_link(self):
        self.client.get("/getkey", follow_redirects=False)
        sid = self.client.cookies.get(web.LOOTLABS_COOKIE)
        response = self.client.get("/lootlab-gateway", params={"session": sid}, follow_redirects=False)
        self.assertEqual(response.headers["location"], "https://loot-link.com/s?ZotyY8T2")

    def test_demo_flow_is_explicitly_opt_in(self):
        with patch.object(web, "LOOTLABS_TEST_MODE", True):
            response = self.client.get("/getkey", follow_redirects=False)
            self.assertTrue(response.headers["location"].startswith("/lootlab-gateway?session="))
            sid = response.headers["location"].split("session=")[1]
            self.assertIn("Demo/Test Mode Active", self.client.get(response.headers["location"]).text)
            claim = self.client.post("/lootlab-callback", data={"session_id": sid}, follow_redirects=False)
            self.assertEqual(claim.status_code, 303)


if __name__ == "__main__":
    unittest.main()

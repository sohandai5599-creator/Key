import asyncio
import importlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

web = importlib.import_module("web.app")


class PanelSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.enterContext(patch.object(web.db, "db_path", Path(self.temp.name) / "panel.sqlite"))
        self.enterContext(patch.object(web, "ADMIN_PASSWORD", "test-panel-password"))
        self.client = self.enterContext(TestClient(web.app))

    def login(self):
        response = self.client.post("/admin/login", data={"password": "test-panel-password"}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)

    def test_custom_panel_saves_without_loadstring_and_survives_restart(self):
        self.login()
        values = {"script_name": "My Custom Script", "panel_header": "My Header", "panel_title": "My Panel", "panel_footer": "My Footer"}
        response = self.client.post("/admin/settings", data=values, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        asyncio.run(web.db.init_db())
        settings = asyncio.run(web.db.get_all_settings())
        for name, value in values.items():
            self.assertEqual(settings[name], value)
        dashboard = self.client.get("/admin").text
        for value in values.values():
            self.assertIn(value, dashboard)
        self.assertIn("Edit Panel", dashboard)
        self.assertNotIn("Get Loadstring", dashboard)
        self.assertNotIn('name="loadstring"', dashboard)

    def test_unauthenticated_and_blank_edits_do_not_change_settings(self):
        values = {"script_name": "Wrong", "panel_header": "Wrong", "panel_title": "Wrong", "panel_footer": "Wrong"}
        response = self.client.post("/admin/settings", data=values, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.login()
        values["script_name"] = "   "
        self.assertEqual(self.client.post("/admin/settings", data=values).status_code, 422)
        self.assertEqual(asyncio.run(web.db.get_all_settings())["script_name"], "Spray Key")

    def test_migration_replaces_old_branding_and_preserves_custom_names(self):
        with closing(sqlite3.connect(web.db.db_path)) as connection:
            connection.execute("DELETE FROM system_settings WHERE key = '_spray_panel_migrated'")
            connection.executemany("INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)", [
                ("script_name", "My Existing Script"), ("panel_title", "LuaProtect Panel"),
                ("panel_header", "LuaProtect"), ("panel_footer", "LuaProtect Management System"),
            ])
            connection.commit()
        asyncio.run(web.db.init_db())
        settings = asyncio.run(web.db.get_all_settings())
        self.assertEqual(settings["script_name"], "My Existing Script")
        self.assertEqual(settings["panel_title"], "Spray Key Panel")
        self.assertEqual(settings["panel_header"], "Spray Key")
        self.assertEqual(settings["panel_footer"], "Spray Key Management System")


if __name__ == "__main__":
    unittest.main()

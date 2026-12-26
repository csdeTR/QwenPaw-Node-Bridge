# -*- coding: utf-8 -*-
"""插件配置读取（``GET /plugin-config/{id}``）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from starlette.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402  pylint: disable=wrong-import-position

PREFIX = "/api/plugins/qwenpaw-node-bridge/plugin-config"


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(
        main._plugin_config_router(),
        prefix="/api/plugins/qwenpaw-node-bridge",
    )
    return TestClient(app, client=("127.0.0.1", 50123))


class _Config:
    def __init__(self, plugins):
        self.plugins = plugins


class PluginConfigTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.temp_dir.name},
        )
        env.start()
        self.addCleanup(env.stop)
        auth = mock.patch.object(main, "_ssh_auth_enabled", return_value=False)
        auth.start()
        self.addCleanup(auth.stop)

    def _patch_config(self, plugins):
        config = mock.patch(
            "qwenpaw.config.utils.load_config",
            return_value=_Config(plugins),
        )
        config.start()
        self.addCleanup(config.stop)

    def _patch_plugins_dir(self, names):
        root = Path(self.temp_dir.name) / "plugins"
        for name in names:
            directory = root / name
            directory.mkdir(parents=True)
            (directory / "plugin.json").write_text("{}", encoding="utf-8")
        patcher = mock.patch(
            "qwenpaw.config.utils.get_plugins_dir",
            return_value=root,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reads_plugin_section(self):
        self._patch_config({"io.example.demo": {"enabled": True, "limit": 3}})
        response = _client().get(f"{PREFIX}/io.example.demo")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["plugin_id"], "io.example.demo")
        # enabled 是框架开关，不属于插件自己的配置。
        self.assertEqual(payload["config"], {"limit": 3})
        self.assertTrue(payload["configured"])
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_installed_without_config_returns_empty(self):
        self._patch_config({})
        self._patch_plugins_dir(["io.example.demo"])
        response = _client().get(f"{PREFIX}/io.example.demo")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["config"], {})
        self.assertFalse(payload["configured"])

    def test_enabled_only_row_counts_as_unconfigured(self):
        self._patch_config({"io.example.demo": {"enabled": False}})
        self._patch_plugins_dir(["io.example.demo"])
        response = _client().get(f"{PREFIX}/io.example.demo")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["config"], {})
        self.assertFalse(response.json()["configured"])

    def test_missing_plugin_returns_404_code(self):
        self._patch_config({"other": {}})
        self._patch_plugins_dir([])
        response = _client().get(f"{PREFIX}/io.example.demo")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"]["code"], "plugin_config_not_found")
        self.assertEqual(response.json()["detail"]["message"], "服务端未安装该插件")

    def test_config_row_without_plugin_dir_is_saved(self):
        # 目录被手工删掉但配置行还在：按已安装处理，避免把残留配置显示成「未安装」。
        self._patch_config({"io.example.demo": {"limit": 3}})
        self._patch_plugins_dir([])
        response = _client().get(f"{PREFIX}/io.example.demo")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["config"], {"limit": 3})

    def test_rejects_invalid_plugin_id(self):
        self._patch_config({})
        self._patch_plugins_dir([])
        response = _client().get(f"{PREFIX}/..%2Fetc")
        self.assertIn(response.status_code, (400, 404))
        if response.status_code == 400:
            self.assertEqual(response.json()["detail"]["code"], "invalid_plugin_id")

    def test_requires_access(self):
        self._patch_config({"io.example.demo": {}})
        self._patch_plugins_dir(["io.example.demo"])
        app = FastAPI()
        app.include_router(
            main._plugin_config_router(),
            prefix="/api/plugins/qwenpaw-node-bridge",
        )
        with mock.patch.object(main, "_ssh_auth_enabled", return_value=True):
            response = TestClient(app, client=("8.8.8.8", 50000)).get(
                f"{PREFIX}/io.example.demo",
            )
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()

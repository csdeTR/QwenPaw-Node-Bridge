# -*- coding: utf-8 -*-
"""数据存储（``GET /data``）与插件数据 meta 的 agent_id。"""
import json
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

PREFIX = "/api/plugins/qwenpaw-node-bridge"


async def _noop_validate(request, agent_id):
    return None


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(main._agent_data_router(), prefix=PREFIX)
    app.include_router(main._plugin_data_router(), prefix=PREFIX)
    app.include_router(main._data_router(), prefix=PREFIX)
    return TestClient(app, client=("127.0.0.1", 50123))


class _Profile:
    def __init__(self, agent_id):
        self.id = agent_id


class _Agents:
    def __init__(self, ids):
        self.profiles = {agent_id: _Profile(agent_id) for agent_id in ids}


class _Config:
    def __init__(self, ids):
        self.agents = _Agents(ids)


class DataStorageTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.temp_dir.name},
        )
        env.start()
        self.addCleanup(env.stop)
        for name in ("_ssh_auth_enabled",):
            patch = mock.patch.object(main, name, return_value=False)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in (
            ("_validate_agent_data_agent", _noop_validate),
            ("_validate_plugin_data_agent", _noop_validate),
        ):
            patch = mock.patch.object(main, name, new=value)
            patch.start()
            self.addCleanup(patch.stop)
        config = mock.patch(
            "qwenpaw.config.utils.load_config",
            return_value=_Config(["agent-a", "agent-b"]),
        )
        config.start()
        self.addCleanup(config.stop)

    def test_empty(self):
        response = _client().get(f"{PREFIX}/data")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {"version": 1, "kinds": ["agent", "plugin"], "items": []},
        )

    def test_merges_agent_and_plugin_items(self):
        client = _client()
        client.put(f"{PREFIX}/agent-data/agent-a", content=b"zip-bytes")
        client.put(
            f"{PREFIX}/plugin-data/io.example.notes?scope=agent",
            content=b"note",
            headers={"X-Agent-Id": "agent-a"},
        )
        client.put(
            f"{PREFIX}/plugin-data/io.example.shared?scope=global",
            content=b"global",
        )
        payload = client.get(f"{PREFIX}/data").json()
        kinds = {item["kind"] for item in payload["items"]}
        self.assertEqual(kinds, {"agent", "plugin"})
        agent_item = next(item for item in payload["items"] if item["kind"] == "agent")
        self.assertEqual(agent_item["id"], "agent-a")
        self.assertEqual(agent_item["label"], "agent-a")
        plugin_items = [item for item in payload["items"] if item["kind"] == "plugin"]
        self.assertEqual(len(plugin_items), 2)
        by_plugin = {item["plugin_id"]: item for item in plugin_items}
        self.assertEqual(by_plugin["io.example.notes"]["agent_id"], "agent-a")
        self.assertEqual(by_plugin["io.example.notes"]["scope"], "agent")
        self.assertEqual(by_plugin["io.example.shared"]["scope"], "global")
        self.assertIsNone(by_plugin["io.example.shared"]["agent_id"])
        for item in payload["items"]:
            self.assertIn("size", item)
            self.assertIn("updated_at", item)

    def test_plugin_meta_records_agent_id(self):
        client = _client()
        client.put(
            f"{PREFIX}/plugin-data/io.example.notes?scope=agent",
            content=b"note",
            headers={"X-Agent-Id": "agent-b"},
        )
        meta_path = next(
            Path(self.temp_dir.name).rglob("io.example.notes.meta.json"),
        )
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["agent_id"], "agent-b")

    def test_legacy_plugin_dir_without_agent_id_is_skipped(self):
        client = _client()
        client.put(
            f"{PREFIX}/plugin-data/io.example.legacy?scope=agent",
            content=b"old",
            headers={"X-Agent-Id": "agent-a"},
        )
        meta_path = next(
            Path(self.temp_dir.name).rglob("io.example.legacy.meta.json"),
        )
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta.pop("agent_id", None)
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        with mock.patch(
            "qwenpaw.config.utils.load_config",
            return_value=_Config(["someone-else"]),
        ):
            payload = client.get(f"{PREFIX}/data").json()
        plugins = [item for item in payload["items"] if item["kind"] == "plugin"]
        self.assertEqual(plugins, [])

    def test_requires_access(self):
        app = FastAPI()
        app.include_router(main._data_router(), prefix=PREFIX)
        with mock.patch.object(main, "_ssh_auth_enabled", return_value=True):
            response = TestClient(app, client=("8.8.8.8", 50000)).get(
                f"{PREFIX}/data",
            )
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()

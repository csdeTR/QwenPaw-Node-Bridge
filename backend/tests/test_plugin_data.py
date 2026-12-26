# -*- coding: utf-8 -*-
"""插件数据 OpenAPI（v1.1.0）的单测。"""
import hashlib
import os
import stat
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

PREFIX = "/api/plugins/qwenpaw-node-bridge/plugin-data"
AGENT_HEADERS = {"X-Agent-Id": "agent-a"}


async def _noop_validate(request, agent_id):
    return None


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(main._plugin_data_router(), prefix="/api/plugins/qwenpaw-node-bridge")
    return TestClient(app, client=("127.0.0.1", 50123))


class PluginDataTest(unittest.TestCase):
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
        validate = mock.patch.object(
            main,
            "_validate_plugin_data_agent",
            new=_noop_validate,
        )
        validate.start()
        self.addCleanup(validate.stop)

    def test_empty_list(self):
        for headers in ({}, AGENT_HEADERS):
            response = _client().get(PREFIX, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"version": 1, "items": []})
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_put_get_round_trip_and_list(self):
        client = _client()
        data = b'{"theme":"dark"}'
        put = client.put(
            f"{PREFIX}/io.example.demo?scope=agent",
            content=data,
            headers=AGENT_HEADERS,
        )
        self.assertEqual(put.status_code, 200, put.text)
        meta = put.json()
        self.assertEqual(meta["plugin_id"], "io.example.demo")
        self.assertEqual(meta["scope"], "agent")
        self.assertEqual(meta["size"], len(data))
        self.assertEqual(meta["etag"], hashlib.sha256(data).hexdigest())
        self.assertTrue(meta["updated_at"].endswith("Z"))

        download = client.get(
            f"{PREFIX}/io.example.demo?scope=agent",
            headers=AGENT_HEADERS,
        )
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, data)
        self.assertEqual(download.headers["content-type"], "application/octet-stream")
        self.assertEqual(download.headers["etag"], meta["etag"])
        self.assertEqual(download.headers["cache-control"], "no-store")
        self.assertEqual(download.headers["content-length"], str(len(data)))

        global_put = client.put(
            f"{PREFIX}/io.example.shared?scope=global",
            content=b"global-bytes",
        )
        self.assertEqual(global_put.status_code, 200, global_put.text)
        self.assertEqual(global_put.json()["scope"], "global")

        listing = client.get(PREFIX, headers=AGENT_HEADERS)
        self.assertEqual(listing.status_code, 200)
        items = {item["plugin_id"]: item for item in listing.json()["items"]}
        self.assertEqual(set(items), {"io.example.demo", "io.example.shared"})
        self.assertEqual(items["io.example.demo"]["scope"], "agent")
        self.assertEqual(items["io.example.shared"]["scope"], "global")

    def test_etag_conditional_update(self):
        client = _client()
        url = f"{PREFIX}/io.example.demo?scope=agent"
        first = client.put(url, content=b"one", headers=AGENT_HEADERS)
        self.assertEqual(first.status_code, 200, first.text)
        etag = first.json()["etag"]

        missing = client.put(url, content=b"two", headers=AGENT_HEADERS)
        self.assertEqual(missing.status_code, 412)
        self.assertEqual(missing.json()["detail"]["code"], "plugin_data_etag_mismatch")

        wrong = client.put(
            url,
            content=b"two",
            headers={**AGENT_HEADERS, "If-Match": "deadbeef"},
        )
        self.assertEqual(wrong.status_code, 412)
        self.assertEqual(wrong.json()["detail"]["code"], "plugin_data_etag_mismatch")

        updated = client.put(
            url,
            content=b"two",
            headers={**AGENT_HEADERS, "If-Match": f'"{etag}"'},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertNotEqual(updated.json()["etag"], etag)
        self.assertEqual(
            client.get(url, headers=AGENT_HEADERS).content,
            b"two",
        )

        created = client.put(
            f"{PREFIX}/io.example.fresh?scope=agent",
            content=b"new",
            headers={**AGENT_HEADERS, "If-None-Match": "*"},
        )
        self.assertEqual(created.status_code, 200, created.text)

    def test_not_found_and_required_agent(self):
        client = _client()
        missing = client.get(f"{PREFIX}/io.example.missing?scope=agent", headers=AGENT_HEADERS)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"]["code"], "plugin_data_not_found")

        global_missing = client.get(f"{PREFIX}/io.example.missing?scope=global")
        self.assertEqual(global_missing.status_code, 404)
        self.assertEqual(
            global_missing.json()["detail"]["code"],
            "plugin_data_not_found",
        )

        no_agent = client.get(f"{PREFIX}/io.example.missing?scope=agent")
        self.assertEqual(no_agent.status_code, 400)
        self.assertEqual(no_agent.json()["detail"]["code"], "agent_id_required")
        no_agent_put = client.put(f"{PREFIX}/io.example.missing?scope=agent", content=b"x")
        self.assertEqual(no_agent_put.status_code, 400)
        self.assertEqual(no_agent_put.json()["detail"]["code"], "agent_id_required")

        bad_scope = client.get(f"{PREFIX}/io.example.missing?scope=user")
        self.assertEqual(bad_scope.status_code, 400)
        self.assertEqual(bad_scope.json()["detail"]["code"], "invalid_scope")

    def test_delete(self):
        client = _client()
        url = f"{PREFIX}/io.example.demo?scope=agent"
        client.put(url, content=b"bytes", headers=AGENT_HEADERS)
        deleted = client.delete(url, headers=AGENT_HEADERS)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])
        self.assertEqual(client.get(url, headers=AGENT_HEADERS).status_code, 404)
        again = client.delete(url, headers=AGENT_HEADERS)
        self.assertEqual(again.status_code, 200)
        self.assertFalse(again.json()["deleted"])

    def test_agents_are_isolated(self):
        client = _client()
        client.put(
            f"{PREFIX}/io.example.demo?scope=agent",
            content=b"agent-a",
            headers={"X-Agent-Id": "agent-a"},
        )
        client.put(
            f"{PREFIX}/io.example.demo?scope=agent",
            content=b"agent-b",
            headers={"X-Agent-Id": "agent-b"},
        )
        client.put(f"{PREFIX}/io.example.demo?scope=global", content=b"global")

        self.assertEqual(
            client.get(
                f"{PREFIX}/io.example.demo?scope=agent",
                headers={"X-Agent-Id": "agent-a"},
            ).content,
            b"agent-a",
        )
        self.assertEqual(
            client.get(
                f"{PREFIX}/io.example.demo?scope=agent",
                headers={"X-Agent-Id": "agent-b"},
            ).content,
            b"agent-b",
        )
        self.assertEqual(
            client.get(f"{PREFIX}/io.example.demo?scope=global").content,
            b"global",
        )

        items = client.get(PREFIX, headers={"X-Agent-Id": "agent-a"}).json()["items"]
        scopes = sorted((item["plugin_id"], item["scope"]) for item in items)
        self.assertEqual(
            scopes,
            [("io.example.demo", "agent"), ("io.example.demo", "global")],
        )
        self.assertEqual(
            len(client.get(PREFIX, headers={"X-Agent-Id": "agent-b"}).json()["items"]),
            2,
        )

    def test_oversized_plugin_and_quota(self):
        client = _client()
        with mock.patch.object(main, "PLUGIN_DATA_MAX_BYTES", 4):
            response = client.put(
                f"{PREFIX}/io.example.big?scope=agent",
                content=b"12345",
                headers=AGENT_HEADERS,
            )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["detail"]["code"], "plugin_data_too_large")

        with mock.patch.object(main, "PLUGIN_DATA_QUOTA_BYTES", 10):
            first = client.put(
                f"{PREFIX}/io.example.one?scope=agent",
                content=b"123456",
                headers={"X-Agent-Id": "quota-size"},
            )
            self.assertEqual(first.status_code, 200, first.text)
            second = client.put(
                f"{PREFIX}/io.example.two?scope=agent",
                content=b"123456",
                headers={"X-Agent-Id": "quota-size"},
            )
        self.assertEqual(second.status_code, 413)
        self.assertEqual(second.json()["detail"]["code"], "quota_exceeded")

        with mock.patch.object(main, "PLUGIN_DATA_MAX_PLUGINS", 1):
            first = client.put(
                f"{PREFIX}/io.example.one?scope=agent",
                content=b"1",
                headers={"X-Agent-Id": "quota-count"},
            )
            self.assertEqual(first.status_code, 200, first.text)
            second = client.put(
                f"{PREFIX}/io.example.two?scope=agent",
                content=b"2",
                headers={"X-Agent-Id": "quota-count"},
            )
        self.assertEqual(second.status_code, 413)
        self.assertEqual(second.json()["detail"]["code"], "quota_exceeded")

    def test_invalid_plugin_id(self):
        client = _client()
        for plugin_id in ("bad%20id", "bad%24id", "a" * 81, "%2E%2E"):
            response = client.put(
                f"{PREFIX}/{plugin_id}?scope=agent",
                content=b"x",
                headers=AGENT_HEADERS,
            )
            self.assertEqual(response.status_code, 400, plugin_id)
            self.assertEqual(
                response.json()["detail"]["code"],
                "invalid_plugin_id",
                plugin_id,
            )

    def test_file_and_directory_permissions(self):
        client = _client()
        client.put(
            f"{PREFIX}/io.example.demo?scope=agent",
            content=b"bytes",
            headers=AGENT_HEADERS,
        )
        digest = hashlib.sha256(b"agent-a").hexdigest()[:32]
        directory = Path(self.temp_dir.name) / "plugin_data" / digest
        data = directory / "io.example.demo"
        meta = directory / "io.example.demo.meta.json"
        self.assertTrue(data.is_file())
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(data.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(meta.stat().st_mode), 0o600)

        global_dir = Path(self.temp_dir.name) / "plugin_data" / "_global"
        client.put(f"{PREFIX}/io.example.shared?scope=global", content=b"g")
        self.assertEqual(stat.S_IMODE(global_dir.stat().st_mode), 0o700)

    def test_auth_required(self):
        with mock.patch.object(main, "_ssh_auth_enabled", return_value=True):
            with mock.patch.object(main, "_ssh_token_user", return_value=None):
                self.assertEqual(_client().get(PREFIX).status_code, 401)
                self.assertEqual(
                    _client().put(
                        f"{PREFIX}/io.example.demo?scope=global",
                        content=b"x",
                    ).status_code,
                    401,
                )


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""智能体本地数据存储端点（v1.0.2）的单测。"""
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

PREFIX = "/api/plugins/qwenpaw-node-bridge/agent-data"


async def _noop_validate(request, agent_id):
    return None


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(main._agent_data_router(), prefix="/api/plugins/qwenpaw-node-bridge")
    return TestClient(app, client=("127.0.0.1", 50123))


class AgentDataTest(unittest.TestCase):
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
            "_validate_agent_data_agent",
            new=_noop_validate,
        )
        validate.start()
        self.addCleanup(validate.stop)

    def test_round_trip_upload_download_list_delete(self):
        data = b"PK\x03\x04 fake zip bytes"
        put = _client().put(f"{PREFIX}/agent-a", content=data)
        self.assertEqual(put.status_code, 200, put.text)
        meta = put.json()
        self.assertEqual(meta["agent_id"], "agent-a")
        self.assertEqual(meta["size"], len(data))
        self.assertEqual(meta["sha256"], hashlib.sha256(data).hexdigest())

        listing = _client().get(PREFIX)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(
            [item["agent_id"] for item in listing.json()["agents"]],
            ["agent-a"],
        )

        download = _client().get(f"{PREFIX}/agent-a")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, data)
        self.assertEqual(download.headers["content-type"], "application/zip")
        self.assertEqual(download.headers["cache-control"], "no-store")
        self.assertEqual(download.headers["etag"], meta["sha256"])

        deleted = _client().delete(f"{PREFIX}/agent-a")
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])
        self.assertEqual(_client().get(f"{PREFIX}/agent-a").status_code, 404)

    def test_agents_are_isolated(self):
        _client().put(f"{PREFIX}/agent-a", content=b"one")
        _client().put(f"{PREFIX}/agent-b", content=b"two")
        self.assertEqual(_client().get(f"{PREFIX}/agent-a").content, b"one")
        self.assertEqual(_client().get(f"{PREFIX}/agent-b").content, b"two")
        self.assertEqual(len(_client().get(PREFIX).json()["agents"]), 2)

    def test_rejects_empty_and_oversized_bundles(self):
        self.assertEqual(_client().put(f"{PREFIX}/agent-a", content=b"").status_code, 400)
        with mock.patch.object(main, "AGENT_DATA_MAX_BYTES", 4):
            response = _client().put(f"{PREFIX}/agent-a", content=b"12345")
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["detail"]["code"], "agent_data_too_large")

    def test_missing_file_and_metadata_permissions(self):
        data = b"bundle"
        _client().put(f"{PREFIX}/agent-a", content=data)
        digest = hashlib.sha256(b"agent-a").hexdigest()[:32]
        directory = Path(self.temp_dir.name) / "agent_data" / digest
        bundle = directory / "bundle.zip"
        meta = directory / "meta.json"
        self.assertTrue(bundle.is_file())
        self.assertEqual(stat.S_IMODE(bundle.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(meta.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)

    def test_not_found_shape_and_auth(self):
        missing = _client().get(f"{PREFIX}/agent-x")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"]["code"], "agent_data_not_found")
        with mock.patch.object(main, "_ssh_auth_enabled", return_value=True):
            with mock.patch.object(main, "_ssh_token_user", return_value=None):
                self.assertEqual(_client().get(PREFIX).status_code, 401)
                self.assertEqual(
                    _client().put(f"{PREFIX}/agent-a", content=b"x").status_code,
                    401,
                )

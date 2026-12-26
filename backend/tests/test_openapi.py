# -*- coding: utf-8 -*-
"""OpenAPI 文档（``GET /openapi.json``）。"""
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


def _build_router() -> object:
    router = main.APIRouter()
    router.include_router(main._data_router())
    router.include_router(main._relay_router())
    router.include_router(main._plugin_config_router())
    return router


class OpenApiTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.temp_dir.name},
        )
        env.start()
        self.addCleanup(env.stop)

    def test_document_contains_paths_and_websocket_extensions(self):
        document = main._build_openapi_document(_build_router(), "1.1.0")
        self.assertEqual(document["info"]["version"], "1.1.0")
        paths = document["paths"]
        self.assertIn(f"{PREFIX}/data", paths)
        self.assertIn(f"{PREFIX}/relay/settings", paths)
        self.assertIn(f"{PREFIX}/relay/services", paths)
        self.assertIn(f"{PREFIX}/relay/services/{{service}}", paths)
        self.assertIn(f"{PREFIX}/relay/{{service}}/ticket", paths)
        ssh = paths[f"{PREFIX}/ssh"]["x-websocket"]
        self.assertEqual(ssh["frames"], "binary")
        relay = paths[f"{PREFIX}/relay/{{service}}"]["x-websocket"]
        self.assertEqual(relay["frames"], "binary")
        self.assertIn("ticket", relay["description"])
        schema = document["components"]["schemas"]["RelayServiceWrite"]["properties"]
        self.assertEqual(set(schema), {"name", "host", "port", "label"})

    def test_streaming_content_types_are_documented(self):
        router = main.APIRouter()
        router.include_router(main._agent_data_router())
        router.include_router(main._plugin_data_router())
        paths = main._build_openapi_document(router, "1.1.0")["paths"]
        self.assertIn("application/zip", paths[f"{PREFIX}/agent-data/{{agent_id}}"]["get"]["responses"]["200"]["content"])
        self.assertIn(
            "application/octet-stream",
            paths[f"{PREFIX}/plugin-data/{{plugin_id}}"]["get"]["responses"]["200"]["content"],
        )

    def test_endpoint_requires_access(self):
        router = _build_router()

        @router.get("/openapi.json")
        async def openapi_document(request: main.Request):
            main._require_ssh_access(request)
            return main.JSONResponse(
                main._build_openapi_document(router, "1.1.0"),
            )

        app = FastAPI()
        app.include_router(router, prefix=PREFIX)
        with mock.patch.object(main, "_ssh_auth_enabled", return_value=True):
            response = TestClient(app, client=("8.8.8.8", 50000)).get(
                f"{PREFIX}/openapi.json",
            )
        self.assertEqual(response.status_code, 401)

        with mock.patch.object(main, "_ssh_auth_enabled", return_value=False):
            response = TestClient(app, client=("127.0.0.1", 50000)).get(
                f"{PREFIX}/openapi.json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"{PREFIX}/ssh", response.json()["paths"])


if __name__ == "__main__":
    unittest.main()

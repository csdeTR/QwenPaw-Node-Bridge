# -*- coding: utf-8 -*-
"""通用 TCP 中继：设置校验、ticket 与 WebSocket 转发。"""
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from starlette.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402  pylint: disable=wrong-import-position

PREFIX = "/api/plugins/qwenpaw-node-bridge"


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(main._relay_router(), prefix=PREFIX)
    return TestClient(app, client=("127.0.0.1", 50123))


class _EchoServer:
    """回环 TCP 回显服务：读到什么原样写回，连接关闭即退出。"""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            while True:
                data = conn.recv(16384)
                if not data:
                    break
                conn.sendall(data)
        except OSError:
            pass
        finally:
            conn.close()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class RelaySettingsTest(unittest.TestCase):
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

    def test_empty_settings(self):
        response = _client().get(f"{PREFIX}/relay/settings")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"version": 1, "services": []})

    def test_put_and_get_round_trip(self):
        client = _client()
        body = {
            "services": [
                {"name": "vnc", "host": "127.0.0.1", "port": 5900, "label": "VNC"},
            ],
        }
        put = client.put(f"{PREFIX}/relay/settings", json=body)
        self.assertEqual(put.status_code, 200, put.text)
        self.assertEqual(put.json()["services"][0]["name"], "vnc")
        self.assertEqual(client.get(f"{PREFIX}/relay/settings").json(), put.json())
        mode = (Path(self.temp_dir.name) / "relay_settings.json").stat().st_mode
        self.assertEqual(mode & 0o777, 0o600)

    def test_rejects_bad_service(self):
        client = _client()
        for service in (
            {"name": "VNC", "host": "127.0.0.1", "port": 5900},
            {"name": "vnc", "host": "http://127.0.0.1", "port": 5900},
            {"name": "vnc", "host": "127.0.0.1", "port": 0},
        ):
            response = client.put(
                f"{PREFIX}/relay/settings",
                json={"services": [service]},
            )
            self.assertEqual(response.status_code, 400, service)

    def test_rejects_duplicate_names(self):
        response = _client().put(
            f"{PREFIX}/relay/settings",
            json={
                "services": [
                    {"name": "vnc", "host": "127.0.0.1", "port": 5900},
                    {"name": "vnc", "host": "127.0.0.1", "port": 5901},
                ],
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["detail"]["code"],
            "duplicate_relay_service",
        )

    def test_rejects_too_many_services(self):
        response = _client().put(
            f"{PREFIX}/relay/settings",
            json={
                "services": [
                    {"name": f"s{index}", "host": "127.0.0.1", "port": 5900}
                    for index in range(main.RELAY_MAX_SERVICES + 1)
                ],
            },
        )
        self.assertEqual(response.status_code, 400)


class RelayCrudTest(unittest.TestCase):
    """单条资源端点：给 OpenAPI 调用方做增删改查。"""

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

    def _create(self, name="vnc", host="127.0.0.1", port=5900, label=""):
        return _client().post(
            f"{PREFIX}/relay/services",
            json={"name": name, "host": host, "port": port, "label": label},
        )

    def test_create_list_read(self):
        created = self._create(label="VNC")
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(
            created.json()["service"],
            {"name": "vnc", "host": "127.0.0.1", "port": 5900, "label": "VNC"},
        )
        listed = _client().get(f"{PREFIX}/relay/services")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json(), {"version": 1, "services": [created.json()["service"]]})
        read = _client().get(f"{PREFIX}/relay/services/vnc")
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual(read.json()["service"]["name"], "vnc")
        mode = (Path(self.temp_dir.name) / "relay_settings.json").stat().st_mode
        self.assertEqual(mode & 0o777, 0o600)

    def test_create_duplicate_name(self):
        self._create()
        response = self._create(port=5901)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"]["code"], "duplicate_relay_service")

    def test_create_rejects_bad_service(self):
        self.assertEqual(self._create(name="VNC").status_code, 400)
        self.assertEqual(self._create(host="http://127.0.0.1").status_code, 400)
        self.assertEqual(self._create(port=0).status_code, 400)

    def test_create_rejects_when_full(self):
        for index in range(main.RELAY_MAX_SERVICES):
            self.assertEqual(self._create(name=f"s{index}").status_code, 201)
        response = self._create(name="overflow")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"]["code"], "too_many_relay_services")

    def test_replace_keeps_name_when_omitted(self):
        self._create()
        response = _client().put(
            f"{PREFIX}/relay/services/vnc",
            json={"host": "10.0.0.5", "port": 5901, "label": "VNC 2"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["service"],
            {"name": "vnc", "host": "10.0.0.5", "port": 5901, "label": "VNC 2"},
        )

    def test_replace_renames_when_name_given(self):
        self._create()
        response = _client().put(
            f"{PREFIX}/relay/services/vnc",
            json={"name": "desktop", "host": "127.0.0.1", "port": 5900},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["service"]["name"], "desktop")
        self.assertEqual(_client().get(f"{PREFIX}/relay/services/vnc").status_code, 404)
        self.assertEqual(_client().get(f"{PREFIX}/relay/services/desktop").status_code, 200)

    def test_replace_rejects_rename_to_existing(self):
        self._create(name="vnc")
        self._create(name="rdp", port=3389)
        response = _client().put(
            f"{PREFIX}/relay/services/vnc",
            json={"name": "rdp", "host": "127.0.0.1", "port": 5900},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"]["code"], "duplicate_relay_service")

    def test_replace_missing_returns_404(self):
        response = _client().put(
            f"{PREFIX}/relay/services/nope",
            json={"host": "127.0.0.1", "port": 5900},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"]["code"], "relay_service_not_found")

    def test_delete_then_404(self):
        self._create()
        deleted = _client().delete(f"{PREFIX}/relay/services/vnc")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json(), {"deleted": True, "name": "vnc"})
        self.assertEqual(_client().get(f"{PREFIX}/relay/services/vnc").status_code, 404)
        self.assertEqual(_client().delete(f"{PREFIX}/relay/services/vnc").status_code, 404)

    def test_settings_put_still_works_after_crud(self):
        self._create()
        response = _client().put(
            f"{PREFIX}/relay/settings",
            json={"services": [{"name": "db", "host": "127.0.0.1", "port": 5432}]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        listed = _client().get(f"{PREFIX}/relay/services").json()["services"]
        self.assertEqual([item["name"] for item in listed], ["db"])


class RelayTicketTest(unittest.TestCase):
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
        main._relay_tickets.clear()
        self.addCleanup(main._relay_tickets.clear)

    def test_ticket_for_configured_service(self):
        client = _client()
        client.put(
            f"{PREFIX}/relay/settings",
            json={"services": [{"name": "vnc", "host": "127.0.0.1", "port": 5900}]},
        )
        response = client.post(f"{PREFIX}/relay/vnc/ticket")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["service"], "vnc")
        self.assertEqual(payload["expires_in"], int(main.RELAY_TICKET_TTL))
        self.assertIn(payload["ticket"], main._relay_tickets)

    def test_ticket_unknown_service(self):
        response = _client().post(f"{PREFIX}/relay/nope/ticket")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json()["detail"]["code"],
            "relay_service_not_found",
        )


class RelaySocketTest(unittest.TestCase):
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
        self.echo = _EchoServer()
        self.addCleanup(self.echo.close)
        main._relay_tickets.clear()
        self.addCleanup(main._relay_tickets.clear)
        main._relay_active_connections = 0

    def _configure(self, port=None, host="127.0.0.1"):
        _client().put(
            f"{PREFIX}/relay/settings",
            json={
                "services": [
                    {
                        "name": "vnc",
                        "host": host,
                        "port": port or self.echo.port,
                    },
                ],
            },
        )

    def test_binary_echo_with_ticket(self):
        self._configure()
        ticket = _client().post(f"{PREFIX}/relay/vnc/ticket").json()["ticket"]
        with _client().websocket_connect(
            f"{PREFIX}/relay/vnc?ticket={ticket}",
        ) as websocket:
            websocket.send_bytes(b"hello")
            self.assertEqual(websocket.receive_bytes(), b"hello")

    def test_ticket_is_one_time(self):
        self._configure()
        ticket = _client().post(f"{PREFIX}/relay/vnc/ticket").json()["ticket"]
        with _client().websocket_connect(
            f"{PREFIX}/relay/vnc?ticket={ticket}",
        ) as websocket:
            websocket.send_bytes(b"x")
            websocket.receive_bytes()
        with self.assertRaises(Exception):
            with _client().websocket_connect(
                f"{PREFIX}/relay/vnc?ticket={ticket}",
            ) as websocket:
                websocket.receive_bytes()

    def test_invalid_ticket_closes_1008(self):
        self._configure()
        with _client().websocket_connect(
            f"{PREFIX}/relay/vnc?ticket=bogus",
        ) as websocket:
            with self.assertRaises(Exception):
                websocket.receive_bytes()

    def test_unreachable_target_closes_1011(self):
        # 先在空闲端口上起一个服务再关掉，确保该端口没人监听。
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        self._configure(port=port)
        ticket = _client().post(f"{PREFIX}/relay/vnc/ticket").json()["ticket"]
        with _client().websocket_connect(
            f"{PREFIX}/relay/vnc?ticket={ticket}",
        ) as websocket:
            with self.assertRaises(Exception):
                websocket.receive_bytes()

    def test_busy_closes_1013(self):
        self._configure()
        ticket = _client().post(f"{PREFIX}/relay/vnc/ticket").json()["ticket"]
        with mock.patch.object(main, "RELAY_MAX_CONNECTIONS", 0):
            with _client().websocket_connect(
                f"{PREFIX}/relay/vnc?ticket={ticket}",
            ) as websocket:
                with self.assertRaises(Exception):
                    websocket.receive_bytes()


if __name__ == "__main__":
    unittest.main()

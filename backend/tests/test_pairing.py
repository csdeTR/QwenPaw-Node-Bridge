# -*- coding: utf-8 -*-
"""设备配对端点与登记表的最小单测。

不启动服务端：签发、登记、吊销这几段都不经过 FastAPI 路由函数，而是直接验证
纯逻辑，避免为了一个端点拉起整台应用。路由层的访问校验由 test_ssh_settings 里
同一套 `_require_*` 用例覆盖。

核心的 ``create_token`` 与吊销表都在服务端 venv 里；这里对二者打桩，只验证本插件
自己的形状：登记条目、脱敏视图、按 jti 吊销的降级行为。
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException
from starlette.requests import Request

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402  pylint: disable=wrong-import-position


def _request(headers=None, client=("127.0.0.1", 50000), user=None):
    raw_headers = [
        (key.lower().encode(), value.encode())
        for key, value in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": raw_headers,
        "query_string": b"",
        "client": client,
    }
    request = Request(scope)
    if user is not None:
        request.state.user = user
    return request


class PairingTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.temp_dir.name},
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    # ---- 载荷 ----
    #
    # 键序固定：v → name → 每条 addr → 每条 alias（与地址同数量、同序）→ buser/bpass
    # → token。客户端 docs/protocol.md 里引用的样例必须与下面这条字面量一致。

    def test_payload_shape_matches_documented_sample(self):
        payload = main._pair_payload(
            ["http://10.10.0.211:8088", "https://a.example.com:8443"],
            "eyJzdWIiOiJkZW1vIn0.c2ln",
            name="家庭服务器",
            aliases=["局域网", ""],
            basic_user="proxy",
            basic_password="s3cret",
        )
        self.assertEqual(
            payload,
            "qwenpaw-node://pair?v=1"
            "&name=%E5%AE%B6%E5%BA%AD%E6%9C%8D%E5%8A%A1%E5%99%A8"
            "&addr=http%3A%2F%2F10.10.0.211%3A8088"
            "&addr=https%3A%2F%2Fa.example.com%3A8443"
            "&alias=%E5%B1%80%E5%9F%9F%E7%BD%91"
            "&alias="
            "&buser=proxy"
            "&bpass=s3cret"
            "&token=eyJzdWIiOiJkZW1vIn0.c2ln",
        )

    def test_payload_encodes_reserved_characters(self):
        payload = main._pair_payload(["http://h:1"], "a+b%c?d&e")
        self.assertIn("token=a%2Bb%25c%3Fd%26e", payload)

    def test_payload_pads_missing_alias_with_empty_value(self):
        # 别名少于地址时，缺的部分补空串：数量始终与地址一致。
        payload = main._pair_payload(
            ["http://a:1", "http://b:2"],
            "t",
            aliases=["内网"],
        )
        self.assertIn(
            "&alias=%E5%86%85%E7%BD%91&alias=&token=t",
            payload,
        )
        self.assertEqual(payload.count("alias="), 2)

    def test_payload_omits_half_configured_credentials(self):
        # 反代凭据必须成对；拼装层只认成对的输入，单边不落进载荷。
        payload = main._pair_payload(
            ["http://a:1"],
            "t",
            basic_user="proxy",
            basic_password="",
        )
        self.assertNotIn("buser", payload)
        self.assertNotIn("bpass", payload)

    def test_payload_keeps_old_key_order(self):
        # 旧码的键序 v → addr → token 原样保留：新键只插在中间，旧客户端忽略未知键即可。
        # 去掉新键后，新载荷必须与旧格式逐字相同（同输入、同令牌）。
        addresses = ["http://10.10.0.211:8088", "https://a.example.com:8443"]
        old_format = (
            "qwenpaw-node://pair?v=1"
            "&addr=http%3A%2F%2F10.10.0.211%3A8088"
            "&addr=https%3A%2F%2Fa.example.com%3A8443"
            "&token=t0k"
        )
        new = main._pair_payload(
            addresses,
            "t0k",
            name="家庭服务器",
            aliases=["局域网", ""],
            basic_user="proxy",
            basic_password="s3cret",
        )
        prefix, _, query = new.partition("?")
        kept = [
            segment
            for segment in query.split("&")
            if not segment.startswith(("name=", "alias=", "buser=", "bpass="))
        ]
        self.assertEqual(prefix + "?" + "&".join(kept), old_format)

    # ---- 隧道载荷 ----
    #
    # 有隧道时键序变成 v → name → addr → alias → ai → tun → buser/bpass → token。
    # ai 是直连条目在整体列表中的位置，tun 是竖线分隔的七段；隧道不输出 addr，
    # 旧客户端于是只看到直连地址。

    def test_payload_with_tunnel_keeps_key_order(self):
        payload = main._pair_payload(
            ["http://10.10.0.211:8088"],
            "t0k",
            aliases=["局域网"],
            tunnels=[
                {
                    "index": 1,
                    "host": "10.10.0.211",
                    "port": 2222,
                    "user": "csdetr",
                    "auth": "key",
                    "needs_pass": True,
                    "label": "跳板",
                },
            ],
        )
        self.assertEqual(
            payload,
            "qwenpaw-node://pair?v=1"
            "&addr=http%3A%2F%2F10.10.0.211%3A8088"
            "&alias=%E5%B1%80%E5%9F%9F%E7%BD%91"
            "&ai=0"
            "&tun=1%7C10.10.0.211%7C2222%7Ccsdetr%7Ckey%7C1%7C%E8%B7%B3%E6%9D%BF"
            "&tpass="
            "&token=t0k",
        )

    def test_payload_without_tunnels_omits_tunnel_keys(self):
        # 没有隧道时 ai、tun 与 tpass 一律不出现：旧码逐字不变，只是多了可选键的缺席。
        payload = main._pair_payload(["http://a:1"], "t")
        self.assertNotIn("ai=", payload)
        self.assertNotIn("tun=", payload)
        self.assertNotIn("tpass=", payload)

    def test_direct_indexes_skip_tunnel_slots(self):
        payload = main._pair_payload(
            ["http://a:1", "http://b:2"],
            "t",
            tunnels=[
                {
                    "index": 0,
                    "host": "h",
                    "port": 22,
                    "user": "u",
                    "auth": "key",
                    "needs_pass": False,
                    "label": "",
                },
                {
                    "index": 2,
                    "host": "h2",
                    "port": 22,
                    "user": "u",
                    "auth": "password",
                    "needs_pass": False,
                    "label": "",
                },
            ],
        )
        # 整体列表是 隧道、直连、隧道、直连 四条：隧道占 0 与 2，直连落在 1 与 3。
        self.assertEqual(payload.count("addr="), 2)
        self.assertEqual(payload.count("ai="), 2)
        self.assertEqual(payload.count("tpass="), 2)
        self.assertIn("&ai=1&ai=3&tun=", payload)

    def test_tunnel_only_payload_has_no_address(self):
        payload = main._pair_payload(
            [],
            "t",
            tunnels=[
                {
                    "index": 0,
                    "host": "h",
                    "port": 22,
                    "user": "u",
                    "auth": "key",
                    "needs_pass": False,
                    "label": "",
                },
            ],
        )
        self.assertNotIn("addr=", payload)
        self.assertNotIn("ai=", payload)
        self.assertIn("&tun=0%7Ch%7C22%7Cu%7Ckey%7C0%7C&tpass=&token=t", payload)

    # ---- 请求校验 ----

    def test_expiry_days_whitelist(self):
        spec = main._validate_pairing_request(
            {"expires_in_days": 0, "addresses": ["http://127.0.0.1:8088"]},
        )
        self.assertEqual(spec["days"], 0)
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {"expires_in_days": 12, "addresses": ["http://127.0.0.1:8088"]},
            )

    def test_addresses_require_scheme(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {"expires_in_days": 7, "addresses": ["10.0.0.1:8088"]},
            )

    def test_addresses_trailing_slash_trimmed(self):
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "addresses": ["http://127.0.0.1:8088/"]},
        )
        self.assertEqual(spec["addresses"], ["http://127.0.0.1:8088"])

    def test_address_count_capped(self):
        addresses = [f"http://10.0.0.{i}:8088" for i in range(1, 10)]
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {"expires_in_days": 7, "addresses": addresses},
            )

    def test_aliases_align_with_addresses(self):
        # 空白地址连同它的别名一起丢弃，后面的别名不能整体前移。
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1", "   ", "http://b:2"],
                "aliases": ["内网", "空白行的别名", "备用"],
            },
        )
        self.assertEqual(spec["addresses"], ["http://a:1", "http://b:2"])
        self.assertEqual(spec["aliases"], ["内网", "备用"])

    def test_aliases_padded_when_short(self):
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1", "http://b:2"],
                "aliases": ["内网"],
            },
        )
        self.assertEqual(spec["aliases"], ["内网", ""])

    def test_aliases_default_to_empty(self):
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "addresses": ["http://a:1", "http://b:2"]},
        )
        self.assertEqual(spec["aliases"], ["", ""])
        self.assertEqual(spec["name"], "")
        self.assertEqual(spec["basic_user"], "")
        self.assertEqual(spec["basic_password"], "")

    def test_alias_count_cannot_exceed_addresses(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "aliases": ["x", "y"],
                },
            )

    def test_alias_must_be_array(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {"expires_in_days": 7, "addresses": ["http://a:1"], "aliases": "x"},
            )

    def test_name_and_alias_length_limits(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "name": "长" * (main.PAIRING_NAME_MAX + 1),
                },
            )
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "aliases": ["长" * (main.PAIRING_ALIAS_MAX + 1)],
                },
            )
        # 上限整好等于限制值时放行。
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1"],
                "name": "长" * main.PAIRING_NAME_MAX,
                "aliases": ["长" * main.PAIRING_ALIAS_MAX],
            },
        )
        self.assertEqual(main.PAIRING_NAME_MAX, len(spec["name"]))

    def test_credentials_must_be_paired(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "basic_user": "proxy",
                },
            )
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "basic_password": "s3cret",
                },
            )
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1"],
                "basic_user": " proxy ",
                "basic_password": "s3cret",
            },
        )
        self.assertEqual(spec["basic_user"], "proxy")
        self.assertEqual(spec["basic_password"], "s3cret")

    def test_whitespace_only_password_counts_as_missing(self):
        # 密码保留原文（首尾空格可能是凭据的一部分），但只有空白等于没填。
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "basic_user": "proxy",
                    "basic_password": "   ",
                },
            )

    def test_credential_length_limit(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "basic_user": "u" * (main.PAIRING_CREDENTIAL_MAX + 1),
                    "basic_password": "p",
                },
            )

    def test_payload_limit_message_is_actionable(self):
        addresses = [f"https://host{i}.example.com:8088/path" for i in range(8)]
        payload = main._pair_payload(
            addresses,
            "t" * 300,
            name="长" * main.PAIRING_NAME_MAX,
            aliases=["长" * main.PAIRING_ALIAS_MAX] * 8,
        )
        self.assertGreater(len(payload), main.PAIRING_PAYLOAD_MAX)
        error = main._pairing_payload_limit_error(payload)
        self.assertIn(str(main.PAIRING_PAYLOAD_MAX), error)
        self.assertIn("地址", error)  # 给出可操作建议
        self.assertEqual("", main._pairing_payload_limit_error("qwenpaw-node://pair?v=1&token=t"))

    # ---- 隧道校验 ----

    def test_tunnels_are_normalized(self):
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1"],
                "tunnels": [
                    {
                        "index": 1,
                        "host": " 10.10.0.211 ",
                        "user": " csdetr ",
                        "auth": "KEY",
                        "label": " 跳板 ",
                    },
                ],
            },
        )
        self.assertEqual(
            [
                {
                    "index": 1,
                    "host": "10.10.0.211",
                    "port": 22,
                    "user": "csdetr",
                    "auth": "key",
                    "needs_pass": False,
                    "label": "跳板",
                    "password": "",
                },
            ],
            spec["tunnels"],
        )
        self.assertEqual(["http://a:1"], spec["addresses"])

    def test_password_tunnel_requires_password(self):
        with self.assertRaises(ValueError) as ctx:
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": ["http://a:1"],
                    "tunnels": [
                        {
                            "index": 1,
                            "host": "h",
                            "user": "u",
                            "auth": "password",
                        },
                    ],
                },
            )
        self.assertIn("隧道密码", str(ctx.exception))

    def test_password_tunnel_preserves_spaces(self):
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1"],
                "tunnels": [
                    {
                        "index": 1,
                        "host": "h",
                        "user": "u",
                        "auth": "password",
                        "password": " p@ss ",
                    },
                ],
            },
        )
        self.assertEqual(" p@ss ", spec["tunnels"][0]["password"])
        payload = main._pair_payload(
            ["http://a:1"],
            "t",
            tunnels=spec["tunnels"],
        )
        self.assertIn("&tpass=%20p%40ss%20", payload)

    def test_tpass_follows_tun_order(self):
        payload = main._pair_payload(
            [],
            "t",
            tunnels=[
                {"index": 0, "host": "h1", "user": "u1", "auth": "key"},
                {
                    "index": 1,
                    "host": "h2",
                    "user": "u2",
                    "auth": "password",
                    "password": "s3cret",
                },
            ],
        )
        self.assertLess(payload.index("&tun="), payload.index("&tpass="))
        self.assertIn("&tpass=&tpass=s3cret", payload)

    def test_key_tunnel_drops_password(self):
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": ["http://a:1"],
                "tunnels": [
                    {
                        "index": 1,
                        "host": "h",
                        "user": "u",
                        "auth": "key",
                        "password": "ignored",
                    },
                ],
            },
        )
        self.assertEqual("", spec["tunnels"][0]["password"])

    def test_old_request_without_tunnels_is_unchanged(self):
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "addresses": ["http://a:1"]},
        )
        self.assertEqual([], spec["tunnels"])

    def test_tunnel_only_request_is_allowed(self):
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "addresses": [],
                "tunnels": [{"index": 0, "host": "h", "user": "u"}],
            },
        )
        self.assertEqual([], spec["addresses"])
        self.assertEqual(1, len(spec["tunnels"]))
        # 一条直连、一条隧道都没有时仍然报错。
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {"expires_in_days": 7, "addresses": [], "tunnels": []},
            )

    def test_tunnels_must_be_array_and_objects(self):
        base = {"expires_in_days": 7, "addresses": ["http://a:1"]}
        with self.assertRaises(ValueError):
            main._validate_pairing_request({**base, "tunnels": "x"})
        with self.assertRaises(ValueError):
            main._validate_pairing_request({**base, "tunnels": ["x"]})

    def test_tunnel_count_capped(self):
        tunnels = [{"index": i, "host": f"h{i}", "user": "u"} for i in range(4)]
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {"expires_in_days": 7, "addresses": [], "tunnels": tunnels},
            )

    def test_addresses_and_tunnels_share_the_cap(self):
        addresses = [f"http://10.0.0.{i}:8088" for i in range(1, 8)]  # 7 条
        tunnels = [{"index": 7, "host": "h", "user": "u"}]
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "addresses": addresses, "tunnels": tunnels},
        )
        self.assertEqual(8, len(spec["addresses"]) + len(spec["tunnels"]))
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    "expires_in_days": 7,
                    "addresses": addresses,
                    "tunnels": tunnels + [{"index": 8, "host": "h2", "user": "u"}],
                },
            )

    def test_tunnel_requires_host_and_user(self):
        base = {"expires_in_days": 7, "addresses": ["http://a:1"]}
        for tunnel in (
            {"index": 1, "host": "", "user": "u"},
            {"index": 1, "host": "h", "user": "  "},
        ):
            with self.assertRaises(ValueError):
                main._validate_pairing_request({**base, "tunnels": [tunnel]})

    def test_tunnel_field_limits(self):
        base = {"expires_in_days": 7, "addresses": ["http://a:1"]}
        for tunnel in (
            {"index": 1, "host": "h" * (main.PAIRING_TUNNEL_HOST_MAX + 1), "user": "u"},
            {"index": 1, "host": "h", "user": "u" * (main.PAIRING_TUNNEL_USER_MAX + 1)},
            {"index": 1, "host": "h|u", "user": "u"},
            {"index": 1, "host": "h", "user": "u", "port": 0},
            {"index": 1, "host": "h", "user": "u", "port": 65536},
            {"index": 1, "host": "h", "user": "u", "port": "x"},
            {"index": 1, "host": "h", "user": "u", "auth": "agent"},
            {"index": 1, "host": "h", "user": "u", "label": "长" * (main.PAIRING_ALIAS_MAX + 1)},
            {"index": 1, "host": "h", "user": "u", "needs_pass": "1"},
        ):
            with self.assertRaises(ValueError):
                main._validate_pairing_request({**base, "tunnels": [tunnel]})

    def test_tunnel_index_must_be_unique_and_inside_list(self):
        base = {"expires_in_days": 7, "addresses": ["http://a:1"]}
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {**base, "tunnels": [{"index": 2, "host": "h", "user": "u"}]},
            )
        with self.assertRaises(ValueError):
            main._validate_pairing_request(
                {
                    **base,
                    "tunnels": [
                        {"index": 1, "host": "h", "user": "u"},
                        {"index": 1, "host": "h2", "user": "u"},
                    ],
                },
            )

    def test_payload_limit_counts_tunnels(self):
        # 隧道也占 1800 字符的预算：上限没被放宽，超限时同样返回可操作提示。
        tunnels = [
            {
                "index": 1,
                "host": "h" * main.PAIRING_TUNNEL_HOST_MAX,
                "port": 22,
                "user": "u" * main.PAIRING_TUNNEL_USER_MAX,
                "auth": "password",
                "needs_pass": True,
                "label": "长" * main.PAIRING_ALIAS_MAX,
            },
            {
                "index": 2,
                "host": "h" * main.PAIRING_TUNNEL_HOST_MAX,
                "port": 22,
                "user": "u" * main.PAIRING_TUNNEL_USER_MAX,
                "auth": "key",
                "needs_pass": False,
                "label": "长" * main.PAIRING_ALIAS_MAX,
            },
        ]
        payload = main._pair_payload(
            [f"https://host{i}.example.com:8088/path" for i in range(1, 7)],
            "t" * 300,
            tunnels=tunnels,
        )
        self.assertGreater(len(payload), main.PAIRING_PAYLOAD_MAX)
        error = main._pairing_payload_limit_error(payload)
        self.assertIn(str(main.PAIRING_PAYLOAD_MAX), error)
        self.assertIn("隧道", error)
        # 常规规模（5 条直连 + 1 条短隧道）仍在预算内。
        lean = main._pair_payload(
            [f"http://10.0.0.{i}:8088" for i in range(1, 6)],
            "t" * 40,
            tunnels=[
                {
                    "index": 5,
                    "host": "h",
                    "port": 22,
                    "user": "u",
                    "auth": "key",
                    "needs_pass": False,
                    "label": "",
                },
            ],
        )
        self.assertEqual("", main._pairing_payload_limit_error(lean))

    # ---- 仅令牌模式 ----
    #
    # 载荷退化为 v → token：客户端只拿到令牌，地址由 App 自己填写。地址、名称、
    # 别名与反代凭据即使传过来也被丢弃，避免「传了就会被用上」的错觉。

    def test_token_only_payload_contains_only_token(self):
        payload = main._pair_payload([], "t0k", token_only=True)
        self.assertEqual(payload, "qwenpaw-node://pair?v=1&token=t0k")
        for key in ("addr", "alias", "name", "buser", "bpass"):
            self.assertNotIn(key + "=", payload)

    def test_token_only_ignores_addresses_and_credentials(self):
        payload = main._pair_payload(
            ["http://a:1"],
            "t0k",
            name="家庭服务器",
            aliases=["局域网"],
            basic_user="proxy",
            basic_password="s3cret",
            token_only=True,
        )
        self.assertEqual(payload, "qwenpaw-node://pair?v=1&token=t0k")

    def test_token_only_payload_encodes_reserved_characters(self):
        payload = main._pair_payload([], "a+b%c?d&e", token_only=True)
        self.assertIn("token=a%2Bb%25c%3Fd%26e", payload)
        self.assertEqual(payload.count("&"), 1)

    def test_token_only_request_allows_zero_addresses(self):
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "token_only": True, "addresses": []},
        )
        self.assertTrue(spec["token_only"])
        self.assertEqual([], spec["addresses"])
        self.assertEqual([], spec["aliases"])
        self.assertEqual(0, len(spec["addresses"]))
        # 允许整个 addresses 键缺席：仅令牌模式不需要地址。
        spec = main._validate_pairing_request({"expires_in_days": 7, "token_only": True})
        self.assertEqual([], spec["addresses"])

    def test_token_only_drops_other_fields_without_validating(self):
        # 地址不带协议、名称超长、反代只填一边：仅令牌模式下都不该报错，全部丢弃。
        spec = main._validate_pairing_request(
            {
                "expires_in_days": 7,
                "token_only": True,
                "addresses": ["10.0.0.1:8088"],
                "aliases": ["内网"],
                "name": "长" * (main.PAIRING_NAME_MAX + 1),
                "basic_user": "proxy",
                "basic_password": "",
            },
        )
        self.assertEqual([], spec["addresses"])
        self.assertEqual([], spec["aliases"])
        self.assertEqual("", spec["name"])
        self.assertEqual("", spec["basic_user"])
        self.assertEqual("", spec["basic_password"])

    def test_token_only_must_be_real_bool(self):
        # "false" 是真值字符串，按 bool() 会变成开启，因此只收真布尔值。
        for value in ("false", 0, "1"):
            with self.assertRaises(ValueError):
                main._validate_pairing_request(
                    {"expires_in_days": 7, "token_only": value},
                )

    def test_full_mode_still_requires_an_address(self):
        with self.assertRaises(ValueError):
            main._validate_pairing_request({"expires_in_days": 7, "addresses": []})
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "addresses": ["http://a:1"]},
        )
        self.assertFalse(spec["token_only"])

    def test_token_only_payload_stays_below_limit(self):
        # 仅令牌模式不改变总长上限：令牌再长也远小于 1800 字符。
        spec = main._validate_pairing_request(
            {"expires_in_days": 7, "token_only": True},
        )
        payload = main._pair_payload(
            spec["addresses"],
            "t" * 300,
            token_only=spec["token_only"],
        )
        self.assertLess(len(payload), main.PAIRING_PAYLOAD_MAX)
        self.assertEqual("", main._pairing_payload_limit_error(payload))
        # 上限本身没被放宽：同样的超长输入在完整模式下仍报错。
        oversize = main._pair_payload(
            [f"https://host{i}.example.com:8088/path" for i in range(8)],
            "t" * 300,
            name="长" * main.PAIRING_NAME_MAX,
            aliases=["长" * main.PAIRING_ALIAS_MAX] * 8,
        )
        self.assertNotEqual("", main._pairing_payload_limit_error(oversize))

    def test_validation_errors_follow_lang(self):
        with self.assertRaises(ValueError) as ctx:
            main._validate_pairing_request(
                {"expires_in_days": 7, "addresses": ["http://a:1"], "name": "长" * 65},
                "en",
            )
        self.assertIn("at most", str(ctx.exception))

    # ---- 旧码兼容 ----

    def _decode(self, payload: str) -> dict:
        """按客户端 `PairQr` 的规则取键值：未知键忽略，重复键按顺序收集。"""
        from urllib.parse import unquote

        prefix, _, query = payload.partition("?")
        self.assertEqual(prefix, f"{main.PAIR_URI_SCHEME}://{main.PAIR_URI_HOST}")
        fields = {"addr": [], "alias": []}
        for segment in query.split("&"):
            key, _, value = segment.partition("=")
            value = unquote(value)
            if key in ("addr", "alias"):
                fields[key].append(value)
            else:
                fields[key] = value
        return fields

    def test_old_sample_still_parses(self):
        # 旧客户端生成的码没有 name/alias/buser/bpass：解析结果里这些键缺省，
        # 地址与令牌不受影响，`v=1` 不变。
        decoded = self._decode(
            "qwenpaw-node://pair?v=1"
            "&addr=http%3A%2F%2F10.10.0.211%3A8088"
            "&token=eyJzdWIiOiJkZW1vIn0.c2ln",
        )
        self.assertEqual(decoded["v"], "1")
        self.assertEqual(decoded["addr"], ["http://10.10.0.211:8088"])
        self.assertEqual(decoded["alias"], [])
        self.assertNotIn("name", decoded)
        self.assertEqual(decoded["token"], "eyJzdWIiOiJkZW1vIn0.c2ln")

    def test_new_sample_decodes_with_positional_aliases(self):
        payload = main._pair_payload(
            ["http://10.10.0.211:8088", "https://a.example.com:8443"],
            "t0k",
            name="家庭服务器",
            aliases=["局域网", ""],
            basic_user="proxy",
            basic_password="s3cret",
        )
        decoded = self._decode(payload)
        self.assertEqual(decoded["name"], "家庭服务器")
        self.assertEqual(decoded["alias"], ["局域网", ""])
        self.assertEqual(decoded["buser"], "proxy")
        self.assertEqual(decoded["token"], "t0k")
        self.assertEqual(decoded["addr"][1], "https://a.example.com:8443")

    # ---- 登记表 ----

    def _seed(self, jti="abc", exp_offset=3600):
        now = int(main.time.time())
        main._save_pairing(
            {
                "version": 1,
                "items": {
                    jti: {
                        "label": "phone",
                        "username": "alice",
                        "issued_at": now,
                        "expires_at": now + exp_offset,
                        "revoked": False,
                    },
                },
            },
        )

    def test_registry_never_holds_token_text(self):
        self._seed()
        raw = main._pairing_path().read_text(encoding="utf-8")
        self.assertNotIn("eyJ", raw)
        self.assertNotIn("token", raw.replace("pairing_tokens", ""))

    def test_registry_file_is_private(self):
        self._seed()
        mode = main._pairing_path().stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_expired_entries_are_pruned_on_read(self):
        self._seed(jti="old", exp_offset=-60)
        self.assertEqual(main._load_pairing()["items"], {})
        # 清理只发生在读路径，文件要等下一次写入才收缩。
        self.assertFalse(main._pairing_path().read_text(encoding="utf-8") == "{}")

    def test_item_view_redacts_token(self):
        view = main._pairing_item_view(
            {
                "label": "phone",
                "username": "alice",
                "issued_at": 1,
                "expires_at": 2,
                "revoked": True,
                "token": "secret",
            },
        )
        self.assertNotIn("token", view)
        self.assertTrue(view["revoked"])

    # ---- 按 jti 吊销 ----

    def test_revoke_jti_calls_core_helper(self):
        with mock.patch(
            "qwenpaw.app.auth._add_to_revocation_list",
        ) as helper:
            self.assertTrue(main._core_revoke_jti("abc", 123))
        helper.assert_called_once_with("abc", 123)

    def test_revoke_jti_degrades_when_core_lacks_helper(self):
        with mock.patch(
            "qwenpaw.app.auth._add_to_revocation_list",
            side_effect=AttributeError("gone"),
        ):
            self.assertFalse(main._core_revoke_jti("abc", 123))

    # ---- 访问校验 ----

    def test_pairing_requires_username(self):
        request = _request(headers={})
        with mock.patch.object(main, "_pairing_auth_enabled", return_value=True):
            with mock.patch.object(main, "_ssh_token_user", return_value=None):
                with self.assertRaises(HTTPException) as ctx:
                    main._require_pairing_access(request)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_pairing_accepts_state_user(self):
        request = _request(user="alice")
        self.assertEqual(main._require_pairing_access(request), "alice")

    def test_pairing_accepts_verified_token(self):
        request = _request({"authorization": "Bearer good"})
        with mock.patch.object(main, "_ssh_token_user", return_value="alice"):
            self.assertEqual(main._require_pairing_access(request), "alice")


    # ---- 改名与删除 ----

    def _item(self, revoked=False):
        return {
            "label": "phone",
            "username": "alice",
            "issued_at": 1,
            "expires_at": 2,
            "revoked": revoked,
        }

    def test_rename_updates_label(self):
        data = {"version": 1, "items": {"abc": self._item()}}
        self.assertEqual("主力手机", main._rename_pairing_item(data, "abc", " 主力手机 "))
        self.assertEqual("主力手机", data["items"]["abc"]["label"])

    def test_rename_rejects_blank_label(self):
        data = {"version": 1, "items": {"abc": self._item()}}
        with self.assertRaises(main.PairingEditError) as ctx:
            main._rename_pairing_item(data, "abc", "   ")
        self.assertEqual(400, ctx.exception.status)

    def test_rename_unknown_is_404(self):
        data = {"version": 1, "items": {}}
        with self.assertRaises(main.PairingEditError) as ctx:
            main._rename_pairing_item(data, "nope", "x")
        self.assertEqual(404, ctx.exception.status)

    def test_rename_revoked_is_rejected(self):
        data = {"version": 1, "items": {"abc": self._item(revoked=True)}}
        with self.assertRaises(main.PairingEditError) as ctx:
            main._rename_pairing_item(data, "abc", "x")
        self.assertEqual(409, ctx.exception.status)

    def test_delete_requires_revoked(self):
        data = {"version": 1, "items": {"abc": self._item()}}
        with self.assertRaises(main.PairingEditError) as ctx:
            main._delete_pairing_item(data, "abc")
        self.assertEqual(409, ctx.exception.status)
        self.assertIn("abc", data["items"])

    def test_delete_revoked_removes_entry(self):
        data = {"version": 1, "items": {"abc": self._item(revoked=True)}}
        main._delete_pairing_item(data, "abc")
        self.assertEqual({}, data["items"])

    def test_delete_unknown_is_404(self):
        with self.assertRaises(main.PairingEditError) as ctx:
            main._delete_pairing_item({"version": 1, "items": {}}, "nope")
        self.assertEqual(404, ctx.exception.status)

    # ---- 长期令牌 ----

    def test_long_token_expires_at_the_fixed_moment(self):
        token = main._create_long_token("alice")
        exp, jti = main._token_claims(token)
        self.assertTrue(jti)
        self.assertEqual(5482118580, exp)
        self.assertEqual(main._long_expiry_epoch(), exp)

    def test_long_expiry_is_utc_independent_of_local_timezone(self):
        original_tz = os.environ.get("TZ")
        try:
            for tz in ("Asia/Shanghai", "UTC"):
                with mock.patch.dict(os.environ, {"TZ": tz}):
                    time.tzset()
                    self.assertEqual(5482118580, main._long_expiry_epoch())
        finally:
            if original_tz is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = original_tz
            time.tzset()

    def test_long_token_hmac_matches_core_format_and_rejects_tampering(self):
        secret = "fixed-test-secret"
        with mock.patch("qwenpaw.app.auth._get_jwt_secret", return_value=secret):
            before = int(time.time())
            token = main._create_long_token("alice")
            after = int(time.time())
        payload_b64, sig = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode(),
            payload_b64.encode(),
            hashlib.sha256,
        ).hexdigest()
        self.assertTrue(hmac.compare_digest(sig, expected_sig))
        claims = json.loads(base64.urlsafe_b64decode(payload_b64))
        self.assertEqual("alice", claims["sub"])
        self.assertEqual(5482118580, claims["exp"])
        self.assertTrue(before <= claims["iat"] <= after)
        self.assertRegex(claims["jti"], r"^[0-9a-f]{32}$")

        tampered_b64 = base64.urlsafe_b64encode(
            json.dumps(dict(claims, sub="mallory")).encode(),
        ).decode()
        bad_sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
        self.assertFalse(hmac.compare_digest(sig, bad_sig))

        with mock.patch(
            "qwenpaw.app.auth._get_jwt_secret",
            return_value=secret,
        ), mock.patch(
            "qwenpaw.app.auth._is_token_revoked",
            return_value=False,
        ):
            from qwenpaw.app.auth import verify_token

            self.assertEqual("alice", verify_token(token))
            self.assertIsNone(verify_token(f"{tampered_b64}.{sig}"))
            self.assertIsNone(verify_token(f"{payload_b64}.{bad_sig}"))

    def test_long_token_falls_back_to_core_when_secret_unavailable(self):
        with mock.patch(
            "qwenpaw.app.auth._get_jwt_secret",
            side_effect=RuntimeError("private helper moved"),
        ), mock.patch(
            "qwenpaw.app.auth.create_token",
            return_value="core-fallback-token",
        ) as create_token:
            self.assertEqual("core-fallback-token", main._create_long_token("alice"))
            create_token.assert_called_once_with("alice", 0)


class PairingCapabilityTest(unittest.TestCase):
    """``pairing_v2`` 只追加能力，不递增协议版本。"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.temp_dir.name},
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_capability_declared_in_manifest_and_code(self):
        manifest = json.loads(
            (ROOT_DIR / "plugin.json").read_text(encoding="utf-8"),
        )
        self.assertIn("pairing_v2", manifest["meta"]["capabilities"])
        self.assertIn("pairing_v2", main.CAPABILITIES)
        self.assertEqual(
            tuple(manifest["meta"]["capabilities"]),
            tuple(main.CAPABILITIES),
        )

    def test_pairing_v3_is_declared_without_raising_version(self):
        # 隧道只是追加能力：码内 v 与 protocol_version 都仍是 1。
        manifest = json.loads(
            (ROOT_DIR / "plugin.json").read_text(encoding="utf-8"),
        )
        self.assertIn("pairing_v3", manifest["meta"]["capabilities"])
        self.assertIn("pairing_v3", main.CAPABILITIES)
        self.assertEqual(1, main.PAIR_URI_VERSION)

    def test_protocol_version_is_unchanged(self):
        self.assertEqual(1, main.PROTOCOL_VERSION)

    def test_info_reports_pairing_v2(self):
        # 用一个只收集 router 的假 api 触发 register，再直接调用 /info 端点：
        # 不必拉起整台应用，也能确认真实响应体里有这个名字。
        api = _FakeApi()
        main.plugin.register(api)
        route = next(
            item for item in api.router.routes if getattr(item, "path", "") == "/info"
        )
        payload = asyncio.run(route.endpoint())
        self.assertIn("pairing_v2", payload["capabilities"])
        self.assertEqual(1, payload["protocol_version"])
        self.assertEqual(
            sorted(main.CAPABILITIES),
            sorted(payload["capabilities"]),
        )


class _FakeApi:
    """只实现 register 用到的那两个方法。"""

    def __init__(self):
        self.manifest = {"version": "1.0.0"}
        self.router = None

    def register_http_router(self, router, prefix=""):  # noqa: ARG002
        self.router = router

    def register_channel(self, **kwargs):  # noqa: ARG002
        return None


if __name__ == "__main__":
    unittest.main()
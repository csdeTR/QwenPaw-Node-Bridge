# -*- coding: utf-8 -*-
"""插件日志的脱敏与尾部读取。

脱敏与尾部读取由 ``/logs`` 使用；两个函数的行为固定在这里，避免日志里的凭据外泄或读取整份大文件。
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402  pylint: disable=wrong-import-position

LOG_LINES = [
    "2026-11-20T10:00:00 INFO bridge starting",
    "2026-11-20T10:00:01 INFO GET /x?token=abc123&lines=5",
    "2026-11-20T10:00:02 ERROR Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
    "2026-11-20T10:00:03 WARN Set-Cookie: sid=deadbeef; HttpOnly",
    "2026-11-20T10:00:04 DEBUG X-Api-Key: sk-live-abcdef api_key=plain-key secret=topsecret",
]

SECRETS = (
    "abc123",
    "eyJhbGciOiJIUzI1NiJ9",
    "deadbeef",
    "sk-live-abcdef",
    "plain-key",
    "topsecret",
)


class SanitizeLogLineTest(unittest.TestCase):
    def test_redacts_headers_and_pairs(self):
        joined = "\n".join(main._sanitize_log_line(line) for line in LOG_LINES)
        for secret in SECRETS:
            self.assertNotIn(secret, joined)
        self.assertEqual(main._sanitize_log_line(LOG_LINES[0]), LOG_LINES[0])
        self.assertIn("Authorization: ***", joined)
        self.assertIn("Set-Cookie: ***", joined)
        self.assertIn("X-Api-Key: ***", joined)
        self.assertIn("token=***", joined)

    def test_redacts_json_keys_and_bearer(self):
        line = '{"api_key": "json-key", "note": "Bearer abcdefgh12345678"}'
        sanitized = main._sanitize_log_line(line)
        self.assertNotIn("json-key", sanitized)
        self.assertNotIn("abcdefgh12345678", sanitized)
        self.assertIn("***", sanitized)

    def test_redacts_dict_repr_credentials(self):
        line = "headers={'authorization': 'Basic dXNlcjpwYXNz'}"
        sanitized = main._sanitize_log_line(line)
        self.assertNotIn("dXNlcjpwYXNz", sanitized)
        self.assertIn("***", sanitized)


class TailLogLinesTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.log_path = Path(self.temp_dir.name) / "plugin.log"

    def _write(self, lines):
        self.log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_keeps_tail_and_marks_truncated(self):
        self._write(LOG_LINES)
        lines, truncated = main._tail_log_lines(self.log_path, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(truncated)
        self.assertTrue(lines[-1].startswith("2026-11-20T10:00:04"))

    def test_all_lines_when_under_limit(self):
        self._write(LOG_LINES)
        lines, truncated = main._tail_log_lines(self.log_path, 100)
        self.assertEqual(len(lines), len(LOG_LINES))
        self.assertFalse(truncated)

    def test_drops_partial_first_line(self):
        # 每行 40 字节左右，64 字节的读取窗口必然从行中间开始。
        self._write([f"line-{index:04d}-{'x' * 30}" for index in range(20)])
        with mock.patch.object(main, "LOG_TAIL_MAX_BYTES", 64):
            lines, truncated = main._tail_log_lines(self.log_path, 500)
        self.assertTrue(truncated)
        self.assertTrue(lines)
        for line in lines:
            self.assertTrue(line.startswith("line-"))


if __name__ == "__main__":
    unittest.main()

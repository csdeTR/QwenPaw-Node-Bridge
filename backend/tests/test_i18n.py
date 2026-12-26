# -*- coding: utf-8 -*-
"""运行时语言判定与译文回退。当前提供中文与英文。"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import i18n  # noqa: E402  pylint: disable=wrong-import-position

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


class ResolveLangTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data_dir = temp.name
        env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.data_dir},
        )
        env.start()
        self.addCleanup(env.stop)
        console = mock.patch.object(i18n, "_console_language", return_value=None)
        console.start()
        self.addCleanup(console.stop)

    def test_defaults_to_chinese(self):
        self.assertEqual("zh", i18n.resolve_lang(None))

    def test_query_language_has_priority(self):
        request = SimpleNamespace(
            query_params={"lang": "zh-CN"},
            headers={"accept-language": "en-US"},
        )
        self.assertEqual("zh", i18n.resolve_lang(request))

    def test_accept_language_is_parsed(self):
        request = SimpleNamespace(
            query_params={},
            headers={"accept-language": "zh-Hans-CN,zh;q=0.9,en;q=0.8"},
        )
        self.assertEqual("zh", i18n.resolve_lang(request))

    def test_english_accept_language_is_supported(self):
        request = SimpleNamespace(
            query_params={},
            headers={"accept-language": "en-US,en;q=0.9,zh-CN;q=0.8"},
        )
        self.assertEqual("en", i18n.resolve_lang(request))

    def test_english_query_language(self):
        request = SimpleNamespace(query_params={"lang": "en-GB"}, headers={})
        self.assertEqual("en", i18n.resolve_lang(request))

    def test_unknown_language_falls_back(self):
        request = SimpleNamespace(
            query_params={},
            headers={"accept-language": "fr-FR"},
        )
        self.assertEqual("zh", i18n.resolve_lang(request))

    def test_console_english_is_picked_when_request_has_none(self):
        request = SimpleNamespace(query_params={}, headers={})
        with mock.patch.object(i18n, "_console_language", return_value="en-US"):
            self.assertEqual("en", i18n.resolve_lang(request))


class BridgeLanguageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data_dir = temp.name
        env = mock.patch.dict(
            os.environ,
            {"QWENPAW_NODE_BRIDGE_DATA_DIR": self.data_dir},
        )
        env.start()
        self.addCleanup(env.stop)
        console = mock.patch.object(i18n, "_console_language", return_value=None)
        console.start()
        self.addCleanup(console.stop)

    def _write(self, payload):
        path = Path(self.data_dir) / "bridge_settings.json"
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_bridge_language_precedes_request(self):
        self._write({"language": "en"})
        request = SimpleNamespace(
            query_params={"lang": "zh"},
            headers={"accept-language": "zh-CN"},
        )
        with mock.patch.object(i18n, "SUPPORTED", ("zh", "en")):
            self.assertEqual("en", i18n.resolve_lang(request))

    def test_bad_file_falls_back_to_request(self):
        (Path(self.data_dir) / "bridge_settings.json").write_text(
            "{not json",
            encoding="utf-8",
        )
        request = SimpleNamespace(query_params={"lang": "zh"}, headers={})
        self.assertEqual("zh", i18n.resolve_lang(request))

    def test_unsupported_bridge_language_is_ignored(self):
        self._write({"language": "fr"})
        self.assertEqual("zh", i18n.resolve_lang(None))


class TranslationTest(unittest.TestCase):
    def test_supported_languages(self):
        self.assertEqual(("zh", "en"), i18n.SUPPORTED)
        self.assertEqual({}, i18n.TRANSLATIONS["zh"])
        self.assertTrue(i18n.TRANSLATIONS["en"])

    def test_sections_merge_without_duplicate_keys(self):
        sections = (
            i18n.EN_PAIRING,
            i18n.EN_SSH,
            i18n.EN_TRUSTED,
            i18n.EN_UPDATE,
            i18n.EN_AGENT_DATA,
            i18n.EN_PLUGIN_DATA,
            i18n.EN_PLUGIN_CONFIG,
            i18n.EN_RELAY,
            i18n.EN_LANGUAGE,
        )
        total = sum(len(section) for section in sections)
        self.assertEqual(total, len(i18n.TRANSLATIONS["en"]))

    def test_user_visible_errors_have_english(self):
        # 配对、SSH、受信任地址、更新设置与语言这几处的报错都必须有英文。
        for key in (
            "未找到该令牌",
            "请先吊销再删除",
            "地址必须以 http:// 或 https:// 开头",
            "反向代理账号与密码必须同时填写",
            "SSH 目标尚未配置",
            "地址重复: {host}",
            "检查时间不能为空",
            "不支持的语言",
            "智能体数据包不能为空",
        ):
            self.assertIn(key, i18n.TRANSLATIONS["en"])
            self.assertFalse(CJK.search(i18n.TRANSLATIONS["en"][key]))

    def test_missing_translation_returns_source(self):
        self.assertEqual("原文", i18n.t("原文", "zh"))
        self.assertEqual("原文", i18n.t("原文", "en"))

    def test_registered_translation_is_used(self):
        i18n.TRANSLATIONS.setdefault("en", {})["原文"] = "source"
        try:
            self.assertEqual("source", i18n.t("原文", "en"))
        finally:
            i18n.TRANSLATIONS["en"].pop("原文", None)

    def test_formatting_is_optional(self):
        i18n.TRANSLATIONS.setdefault("en", {})["数量 {count}"] = "count {count}"
        try:
            self.assertEqual("count 3", i18n.t("数量 {count}", "en", count=3))
        finally:
            i18n.TRANSLATIONS["en"].pop("数量 {count}", None)

    def test_placeholder_matches_between_languages(self):
        # 译文漏写占位符会让界面丢掉具体数值，这里按原名逐个核对。
        for key, value in i18n.TRANSLATIONS["en"].items():
            self.assertEqual(
                set(re.findall(r"\{(\w+)\}", key)),
                set(re.findall(r"\{(\w+)\}", value)),
                f"{key!r} 的译文占位符与原文不一致",
            )

    def test_english_templates_render(self):
        self.assertEqual(
            "At most 8 addresses",
            i18n.t("地址最多 {limit} 条", "en", limit=8),
        )
        self.assertIn(
            "09:00",
            i18n.t("检查时间必须是 HH:MM 格式，例如 09:00", "en"),
        )


if __name__ == "__main__":
    unittest.main()

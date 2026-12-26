# -*- coding: utf-8 -*-
"""Console 面板（``ui/index.js``）的译文静态检查。

前端是单文件、无构建步骤的 ESM，既不能相对 import，也没法在这里跑 JSX 或
antd；因此只做**静态**检查：读源码，按正则取出词典与调用点。

三条判据：

1. ``message.*`` 的首参不能是中文字面量——antd 的 message 不经过 ``h()``，
   写死的中文在英文界面里会原样漏出。
2. 每个 ``EN_*`` 分节非空，且 ``TRANSLATIONS.en`` 合并了全部分节。
3. 键集合一致：中文表为空、中文原文即键，因此英文的每个键都必须是文件里
   真实存在的中文原文（既没有多余键，也不会因改写文案而留下孤儿译文）；
   分节之间不得重复登记同一个键。
"""
import re
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
UI_PATH = ROOT_DIR / "ui" / "index.js"

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

SECTION = re.compile(r"const (EN_[A-Z_]+) = \{(.*?)\n\};", re.S)
ENTRY = re.compile(r'"([^"\n]+)"\s*:\s*"((?:[^"\\\n]|\\.)*)"')
STRING_LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
MESSAGE_CALL = re.compile(r"message\.(success|error|info|warning)\(")
MESSAGE_LITERAL = re.compile(r"message\.(success|error|info|warning)\(\s*([\"'])(.*?)\2")

#: 语言显示名用各语言自己的写法（zh 显示「简体中文」，en 显示 English），不互译。
DISPLAY_NAMES = {"简体中文"}


def _read_ui():
    return UI_PATH.read_text(encoding="utf-8")


def _sections(source):
    return {name: body for name, body in SECTION.findall(source)}


def _entries(body):
    return dict(ENTRY.findall(body))


def _chinese_literals(source):
    return {
        literal
        for literal in STRING_LITERAL.findall(source)
        if CJK.search(literal)
    }


class TranslationTableTest(unittest.TestCase):
    def setUp(self):
        self.source = _read_ui()
        self.sections = _sections(self.source)
        self.assertIn("EN_COMMON", self.sections)

    def test_every_section_is_non_empty(self):
        for name, body in self.sections.items():
            self.assertTrue(_entries(body), f"{name} 没有登记任何译文")

    def test_translations_merge_every_section(self):
        merged = re.search(r"const TRANSLATIONS = \{(.*?)\n\};", self.source, re.S)
        self.assertIsNotNone(merged)
        block = merged.group(1)
        for name in self.sections:
            self.assertIn("..." + name, block, f"TRANSLATIONS 没有合并 {name}")

    def test_no_duplicate_keys_across_sections(self):
        seen = {}
        for name, body in self.sections.items():
            for key in _entries(body):
                self.assertNotIn(
                    key,
                    seen,
                    f"{name} 与 {seen.get(key)} 重复登记了 {key!r}",
                )
                seen[key] = name

    def test_every_english_key_is_a_live_chinese_literal(self):
        literals = _chinese_literals(self.source)
        for name, body in self.sections.items():
            for key in _entries(body):
                self.assertIn(
                    key,
                    literals,
                    f"{name} 的键 {key!r} 在界面代码里已不存在（孤儿译文）",
                )

    def test_every_translated_string_is_used(self):
        # 键作为对象键出现一次，另需至少一个调用点；只出现一次说明译文没人用。
        for name, body in self.sections.items():
            for key in _entries(body):
                self.assertGreaterEqual(
                    self.source.count('"' + key + '"'),
                    2,
                    f"{name} 的 {key!r} 只出现在词典里，没有调用点",
                )

    def test_english_values_contain_no_chinese(self):
        for name, body in self.sections.items():
            for key, value in _entries(body).items():
                self.assertFalse(
                    CJK.search(value),
                    f"{name} 的 {key!r} 译文里仍有中文：{value!r}",
                )

    def test_language_display_names_are_endonyms(self):
        for name in DISPLAY_NAMES:
            self.assertIn(name, self.source)
        self.assertIn('en: "English"', self.source)


class MessageCallTest(unittest.TestCase):
    """``message.*`` 与 Modal 的文案不经 h()，必须显式过 t()/tf()。"""

    def setUp(self):
        self.source = _read_ui()

    def test_message_first_argument_is_not_chinese_literal(self):
        calls = MESSAGE_CALL.findall(self.source)
        self.assertGreaterEqual(len(calls), 15, "没匹配到 message.* 调用，正则可能失效")
        for method, _quote, argument in MESSAGE_LITERAL.findall(self.source):
            self.assertFalse(
                CJK.search(argument),
                f"message.{method} 直接写了中文字面量：{argument!r}",
            )

    def test_paragraphs_use_normal_color(self):
        # 整段说明是正文，不是辅助信息；灰色只留给 hint、加载中与空态。
        for match in re.finditer(r"h\(\s*Paragraph,\s*\{([^}]*)\}", self.source):
            self.assertNotIn(
                '"secondary"',
                match.group(1),
                "段落说明不应使用 type: secondary",
            )

    def test_no_hand_written_opacity(self):
        # 灰色统一走 antd 的 type="secondary"，手写 opacity 会随主题失效。
        self.assertNotIn("opacity: 0.72", self.source)
        self.assertNotIn("opacity: 0.65", self.source)

    def test_current_lang_maps_english_prefix(self):
        self.assertIn('if (lang.startsWith("en")) return "en";', self.source)
        self.assertIn('return "zh";', self.source)

    def test_select_options_go_through_tl(self):
        # AntD 的 options 由组件直接渲染，不经过 h()，必须用 tl() 过一遍。
        self.assertRegex(self.source, r"options: tl\(LOG_RANGE_OPTIONS\)")
        self.assertRegex(self.source, r"options: tl\(LOG_CATEGORY_OPTIONS\)")

    def test_modal_confirm_texts_are_translated(self):
        self.assertRegex(self.source, r"okText: t\(")
        self.assertRegex(self.source, r"cancelText: t\(")


class PairingTunnelUiTest(unittest.TestCase):
    """配对面板要能提交直连与 SSH 隧道混排的地址列表。"""

    def setUp(self):
        self.source = _read_ui()

    def test_panel_offers_both_row_kinds(self):
        self.assertIn("PAIRING_MAX_TUNNELS = 3", self.source)
        self.assertIn('h(Radio.Button, { value: "direct" }, "直连")', self.source)
        self.assertIn('h(Radio.Button, { value: "ssh" }, "SSH 隧道")', self.source)

    def test_tunnel_count_is_enforced(self):
        # 新增与切换两条路径都要拦在第 4 条之前。
        self.assertIn('message.warning(t("隧道最多 3 条"))', self.source)

    def test_request_body_carries_tunnels_with_position(self):
        self.assertRegex(self.source, r"tunnels: tunnelEntries")
        self.assertRegex(self.source, r"tunnelEntries\.push\(\{\s*index,")

    def test_qr_hint_explains_private_key_stays_off_qr(self):
        self.assertIn(
            '"私钥不会写进二维码，扫码后由手机选择本机私钥。"',
            self.source,
        )


if __name__ == "__main__":
    unittest.main()

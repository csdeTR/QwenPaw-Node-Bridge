# -*- coding: utf-8 -*-
"""插件运行时文案。

提供简体中文与英文两套。译文按功能分节登记，键一律是**中文原文**，调用点只写字面量，
不必关心当前语言；新增语言时先加进 ``SUPPORTED``，再补一节 ``EN_*`` 同形的词典。

日志（``logger.*``）保持中文不译：它写给排查问题的人看，不面向界面。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SUPPORTED = ("zh", "en")

#: 配对：签发校验、令牌改名与删除。
EN_PAIRING = {
    "有效期必须是整数天": "Expiry must be an integer number of days",
    "有效期只能是 {allowed} 天或 0（长期）": (
        "Expiry must be {allowed} days, or 0 for a long-lived token"
    ),
    "addresses 必须是数组": "addresses must be an array",
    "地址必须以 http:// 或 https:// 开头": (
        "Addresses must start with http:// or https://"
    ),
    "至少需要一个服务器地址": "At least one server address is required",
    "地址最多 {limit} 条": "At most {limit} addresses",
    "服务器名称最多 {limit} 个字符": (
        "The server name must be at most {limit} characters"
    ),
    "别名必须是数组": "aliases must be an array",
    "别名条数不能多于地址条数": "There cannot be more aliases than addresses",
    "单条别名最多 {limit} 个字符": "Each alias must be at most {limit} characters",
    "反向代理账号与密码必须同时填写": (
        "The reverse proxy account and password must be provided together"
    ),
    "反向代理账号最多 {limit} 个字符": (
        "The reverse proxy account must be at most {limit} characters"
    ),
    "反向代理密码最多 {limit} 个字符": (
        "The reverse proxy password must be at most {limit} characters"
    ),
    "配对码过长（{length} 字符，上限 {limit}）：请减少地址或隧道条数，或缩短名称、别名、隧道标签与隧道密码": (
        "Pairing code too long ({length} chars, limit {limit}): "
        "remove some addresses or tunnels, or shorten names, aliases, tunnel labels and tunnel passwords"
    ),
    "tunnels 必须是数组": "tunnels must be an array",
    "隧道最多 {limit} 条": "At most {limit} tunnels",
    "每条隧道必须是对象": "Each tunnel must be an object",
    "隧道主机地址不能为空": "The tunnel host address cannot be empty",
    "隧道主机地址最多 {limit} 个字符": (
        "The tunnel host address must be at most {limit} characters"
    ),
    "隧道主机地址不能包含竖线": (
        "The tunnel host address cannot contain a vertical bar"
    ),
    "隧道端口必须是整数": "The tunnel port must be an integer",
    "隧道端口必须在 1–65535 之间": "The tunnel port must be between 1 and 65535",
    "隧道用户名不能为空": "The tunnel username cannot be empty",
    "隧道用户名最多 {limit} 个字符": (
        "The tunnel username must be at most {limit} characters"
    ),
    "隧道认证方式只能是密钥或密码": (
        "The tunnel authentication method must be key or password"
    ),
    "隧道标签最多 {limit} 个字符": (
        "The tunnel label must be at most {limit} characters"
    ),
    "密码认证需要填写隧道密码": (
        "Password-authenticated tunnels require a login password"
    ),
    "隧道密码最多 {limit} 个字符": (
        "The tunnel password must be at most {limit} characters"
    ),
    "隧道位置必须是整数": "The tunnel position must be an integer",
    "隧道位置超出地址列表范围": "The tunnel position is outside the address list",
    "隧道位置不能重复": "The tunnel positions must be unique",
    "地址与隧道合计最多 {limit} 条": (
        "At most {limit} addresses and tunnels combined"
    ),
    "标签不能为空": "The label cannot be empty",
    "未找到该令牌": "Token not found",
    "已吊销的令牌不能改名": "A revoked token cannot be renamed",
    "请先吊销再删除": "Revoke the token before deleting it",
    "服务端生成的令牌缺少 jti，无法登记": (
        "The server-generated token has no jti, so it cannot be registered"
    ),
}

#: SSH 中继：设置校验与凭据下发。
EN_SSH = {
    "主机地址不能为空": "The host address cannot be empty",
    "端口必须是整数": "The port must be an integer",
    "端口必须在 1–65535 之间": "The port must be between 1 and 65535",
    "用户名不能为空": "The username cannot be empty",
    "认证方式只能是密钥或密码": (
        "The authentication method must be key or password"
    ),
    "私钥来源只能是服务端路径或粘贴私钥": (
        "The key source must be a server path or a pasted key"
    ),
    "密钥认证需要填写服务端私钥路径": (
        "Key authentication requires a private key path on the server"
    ),
    "私钥路径不存在或不是文件": (
        "The private key path does not exist or is not a file"
    ),
    "只有「密钥 + 粘贴私钥」方式才需要私钥内容": (
        "Private key content is only accepted for key authentication with a pasted key"
    ),
    "密码认证需要填写登录密码": "Password authentication requires a login password",
    "粘贴私钥方式需要填写私钥内容": "Pasting a key requires the private key content",
    "SSH 目标尚未配置": "The SSH target is not configured",
    "SSH 登录密码尚未配置": "The SSH login password is not configured",
    "SSH 私钥文件不可用": "The SSH private key file is unavailable",
    "SSH 私钥文件过大": "The SSH private key file is too large",
    "SSH 私钥文件不可读": "The SSH private key file is unreadable",
    "SSH 私钥尚未配置": "The SSH private key is not configured",
    "SSH 需要登录认证": "SSH requires sign-in",
    "来源地址不在私有网段；请开启 Web 登录认证，或在 Bridge 设置页添加受信任的连接": (
        "The source address is not on a private network; enable Web sign-in, "
        "or add a trusted connection on the Bridge settings page"
    ),
}

#: 受信任的连接。
EN_TRUSTED = {
    "items 必须是数组": "items must be an array",
    "每一项必须是对象": "Each item must be an object",
    "地址不能为空": "The address cannot be empty",
    "地址重复: {host}": "Duplicate address: {host}",
}

#: 更新检查设置。
EN_UPDATE = {
    "{name} 必须是布尔值": "{name} must be a boolean",
    "检查时间不能为空": "The check time cannot be empty",
    "检查时间必须是 HH:MM 格式，例如 09:00": (
        "The check time must be HH:MM, for example 09:00"
    ),
}

#: 智能体本地数据存储。
EN_AGENT_DATA = {
    "智能体数据包不能为空": "The agent data bundle cannot be empty",
    "智能体数据包过大": "The agent data bundle is too large",
    "未找到该智能体的本地数据": "No local data found for this agent",
}

#: 插件数据 OpenAPI。
EN_PLUGIN_DATA = {
    "插件标识不合法": "Invalid plugin id",
    "数据作用域只能是 agent 或 global": (
        "The data scope must be agent or global"
    ),
    "缺少 X-Agent-Id 请求头": "The X-Agent-Id header is required",
    "未找到该插件数据": "Plugin data not found",
    "插件数据的 ETag 不匹配": "The plugin data ETag does not match",
    "插件数据过大": "The plugin data is too large",
    "插件数据配额已满": "The plugin data quota is exhausted",
}

#: 插件配置读取。
EN_PLUGIN_CONFIG = {
    "服务端未安装该插件": "The server does not have this plugin installed",
}

#: 通用 TCP 中继。
EN_RELAY = {
    "服务名只能是小写字母、数字、点、下划线与短横线，长度 1 到 32":
        "Service names allow lowercase letters, digits, dots, underscores and hyphens, length 1-32",
    "中继目标地址不合法": "Invalid relay target host",
    "中继目标端口不合法": "Invalid relay target port",
    "services 必须是数组": "services must be an array",
    "中继服务最多 16 条": "At most 16 relay services",
    "中继服务名重复": "Duplicate relay service name",
    "未配置该中继服务": "Relay service is not configured",
}

#: 语言设置。
EN_LANGUAGE = {
    "不支持的语言": "Unsupported language",
}

#: 语言 -> {中文原文: 译文}。中文留空表示直接使用原文。
TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh": {},
    "en": {
        **EN_PAIRING,
        **EN_SSH,
        **EN_TRUSTED,
        **EN_UPDATE,
        **EN_AGENT_DATA,
        **EN_PLUGIN_DATA,
        **EN_PLUGIN_CONFIG,
        **EN_RELAY,
        **EN_LANGUAGE,
    },
}


def _primary_language(value: str | None) -> str | None:
    if not value:
        return None
    first = value.split(",", 1)[0].split(";", 1)[0].strip().lower()
    if not first:
        return None
    return first.split("-", 1)[0]


def _bridge_language() -> str | None:
    """Bridge 插件自己的语言设置；读不到时返回 None。"""
    try:
        override = os.environ.get("QWENPAW_NODE_BRIDGE_DATA_DIR")
        if override:
            root = Path(override).expanduser()
        else:
            from qwenpaw.constant import WORKING_DIR

            root = Path(WORKING_DIR) / "plugin_data" / "qwenpaw-node-bridge"
        data = json.loads(
            (root / "bridge_settings.json").read_text(encoding="utf-8"),
        )
        language = data.get("language") if isinstance(data, dict) else None
        primary = _primary_language(str(language) if language else None)
        return primary if primary in SUPPORTED else None
    except Exception:  # pylint: disable=broad-except
        return None


def _console_language() -> str | None:
    """Console 的语言设置；读不到时返回 None。"""
    try:
        from qwenpaw.constant import WORKING_DIR

        data = json.loads(
            (Path(WORKING_DIR) / "settings.json").read_text(encoding="utf-8"),
        )
        language = data.get("language") if isinstance(data, dict) else None
        return str(language) if language else None
    except Exception:  # pylint: disable=broad-except
        return None


def resolve_lang(request=None) -> str:
    """按 Bridge 语言 → ?lang → Accept-Language → Console 语言 → 中文 的顺序判定。"""
    bridge = _bridge_language()
    if bridge:
        return bridge
    candidate = None
    if request is not None:
        query = getattr(request, "query_params", None)
        if query is not None:
            candidate = query.get("lang")
        if not candidate:
            candidate = request.headers.get("accept-language")
    primary = _primary_language(str(candidate) if candidate else None)
    if primary in SUPPORTED:
        return primary
    console = _primary_language(_console_language())
    if console in SUPPORTED:
        return console
    return "zh"


def t(text: str, lang: str = "zh", **kwargs: Any) -> str:
    """取译文并按需格式化；缺失时回退中文原文。"""
    template = TRANSLATIONS.get(lang, {}).get(text, text)
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        return template

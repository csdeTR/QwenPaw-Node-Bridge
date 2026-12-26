# -*- coding: utf-8 -*-
"""QwenPaw Node Bridge：供 Android 客户端使用的桥接端点。

提供 ``/update/status``、``/update/settings`` 与 ``/update/check``：按每天
固定的 HH:MM 查 GitHub latest release，结果供 Console「关于」块与客户端提示使用。
能力名（`update`）同样只追加到 `capabilities`，`protocol_version` 仍为 1。

v0.4.3 起另外提供 ``/pairing/tokens`` 系列端点：签发、登记与吊销移动端访问令牌，
供客户端「设备配对」使用。能力名（`pairing`）追加到 `capabilities` 数组，
客户端按名字开关功能，不比对版本号。

v1.0.0 起配对码在 ``v=1`` 上追加可选的 ``name``、``alias``、``buser``/``bpass``，
并对总长设 1800 字符上限；旧客户端忽略未知键，旧码仍可解析。同一版本提供中英文案，
日志保持中文。

同一版本追加能力 ``pairing_v2``（只进 ``capabilities``，``protocol_version`` 仍为 1）：
表达配对端支持服务器名称、别名、反代凭据与「仅令牌」模式。仅令牌模式签发时传
``token_only: true``，配对码退化为 ``v=1&token=…``，地址、名称、别名与反代凭据一律忽略。

v1.0.1 再追加能力 ``pairing_v3``（同样只进 ``capabilities``，``protocol_version`` 与码内
``v`` 都仍为 1）：地址列表可混排直连条目与 SSH 隧道条目。直连条目照旧输出
``addr``，另外用 ``ai`` 记下它在整体列表中的位置；隧道条目只输出 ``tun``，
**不输出 ``addr``**，因此旧客户端只看得到直连地址，属于优雅降级。隧道里的私钥
不进二维码，由手机端自行选择本机私钥；密码认证的登录密码另用 ``tpass`` 键随码
下发（与 ``tun`` 同序，一条隧道一个键），旧客户端忽略未知键即可继续解析。

三条硬约束（都来自 qwenpaw 的插件加载器）：

1. 模块必须导出名为 ``plugin`` 的对象，并实现 ``register(api)``；加载器用
   ``getattr(module, "plugin")`` 取它。
2. 路由前缀不能是 ``/``，也不能与其他插件重复（registry 会抛 ``ValueError``）。
3. 只使用核心 ``plugins.py`` 没有的子路径：``/status`` 与 ``/files`` 下的任意
   子路径已被核心 router 先注册，请求到不了这里。``/info``、``/search``、
   ``/events`` 是安全的。

检索为什么不用纯 FTS5：``history.db`` 的索引是
``fts5(content, content='conversation_history', tokenize='porter unicode61')``，
``unicode61`` 把连续的 CJK 字符当成**一个 token**。实测 ``match '缓存'`` 命中 0 条，
而 ``match '"工作目录中存在"'`` 命中 1 条。因此中文查询一律走 ``LIKE``，
英文查询仍走 FTS5（porter 词干化在那里是有用的）。
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import logging.handlers
import os
import re
import secrets
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import httpx

from fastapi import (
    APIRouter,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

try:  # 插件加载器两种导入方式都要兼容
    from .i18n import SUPPORTED as _SUPPORTED_LANGUAGES, resolve_lang as _resolve_lang, t as _t
except ImportError:  # pragma: no cover - 顶层模块加载
    try:
        from i18n import SUPPORTED as _SUPPORTED_LANGUAGES, resolve_lang as _resolve_lang, t as _t
    except ImportError:
        _SUPPORTED_LANGUAGES = ("zh",)

        def _resolve_lang(request=None):  # type: ignore[no-redef]
            return "zh"

        def _t(text, lang="zh", **kwargs):  # type: ignore[no-redef]
            return text.format(**kwargs) if kwargs else text

import logging

logger = logging.getLogger(__name__)

#: 与客户端约定的契约版本。新增**能力**只追加 CAPABILITIES，不递增此值；
#: 只有既有端点形状发生不兼容变化时才递增，否则旧客户端会直接判为未检测到。
PROTOCOL_VERSION = 1

#: 本插件声明的能力。客户端按名字开关功能，不看版本号。
CAPABILITIES = (
    "info",
    "search",
    "sse",
    "portability",
    "ssh",
    "pairing",
    "update",
    # 配对码扩展：服务器名称、别名、反代凭据与「仅令牌」模式。追加能力不递增
    # PROTOCOL_VERSION；客户端看到这个名字才启用配对页的新选项。
    "pairing_v2",
    # 地址列表混排直连与 SSH 隧道。同样只追加能力，码内 `v` 保持 1。
    "pairing_v3",
    # 按智能体保存与下发本地数据包（头像、背景与外观设置）。
    "agent_data",
    # 按插件保存与下发插件数据，带 ETag 条件更新与配额。
    "plugin_data",
    # 读取服务端 config.json 里某个插件的当前配置，供客户端「插件配置编辑」预填。
    "plugin_config",
    # 通用 TCP 中继（VNC 等）与 OpenAPI 文档。
    "relay",
)

#: 配对码的类型前缀。客户端与服务端各实现一份编解码，靠协议文档里的同一条样例串对齐。
PAIR_URI_SCHEME = "qwenpaw-node"
PAIR_URI_HOST = "pair"
PAIR_URI_VERSION = 1

#: 允许签发的有效期，单位天；0 表示长期：本插件自签固定 2143-09-21 UTC 到期，失败回落核心 100 年令牌。
PAIRING_ALLOWED_DAYS = (7, 30, 90, 0)

#: 单次请求最多接受多少个地址。客户端表单通常只有一两条。
PAIRING_MAX_ADDRESSES = 8

#: 单次请求最多接受几条 SSH 隧道。直连与隧道合计仍不得超过 PAIRING_MAX_ADDRESSES。
PAIRING_MAX_TUNNELS = 3

#: 隧道主机地址与用户名的最大字符数。主机名比用户名长得多，但都不该塞进二维码里。
PAIRING_TUNNEL_HOST_MAX = 128
PAIRING_TUNNEL_USER_MAX = 64

#: 服务器名称与单条别名的最大字符数。
PAIRING_NAME_MAX = 64
PAIRING_ALIAS_MAX = 64

#: 反向代理 Basic 验证的账号与密码各自的最大字符数。
PAIRING_CREDENTIAL_MAX = 128

#: 配对码总长上限。QR 码 error=M 的容量约 2331 字符，留出余量：
#: 扫码结果可能被客户端包装上引号或换行，太长的串还会让部分相机识别变慢。
PAIRING_PAYLOAD_MAX = 1800

#: 事件流的轮询间隔，与客户端原先 `push-messages` 的轮询周期一致。
EVENT_POLL_SECONDS = 2.5

#: 路由前缀。最终路径是 ``/api/plugins/qwenpaw-node-bridge``。
ROUTE_PREFIX = "/plugins/qwenpaw-node-bridge"

#: 命中片段里高亮词用的包裹字符，与客户端约定一致。
SNIPPET_OPEN = "["
SNIPPET_CLOSE = "]"

#: 片段左右各留多少字符。
SNIPPET_PAD_LEFT = 28
SNIPPET_PAD_RIGHT = 56

_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

#: 检索范围：只查用户与助手可见的正文。
#:
#: ``history.db`` 的 ``kind`` 不是 API 的 ``type``。实测（2.2.2.post1 与 2.3.0b2 一致）
#: 只有三种值：``context_msg``（role=user）、``model_turn``（role=assistant 正文）、
#: ``tool_result``（role=assistant 工具输出）。按 API 的 ``type=message`` 写
#: ``kind='message'`` 会一条都查不到。``tool_result`` 体积大且对用户是噪音，排除。
_MESSAGE_KIND = "kind in ('context_msg', 'model_turn')"


def _server_version() -> str:
    """服务端版本。

    读的是分发包的元数据，不是 ``qwenpaw.__version__``：后者在 2.2.2.post1 里
    是一个模块，``str()`` 出来是 ``<module 'qwenpaw.__version__' from ...>``，
    客户端原样显示会得到一串没有意义的路径。拿不到时返回空串而不是抛异常：
    这个字段只用于排查「两端配错版本」。
    """
    try:
        from importlib.metadata import version

        return version("qwenpaw")
    except Exception:  # pylint: disable=broad-except
        return ""


def _agent_dirs() -> list[Path]:
    """所有智能体的工作区目录。

    用核心的 ``get_agent_dirs()``，不要自己扫目录：自定义 ``workspace_dir`` 与
    已删除的智能体扫不出来、也过滤不掉。
    """
    try:
        from qwenpaw.config.utils import get_agent_dirs

        return get_agent_dirs()
    except Exception:  # pylint: disable=broad-except
        logger.exception("读取智能体目录失败")
        return []


def _connect(db: Path) -> sqlite3.Connection:
    """只读打开 history.db。

    服务端进程同时在写这个库，只读连接能避免插件成为一个写入方；
    ``timeout`` 让偶发的写锁不至于立刻抛 ``database is locked``。
    """
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)


def _fts_query(q: str) -> str:
    """把用户输入拼成 FTS5 查询。

    逐词加引号成短语，避免 ``-``、``*``、``:`` 被当成 FTS5 语法；
    引号本身按 FTS5 规则双写转义。
    """
    words = [w for w in q.split() if w]
    return " ".join('"{}"'.format(w.replace('"', '""')) for w in words)


def _like_snippet(content: str, q: str) -> str:
    """LIKE 分支的命中片段。

    SQLite 没有针对中文可用的 ``snippet()``，这里自己截一段并用方括号包住命中词。
    """
    lowered = content.lower()
    pos = lowered.find(q.lower())
    if pos < 0:
        return content[: SNIPPET_PAD_LEFT + SNIPPET_PAD_RIGHT]
    start = max(0, pos - SNIPPET_PAD_LEFT)
    end = min(len(content), pos + len(q) + SNIPPET_PAD_RIGHT)
    head = "…" if start > 0 else ""
    tail = "…" if end < len(content) else ""
    return (
        head
        + content[start:pos]
        + SNIPPET_OPEN
        + content[pos:pos + len(q)]
        + SNIPPET_CLOSE
        + content[pos + len(q):end]
        + tail
    )


def _search_like(db: Path, q: str, agent: str | None, take: int) -> tuple[list[dict], int]:
    """中文查询：``content LIKE '%q%'``，按时间倒序。"""
    sql_where = f"{_MESSAGE_KIND} and content like ?"
    params: list = [f"%{q}%"]
    if agent:
        sql_where += " and agent_id = ?"
        params.append(agent)
    try:
        with _connect(db) as conn:
            total = conn.execute(
                f"select count(*) from conversation_history where {sql_where}", params
            ).fetchone()[0]
            rows = conn.execute(
                f"select seq, session_id, role, created_at, content, dedup_key"
                f" from conversation_history where {sql_where}"
                " order by created_at desc, seq desc limit ?",
                params + [take],
            ).fetchall()
    except sqlite3.Error:
        logger.exception("检索失败 db=%s", db)
        return [], 0
    items = [
        {
            "session_id": row[1],
            "msg_id": row[5] or str(row[0]),
            "role": row[2],
            "created_at": row[3],
            "snippet": _like_snippet(row[4] or "", q),
            "score": 0.0,
        }
        for row in rows
    ]
    return items, total


def _search_fts(db: Path, q: str, agent: str | None, take: int) -> tuple[list[dict], int]:
    """英文查询：FTS5，命中片段交给 ``snippet()``。"""
    match = _fts_query(q)
    if not match:
        return [], 0
    sql_where = f"{_MESSAGE_KIND} and f.content match ?"
    params: list = [match]
    if agent:
        sql_where += " and h.agent_id = ?"
        params.append(agent)
    try:
        with _connect(db) as conn:
            total = conn.execute(
                "select count(*) from conversation_history_fts f"
                " join conversation_history h on h.seq = f.rowid"
                f" where {sql_where}",
                params,
            ).fetchone()[0]
            rows = conn.execute(
                "select h.seq, h.session_id, h.role, h.created_at,"
                " snippet(conversation_history_fts, 0, ?, ?, '…', 12),"
                " bm25(conversation_history_fts), h.dedup_key"
                " from conversation_history_fts f"
                " join conversation_history h on h.seq = f.rowid"
                f" where {sql_where}"
                " order by h.created_at desc, h.seq desc limit ?",
                [SNIPPET_OPEN, SNIPPET_CLOSE] + params + [take],
            ).fetchall()
    except sqlite3.Error:
        logger.exception("检索失败 db=%s", db)
        return [], 0
    items = [
        {
            "session_id": row[1],
            "msg_id": row[6] or str(row[0]),
            "role": row[2],
            "created_at": row[3],
            "snippet": row[4],
            "score": float(-(row[5] or 0.0)),
        }
        for row in rows
    ]
    return items, total


async def _snapshot() -> dict:
    """取一份事件快照。

    只取进程级、插件能直接读到的两项：

    - ``inbox``：未读事件数，走 ``inbox_store.query_events``，与
      ``GET /api/console/inbox/events`` 同源。
    - ``approval``：待审批数，读 ``ApprovalService._pending``。这是私有字段，
      但 ``GET /api/console/push-messages`` 也是这么读的，属于同一取数口径。

    **不含定时任务。** ``CronManager`` 按 workspace（智能体）隔离，要由
    ``Request`` 解析出当前 agent 才能拿到；插件没有请求上下文，读它的持久化文件
    又依赖未公开的 schema。定时任务列表因此继续由客户端按原方式刷新。

    任何一项取不到就沿用上一次的值：事件流是增量提示，不是数据源，缺一项
    不该让整条流断掉。
    """
    inbox = 0
    approvals = 0
    try:
        from qwenpaw.app.inbox_store import query_events

        _, _, unread = await query_events(limit=1)
        inbox = int(unread)
    except Exception:  # pylint: disable=broad-except
        logger.exception("读取收件箱未读数失败")
    try:
        from qwenpaw.app.approvals import get_approval_service

        service = get_approval_service()
        # pylint: disable=protected-access
        async with service._lock:
            approvals = len(service._pending)
    except Exception:  # pylint: disable=broad-except
        logger.exception("读取待审批数失败")
    return {"inbox": inbox, "approval": approvals}


def _sse(event: str, data: dict) -> str:
    """拼一帧 SSE。``data`` 只放一行 JSON，用不到多行拼接。"""
    return "event: {}\ndata: {}\n\n".format(event, json.dumps(data, ensure_ascii=False))


# ---------------------------------------------------------------- portability

class _CreateImportJobRequest(BaseModel):
    """用户在来源页勾选的应用。"""

    sources: list[str] = Field(min_length=1, max_length=2)


class _StartImportJobRequest(BaseModel):
    """用户在清单页勾选的资产。"""

    selections: dict
    allow_plugin_execution: bool = False


def _api_error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=409 if isinstance(exc, RuntimeError) else 400,
        detail=str(exc),
    )


async def _portability_workspace(request: Request):
    """解析当前请求对应的 agent。

    插件路由不在 `/api/agents/{id}/...` 下，`request.state.agent_id` 取不到；
    `get_agent_for_request` 会回落到 `X-Agent-Id` 头，客户端每个请求都带它。
    """
    from qwenpaw.app.agent_context import get_agent_for_request

    return await get_agent_for_request(request)


async def _require_qwenpaw_backend(workspace) -> None:
    from qwenpaw.config.config import load_agent_config_async

    if (await load_agent_config_async(workspace.agent_id)).backend != "qwenpaw":
        raise RuntimeError(
            "PawPort requires the destination Agent to use the qwenpaw backend",
        )


#: 智能体本地数据包的单包上限，超过按 413 拒绝。
AGENT_DATA_MAX_BYTES = 64 * 1024 * 1024


def _agent_data_root() -> Path:
    root = _data_dir() / "agent_data"
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def _agent_data_dir(agent_id: str) -> Path:
    digest = hashlib.sha256(agent_id.encode("utf-8")).hexdigest()[:32]
    return _agent_data_root() / digest


async def _validate_agent_data_agent(request: Request, agent_id: str) -> None:
    from qwenpaw.app.agent_context import get_agent_for_request

    await get_agent_for_request(request, agent_id=agent_id)


def _read_agent_data_meta(agent_id: str) -> dict | None:
    directory = _agent_data_dir(agent_id)
    try:
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    bundle = directory / "bundle.zip"
    if not isinstance(meta, dict) or not bundle.is_file():
        return None
    meta["agent_id"] = agent_id
    return meta


def _agent_data_router() -> APIRouter:
    """按智能体保存与下发 Node 的本地数据包（zip 字节）。"""
    router = APIRouter(prefix="/agent-data")

    @router.get("")
    async def list_agent_data(request: Request):
        _require_ssh_access(request)
        agents = []
        root = _agent_data_root()
        for child in root.iterdir():
            if not child.is_dir():
                continue
            meta_path = child / "meta.json"
            bundle = child / "bundle.zip"
            if not bundle.is_file():
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(meta, dict) and isinstance(meta.get("agent_id"), str):
                agents.append(meta)
        agents.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
        return JSONResponse(
            {"version": 1, "agents": agents},
            headers={"Cache-Control": "no-store"},
        )

    @router.put("/{agent_id}")
    async def upload_agent_data(agent_id: str, request: Request):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        await _validate_agent_data_agent(request, agent_id)
        length = request.headers.get("content-length")
        if length:
            try:
                if int(length) > AGENT_DATA_MAX_BYTES:
                    raise HTTPException(
                        413,
                        {
                            "code": "agent_data_too_large",
                            "message": _t("智能体数据包过大", lang),
                        },
                    )
            except ValueError:
                pass
        chunks = bytearray()
        async for chunk in request.stream():
            chunks.extend(chunk)
            if len(chunks) > AGENT_DATA_MAX_BYTES:
                raise HTTPException(
                    413,
                    {
                        "code": "agent_data_too_large",
                        "message": _t("智能体数据包过大", lang),
                    },
                )
        data = bytes(chunks)
        if not data:
            raise HTTPException(
                400,
                {
                    "code": "agent_data_empty",
                    "message": _t("智能体数据包不能为空", lang),
                },
            )
        directory = _agent_data_dir(agent_id)
        directory.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(directory, 0o700)
        except OSError:
            pass
        bundle = directory / "bundle.zip"
        tmp = directory / "bundle.zip.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, bundle)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        meta = {
            "agent_id": agent_id,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "updated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }
        _atomic_write_json(directory / "meta.json", meta)
        logger.info("[agent-data] stored agent=%s bytes=%s", agent_id, len(data))
        return JSONResponse(meta, headers={"Cache-Control": "no-store"})

    @router.get(
        "/{agent_id}",
        response_class=StreamingResponse,
        responses={200: {"content": {"application/zip": {}}}},
    )
    async def download_agent_data(agent_id: str, request: Request):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        await _validate_agent_data_agent(request, agent_id)
        directory = _agent_data_dir(agent_id)
        bundle = directory / "bundle.zip"
        meta = _read_agent_data_meta(agent_id)
        if meta is None or not bundle.is_file():
            raise HTTPException(
                404,
                {
                    "code": "agent_data_not_found",
                    "message": _t("未找到该智能体的本地数据", lang),
                },
            )
        size = bundle.stat().st_size

        def iter_file():
            with bundle.open("rb") as handle:
                while True:
                    chunk = handle.read(64 * 1024)
                    if not chunk:
                        break
                    yield chunk

        return StreamingResponse(
            iter_file(),
            media_type="application/zip",
            headers={
                "Content-Length": str(size),
                "ETag": str(meta.get("sha256", "")),
                "Cache-Control": "no-store",
            },
        )

    @router.delete("/{agent_id}")
    async def delete_agent_data(agent_id: str, request: Request):
        _require_ssh_access(request)
        await _validate_agent_data_agent(request, agent_id)
        directory = _agent_data_dir(agent_id)
        existed = directory.exists()
        if existed:
            shutil.rmtree(directory, ignore_errors=True)
        logger.info("[agent-data] deleted agent=%s existed=%s", agent_id, existed)
        return JSONResponse(
            {"deleted": existed},
            headers={"Cache-Control": "no-store"},
        )

    return router


#: 插件数据单插件上限、单作用域总量上限与插件数上限。
PLUGIN_DATA_MAX_BYTES = 16 * 1024 * 1024
PLUGIN_DATA_QUOTA_BYTES = 64 * 1024 * 1024
PLUGIN_DATA_MAX_PLUGINS = 200

#: 插件 id 只允许字母、数字、点、下划线与短横线，长度 1–80。
_PLUGIN_DATA_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")

#: 插件数据的作用域。agent 按 X-Agent-Id 隔离，global 由所有智能体共享。
_PLUGIN_DATA_SCOPES = ("agent", "global")


def _plugin_data_root() -> Path:
    root = _data_dir() / "plugin_data"
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def _plugin_data_scope_dir(scope: str, agent_id: str | None) -> Path:
    root = _plugin_data_root()
    if scope == "global":
        return root / "_global"
    digest = hashlib.sha256(str(agent_id or "").encode("utf-8")).hexdigest()[:32]
    return root / digest


def _plugin_data_meta_path(directory: Path, plugin_id: str) -> Path:
    return directory / f"{plugin_id}.meta.json"


def _plugin_data_error(
    status_code: int,
    code: str,
    message: str,
    lang: str,
) -> HTTPException:
    return HTTPException(
        status_code,
        {"code": code, "message": _t(message, lang)},
    )


def _plugin_data_checked_id(plugin_id: str, lang: str) -> str:
    # 正则本身允许点号，但 "." 与 ".." 会让目标路径跳出插件目录，必须单独拒绝。
    if (
        not _PLUGIN_DATA_ID_RE.fullmatch(plugin_id or "")
        or plugin_id in (".", "..")
    ):
        raise _plugin_data_error(400, "invalid_plugin_id", "插件标识不合法", lang)
    return plugin_id


def _plugin_data_checked_scope(raw: str | None, lang: str) -> str:
    scope = (raw or "agent").strip().lower()
    if scope not in _PLUGIN_DATA_SCOPES:
        raise _plugin_data_error(
            400,
            "invalid_scope",
            "数据作用域只能是 agent 或 global",
            lang,
        )
    return scope


def _plugin_data_agent_id(
    request: Request,
    lang: str,
    *,
    required: bool,
) -> str | None:
    agent_id = (request.headers.get("x-agent-id") or "").strip()
    if not agent_id and required:
        raise _plugin_data_error(
            400,
            "agent_id_required",
            "缺少 X-Agent-Id 请求头",
            lang,
        )
    return agent_id or None


async def _validate_plugin_data_agent(request: Request, agent_id: str) -> None:
    from qwenpaw.app.agent_context import get_agent_for_request

    await get_agent_for_request(request, agent_id=agent_id)


def _plugin_data_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_plugin_data_meta(
    directory: Path,
    plugin_id: str,
    scope: str,
) -> dict | None:
    """读取数据文件与 ``.meta.json``，坏元数据按文件本身补齐。"""
    path = directory / plugin_id
    if not path.is_file():
        return None
    try:
        stored = json.loads(
            _plugin_data_meta_path(directory, plugin_id).read_text(encoding="utf-8"),
        )
    except (OSError, json.JSONDecodeError):
        stored = {}
    if not isinstance(stored, dict):
        stored = {}
    state = path.stat()
    etag = stored.get("etag")
    if not isinstance(etag, str) or not etag:
        etag = _plugin_data_sha256(path)
    updated_at = stored.get("updated_at")
    if not isinstance(updated_at, str) or not updated_at:
        updated_at = (
            datetime.utcfromtimestamp(state.st_mtime).isoformat(timespec="seconds")
            + "Z"
        )
    return {
        "plugin_id": plugin_id,
        "scope": scope,
        "size": state.st_size,
        "etag": etag,
        "updated_at": updated_at,
    }


def _plugin_data_entries(directory: Path) -> dict[str, int]:
    """数据目录里的插件文件与大小，跳过元数据与临时文件。"""
    entries: dict[str, int] = {}
    if not directory.is_dir():
        return entries
    for child in directory.iterdir():
        if not child.is_file():
            continue
        if child.name.endswith(".meta.json") or child.name.endswith(".tmp"):
            continue
        entries[child.name] = child.stat().st_size
    return entries


def _plugin_data_list_dir(directory: Path, scope: str) -> list[dict]:
    items = []
    for plugin_id in _plugin_data_entries(directory):
        meta = _read_plugin_data_meta(directory, plugin_id, scope)
        if meta is not None:
            items.append(meta)
    return items


def _plugin_data_etag_values(header: str | None) -> list[str]:
    """拆 ``If-Match`` / ``If-None-Match``，兼容 W/ 前缀与引号。"""
    values = []
    for part in (header or "").split(","):
        value = part.strip()
        if value.startswith("W/"):
            value = value[2:].strip()
        if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        if value:
            values.append(value)
    return values


def _write_plugin_data_file(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _write_plugin_data_meta(path: Path, meta: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(meta, ensure_ascii=False, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _plugin_data_router() -> APIRouter:
    """按插件保存与下发插件数据，支持 ETag 条件更新与作用域配额。"""
    router = APIRouter(prefix="/plugin-data")

    @router.get("")
    async def list_plugin_data(request: Request):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        items = _plugin_data_list_dir(_plugin_data_scope_dir("global", None), "global")
        agent_id = _plugin_data_agent_id(request, lang, required=False)
        if agent_id:
            items.extend(
                _plugin_data_list_dir(
                    _plugin_data_scope_dir("agent", agent_id),
                    "agent",
                ),
            )
        items.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
        return JSONResponse(
            {"version": 1, "items": items},
            headers={"Cache-Control": "no-store"},
        )

    @router.get(
        "/{plugin_id}",
        response_class=StreamingResponse,
        responses={200: {"content": {"application/octet-stream": {}}}},
    )
    async def get_plugin_data(
        plugin_id: str,
        request: Request,
        scope: str = Query("agent"),
    ):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        scope = _plugin_data_checked_scope(scope, lang)
        plugin_id = _plugin_data_checked_id(plugin_id, lang)
        agent_id = None
        if scope == "agent":
            agent_id = _plugin_data_agent_id(request, lang, required=True)
            await _validate_plugin_data_agent(request, agent_id)
        directory = _plugin_data_scope_dir(scope, agent_id)
        meta = _read_plugin_data_meta(directory, plugin_id, scope)
        if meta is None:
            raise _plugin_data_error(
                404,
                "plugin_data_not_found",
                "未找到该插件数据",
                lang,
            )
        data_path = directory / plugin_id

        def iter_data():
            with data_path.open("rb") as handle:
                while True:
                    chunk = handle.read(64 * 1024)
                    if not chunk:
                        break
                    yield chunk

        return StreamingResponse(
            iter_data(),
            media_type="application/octet-stream",
            headers={
                "Content-Length": str(meta["size"]),
                "ETag": str(meta["etag"]),
                "Cache-Control": "no-store",
            },
        )

    @router.put("/{plugin_id}")
    async def put_plugin_data(
        plugin_id: str,
        request: Request,
        scope: str = Query("agent"),
    ):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        scope = _plugin_data_checked_scope(scope, lang)
        plugin_id = _plugin_data_checked_id(plugin_id, lang)
        agent_id = None
        if scope == "agent":
            agent_id = _plugin_data_agent_id(request, lang, required=True)
            await _validate_plugin_data_agent(request, agent_id)
        length = request.headers.get("content-length")
        if length:
            try:
                if int(length) > PLUGIN_DATA_MAX_BYTES:
                    raise _plugin_data_error(
                        413,
                        "plugin_data_too_large",
                        "插件数据过大",
                        lang,
                    )
            except ValueError:
                pass
        chunks = bytearray()
        async for chunk in request.stream():
            chunks.extend(chunk)
            if len(chunks) > PLUGIN_DATA_MAX_BYTES:
                raise _plugin_data_error(
                    413,
                    "plugin_data_too_large",
                    "插件数据过大",
                    lang,
                )
        data = bytes(chunks)
        directory = _plugin_data_scope_dir(scope, agent_id)
        data_path = directory / plugin_id
        meta_path = _plugin_data_meta_path(directory, plugin_id)
        exists = data_path.is_file()
        if exists:
            current_etag = _plugin_data_sha256(data_path)
            if_match = _plugin_data_etag_values(request.headers.get("if-match"))
            if not if_match or (
                current_etag not in if_match and "*" not in if_match
            ):
                raise _plugin_data_error(
                    412,
                    "plugin_data_etag_mismatch",
                    "插件数据的 ETag 不匹配",
                    lang,
                )
        entries = _plugin_data_entries(directory)
        projected_count = len(entries) + (0 if exists else 1)
        if projected_count > PLUGIN_DATA_MAX_PLUGINS:
            raise _plugin_data_error(
                413,
                "quota_exceeded",
                "插件数据配额已满",
                lang,
            )
        used = sum(entries.values()) - (entries.get(plugin_id, 0) if exists else 0)
        if used + len(data) > PLUGIN_DATA_QUOTA_BYTES:
            raise _plugin_data_error(
                413,
                "quota_exceeded",
                "插件数据配额已满",
                lang,
            )
        directory.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(directory, 0o700)
        except OSError:
            pass
        _write_plugin_data_file(data_path, data)
        meta = {
            "plugin_id": plugin_id,
            "scope": scope,
            "agent_id": agent_id,
            "size": len(data),
            "etag": hashlib.sha256(data).hexdigest(),
            "updated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }
        _write_plugin_data_meta(meta_path, meta)
        logger.info(
            "[plugin-data] stored plugin=%s scope=%s bytes=%s",
            plugin_id,
            scope,
            len(data),
        )
        return JSONResponse(meta, headers={"Cache-Control": "no-store"})

    @router.delete("/{plugin_id}")
    async def delete_plugin_data(
        plugin_id: str,
        request: Request,
        scope: str = Query("agent"),
    ):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        scope = _plugin_data_checked_scope(scope, lang)
        plugin_id = _plugin_data_checked_id(plugin_id, lang)
        agent_id = None
        if scope == "agent":
            agent_id = _plugin_data_agent_id(request, lang, required=True)
            await _validate_plugin_data_agent(request, agent_id)
        directory = _plugin_data_scope_dir(scope, agent_id)
        data_path = directory / plugin_id
        deleted = data_path.is_file()
        try:
            data_path.unlink()
        except OSError:
            pass
        try:
            _plugin_data_meta_path(directory, plugin_id).unlink()
        except OSError:
            pass
        logger.info(
            "[plugin-data] deleted plugin=%s scope=%s existed=%s",
            plugin_id,
            scope,
            deleted,
        )
        return JSONResponse(
            {"deleted": deleted},
            headers={"Cache-Control": "no-store"},
        )

    return router


#: 数据存储里已知的数据类型。顺序即前端下拉的顺序；新增类型只追加。
DATA_STORAGE_KINDS = ("agent", "plugin")


def _data_storage_agent_labels() -> dict[str, str]:
    """插件数据目录 digest -> 智能体 id 的映射。

    早期插件数据没有在 meta 里记 ``agent_id``，只能按目录名反查。智能体列表
    读不到时返回空表：旧数据无法归属，按「跳过」处理，不影响其他条目。
    """
    try:
        from qwenpaw.config.utils import load_config

        profiles = getattr(getattr(load_config(), "agents", None), "profiles", None) or {}
    except Exception:  # pylint: disable=broad-except
        return {}
    labels = {}
    for key, profile in profiles.items():
        agent_id = str(getattr(profile, "id", "") or key).strip()
        if agent_id:
            labels[hashlib.sha256(agent_id.encode("utf-8")).hexdigest()[:32]] = agent_id
    return labels


def _data_storage_plugin_items() -> list[dict]:
    """插件数据目录下的全部条目，按类型统一成数据存储的 item 形状。"""
    root = _plugin_data_root()
    items = []
    if not root.is_dir():
        return items
    labels = None
    for directory in root.iterdir():
        if not directory.is_dir():
            continue
        if directory.name == "_global":
            scope = "global"
            agent_id = None
        else:
            scope = "agent"
            if labels is None:
                labels = _data_storage_agent_labels()
            agent_id = labels.get(directory.name)
            if not agent_id:
                # 归属不明的旧目录不展示，避免删除时误伤其他智能体的数据。
                continue
        for meta in _plugin_data_list_dir(directory, scope):
            plugin_id = str(meta.get("plugin_id", ""))
            if not plugin_id:
                continue
            items.append(
                {
                    "kind": "plugin",
                    "id": f"{scope}:{agent_id or ''}:{plugin_id}",
                    "plugin_id": plugin_id,
                    "scope": scope,
                    "agent_id": agent_id,
                    "label": plugin_id,
                    "size": int(meta.get("size", 0)),
                    "updated_at": str(meta.get("updated_at", "")),
                },
            )
    return items


def _data_router() -> APIRouter:
    """统一的「数据存储」列表：智能体数据与插件数据。"""
    router = APIRouter(prefix="/data")

    @router.get("")
    async def list_data(request: Request):
        _require_ssh_access(request)
        agent_items = []
        root = _agent_data_root()
        for child in root.iterdir():
            if not child.is_dir():
                continue
            try:
                meta = json.loads(
                    (child / "meta.json").read_text(encoding="utf-8"),
                )
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(meta, dict):
                continue
            agent_id = str(meta.get("agent_id", "")).strip()
            if not agent_id or not (child / "bundle.zip").is_file():
                continue
            agent_items.append(
                {
                    "kind": "agent",
                    "id": agent_id,
                    "label": agent_id,
                    "size": int(meta.get("size", 0)),
                    "updated_at": str(meta.get("updated_at", "")),
                },
            )
        items = agent_items + _data_storage_plugin_items()
        items.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
        return JSONResponse(
            {"version": 1, "kinds": list(DATA_STORAGE_KINDS), "items": items},
            headers={"Cache-Control": "no-store"},
        )

    return router


#: 插件 id 的字符集。与插件加载器接受的名字一致，同时挡掉路径分隔符与 ``..``。
_PLUGIN_CONFIG_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")

#: ``config.plugins.<id>`` 里由框架维护的键，不属于插件自己的配置。
_PLUGIN_FRAMEWORK_KEYS = frozenset({"enabled"})


def _plugin_public_config(raw: object) -> dict:
    """去掉框架键后的插件配置。与核心 ``runtime_config()`` 同义。"""
    if not isinstance(raw, dict):
        return {}
    return {key: value for key, value in raw.items() if key not in _PLUGIN_FRAMEWORK_KEYS}


def _plugin_config_router() -> APIRouter:
    """读取服务端 ``config.json`` 中单个插件的配置。

    核心的 ``GET /api/plugins/{id}`` 只返回 id/loaded/enabled，客户端无法预填
    配置编辑框。Bridge 与核心同进程、同用户，直接读 ``load_config()`` 即可拿到
    ``plugins.<id>`` 整段配置，且不必经过核心的插件列表接口。

    ``config.plugins`` 只记录保存过配置的插件，从未保存过的插件没有这一行。
    这类插件仍然是已安装的，因此按插件目录判断安装状态并返回空配置；只有
    目录与配置行都不存在时才返回 404。
    """
    router = APIRouter(prefix="/plugin-config")

    @router.get("/{plugin_id}")
    async def read_plugin_config(plugin_id: str, request: Request):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        if not _PLUGIN_CONFIG_ID_RE.fullmatch(plugin_id or ""):
            raise HTTPException(
                400,
                {
                    "code": "invalid_plugin_id",
                    "message": _t("插件标识不合法", lang),
                },
            )
        from qwenpaw.config.utils import get_plugins_dir, load_config

        plugins = getattr(load_config(), "plugins", None) or {}
        row = plugins.get(plugin_id) if isinstance(plugins, dict) else None
        installed = (get_plugins_dir() / plugin_id / "plugin.json").is_file()
        if row is None and not installed:
            raise HTTPException(
                404,
                {
                    "code": "plugin_config_not_found",
                    "message": _t("服务端未安装该插件", lang),
                },
            )
        config = _plugin_public_config(row)
        # 配置里可能有插件写入的非 JSON 原生类型，统一走 FastAPI 的编码器。
        payload = {
            "version": 1,
            "plugin_id": plugin_id,
            "config": jsonable_encoder(config),
            "configured": bool(config),
        }
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})

    return router


def _portability_router() -> APIRouter:
    """portability 导入转发。

    核心同名端点位于 `/api/agents/{id}/portability/imports/*`，由 `_local_only`
    限制为回环地址；手机经局域网访问会得到 403。插件在服务端进程内运行，
    直接调用任务管理器即可，不再复用核心 router —— 否则 `_local_only` 仍会拦截。

    只暴露 sources / jobs 两类路径，不做任意路径转发。
    """
    router = APIRouter(prefix="/portability")

    @router.get("/sources")
    async def import_sources(request: Request):
        from qwenpaw.portability.providers import (
            provider_names,
            resolve_source_location,
        )

        await _portability_workspace(request)
        result = []
        for source in provider_names():
            location = resolve_source_location(source)
            result.append(
                {
                    "source": source,
                    "name": source.title(),
                    "detected": bool(
                        location.data_home_exists
                        or location.user_data_home_exists
                        or location.runtime_path
                    ),
                },
            )
        return result

    @router.post("/jobs", status_code=202)
    async def create_import_job(
        body: _CreateImportJobRequest,
        request: Request,
    ):
        from qwenpaw.app.routers.portability_imports import (
            PORTABILITY_IMPORT_JOBS,
        )

        workspace = await _portability_workspace(request)
        try:
            await _require_qwenpaw_backend(workspace)
            return await PORTABILITY_IMPORT_JOBS.create(workspace, body.sources)
        except (ValueError, RuntimeError) as exc:
            raise _api_error(exc) from exc

    @router.get("/jobs/current")
    async def current_import_job(request: Request):
        from qwenpaw.app.routers.portability_imports import (
            PORTABILITY_IMPORT_JOBS,
        )

        workspace = await _portability_workspace(request)
        return await PORTABILITY_IMPORT_JOBS.current(workspace)

    @router.get("/jobs/{job_id}")
    async def get_import_job(job_id: str, request: Request):
        from qwenpaw.app.routers.portability_imports import (
            PORTABILITY_IMPORT_JOBS,
        )

        workspace = await _portability_workspace(request)
        try:
            return await PORTABILITY_IMPORT_JOBS.snapshot(workspace, job_id)
        except (ValueError, RuntimeError) as exc:
            raise _api_error(exc) from exc

    @router.post("/jobs/{job_id}/start", status_code=202)
    async def start_import_job(
        job_id: str,
        body: _StartImportJobRequest,
        request: Request,
    ):
        from qwenpaw.app.routers.portability_imports import (
            PORTABILITY_IMPORT_JOBS,
        )
        from qwenpaw.portability.models import ImportSelection

        workspace = await _portability_workspace(request)
        try:
            await _require_qwenpaw_backend(workspace)
            selections = {
                key: ImportSelection.model_validate(value)
                for key, value in body.selections.items()
            }
            if (
                any(selection.plugins for selection in selections.values())
                and not body.allow_plugin_execution
            ):
                raise ValueError(
                    "confirm plugin code execution before importing",
                )
            return await PORTABILITY_IMPORT_JOBS.start(
                workspace,
                job_id,
                selections,
            )
        except (ValueError, RuntimeError) as exc:
            raise _api_error(exc) from exc

    @router.post("/jobs/{job_id}/retry", status_code=202)
    async def retry_import_job(
        job_id: str,
        body: _StartImportJobRequest,
        request: Request,
    ):
        from qwenpaw.app.routers.portability_imports import (
            PORTABILITY_IMPORT_JOBS,
        )
        from qwenpaw.portability.models import ImportSelection

        workspace = await _portability_workspace(request)
        try:
            await _require_qwenpaw_backend(workspace)
            selections = {
                key: ImportSelection.model_validate(value)
                for key, value in body.selections.items()
            }
            if (
                any(selection.plugins for selection in selections.values())
                and not body.allow_plugin_execution
            ):
                raise ValueError(
                    "confirm plugin code execution before importing",
                )
            return await PORTABILITY_IMPORT_JOBS.retry(
                workspace,
                job_id,
                selections,
            )
        except (ValueError, RuntimeError) as exc:
            raise _api_error(exc) from exc

    @router.post("/jobs/{job_id}/cancel")
    async def cancel_import_job(job_id: str, request: Request):
        from qwenpaw.app.routers.portability_imports import (
            PORTABILITY_IMPORT_JOBS,
        )

        workspace = await _portability_workspace(request)
        try:
            return await PORTABILITY_IMPORT_JOBS.cancel(workspace, job_id)
        except (ValueError, RuntimeError) as exc:
            raise _api_error(exc) from exc

    return router


# ------------------------------------------------------------------- ssh

#: 同时允许的 SSH 中继连接数。SSH 只服务一个用户，4 条足够覆盖多窗口。
SSH_MAX_CONNECTIONS = 4

#: 私钥文件上限。正常的 OpenSSH 私钥只有几 KB，超过这个值说明配错了路径。
SSH_KEY_MAX_BYTES = 256 * 1024

#: 当前活动的 SSH 中继数。只在事件循环内增减，不需要额外加锁。
_ssh_active_connections = 0


def _data_dir() -> Path:
    """插件自己的数据目录。

    不放在插件源码目录：重装或升级插件时会整目录替换。``QWENPAW_NODE_BRIDGE_DATA_DIR``
    只给测试用，生产环境固定在 ``~/.qwenpaw/plugin_data/qwenpaw-node-bridge``。
    """
    override = os.environ.get("QWENPAW_NODE_BRIDGE_DATA_DIR")
    if override:
        root = Path(override).expanduser()
    else:
        from qwenpaw.constant import WORKING_DIR

        root = Path(WORKING_DIR) / "plugin_data" / "qwenpaw-node-bridge"
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


#: 插件日志文件。设置变更、SSH 连接与修复动作都写到这里，供设置页查看。
PLUGIN_LOG_MAX_BYTES = 512 * 1024
PLUGIN_LOG_BACKUPS = 2
_plugin_log_handler: logging.Handler | None = None


def _plugin_log_path() -> Path:
    return _data_dir() / "plugin.log"


def _ensure_file_logging() -> None:
    """把插件自己的日志写进数据目录，供设置页读取。

    只挂在插件 logger 上，不碰根 logger；重复加载时复用已有 handler，
    避免同一条记录写两遍。
    """
    global _plugin_log_handler  # pylint: disable=global-statement
    if _plugin_log_handler is not None:
        return
    path = _plugin_log_path()
    handler = logging.handlers.RotatingFileHandler(
        path,
        maxBytes=PLUGIN_LOG_MAX_BYTES,
        backupCount=PLUGIN_LOG_BACKUPS,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.setLevel(logging.INFO)
    logger.addHandler(handler)
    if logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    _plugin_log_handler = handler


def _tail_plugin_log(limit: int) -> tuple[list[str], bool]:
    path = _plugin_log_path()
    if not path.is_file():
        return [], False
    return _tail_log_lines(path, limit)


def _require_logs_access(request: Request) -> None:
    client_host = request.client.host if request.client else None
    if not _ssh_access_allowed(
        token=_http_token(request),
        client_host=client_host,
        headers=request.headers,
    ):
        raise HTTPException(401, "Plugin logs require authentication")


def _ssh_settings_path() -> Path:
    return _data_dir() / "ssh_settings.json"


def _ssh_key_path() -> Path:
    return _data_dir() / "ssh_key"


def _load_ssh_settings() -> dict:
    try:
        data = json.loads(_ssh_settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _atomic_write_text(path: Path, text: str, mode: int = 0o600) -> None:
    """先以目标权限写临时文件，再原子替换。

    旧写法先写后 chmod，窗口期内是 0644；凭据文件不能有这个窗口。
    """
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _save_ssh_settings(data: dict) -> None:
    _atomic_write_text(
        _ssh_settings_path(),
        json.dumps(data, ensure_ascii=False, indent=2),
    )


def _write_inline_key(key: str) -> None:
    _atomic_write_text(_ssh_key_path(), key)


def _read_inline_key() -> str | None:
    try:
        return _ssh_key_path().read_text(encoding="utf-8")
    except OSError:
        return None


def _delete_inline_key() -> None:
    try:
        _ssh_key_path().unlink()
    except OSError:
        pass


# ------------------------------------------------------------------- relay

#: 通用 TCP 中继可配置的服务数上限。一个用户可能同时配 VNC、数据库等，16 条足够。
RELAY_MAX_SERVICES = 16

#: 通用 TCP 中继的并发连接上限。每服务与 VNC 单连接类似，不需要很多。
RELAY_MAX_CONNECTIONS = 8

#: ticket 的有效期（秒）。只用于「先取 ticket、再连 WS」的两次请求之间。
RELAY_TICKET_TTL = 60.0

#: 服务名与网络主机名的约束。服务名同时出现在 URL 路径里，必须是最小字符集。
_RELAY_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
_RELAY_HOST_RE = re.compile(r"^[A-Za-z0-9.:\[\]-]+$")


class RelayServiceWrite(BaseModel):
    """新增一条中继服务。"""

    name: str = Field(description="服务名，小写字母、数字、点、下划线与短横线，1-32 字符")
    host: str = Field(description="TCP 目标主机，例如 127.0.0.1")
    port: int = Field(description="TCP 目标端口，1-65535")
    label: str = Field(default="", description="显示名称，最长 64 字符；留空时使用服务名")


class RelayServiceReplace(BaseModel):
    """整条替换一条中继服务；``name`` 省略时沿用路径中的服务名。"""

    name: str | None = Field(default=None, description="新服务名；省略时沿用路径中的服务名")
    host: str = Field(description="TCP 目标主机，例如 127.0.0.1")
    port: int = Field(description="TCP 目标端口，1-65535")
    label: str = Field(default="", description="显示名称，最长 64 字符；留空时使用服务名")


class RelayServiceItem(BaseModel):
    """一条中继服务的对外形状。"""

    name: str
    host: str
    port: int
    label: str


class RelayServiceList(BaseModel):
    """中继服务列表。"""

    version: int = 1
    services: list[RelayServiceItem]


class RelayServiceEnvelope(BaseModel):
    """单条中继服务响应。"""

    version: int = 1
    service: RelayServiceItem


#: 未过期的 ticket：ticket -> {service, client_host, expires_at}。进程内缓存即可。
_relay_tickets: dict[str, dict] = {}

#: 当前活动的中继连接数。只在事件循环内增减。
_relay_active_connections = 0


def _relay_settings_path() -> Path:
    return _data_dir() / "relay_settings.json"


def _load_relay_settings() -> dict:
    try:
        data = json.loads(_relay_settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "services": []}
    if not isinstance(data, dict):
        return {"version": 1, "services": []}
    services = data.get("services")
    if not isinstance(services, list):
        services = []
    return {"version": 1, "services": services}


def _save_relay_settings(data: dict) -> None:
    _atomic_write_text(
        _relay_settings_path(),
        json.dumps(data, ensure_ascii=False, indent=2),
    )


def _relay_checked_service(raw: dict, lang: str) -> dict:
    """校验一条服务配置，返回规范化后的字典。"""
    name = str((raw or {}).get("name", "")).strip()
    if not _RELAY_NAME_RE.fullmatch(name):
        raise HTTPException(
            400,
            {
                "code": "invalid_relay_service",
                "message": _t(
                    "服务名只能是小写字母、数字、点、下划线与短横线，长度 1 到 32",
                    lang,
                ),
            },
        )
    host = str((raw or {}).get("host", "")).strip()
    if not host or not _RELAY_HOST_RE.fullmatch(host):
        raise HTTPException(
            400,
            {
                "code": "invalid_relay_host",
                "message": _t("中继目标地址不合法", lang),
            },
        )
    try:
        port = int((raw or {}).get("port"))
    except (TypeError, ValueError):
        port = 0
    if not 0 < port < 65536:
        raise HTTPException(
            400,
            {
                "code": "invalid_relay_port",
                "message": _t("中继目标端口不合法", lang),
            },
        )
    label = str((raw or {}).get("label", "")).strip()[:64]
    return {"name": name, "host": host, "port": port, "label": label or name}


def _relay_service(name: str) -> dict | None:
    for service in _load_relay_settings().get("services", []):
        if str(service.get("name", "")) == name:
            return service
    return None


def _relay_write_services(services: list[dict]) -> None:
    """整表落盘。调用方负责校验与去重。"""
    _save_relay_settings({"version": 1, "services": services})


def _relay_service_not_found(lang: str) -> HTTPException:
    return HTTPException(
        404,
        {
            "code": "relay_service_not_found",
            "message": _t("未配置该中继服务", lang),
        },
    )


def _relay_cleanup_tickets(now: float | None = None) -> None:
    moment = time.monotonic() if now is None else now
    for ticket in [key for key, value in _relay_tickets.items() if value["expires_at"] <= moment]:
        _relay_tickets.pop(ticket, None)


async def _pipe_ws_tcp(websocket: WebSocket, reader, writer) -> None:
    """WebSocket 与 TCP 之间的双向二进制泵。

    ``/ssh`` 与 ``/relay`` 共用：两边任一方向结束就取消另一方向。调用方负责
    accept、并发上限与 finally 里的 writer 关闭。
    """

    async def socket_to_ws():
        try:
            while True:
                chunk = await reader.read(16384)
                if not chunk:
                    break
                await websocket.send_bytes(chunk)
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass

    async def ws_to_socket():
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                chunk = message.get("bytes")
                if not chunk:
                    # 只接受二进制帧；文本帧丢弃。
                    continue
                writer.write(chunk)
                await writer.drain()
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass

    tasks = {asyncio.create_task(socket_to_ws()), asyncio.create_task(ws_to_socket())}
    _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)


def _relay_router() -> APIRouter:
    """通用 TCP 中继：把 /relay/{service} 的 WebSocket 转发到配置的 TCP 目标。"""
    router = APIRouter(prefix="/relay")

    @router.get("/settings")
    async def get_relay_settings(request: Request):
        _require_ssh_access(request)
        data = _load_relay_settings()
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    @router.put("/settings")
    async def put_relay_settings(request: Request, body: dict):
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        services = (body or {}).get("services")
        if not isinstance(services, list):
            raise HTTPException(
                400,
                {
                    "code": "invalid_relay_services",
                    "message": _t("services 必须是数组", lang),
                },
            )
        if len(services) > RELAY_MAX_SERVICES:
            raise HTTPException(
                400,
                {
                    "code": "too_many_relay_services",
                    "message": _t("中继服务最多 16 条", lang),
                },
            )
        checked = []
        seen = set()
        for raw in services:
            service = _relay_checked_service(raw if isinstance(raw, dict) else {}, lang)
            if service["name"] in seen:
                raise HTTPException(
                    400,
                    {
                        "code": "duplicate_relay_service",
                        "message": _t("中继服务名重复", lang),
                    },
                )
            seen.add(service["name"])
            checked.append(service)
        data = {"version": 1, "services": checked}
        _save_relay_settings(data)
        logger.info("[relay] settings saved services=%s", len(checked))
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    # ---- 单条资源端点：给 OpenAPI 调用方做增删改查 ----

    @router.get("/services", response_model=RelayServiceList)
    async def list_relay_services(request: Request):
        """列出全部中继服务，与 ``GET /relay/settings`` 同形。"""
        _require_ssh_access(request)
        return JSONResponse(_load_relay_settings(), headers={"Cache-Control": "no-store"})

    @router.post("/services", response_model=RelayServiceEnvelope, status_code=201)
    async def create_relay_service(request: Request, body: RelayServiceWrite):
        """新增一条中继服务。服务名必须唯一，总数最多 16 条。"""
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        data = _load_relay_settings()
        services = data.get("services", [])
        if len(services) >= RELAY_MAX_SERVICES:
            raise HTTPException(
                400,
                {
                    "code": "too_many_relay_services",
                    "message": _t("中继服务最多 16 条", lang),
                },
            )
        checked = _relay_checked_service(body.model_dump(), lang)
        if any(str(item.get("name", "")) == checked["name"] for item in services):
            raise HTTPException(
                400,
                {
                    "code": "duplicate_relay_service",
                    "message": _t("中继服务名重复", lang),
                },
            )
        _relay_write_services(services + [checked])
        logger.info("[relay] service created name=%s", checked["name"])
        return JSONResponse(
            {"version": 1, "service": checked},
            status_code=201,
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/services/{service}", response_model=RelayServiceEnvelope)
    async def read_relay_service(service: str, request: Request):
        """读取一条中继服务。"""
        _require_ssh_access(request)
        target = _relay_service(service)
        if target is None:
            raise _relay_service_not_found(_resolve_lang(request))
        return JSONResponse(
            {"version": 1, "service": target},
            headers={"Cache-Control": "no-store"},
        )

    @router.put("/services/{service}", response_model=RelayServiceEnvelope)
    async def replace_relay_service(service: str, request: Request, body: RelayServiceReplace):
        """整条替换；``name`` 省略时沿用路径中的服务名，改名时检查重名。"""
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        services = _load_relay_settings().get("services", [])
        index = next(
            (position for position, item in enumerate(services) if str(item.get("name", "")) == service),
            None,
        )
        if index is None:
            raise _relay_service_not_found(lang)
        raw = body.model_dump()
        raw["name"] = service if body.name is None else body.name
        checked = _relay_checked_service(raw, lang)
        if checked["name"] != service and any(
            str(item.get("name", "")) == checked["name"] for item in services
        ):
            raise HTTPException(
                400,
                {
                    "code": "duplicate_relay_service",
                    "message": _t("中继服务名重复", lang),
                },
            )
        services[index] = checked
        _relay_write_services(services)
        logger.info("[relay] service replaced name=%s new_name=%s", service, checked["name"])
        return JSONResponse(
            {"version": 1, "service": checked},
            headers={"Cache-Control": "no-store"},
        )

    @router.delete("/services/{service}")
    async def delete_relay_service(service: str, request: Request):
        """删除一条中继服务。进行中的连接不受影响。"""
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        services = _load_relay_settings().get("services", [])
        kept = [item for item in services if str(item.get("name", "")) != service]
        if len(kept) == len(services):
            raise _relay_service_not_found(lang)
        _relay_write_services(kept)
        logger.info("[relay] service deleted name=%s", service)
        return JSONResponse(
            {"deleted": True, "name": service},
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/{service}/ticket")
    async def issue_relay_ticket(service: str, request: Request):
        """签发一次性 ticket：WS 握手用，避免把长期令牌放进 URL。"""
        _require_ssh_access(request)
        lang = _resolve_lang(request)
        target = _relay_service(service)
        if target is None:
            raise HTTPException(
                404,
                {
                    "code": "relay_service_not_found",
                    "message": _t("未配置该中继服务", lang),
                },
            )
        now = time.monotonic()
        _relay_cleanup_tickets(now)
        ticket = secrets.token_urlsafe(32)
        client_host = request.client.host if request.client else ""
        _relay_tickets[ticket] = {
            "service": service,
            "client_host": client_host,
            "expires_at": now + RELAY_TICKET_TTL,
        }
        return JSONResponse(
            {"ticket": ticket, "expires_in": int(RELAY_TICKET_TTL), "service": service},
            headers={"Cache-Control": "no-store"},
        )

    @router.websocket("/{service}")
    async def relay_socket(websocket: WebSocket, service: str):
        """二进制帧中继到 relay_settings.json 里配置的 host:port。

        ticket 优先（URL 查询参数，60 秒一次性），也接受 Bearer/?token 以便
        Web 控制台直接调试。只连配置里的目标，不接受客户端指定主机。
        """
        global _relay_active_connections  # pylint: disable=global-statement

        async def reject(code: int, reason: str) -> None:
            await websocket.accept()
            await websocket.close(code=code, reason=reason)

        client_host = websocket.client.host if websocket.client else None
        ticket = str(websocket.query_params.get("ticket") or "").strip()
        authorized = False
        if ticket:
            _relay_cleanup_tickets()
            record = _relay_tickets.pop(ticket, None)
            if (
                record
                and record["service"] == service
                and record["client_host"] == (client_host or "")
            ):
                authorized = True
            else:
                await reject(1008, "invalid ticket")
                return
        if not authorized and not _ssh_access_allowed(
            token=_ws_token(websocket),
            client_host=client_host,
            headers=websocket.headers,
        ):
            await reject(1008, "unauthorized")
            return
        target = _relay_service(service)
        if target is None:
            await reject(1008, "not configured")
            return
        if _relay_active_connections >= RELAY_MAX_CONNECTIONS:
            await reject(1013, "busy")
            return

        await websocket.accept()
        _relay_active_connections += 1
        writer = None
        host = str(target.get("host", ""))
        port = int(target.get("port", 0) or 0)
        logger.info("[relay] connected service=%s target=%s:%s", service, host, port)
        try:
            try:
                reader, writer = await asyncio.open_connection(host, port)
            except OSError:
                logger.warning("[relay] target unreachable service=%s", service)
                await websocket.close(code=1011, reason="target unreachable")
                return
            await _pipe_ws_tcp(websocket, reader, writer)
        finally:
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:  # pylint: disable=broad-except
                    pass
            _relay_active_connections -= 1
            try:
                await websocket.close()
            except Exception:  # pylint: disable=broad-except
                pass
            logger.info("[relay] disconnected service=%s", service)

    return router


def _masked_ssh_settings() -> dict:
    """给界面看的设置。私钥内容、口令与登录密码永不回传。"""
    data = _load_ssh_settings()
    auth = str(data.get("auth", "key")).lower()
    key_source = str(data.get("key_source", "file")).lower()
    key_path = str(data.get("key_path", ""))
    if auth == "key":
        if key_source == "inline":
            key_configured = _read_inline_key() is not None
        else:
            key_configured = bool(key_path) and Path(key_path).expanduser().is_file()
    else:
        key_configured = False
    return {
        "host": str(data.get("host", "127.0.0.1")),
        "port": int(data.get("port", 22) or 22),
        "user": str(data.get("user", "")),
        "auth": auth,
        "key_source": key_source,
        "key_path": key_path,
        "key_configured": key_configured,
        "password_configured": bool(str(data.get("password", ""))),
        "passphrase_configured": bool(str(data.get("passphrase", ""))),
        "configured": bool(str(data.get("user", "")).strip()),
    }


def _validate_ssh_settings(body: dict, current: dict, lang: str = "zh") -> dict:
    """校验并合并设置；空白密钥字段表示保留原值。"""
    host = str(body.get("host", current.get("host", "127.0.0.1"))).strip()
    if not host:
        raise ValueError(_t("主机地址不能为空", lang))
    try:
        port = int(body.get("port", current.get("port", 22)))
    except (TypeError, ValueError):
        raise ValueError(_t("端口必须是整数", lang)) from None
    if not 1 <= port <= 65535:
        raise ValueError(_t("端口必须在 1–65535 之间", lang))
    user = str(body.get("user", current.get("user", ""))).strip()
    if not user:
        raise ValueError(_t("用户名不能为空", lang))
    auth = str(body.get("auth", current.get("auth", "key"))).strip().lower()
    if auth not in ("key", "password"):
        raise ValueError(_t("认证方式只能是密钥或密码", lang))
    key_source = str(
        body.get("key_source", current.get("key_source", "file")),
    ).strip().lower()
    if key_source not in ("file", "inline"):
        raise ValueError(_t("私钥来源只能是服务端路径或粘贴私钥", lang))
    key_path = str(body.get("key_path", current.get("key_path", ""))).strip()
    if auth == "key" and key_source == "file":
        if not key_path:
            raise ValueError(_t("密钥认证需要填写服务端私钥路径", lang))
        if not Path(key_path).expanduser().is_file():
            raise ValueError(_t("私钥路径不存在或不是文件", lang))

    next_data = dict(current)
    next_data.update(
        {
            "host": host,
            "port": port,
            "user": user,
            "auth": auth,
            "key_source": key_source,
            "key_path": key_path,
        },
    )

    private_key = body.get("private_key")
    if isinstance(private_key, str) and private_key.strip():
        if auth != "key" or key_source != "inline":
            raise ValueError(
                _t("只有「密钥 + 粘贴私钥」方式才需要私钥内容", lang),
            )
        next_data["_new_inline_key"] = private_key.strip() + "\n"
    password = body.get("password")
    if isinstance(password, str) and password:
        next_data["password"] = password
    passphrase = body.get("passphrase")
    if isinstance(passphrase, str) and passphrase:
        next_data["passphrase"] = passphrase

    if auth == "password" and not str(next_data.get("password", "")):
        raise ValueError(_t("密码认证需要填写登录密码", lang))
    if (
        auth == "key"
        and key_source == "inline"
        and "_new_inline_key" not in next_data
        and _read_inline_key() is None
    ):
        raise ValueError(_t("粘贴私钥方式需要填写私钥内容", lang))
    return next_data


def _apply_ssh_settings(body: dict, lang: str = "zh") -> dict:
    current = _load_ssh_settings()
    data = _validate_ssh_settings(body, current, lang)
    new_key = data.pop("_new_inline_key", None)
    if new_key is not None:
        _write_inline_key(new_key)
    if data.get("auth") != "key" or data.get("key_source") != "inline":
        # 不再使用粘贴的私钥时删除它，避免多留一份明文。
        _delete_inline_key()
    _save_ssh_settings(data)
    logger.info(
        "SSH settings updated host=%s port=%s user=%s auth=%s",
        data.get("host", ""),
        data.get("port", 22),
        data.get("user", ""),
        data.get("auth", ""),
    )
    return _masked_ssh_settings()


def _ssh_auth_enabled() -> bool:
    try:
        from qwenpaw.app.auth import is_auth_enabled

        return bool(is_auth_enabled())
    except Exception:  # pylint: disable=broad-except
        return False


def _ssh_token_user(token: str | None) -> str | None:
    if not token:
        return None
    try:
        from qwenpaw.app.auth import (
            has_registered_users,
            is_auth_enabled,
            verify_token,
        )

        if not is_auth_enabled() or not has_registered_users():
            return None
        return verify_token(token)
    except Exception:  # pylint: disable=broad-except
        return None


def _ws_token(websocket: WebSocket) -> str | None:
    authorization = websocket.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    token = websocket.query_params.get("token")
    return token.strip() if token else None


def _http_token(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    token = request.query_params.get("token")
    return token.strip() if token else None


def _trusted_networks() -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """额外视为私有的来源网段；用于组网工具分配非标准地址段。"""
    raw = os.environ.get("QWENPAW_BRIDGE_TRUSTED_CIDRS", "")
    networks = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            logger.warning("忽略无效的 QWENPAW_BRIDGE_TRUSTED_CIDRS 项: %s", value)
    return tuple(networks)


def _proxy_enabled() -> bool:
    return os.environ.get("QWENPAW_BRIDGE_TRUST_PROXY", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _has_forwarded_headers(headers) -> bool:
    return any(
        headers.get(key)
        for key in ("x-forwarded-for", "x-real-ip", "x-forwarded-host")
    )


def _is_private_client(host: str | None) -> bool:
    """回环、私有、链路本地、CGNAT 与额外组网网段。"""
    if not host:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if address.is_private or address.is_loopback or address.is_link_local:
        return True
    if address in ipaddress.ip_network("100.64.0.0/10"):
        return True
    return any(address in network for network in _trusted_networks())


def _normalize_host(raw: str) -> str | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    for prefix in ("https://", "http://"):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    value = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if value.startswith("["):
        end = value.find("]")
        if end < 0:
            return None
        value = value[1:end]
    else:
        value = value.split(":", 1)[0]
    value = value.rstrip(".")
    return value or None


def _forwarded_client(peer: str | None, headers) -> str | None:
    """只在显式信任反代、且直连对端本身是私有/回环时采信转发头。"""
    if not _proxy_enabled() or not _is_private_client(peer):
        return None
    forwarded = headers.get("x-forwarded-for", "")
    if forwarded:
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if parts:
            # 只取最右一跳：它是可信反代追加的，左侧可由客户端伪造。
            return parts[-1]
    real_ip = headers.get("x-real-ip", "").strip()
    return real_ip or None


def _request_host(headers) -> str | None:
    host = headers.get("host", "")
    if _proxy_enabled():
        forwarded = headers.get("x-forwarded-host", "")
        if forwarded:
            host = forwarded.split(",")[-1].strip()
    return _normalize_host(host)


def _trusted_addresses_path() -> Path:
    return _data_dir() / "trusted_addresses.json"


def _bridge_settings_path() -> Path:
    return _data_dir() / "bridge_settings.json"


def _load_bridge_language() -> str:
    """Bridge 界面语言；缺失或非法时回退中文。"""
    try:
        data = json.loads(_bridge_settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "zh"
    language = str(data.get("language") or "").lower() if isinstance(data, dict) else ""
    return language if language in _SUPPORTED_LANGUAGES else "zh"


def _save_bridge_language(language: str) -> None:
    _atomic_write_text(
        _bridge_settings_path(),
        json.dumps({"language": language}, ensure_ascii=False, indent=2),
    )


def _load_trusted_addresses() -> list[dict]:
    try:
        data = json.loads(_trusted_addresses_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        host = _normalize_host(str(item.get("host", "")))
        if host:
            result.append({"host": host})
    return result


def _save_trusted_addresses(items: list[dict]) -> None:
    _atomic_write_text(
        _trusted_addresses_path(),
        json.dumps({"version": 1, "items": items}, ensure_ascii=False, indent=2),
    )


def _validate_trusted_addresses(body: dict, lang: str = "zh") -> list[dict]:
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise ValueError(_t("items 必须是数组", lang))
    result = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(_t("每一项必须是对象", lang))
        host = _normalize_host(str(item.get("host", "")))
        if not host:
            raise ValueError(_t("地址不能为空", lang))
        if host in seen:
            raise ValueError(_t("地址重复: {host}", lang, host=host))
        seen.add(host)
        result.append({"host": host})
    return result


def _trusted_address_matches(host: str | None) -> bool:
    """请求 Host 命中受信任的连接即放行。

    受信任的连接的语义是「我确认这个地址/域名是私有的」；不再绑定来源网段。
    """
    normalized = _normalize_host(host or "")
    if not normalized:
        return False
    return any(item["host"] == normalized for item in _load_trusted_addresses())


def _sensitive_access_allowed(
    *,
    token: str | None,
    client_host: str | None,
    headers,
) -> bool:
    """敏感端点的统一访问策略。

    开启 Web 认证时只认有效 token；未开启时放行以下任一种：
    1. 来源是私有/回环/组网网段；
    2. 请求 Host 命中 Bridge 的受信任的连接。
    反代转发头未显式开启 TRUST_PROXY 时按不确定处理，不因回环而对公网放行。
    """
    if _ssh_auth_enabled():
        return bool(_ssh_token_user(token))
    forwarded = _forwarded_client(client_host, headers)
    effective = forwarded or client_host
    proxy_unknown = _has_forwarded_headers(headers) and not _proxy_enabled()
    if not proxy_unknown and _is_private_client(effective):
        return True
    return _trusted_address_matches(_request_host(headers))


def _ssh_access_allowed(
    *,
    token: str | None,
    client_host: str | None,
    headers,
) -> bool:
    return _sensitive_access_allowed(
        token=token,
        client_host=client_host,
        headers=headers,
    )


def _require_ssh_access(request: Request) -> None:
    """插件的 HTTP 敏感端点自己做一次访问校验。

    不能只依赖核心的 ``AuthMiddleware``：实测在服务端热切换鉴权开关后，带空
    ``Authorization: Bearer`` 的请求仍能到达插件路由。因此这里同时检查鉴权开关、
    用户集合与客户端来源。
    """
    client_host = request.client.host if request.client else None
    if not _ssh_access_allowed(
        token=_http_token(request),
        client_host=client_host,
        headers=request.headers,
    ):
        lang = _resolve_lang(request)
        if not _ssh_auth_enabled():
            # 给客户端一个可识别的 code，便于提示「去 Bridge 设置页添加受信任的连接」。
            raise HTTPException(
                401,
                {
                    "code": "trusted_address_required",
                    "message": _t(
                        "来源地址不在私有网段；请开启 Web 登录认证，"
                        "或在 Bridge 设置页添加受信任的连接",
                        lang,
                    ),
                },
            )
        raise HTTPException(401, _t("SSH 需要登录认证", lang))


# ---------------------------------------------------------------------------
# 设备配对：签发与登记移动端访问令牌
# ---------------------------------------------------------------------------


def _pairing_path() -> Path:
    return _data_dir() / "pairing_tokens.json"


def _load_pairing() -> dict:
    """读登记文件。**只存元数据，不存令牌原文。**

    结构 ``{"version": 1, "items": {jti: {label, username, issued_at, expires_at, revoked}}}``。
    读取时顺手清掉已过期的条目，避免文件无限增长；已吊销的过期条目也算过期。
    """
    try:
        data = json.loads(_pairing_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "items": {}}
    if not isinstance(data, dict):
        return {"version": 1, "items": {}}
    items = data.get("items")
    if not isinstance(items, dict):
        items = {}
    now = int(time.time())
    kept = {
        jti: item
        for jti, item in items.items()
        if isinstance(item, dict) and int(item.get("expires_at", 0) or 0) > now
    }
    data["version"] = 1
    data["items"] = kept
    return data


def _save_pairing(data: dict) -> None:
    _atomic_write_text(
        _pairing_path(),
        json.dumps(data, ensure_ascii=False, indent=2),
    )


def _pair_tunnel_text(tunnel: dict) -> str:
    """把一条隧道拼成 ``tun`` 的值，竖线分隔的七段：位置、主机、端口、用户名、
    认证方式、是否需要口令、标签。整段随后再整体百分号编码，竖线不会裸露在码里。

    七段**不含密码**：密码认证的登录密码单独用 ``tpass`` 下发，见 ``_pair_payload``。
    """
    return "|".join(
        (
            str(int(tunnel.get("index", 0) or 0)),
            str(tunnel.get("host", "")),
            str(int(tunnel.get("port", 22) or 22)),
            str(tunnel.get("user", "")),
            str(tunnel.get("auth", "key")),
            "1" if tunnel.get("needs_pass") else "0",
            str(tunnel.get("label", "")),
        ),
    )


def _pair_payload(
    addresses: list[str],
    token: str,
    name: str = "",
    aliases: list[str] | None = None,
    basic_user: str = "",
    basic_password: str = "",
    token_only: bool = False,
    tunnels: list[dict] | None = None,
) -> str:
    """拼配对码。格式与客户端 `PairQr` 一一对应，改一处必须同步另一处。

    键序固定：``v`` → ``name``（可选）→ 每条 ``addr`` → 每条 ``alias``（与地址
    同数量、同序按位置配对，没有别名也输出空值）→ 每条 ``ai`` → 每条 ``tun``
    → 每条 ``tpass`` → ``buser``/``bpass``（成对时）→ ``token`` 最后。``v`` 恒为 1：
    新键都是可选的，旧客户端忽略未知键，旧码（没有新键）也仍能被新代码解析。

    ``tpass`` 与 ``tun`` 同序，有隧道时每条都输出一个（密钥认证为空值），
    手机端按出现顺序与 `tun` 对齐；避免只给非空密码的隧道输出导致下标错位。

    ``tunnels`` 为空时完全不输出 ``ai`` 与 ``tun``，旧码的键序逐字不变。有隧道
    时 ``ai`` 给出每条直连条目在整体地址列表中的位置，``tun`` 给出隧道条目；
    隧道**不输出** ``addr``，只认 ``addr`` 的旧客户端于是只看到直连地址。

    ``token_only`` 为真时只输出 ``v`` 与 ``token``：地址、名称、别名、反代凭据
    与隧道全部忽略，客户端按「仅令牌」模式自行填写服务器地址。
    """
    if token_only:
        return (
            f"{PAIR_URI_SCHEME}://{PAIR_URI_HOST}?v={PAIR_URI_VERSION}"
            "&token=" + quote(token, safe="")
        )
    parts = [f"v={PAIR_URI_VERSION}"]
    if name:
        parts.append("name=" + quote(name, safe=""))
    for address in addresses:
        parts.append("addr=" + quote(address, safe=""))
    alias_values = list(aliases or [])
    for index in range(len(addresses)):
        alias = alias_values[index] if index < len(alias_values) else ""
        parts.append("alias=" + quote(alias, safe=""))
    tunnel_values = list(tunnels or [])
    if tunnel_values:
        # 隧道占掉的槽位不出现 ai；直连条目按整体列表顺序补上其余位置。
        taken = {int(entry.get("index", 0) or 0) for entry in tunnel_values}
        direct_indexes = [
            index
            for index in range(len(addresses) + len(tunnel_values))
            if index not in taken
        ]
        # 校验层已保证数量对得上；这里只做兜底，宁可退化成顺序位置也不抛错。
        if len(direct_indexes) != len(addresses):
            direct_indexes = list(range(len(addresses)))
        for index in direct_indexes:
            parts.append(f"ai={index}")
        for entry in tunnel_values:
            parts.append("tun=" + quote(_pair_tunnel_text(entry), safe=""))
        # 与 tun 同序、每条一个：密钥认证也输出空值占位，避免下标错位。
        for entry in tunnel_values:
            parts.append(
                "tpass=" + quote(str(entry.get("password", "") or ""), safe=""),
            )
    if basic_user and basic_password:
        parts.append("buser=" + quote(basic_user, safe=""))
        parts.append("bpass=" + quote(basic_password, safe=""))
    parts.append("token=" + quote(token, safe=""))
    return f"{PAIR_URI_SCHEME}://{PAIR_URI_HOST}?" + "&".join(parts)


def _pairing_payload_limit_error(payload: str, lang: str = "zh") -> str:
    """配对码超出总长上限时返回可操作的错误文案；未超限返回空串。

    上限是给 QR 码留的：error=M 的容量约 2331 字符，超限的码多数相机扫不出来。
    """
    if len(payload) <= PAIRING_PAYLOAD_MAX:
        return ""
    return _t(
        "配对码过长（{length} 字符，上限 {limit}）："
        "请减少地址或隧道条数，或缩短名称、别名、隧道标签与隧道密码",
        lang,
        length=len(payload),
        limit=PAIRING_PAYLOAD_MAX,
    )


def _pair_qrcode_image(payload: str) -> str:
    """base64 PNG。用 ``segno``，不 import 核心的 qrcode_auth_handler。

    那个模块在顶层 import ``cryptography``，只为扫码失败时就把它整包拉起来不划算。
    """
    import base64
    import io

    import segno

    code = segno.make(payload, error="M")
    buf = io.BytesIO()
    code.save(buf, kind="png", scale=6, border=2)
    return base64.b64encode(buf.getvalue()).decode()


def _pairing_auth_enabled() -> bool:
    return _ssh_auth_enabled()


def _require_pairing_access(request: Request) -> str:
    """配对端点的访问校验，返回调用者用户名。

    三种放行途径，按可信度从高到低：
    1. 核心中间件验过 token 并写入 ``request.state.user``；
    2. 自行校验请求里的 token（中间件在鉴权热切换时会整段跳过）；
    3. 服务端未启用登录时，放行私有/回环来源，用户名记为 ``default``——
       这时令牌不会被执行链校验，签发端会另行返回 409。
    """
    state_user = getattr(request.state, "user", None)
    if state_user:
        return str(state_user)
    user = _ssh_token_user(_http_token(request))
    if user:
        return user
    if not _pairing_auth_enabled():
        client_host = request.client.host if request.client else None
        if _sensitive_access_allowed(
            token=_http_token(request),
            client_host=client_host,
            headers=request.headers,
        ):
            return "default"
    raise HTTPException(401, "Pairing requires authentication")


def _core_revoke_jti(jti: str, exp: int) -> bool:
    """按 jti 吊销。

    核心只公开 ``revoke_token(token)``，而它需要令牌原文；把原文存进插件数据目录
    等于多一处凭据存储。改为直接用核心吊销表内部使用的 ``_add_to_revocation_list``，
    ``verify_token`` 会用同一个 ``_is_token_revoked`` 检查。

    这是私有符号，升级核心可能改名，因此失败返回 False，由调用方降级为
    「已从列表移除，令牌将在到期时间失效」。
    """
    try:
        from qwenpaw.app.auth import _add_to_revocation_list

        _add_to_revocation_list(jti, int(exp))
        return True
    except Exception:  # pylint: disable=broad-except
        logger.warning("core does not support revoking by jti; token expires naturally")
        return False


def _long_expiry_epoch() -> int:
    """「长期」令牌的固定到期时刻：2143-09-21 10:43 UTC。

    彩蛋，不写进对外文档。核心的 ``create_token`` 会把有效期截到 100 年，
    到不了这个时刻，因此这条路自己按同样的载荷格式签一枚。
    """
    from datetime import datetime, timezone

    return int(datetime(2143, 9, 21, 10, 43, tzinfo=timezone.utc).timestamp())


def _create_long_token(username: str) -> str:
    """按核心的令牌格式签发一枚固定到 2143-09-21 UTC 的令牌。

    这是有意保留的彩蛋。格式与 ``qwenpaw.app.auth.create_token`` 一致：
    ``base64url(payload).hmac_sha256``。实现依赖核心私有符号
    ``_get_jwt_secret``，核心升级若改名或改了签名格式，这里会失败并回落到
    核心的 100 年令牌。
    """
    import base64
    import hashlib
    import hmac
    import secrets

    try:
        from qwenpaw.app.auth import _get_jwt_secret

        now = int(time.time())
        exp = _long_expiry_epoch()
        payload = json.dumps(
            {
                "sub": username,
                "exp": exp,
                "iat": now,
                "jti": secrets.token_hex(16),
            },
        )
        payload_b64 = base64.urlsafe_b64encode(payload.encode()).decode()
        sig = hmac.new(
            _get_jwt_secret().encode(),
            payload_b64.encode(),
            hashlib.sha256,
        ).hexdigest()
        return f"{payload_b64}.{sig}"
    except Exception:  # pylint: disable=broad-except
        from qwenpaw.app.auth import create_token

        return create_token(username, 0)


def _token_claims(token: str) -> tuple[int, str]:
    """从令牌里读出 ``exp`` 与 ``jti``。

    只解析载荷，不验签：令牌刚由 ``create_token`` 生成，验签由客户端与服务端各自做。
    解析失败返回 ``(0, "")``，调用方据此拒绝签发。
    """
    import base64

    try:
        payload_b64 = token.split(".", 1)[0]
        payload = json.loads(base64.urlsafe_b64decode(payload_b64))
        return int(payload.get("exp", 0) or 0), str(payload.get("jti", "") or "")
    except Exception:  # pylint: disable=broad-except
        return 0, ""


class PairingEditError(Exception):
    """登记条目的改名 / 删除校验失败。"""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _rename_pairing_item(data: dict, jti: str, label: str, lang: str = "zh") -> str:
    """改登记条目的标签。只改本地元数据，令牌本身不受影响。"""
    text = label.strip()[:64]
    if not text:
        raise PairingEditError(400, _t("标签不能为空", lang))
    item = data["items"].get(jti)
    if not item:
        raise PairingEditError(404, _t("未找到该令牌", lang))
    if item.get("revoked"):
        # 已吊销的只能删除，避免把作废条目改成看起来仍有效的名字。
        raise PairingEditError(409, _t("已吊销的令牌不能改名", lang))
    item["label"] = text
    return text


def _delete_pairing_item(data: dict, jti: str, lang: str = "zh") -> None:
    """删除登记条目。只允许删除已吊销的令牌。"""
    item = data["items"].get(jti)
    if not item:
        raise PairingEditError(404, _t("未找到该令牌", lang))
    if not item.get("revoked"):
        raise PairingEditError(409, _t("请先吊销再删除", lang))
    del data["items"][jti]


def _pairing_item_view(item: dict) -> dict:
    """登记条目对外的形状。**不含令牌原文**。"""
    return {
        "label": str(item.get("label", "")),
        "username": str(item.get("username", "")),
        "issued_at": int(item.get("issued_at", 0) or 0),
        "expires_at": int(item.get("expires_at", 0) or 0),
        "revoked": bool(item.get("revoked", False)),
    }


def _validate_pairing_tunnels(raw: object, lang: str = "zh") -> list[dict]:
    """校验 ``tunnels`` 数组，返回规范化后的条目。

    每条隧道是 ``{index, host, port, user, auth, needs_pass, label}``：``index`` 是它
    在整体地址列表中的位置，直连条目占据其余位置。位置上界与重复检查在这里做，
    是否与直连条目拼成一个连续列表由调用方按数量核对。
    """
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(_t("tunnels 必须是数组", lang))
    if len(raw) > PAIRING_MAX_TUNNELS:
        raise ValueError(
            _t("隧道最多 {limit} 条", lang, limit=PAIRING_MAX_TUNNELS),
        )
    tunnels = []
    seen_indexes = set()
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError(_t("每条隧道必须是对象", lang))
        host = str(entry.get("host", "") or "").strip()
        if not host:
            raise ValueError(_t("隧道主机地址不能为空", lang))
        if len(host) > PAIRING_TUNNEL_HOST_MAX:
            raise ValueError(
                _t(
                    "隧道主机地址最多 {limit} 个字符",
                    lang,
                    limit=PAIRING_TUNNEL_HOST_MAX,
                ),
            )
        if "|" in host:
            # 竖线是 tun 字段的分隔符，出现在主机名里会让手机端切错段。
            raise ValueError(_t("隧道主机地址不能包含竖线", lang))
        try:
            port = int(entry.get("port", 22))
        except (TypeError, ValueError):
            raise ValueError(_t("隧道端口必须是整数", lang)) from None
        if not 1 <= port <= 65535:
            raise ValueError(_t("隧道端口必须在 1–65535 之间", lang))
        user = str(entry.get("user", "") or "").strip()
        if not user:
            raise ValueError(_t("隧道用户名不能为空", lang))
        if len(user) > PAIRING_TUNNEL_USER_MAX:
            raise ValueError(
                _t(
                    "隧道用户名最多 {limit} 个字符",
                    lang,
                    limit=PAIRING_TUNNEL_USER_MAX,
                ),
            )
        auth = str(entry.get("auth", "key") or "").strip().lower()
        if auth not in ("key", "password"):
            raise ValueError(_t("隧道认证方式只能是密钥或密码", lang))
        label = str(entry.get("label", "") or "").strip()
        if len(label) > PAIRING_ALIAS_MAX:
            raise ValueError(
                _t("隧道标签最多 {limit} 个字符", lang, limit=PAIRING_ALIAS_MAX),
            )
        # 密码是凭据，不能 strip：首尾空格可能本来就是密码的一部分。
        password = str(entry.get("password", "") or "")
        if auth == "password" and not password.strip():
            raise ValueError(_t("密码认证需要填写隧道密码", lang))
        if len(password) > PAIRING_CREDENTIAL_MAX:
            raise ValueError(
                _t(
                    "隧道密码最多 {limit} 个字符",
                    lang,
                    limit=PAIRING_CREDENTIAL_MAX,
                ),
            )
        # 是否需要口令只有手机端选完私钥才知道，控制台因此不提供该开关（一律 false）；
        # 第三方客户端若明确知道，可以显式传 true。
        needs_pass = _bool_field(entry, "needs_pass", False, lang)
        try:
            index = int(entry.get("index", -1))
        except (TypeError, ValueError):
            raise ValueError(_t("隧道位置必须是整数", lang)) from None
        if not 0 <= index < PAIRING_MAX_ADDRESSES:
            raise ValueError(_t("隧道位置超出地址列表范围", lang))
        if index in seen_indexes:
            raise ValueError(_t("隧道位置不能重复", lang))
        seen_indexes.add(index)
        tunnels.append(
            {
                "index": index,
                "host": host,
                "port": port,
                "user": user,
                "auth": auth,
                "needs_pass": needs_pass,
                "label": label,
                # 密钥认证不携带密码，归一为空串，避免把误传的密码带进二维码。
                "password": password if auth == "password" else "",
            },
        )
    return tunnels


def _validate_pairing_request(body: dict, lang: str = "zh") -> dict:
    """校验签发请求。

    ``aliases`` 与 ``addresses`` 按位置对齐：空白地址被丢弃时，它对应的别名也一并
    丢弃，避免后面的别名整体错位。缺省或不足的部分补空串到与地址同长。

    ``tunnels`` 是 SSH 隧道条目，各自带 ``index`` 表示在整体地址列表中的位置。
    直连与隧道合计不得超过 ``PAIRING_MAX_ADDRESSES``，隧道单独不得超过
    ``PAIRING_MAX_TUNNELS``；只填隧道不填直连地址是允许的。

    ``token_only`` 为真时走「仅令牌」模式：地址、别名、名称、反代凭据与隧道都不进
    配对码，这里直接忽略（也不校验），因此允许 ``addresses`` 为空。
    """
    try:
        days = int(body.get("expires_in_days", 30))
    except (TypeError, ValueError):
        raise ValueError(_t("有效期必须是整数天", lang)) from None
    if days not in PAIRING_ALLOWED_DAYS:
        separator = "、" if lang == "zh" else ", "
        allowed = separator.join(str(d) for d in PAIRING_ALLOWED_DAYS if d)
        raise ValueError(
            _t("有效期只能是 {allowed} 天或 0（长期）", lang, allowed=allowed),
        )

    token_only = _bool_field(body, "token_only", False, lang)
    label = str(body.get("label", "")).strip()[:64]
    if token_only:
        # 地址、别名、名称与反代凭据在界面上已隐藏，第三方客户端也可能照旧传过来：
        # 一律丢弃，不报错也不写进配对码，避免「传了就会被用上」的错觉。
        return {
            "days": days,
            "token_only": True,
            "addresses": [],
            "aliases": [],
            "tunnels": [],
            "name": "",
            "basic_user": "",
            "basic_password": "",
            "label": label,
        }

    raw_addresses = body.get("addresses")
    if not isinstance(raw_addresses, list):
        raise ValueError(_t("addresses 必须是数组", lang))

    raw_aliases = body.get("aliases")
    if raw_aliases is None:
        raw_aliases = []
    if not isinstance(raw_aliases, list):
        raise ValueError(_t("别名必须是数组", lang))
    if len(raw_aliases) > len(raw_addresses):
        raise ValueError(_t("别名条数不能多于地址条数", lang))
    alias_texts = []
    for entry in raw_aliases:
        alias_text = str(entry or "").strip()
        if len(alias_text) > PAIRING_ALIAS_MAX:
            raise ValueError(
                _t("单条别名最多 {limit} 个字符", lang, limit=PAIRING_ALIAS_MAX),
            )
        alias_texts.append(alias_text)
    while len(alias_texts) < len(raw_addresses):
        alias_texts.append("")

    addresses = []
    aliases = []
    for index, entry in enumerate(raw_addresses):
        text = str(entry or "").strip()
        if not text:
            continue
        if not text.startswith(("http://", "https://")):
            raise ValueError(_t("地址必须以 http:// 或 https:// 开头", lang))
        addresses.append(text.rstrip("/"))
        aliases.append(alias_texts[index])
    if len(addresses) > PAIRING_MAX_ADDRESSES:
        raise ValueError(
            _t("地址最多 {limit} 条", lang, limit=PAIRING_MAX_ADDRESSES),
        )

    # 隧道条目只认位置，不参与别名对齐：别名始终只属于直连地址。
    tunnels = _validate_pairing_tunnels(body.get("tunnels"), lang)
    total_entries = len(addresses) + len(tunnels)
    if total_entries > PAIRING_MAX_ADDRESSES:
        raise ValueError(
            _t(
                "地址与隧道合计最多 {limit} 条",
                lang,
                limit=PAIRING_MAX_ADDRESSES,
            ),
        )
    for tunnel in tunnels:
        if tunnel["index"] >= total_entries:
            # 位置必须落在整体列表里，否则手机端拼出的条目会缺号。
            raise ValueError(_t("隧道位置超出地址列表范围", lang))
    if not addresses and not tunnels:
        raise ValueError(_t("至少需要一个服务器地址", lang))

    name = str(body.get("name", "") or "").strip()
    if len(name) > PAIRING_NAME_MAX:
        raise ValueError(
            _t("服务器名称最多 {limit} 个字符", lang, limit=PAIRING_NAME_MAX),
        )

    basic_user = str(body.get("basic_user", "") or "").strip()
    # 密码按原文保留：首尾空格可能就是凭据的一部分，只拿它判断「是否填写」。
    basic_password = str(body.get("basic_password", "") or "")
    if bool(basic_user) != bool(basic_password.strip()):
        raise ValueError(_t("反向代理账号与密码必须同时填写", lang))
    if len(basic_user) > PAIRING_CREDENTIAL_MAX:
        raise ValueError(
            _t("反向代理账号最多 {limit} 个字符", lang, limit=PAIRING_CREDENTIAL_MAX),
        )
    if len(basic_password) > PAIRING_CREDENTIAL_MAX:
        raise ValueError(
            _t("反向代理密码最多 {limit} 个字符", lang, limit=PAIRING_CREDENTIAL_MAX),
        )

    return {
        "days": days,
        "token_only": False,
        "addresses": addresses,
        "aliases": aliases,
        "tunnels": tunnels,
        "name": name,
        "basic_user": basic_user,
        "basic_password": basic_password,
        "label": label,
    }


def _ssh_credential(lang: str = "zh") -> dict:
    """按需组装凭据。调用方必须先确认访问策略已放行。

    这个返回值含私钥或登录密码，**不能写进任何日志**，也不能放进错误 detail。
    """
    data = _load_ssh_settings()
    if not str(data.get("user", "")).strip():
        raise HTTPException(404, _t("SSH 目标尚未配置", lang))
    auth = str(data.get("auth", "key")).lower()
    if auth == "password":
        password = str(data.get("password", ""))
        if not password:
            raise HTTPException(409, _t("SSH 登录密码尚未配置", lang))
        return {"auth": "password", "password": password}

    key_source = str(data.get("key_source", "file")).lower()
    if key_source == "inline":
        private_key = _read_inline_key()
    else:
        key_path = Path(str(data.get("key_path", ""))).expanduser()
        if not key_path.is_file():
            raise HTTPException(409, _t("SSH 私钥文件不可用", lang))
        if key_path.stat().st_size > SSH_KEY_MAX_BYTES:
            raise HTTPException(413, _t("SSH 私钥文件过大", lang))
        try:
            private_key = key_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise HTTPException(409, _t("SSH 私钥文件不可读", lang)) from exc
    if not private_key:
        raise HTTPException(409, _t("SSH 私钥尚未配置", lang))
    return {
        "auth": "key",
        "private_key": private_key,
        "passphrase": str(data.get("passphrase", "")),
    }


# ---------------------------------------------------------------------------
# 日志尾部读取
# ---------------------------------------------------------------------------

#: 从文件尾部最多读多少字节。正常日志远小于这个值；设上限是为了避免
#: 一份几百 MB 的日志把内存吃满。
LOG_TAIL_MAX_BYTES = 512 * 1024

#: 脱敏替换结果。要求可逆性为零：原文一旦匹配就整体丢弃。
REDACTED = "***"

#: JSON 里以引号包裹的敏感键。放在最前：先整体吃掉值，后面的规则才不会被引号打断。
_REDACT_JSON = re.compile(
    r"(?i)(\"(?:authorization|proxy-authorization|cookie|set-cookie|token|"
    r"access_token|refresh_token|api_key|apikey|x-api-key|secret|password|passphrase)\""
    r"\s*:\s*)\"(?:[^\"\\]|\\.)*\"",
)

#: Cookie 头值含多个 ``k=v``，只遮第一个会漏，整段遮到行尾。
_REDACT_COOKIE_HEADER = re.compile(
    r"(?i)\b(set-cookie|cookie)\s*:\s*[^\r\n]*",
)

#: 只遮令牌本身，保留行内的其余字段（状态码、路径）便于排查。
_REDACT_AUTH_HEADER = re.compile(
    r"(?i)\b(proxy-authorization|authorization|x-api-key)\s*:\s*(?:bearer\s+)?[^\s,;]+",
)

#: 裸 ``Bearer`` / ``Basic`` 凭据，例如写在 URL、字典 repr 或错误文本里。
_REDACT_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9\-._~+/]{8,}=*")

#: 键值对形式：``token=``、``api_key=``、``secret=`` 等。
_REDACT_PAIR = re.compile(
    r"(?i)\b(access_token|refresh_token|api_key|apikey|token|secret|password|passphrase)"
    r"\s*=\s*[^\s&,;\"']+",
)


def _sanitize_log_line(line: str) -> str:
    """按行脱敏。**只用于返回值，不用于日志**。

    覆盖 Authorization / Bearer / Cookie / Set-Cookie / token= / api_key= /
    X-Api-Key / secret= 这八类；整行返回，不做截断，客户端按原样显示。
    """
    text = _REDACT_JSON.sub(r'\1"' + REDACTED + '"', line)
    text = _REDACT_COOKIE_HEADER.sub(r"\1: " + REDACTED, text)
    text = _REDACT_AUTH_HEADER.sub(r"\1: " + REDACTED, text)
    text = _REDACT_BEARER.sub(r"\1 " + REDACTED, text)
    text = _REDACT_PAIR.sub(r"\1=" + REDACTED, text)
    return text


def _tail_log_lines(path: Path, limit: int) -> tuple[list[str], bool]:
    """读文件末尾最多 ``limit`` 行，返回 ``(行, 是否被截断)``。

    只从尾部读 ``LOG_TAIL_MAX_BYTES`` 字节：按行遍历整份日志在日志轮转
    之前会一次吃掉几百 MB。从中间开始时首行可能是半行，丢弃。
    """
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        read_size = min(size, LOG_TAIL_MAX_BYTES)
        handle.seek(size - read_size)
        raw = handle.read(read_size)

    truncated = read_size < size
    lines = raw.decode("utf-8", errors="replace").splitlines()
    if truncated and lines:
        lines = lines[1:]
    if len(lines) > limit:
        lines = lines[-limit:]
        truncated = True
    return lines, truncated


def _version_key(version: str) -> tuple:
    """把 ``0.1.1`` 变成可比较的元组；非数字段直接忽略。"""
    return tuple(int(part) for part in re.findall(r"\d+", version or "")[:4])


# ---------------------------------------------------------------------------
# 更新检查：GitHub latest release、每日定时与 Console「关于」块
# ---------------------------------------------------------------------------

#: 检查时间的默认值，也是 ``check_time`` 缺项或写坏时的回退值。
UPDATE_DEFAULT_CHECK_TIME = "09:00"

#: 定时任务的轮询间隔。判断精确到分钟，60 秒足够，也便于「过了检查点才启动」
#: 的补查在一个周期内发生。
UPDATE_POLL_SECONDS = 60.0

#: 只查这个仓库的 latest release。换成 ``/releases`` 列表会让 draft/prerelease
#: 也要自己过滤，latest 端点已经排除了 draft。
UPDATE_RELEASE_URL = (
    "https://api.github.com/repos/csdeTR/QwenPaw-Node-Bridge/releases/latest"
)

#: 「关于」块与取不到 ``html_url`` 时用的仓库地址。
UPDATE_REPO_URL = "https://github.com/csdeTR/QwenPaw-Node-Bridge"

#: 设置与最近一次检查结果分开存：前者由用户维护，后者由定时任务写。
UPDATE_SETTINGS_FILE = "update_settings.json"
UPDATE_STATE_FILE = "update_state.json"

#: ``HH:MM``，24 小时制。允许 ``09:00``，不接受 ``9:0`` 与 ``24:00``。
_UPDATE_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

#: 定时任务句柄。热重载会重新执行本模块，旧模块的句柄随之丢失，因此取消旧任务
#: 依赖 shutdown hook（卸载插件时一定会跑），而不是这个变量。
_update_task: asyncio.Task | None = None


def _update_settings_path() -> Path:
    return _data_dir() / UPDATE_SETTINGS_FILE


def _update_state_path() -> Path:
    return _data_dir() / UPDATE_STATE_FILE


def _atomic_write_json(path: Path, data: dict) -> None:
    """与 ``_save_ssh_settings`` 同一套原子写：临时文件 + 0600 + rename。"""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _default_update_settings() -> dict:
    return {
        "enabled": True,
        "check_time": UPDATE_DEFAULT_CHECK_TIME,
        "notify_console": True,
        "notify_client": True,
    }


def _parse_check_time(text: object) -> tuple[int, int] | None:
    """``HH:MM`` 解析成 ``(时, 分)``。定时判断与界面共用这一套规则。"""
    match = _UPDATE_TIME_RE.match(str(text or "").strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _load_update_settings() -> dict:
    """读设置，缺项与坏值一律按默认值补齐，不抛异常。

    文件可能被手工改坏或来自旧版本；更新检查坏了不该让设置页打不开。
    """
    defaults = _default_update_settings()
    try:
        data = json.loads(_update_settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    settings = dict(defaults)
    for name in ("enabled", "notify_console", "notify_client"):
        if isinstance(data.get(name), bool):
            settings[name] = data[name]
    if _parse_check_time(data.get("check_time")) is not None:
        settings["check_time"] = str(data["check_time"]).strip()
    return settings


def _bool_field(body: dict, name: str, current: bool, lang: str = "zh") -> bool:
    """只接受真布尔值：``"false"`` 是真值字符串，按 ``bool()`` 会变成开启。"""
    if name not in body:
        return current
    value = body[name]
    if not isinstance(value, bool):
        raise ValueError(_t("{name} 必须是布尔值", lang, name=name))
    return value


def _validate_update_settings(body: dict, current: dict, lang: str = "zh") -> dict:
    """校验并合并设置。只写这四个字段，未知字段忽略。"""
    settings = {
        "enabled": _bool_field(body, "enabled", current["enabled"], lang),
        "check_time": current["check_time"],
        "notify_console": _bool_field(
            body,
            "notify_console",
            current["notify_console"],
            lang,
        ),
        "notify_client": _bool_field(
            body,
            "notify_client",
            current["notify_client"],
            lang,
        ),
    }
    if "check_time" in body:
        text = str(body.get("check_time") or "").strip()
        if not text:
            raise ValueError(_t("检查时间不能为空", lang))
        if _parse_check_time(text) is None:
            raise ValueError(
                _t("检查时间必须是 HH:MM 格式，例如 09:00", lang),
            )
        settings["check_time"] = text
    return settings


def _load_update_state() -> dict:
    try:
        data = json.loads(_update_state_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _local_date_key(moment: datetime | None = None) -> str:
    """本地日期键。用户填的 HH:MM 是墙上时间，判断必须用同一时区。"""
    return (moment or datetime.now()).strftime("%Y-%m-%d")


def _update_due(now: datetime, check_time: str, last_check_date: str) -> bool:
    """今天该不该跑一次检查。纯函数，单测直接调。

    两条规则合并成一个判断：到了检查点、且今天没查过。服务在检查点之后启动时，
    第一次轮询就满足「已过检查点」，于是立即补查，不需要单独的启动分支。
    """
    if str(last_check_date or "") == _local_date_key(now):
        return False
    parsed = _parse_check_time(check_time) or _parse_check_time(
        UPDATE_DEFAULT_CHECK_TIME,
    )
    return (now.hour, now.minute) >= parsed


def _release_version(payload: dict) -> str:
    """从 release 里取版本号。``tag_name`` 可能带 ``v`` 前缀。"""
    tag = str(payload.get("tag_name", "") or "").strip()
    return tag[1:].strip() if tag.startswith("v") else tag


async def _github_get(url: str, headers: dict, *, trust_env: bool) -> httpx.Response:
    """发一次 GitHub 请求。``trust_env`` 决定是否读环境里的代理设置。"""
    async with httpx.AsyncClient(
        timeout=10.0,
        follow_redirects=True,
        trust_env=trust_env,
    ) as client:
        return await client.get(url, headers=headers)


async def _fetch_latest_release(plugin_version: str) -> dict:
    """查 GitHub 的 latest release，返回原始对象。

    独立 client、``trust_env=True``：服务器上常见 ``HTTPS_PROXY`` 才能出网；
    与自请求的 ``trust_env=False`` 相反，那个是为了避免回环请求绕到代理。

    代理配置本身解析失败时直连重试一次。实测 httpx 0.28 在 ``no_proxy`` 含
    ``[::1]`` 时把方括号当成端口，抛 ``InvalidURL: Invalid port: ':1]'``；
    此时请求还没发出去，重试不会重复提交。网络本身不通时直连也会失败，
    与不重试的结果相同。
    """
    headers = {
        "User-Agent": f"qwenpaw-node-bridge/{plugin_version or 'unknown'}",
        "Accept": "application/vnd.github+json",
    }
    try:
        response = await _github_get(UPDATE_RELEASE_URL, headers, trust_env=True)
    except httpx.InvalidURL:
        logger.warning("[update] proxy environment unusable; retrying without it")
        response = await _github_get(UPDATE_RELEASE_URL, headers, trust_env=False)
    if response.status_code != 200:
        raise RuntimeError(f"GitHub 返回 HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("GitHub 返回内容不是 JSON") from None
    if not isinstance(payload, dict):
        raise RuntimeError("GitHub 返回内容不是对象")
    return payload


async def _check_for_update(plugin_version: str) -> dict:
    """执行一次检查并落盘。

    **失败只记 ``error``，保留上次成功结论**：网络抖动不该把「有新版本」抹成
    「已是最新」。``checked_at`` 与 ``last_check_date`` 无论如何都推进，避免
    失败后每分钟重试把 GitHub 打到限流。
    """
    state = _load_update_state()
    now = int(time.time())
    try:
        payload = await _fetch_latest_release(plugin_version)
        latest = _release_version(payload)
        if not latest:
            raise RuntimeError("GitHub 未返回版本号")
        if payload.get("draft") or payload.get("prerelease"):
            state.update(
                {
                    "update_available": False,
                    "latest_version": latest,
                    "latest_url": str(payload.get("html_url", "") or ""),
                    "error": "",
                },
            )
            logger.info("[update] latest release skipped (draft/prerelease) tag=%s", latest)
        else:
            available = _version_key(latest) > _version_key(plugin_version)
            state.update(
                {
                    "update_available": available,
                    "latest_version": latest,
                    "latest_url": str(
                        payload.get("html_url", "") or UPDATE_REPO_URL,
                    ),
                    "error": "",
                },
            )
            logger.info(
                "[update] check ok current=%s latest=%s update_available=%s",
                plugin_version,
                latest,
                available,
            )
    except Exception as exc:  # pylint: disable=broad-except
        state["error"] = f"{type(exc).__name__}: {exc}"[:300]
        logger.warning("[update] check failed error=%s", state["error"])
    state["checked_at"] = now
    state["last_check_date"] = _local_date_key()
    _atomic_write_json(_update_state_path(), state)
    return state


def _update_status(plugin_version: str) -> dict:
    """设置与最近一次检查结果的合并视图。``error`` 为空表示最近一次成功。"""
    settings = _load_update_settings()
    state = _load_update_state()
    return {
        "enabled": settings["enabled"],
        "check_time": settings["check_time"],
        "notify_console": settings["notify_console"],
        "notify_client": settings["notify_client"],
        "update_available": bool(state.get("update_available", False)),
        "latest_version": str(state.get("latest_version", "") or ""),
        "latest_url": str(state.get("latest_url", "") or ""),
        "checked_at": int(state.get("checked_at", 0) or 0),
        "last_check_date": str(state.get("last_check_date", "") or ""),
        "error": str(state.get("error", "") or ""),
        "plugin_version": plugin_version,
        "protocol_version": PROTOCOL_VERSION,
        "server_version": _server_version(),
        "repo_url": UPDATE_REPO_URL,
    }


async def _update_loop(plugin_version: str) -> None:
    """每 60 秒判断一次；单次失败不退出循环。"""
    logger.info(
        "[update] scheduler started check_time=%s",
        _load_update_settings()["check_time"],
    )
    try:
        while True:
            try:
                settings = _load_update_settings()
                if settings["enabled"] and _update_due(
                    datetime.now(),
                    settings["check_time"],
                    str(_load_update_state().get("last_check_date", "")),
                ):
                    await _check_for_update(plugin_version)
            except asyncio.CancelledError:
                raise
            except Exception:  # pylint: disable=broad-except
                logger.exception("[update] scheduler tick failed")
            await asyncio.sleep(UPDATE_POLL_SECONDS)
    except asyncio.CancelledError:
        logger.info("[update] scheduler stopped")
        raise


def _start_update_loop(plugin_version: str) -> None:
    """启动定时任务。同一模块内重复调用时先取消旧任务。"""
    global _update_task  # pylint: disable=global-statement
    if _update_task is not None and not _update_task.done():
        _update_task.cancel()
    _update_task = asyncio.create_task(_update_loop(plugin_version))


async def _stop_update_loop() -> None:
    """取消定时任务并等它退出。热重载与停服都会走到这里。"""
    global _update_task  # pylint: disable=global-statement
    task = _update_task
    _update_task = None
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    except Exception:  # pylint: disable=broad-except
        logger.exception("[update] scheduler exit failed")


def _require_update_access(request: Request) -> None:
    """更新端点的访问校验，策略与 SSH、浏览器、配对相同。"""
    client_host = request.client.host if request.client else None
    if not _ssh_access_allowed(
        token=_http_token(request),
        client_host=client_host,
        headers=request.headers,
    ):
        raise HTTPException(401, "Update endpoints require authentication")


#: 生成出的 OpenAPI 文档。按插件版本缓存：路由在 register 时固定，版本不变就不重算。
_openapi_cache: dict[str, dict] = {}


def _build_openapi_document(router: APIRouter, plugin_version: str) -> dict:
    """把插件自己的 router 包进一个临时 FastAPI 应用，生成 OpenAPI 文档。

    核心的 ``/openapi.json`` 默认不对外（``QWENPAW_OPENAPI_DOCS`` 关闭），
    而 QwenPaw Node 插件需要一个稳定的契约来源。临时应用不注册任何生命周期，
    也不暴露 doc 页面，只用来调用 ``app.openapi()``。

    FastAPI 不把 WebSocket 路由写进 schema，因此 ``/ssh`` 与 ``/relay/{service}``
    由这里补 ``x-websocket`` 扩展，客户端插件据此识别可用的流式端点。
    """
    from fastapi import FastAPI

    app = FastAPI(
        title="QwenPaw Node Bridge",
        version=plugin_version or "0.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.include_router(router, prefix="/api" + ROUTE_PREFIX)
    document = app.openapi()
    paths = document.setdefault("paths", {})
    paths["/api" + ROUTE_PREFIX + "/ssh"] = {
        "x-websocket": {
            "summary": "SSH 中继（二进制帧）",
            "description": (
                "把 WebSocket 二进制帧转发到 ssh_settings.json 配置的 host:port。"
                "认证用 Bearer 头或 ?token=；关闭码 1008 未授权/未配置，"
                "1011 目标不可达，1013 并发已满。"
            ),
            "protocol": "websocket",
            "frames": "binary",
        },
    }
    paths["/api" + ROUTE_PREFIX + "/relay/{service}"] = {
        "x-websocket": {
            "summary": "通用 TCP 中继（二进制帧）",
            "description": (
                "把 WebSocket 二进制帧转发到 relay_settings.json 中该 service 的 "
                "host:port。优先用 POST /relay/{service}/ticket 换取的一次性 ticket"
                "（60 秒，绑定来源），也接受 Bearer/?token=。关闭码 1008/1011/1013。"
            ),
            "protocol": "websocket",
            "frames": "binary",
        },
    }
    return document


def _update_router(plugin_version: str) -> APIRouter:
    """更新检查的四条端点。

    ``GET /update/status`` 给「关于」块与客户端读取；``GET/PUT /update/settings``
    只碰设置；``POST /update/check`` 立即检查，失败回 502 且状态文件里同时留下
    ``error``，界面据此区分「检查失败」与「没有新版本」。
    """
    router = APIRouter(prefix="/update")

    @router.get("/status")
    async def update_status(request: Request):
        _require_update_access(request)
        return JSONResponse(
            _update_status(plugin_version),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/settings")
    async def get_update_settings(request: Request):
        _require_update_access(request)
        return JSONResponse(
            _load_update_settings(),
            headers={"Cache-Control": "no-store"},
        )

    @router.put("/settings")
    async def put_update_settings(request: Request, body: dict):
        _require_update_access(request)
        try:
            settings = _validate_update_settings(
                body,
                _load_update_settings(),
                _resolve_lang(request),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        _atomic_write_json(_update_settings_path(), settings)
        logger.info(
            "[update] settings updated enabled=%s check_time=%s"
            " notify_console=%s notify_client=%s",
            settings["enabled"],
            settings["check_time"],
            settings["notify_console"],
            settings["notify_client"],
        )
        return JSONResponse(settings, headers={"Cache-Control": "no-store"})

    @router.post("/check")
    async def check_update_now(request: Request):
        _require_update_access(request)
        logger.info("[update] manual check requested")
        state = await _check_for_update(plugin_version)
        if state.get("error"):
            raise HTTPException(
                502,
                detail={
                    "code": "update_check_failed",
                    "message": str(state["error"]),
                },
            )
        return JSONResponse(
            _update_status(plugin_version),
            headers={"Cache-Control": "no-store"},
        )

    return router


class BridgePlugin:
    """插件主体。"""

    def register(self, api) -> None:
        _ensure_file_logging()
        router = APIRouter()

        @router.get("/info")
        async def info():
            """自述：版本、契约版本、服务端版本与能力清单。

            ``plugin_version`` 直接读 manifest，不另存常量——两处各维护一份
            迟早会对不上。
            """
            return {
                "plugin_version": str(api.manifest.get("version", "")),
                "protocol_version": PROTOCOL_VERSION,
                "server_version": _server_version(),
                "capabilities": list(CAPABILITIES),
            }

        @router.get("/logs")
        async def plugin_logs(
            request: Request,
            lines: int = Query(200, ge=1, le=1000, description="返回尾部多少行"),
        ):
            """插件自己的日志（设置变更、SSH 连接、修复动作）。

            行内容按浏览器日志同一套规则脱敏；只读接口，不写入日志文件。
            """
            _require_logs_access(request)
            raw, truncated = _tail_plugin_log(lines)
            return {
                "lines": [_sanitize_log_line(line) for line in raw],
                "truncated": truncated,
            }

        @router.get("/search")
        async def search(
            q: str = Query(..., description="关键词"),
            limit: int = Query(20, ge=1, le=50),
            cursor: int = Query(0, ge=0, description="已取到的条数，翻页时回传 next_cursor"),
            x_agent_id: str | None = Header(default=None, alias="X-Agent-Id"),
        ):
            """会话全文检索。

            ``cursor`` 是**偏移量**，不是某条记录的 id：``seq`` 只在单个
            ``history.db`` 内唯一，多个智能体之间拼不成全序。

            每条命中带两个定位字段。``session_id`` 是 ``history.db`` 的
            ``session_id`` 列，**不是** ``/api/chats`` 返回的对话 ``id``：两者
            在 ``mobile-*`` 形态下恰好一一对应，但 Web 端的历史会话会出现多个
            对话共用一个 ``session_id``。客户端要先用它到对话列表里换出对话
            ``id``。``msg_id`` 取 ``dedup_key``，服务端每次请求重新生成的
            消息 ``id`` 不稳定，不能用来定位。
            """
            keyword = q.strip()
            if not keyword:
                raise HTTPException(status_code=400, detail="q 不能为空")
            if len(keyword) > 200:
                raise HTTPException(status_code=400, detail="q 过长")

            dirs = _agent_dirs()
            items: list[dict] = []
            total = 0
            take = cursor + limit + 1
            for d in dirs:
                db = d / "history.db"
                if not db.exists():
                    continue
                if _CJK.search(keyword):
                    part, count = _search_like(db, keyword, x_agent_id, take)
                else:
                    part, count = _search_fts(db, keyword, x_agent_id, take)
                items.extend(part)
                total += count

            items.sort(key=lambda it: (it["created_at"] or "", it["msg_id"]), reverse=True)
            window = items[cursor:cursor + limit]
            next_cursor = cursor + len(window) if len(items) > cursor + limit else None
            return {"items": window, "next_cursor": next_cursor, "total": total}

        @router.get(
            "/events",
            response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}},
        )
        async def events(request: Request):
            """事件流（SSE）。

            连接建立后先发一帧 ``ready``，随后只在快照变化时发帧：
            ``inbox`` 带未读数，``approval`` 带待审批数。**不回放历史事件**，
            客户端只按这两项做增量提示，丢帧不影响正确性。

            轮询循环挂在连接自己的生成器里，而不是 ``register_startup_hook``
            起的常驻任务：常驻任务要处理应用生命周期、多实例订阅者与优雅退出，
            而本插件只服务「一个设备一条连接」，随连接生灭最简单，也没有泄漏风险。
            """
            async def stream():
                last = await _snapshot()
                yield _sse("ready", {"protocol_version": PROTOCOL_VERSION})
                yield _sse("inbox", {"unread_count": last["inbox"]})
                yield _sse("approval", {"pending": last["approval"]})
                while True:
                    await asyncio.sleep(EVENT_POLL_SECONDS)
                    if await request.is_disconnected():
                        break
                    current = await _snapshot()
                    for name in ("inbox", "approval"):
                        if current[name] != last[name]:
                            payload = (
                                {"unread_count": current["inbox"]}
                                if name == "inbox"
                                else {"pending": current["approval"]}
                            )
                            yield _sse(name, payload)
                    last = current

            return StreamingResponse(
                stream(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    # 关掉反向代理的缓冲，否则帧会被攒到连接结束才下发。
                    "X-Accel-Buffering": "no",
                },
            )

        @router.get("/ssh/settings")
        async def ssh_settings(request: Request):
            """脱敏设置。私钥、口令与登录密码不回传。"""
            _require_ssh_access(request)
            return _masked_ssh_settings()

        @router.put("/ssh/settings")
        async def update_ssh_settings(request: Request, body: dict):
            """写设置；空白密钥字段表示保留原值。

            自己校验访问策略：核心中间件在鉴权开关热切换的边界上不可靠（实测空 Bearer
            仍能到达插件），这条写路径又直接落盘私钥/口令，不能只靠外层。
            """
            _require_ssh_access(request)
            try:
                return _apply_ssh_settings(body, _resolve_lang(request))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

        @router.get("/ssh/config")
        async def ssh_config(request: Request):
            """给手机端的脱敏目标信息；私钥与口令永不在这里出现。"""
            _require_ssh_access(request)
            data = _masked_ssh_settings()
            if not data["configured"]:
                raise HTTPException(
                    404,
                    _t("SSH 目标尚未配置", _resolve_lang(request)),
                )
            return {
                "host": data["host"],
                "port": data["port"],
                "user": data["user"],
                "auth": data["auth"],
                "key_configured": data["key_configured"],
                "key_source": data["key_source"],
            }

        @router.get("/trusted-addresses")
        async def trusted_addresses(request: Request):
            """Bridge 侧的受信任的连接列表。

            与 App 侧受信任的连接是两套独立配置：敏感下发必须两边都命中。
            """
            _require_ssh_access(request)
            return {"items": _load_trusted_addresses()}

        @router.put("/trusted-addresses")
        async def update_trusted_addresses(request: Request, body: dict):
            """全量替换受信任的连接。条目只含地址或域名。"""
            _require_ssh_access(request)
            try:
                items = _validate_trusted_addresses(body, _resolve_lang(request))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            _save_trusted_addresses(items)
            logger.info("trusted connections updated count=%s", len(items))
            return {"items": items}

        @router.get("/language")
        async def get_language(request: Request):
            """Bridge 界面语言；与 Console 语言分开存储。"""
            _require_ssh_access(request)
            return {
                "language": _load_bridge_language(),
                "supported": list(_SUPPORTED_LANGUAGES),
            }

        @router.put("/language")
        async def update_language(request: Request, body: dict):
            """切换 Bridge 界面语言；保留 Console 语言互不影响。"""
            _require_ssh_access(request)
            raw = body.get("language") if isinstance(body, dict) else None
            language = str(raw or "").strip().lower()
            if language not in _SUPPORTED_LANGUAGES:
                raise HTTPException(
                    400,
                    _t("不支持的语言", _resolve_lang(request)),
                )
            _save_bridge_language(language)
            return {"language": language}

        @router.get("/ssh/credential")
        async def ssh_credential(request: Request):
            """按需下发凭据。

            不依赖核心中间件的鉴权：这里返回私钥或登录密码，必须自己校验访问策略。
            """
            _require_ssh_access(request)
            return JSONResponse(
                _ssh_credential(_resolve_lang(request)),
                headers={"Cache-Control": "no-store"},
            )

        @router.websocket("/ssh")
        async def ssh_relay(websocket: WebSocket):
            """二进制帧中继到设置里的 host:port。

            **AuthMiddleware 看不到 WebSocket 连接**，因此 token 必须在这里校验。
            只连设置里的目标，不接受客户端指定主机；并发数受限。
            """
            global _ssh_active_connections  # pylint: disable=global-statement
            token = _ws_token(websocket)

            async def reject(code: int, reason: str) -> None:
                """先完成握手再关闭。

                Starlette 在 ``accept()`` 之前 `close()` 会变成 HTTP 403，客户端分不清
                「没登录」「没配置」与「连不上」。先 accept 再发关闭帧，才能把原因带给客户端。
                """
                await websocket.accept()
                await websocket.close(code=code, reason=reason)

            client_host = websocket.client.host if websocket.client else None
            if not _ssh_access_allowed(
                token=token,
                client_host=client_host,
                headers=websocket.headers,
            ):
                await reject(1008, "unauthorized")
                return
            data = _load_ssh_settings()
            host = str(data.get("host", "")).strip()
            try:
                port = int(data.get("port", 22) or 22)
            except (TypeError, ValueError):
                port = 22
            if not host or not str(data.get("user", "")).strip():
                await reject(1008, "not configured")
                return
            if _ssh_active_connections >= SSH_MAX_CONNECTIONS:
                await reject(1013, "busy")
                return

            await websocket.accept()
            _ssh_active_connections += 1
            writer = None
            logger.info("SSH relay connected target=%s:%s", host, port)
            try:
                try:
                    reader, writer = await asyncio.open_connection(host, port)
                except OSError:
                    logger.warning("SSH relay target unreachable target=%s:%s", host, port)
                    await websocket.close(code=1011, reason="target unreachable")
                    return

                await _pipe_ws_tcp(websocket, reader, writer)
            finally:
                if writer is not None:
                    writer.close()
                    try:
                        await writer.wait_closed()
                    except Exception:  # pylint: disable=broad-except
                        pass
                _ssh_active_connections -= 1
                try:
                    await websocket.close()
                except Exception:  # pylint: disable=broad-except
                    pass
                logger.info("SSH relay disconnected target=%s:%s", host, port)

        @router.post("/pairing/tokens")
        async def issue_pairing_token(request: Request, body: dict):
            """签发一枚移动端访问令牌，并给出二维码载荷与图片。

            令牌是**凭据**：不回显在列表里，不进日志。二维码等于把这枚令牌画在屏幕上，
            页面必须提示不要外传。名称、别名与反代凭据只进二维码，不落登记表：
            它们要么属于展示信息，要么本身就是凭据。

            ``token_only`` 为真时只签发令牌：载荷退化为 ``v=1&token=…``，
            地址、名称、别名与反代凭据一律忽略，摘要里的地址条数为 0。
            """
            lang = _resolve_lang(request)
            username = _require_pairing_access(request)
            if not _pairing_auth_enabled():
                # 服务端未启用登录时令牌不会被执行链校验，签了也没有意义。
                raise HTTPException(409, "Authentication is not enabled")
            try:
                spec = _validate_pairing_request(body, lang)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

            from qwenpaw.app.auth import create_token

            # 正数按秒计；0 走固定到期日的「长期」。
            if spec["days"]:
                expiry_seconds = spec["days"] * 24 * 3600
                token = create_token(username, expiry_seconds)
            else:
                expiry_seconds = 0
                token = _create_long_token(username)
            exp, jti = _token_claims(token)
            if not jti:
                raise HTTPException(
                    500,
                    _t("服务端生成的令牌缺少 jti，无法登记", lang),
                )

            # 总长校验放在登记之前：超限的码扫不出来，令牌也不该留在列表里。
            payload = _pair_payload(
                spec["addresses"],
                token,
                name=spec["name"],
                aliases=spec["aliases"],
                basic_user=spec["basic_user"],
                basic_password=spec["basic_password"],
                token_only=spec["token_only"],
                tunnels=spec["tunnels"],
            )
            limit_error = _pairing_payload_limit_error(payload, lang)
            if limit_error:
                raise HTTPException(400, limit_error)

            now = int(time.time())
            data = _load_pairing()
            data["items"][jti] = {
                "label": spec["label"],
                "username": username,
                "issued_at": now,
                "expires_at": exp or (now + expiry_seconds),
                "revoked": False,
            }
            _save_pairing(data)
            logger.info(
                "pairing token issued jti=%s user=%s label=%s token_only=%s "
                "address_count=%s tunnel_count=%s has_credentials=%s",
                jti,
                username,
                spec["label"],
                spec["token_only"],
                len(spec["addresses"]),
                len(spec["tunnels"]),
                bool(spec["basic_user"]),
            )
            try:
                image = _pair_qrcode_image(payload)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("pairing qrcode generation failed: %s", exc)
                image = ""
            return JSONResponse(
                {
                    "token": token,
                    "jti": jti,
                    "username": username,
                    "issued_at": now,
                    "expires_at": data["items"][jti]["expires_at"],
                    "payload": payload,
                    "qrcode_img": image,
                    # 摘要：名称与地址条数便于确认生成的到底是什么，密码永不回显。
                    # 仅令牌模式的 address_count 恒为 0，客户端据此显示「仅令牌」。
                    "name": spec["name"],
                    "address_count": len(spec["addresses"]),
                    "tunnel_count": len(spec["tunnels"]),
                    "has_credentials": bool(spec["basic_user"]),
                    "token_only": spec["token_only"],
                },
                headers={"Cache-Control": "no-store"},
            )

        @router.get("/pairing/tokens")
        async def list_pairing_tokens(request: Request):
            """已签发的令牌。只回元数据，**不回令牌原文**。"""
            _require_pairing_access(request)
            if not _pairing_auth_enabled():
                return JSONResponse(
                    {"items": []},
                    headers={"Cache-Control": "no-store"},
                )
            data = _load_pairing()
            items = [
                {"jti": jti, **_pairing_item_view(item)}
                for jti, item in sorted(
                    data["items"].items(),
                    key=lambda kv: int(kv[1].get("issued_at", 0) or 0),
                    reverse=True,
                )
            ]
            return JSONResponse(
                {"items": items},
                headers={"Cache-Control": "no-store"},
            )

        @router.post("/pairing/tokens/{jti}/revoke")
        async def revoke_pairing_token(request: Request, jti: str):
            """按 jti 吊销。

            核心没有「按 jti 吊销」的公开接口，这里直接用吊销表；失败时仍把本地记录
            标为已吊销，界面据此提示「该令牌将在到期时间失效」。
            """
            _require_pairing_access(request)
            data = _load_pairing()
            item = data["items"].get(jti)
            if not item:
                raise HTTPException(
                    404,
                    _t("未找到该令牌", _resolve_lang(request)),
                )
            applied = _core_revoke_jti(jti, int(item.get("expires_at", 0) or 0))
            item["revoked"] = True
            _save_pairing(data)
            logger.info("pairing token revoked jti=%s immediate=%s", jti, applied)
            return JSONResponse(
                {"revoked": True, "immediate": applied},
                headers={"Cache-Control": "no-store"},
            )

        @router.patch("/pairing/tokens/{jti}")
        async def rename_pairing_token(request: Request, jti: str, body: dict):
            """改名。只改登记表里的标签，令牌本身不受影响。"""
            _require_pairing_access(request)
            data = _load_pairing()
            try:
                label = _rename_pairing_item(
                    data,
                    jti,
                    str(body.get("label", "")),
                    _resolve_lang(request),
                )
            except PairingEditError as exc:
                raise HTTPException(exc.status, exc.detail) from exc
            _save_pairing(data)
            return JSONResponse(
                {"renamed": True, "label": label},
                headers={"Cache-Control": "no-store"},
            )

        @router.delete("/pairing/tokens/{jti}")
        async def delete_pairing_token(request: Request, jti: str):
            """删除登记条目。只允许删除已吊销的令牌。"""
            _require_pairing_access(request)
            data = _load_pairing()
            try:
                _delete_pairing_item(data, jti, _resolve_lang(request))
            except PairingEditError as exc:
                raise HTTPException(exc.status, exc.detail) from exc
            _save_pairing(data)
            return JSONResponse(
                {"deleted": True},
                headers={"Cache-Control": "no-store"},
            )

        router.include_router(_agent_data_router())
        router.include_router(_plugin_data_router())
        router.include_router(_data_router())
        router.include_router(_relay_router())
        router.include_router(_plugin_config_router())
        router.include_router(_portability_router())
        # 版本读 manifest，与 /info 的 plugin_version 同源。
        plugin_version = str(api.manifest.get("version", ""))
        router.include_router(_update_router(plugin_version))

        @router.get("/openapi.json")
        async def openapi_document(request: Request):
            """本插件的 OpenAPI 文档。

            与核心的 ``/openapi.json`` 无关；后者默认关闭，且不会包含插件路由。
            要求登录或受信任来源，避免把内部端点形状暴露给公网匿名请求。
            """
            _require_ssh_access(request)
            cached = _openapi_cache.get(plugin_version)
            if cached is None:
                cached = _build_openapi_document(router, plugin_version)
                _openapi_cache[plugin_version] = cached
            return JSONResponse(cached, headers={"Cache-Control": "no-store"})

        api.register_http_router(router, prefix=ROUTE_PREFIX)
        # 更新检查的定时任务挂在插件生命周期上。热重载会重新执行本模块：
        # 卸载时 registry 先跑一次 shutdown hook 取消旧任务，新模块再起新任务，
        # 因此不会出现两个循环同时写状态文件。
        register_startup = getattr(api, "register_startup_hook", None)
        register_shutdown = getattr(api, "register_shutdown_hook", None)
        if register_startup and register_shutdown:
            register_startup(
                hook_name="qwenpaw_node_bridge_update",
                callback=lambda: _start_update_loop(plugin_version),
                priority=60,
            )
            register_shutdown(
                hook_name="qwenpaw_node_bridge_update",
                callback=_stop_update_loop,
                priority=60,
            )
        else:
            logger.warning(
                "[update] server has no lifecycle hooks; scheduled checks disabled",
            )
        logger.info(
            "qwenpaw-node-bridge registered at %s (protocol=%s)",
            ROUTE_PREFIX,
            PROTOCOL_VERSION,
        )


plugin = BridgePlugin()

# 变更记录

本文件记录 QwenPaw Node Bridge 的版本变化。每个 tag 对应本文件顶部第一个 `##` 小节，发布工作流会把该节内容写入 GitHub Release 正文。

## v1.1.0 — 2026-12-23

本版为端内插件提供可选的 Bridge 数据备份与同步端点。

### 配对码

- 移除 `pairing_v3` 能力：配对码不再携带 SSH 隧道条目，只输出直连 `addr`/`alias`。
  旧码里的 `ai`/`tun`/`tpass` 由新客户端按未知键忽略并降级为直连地址。
- 配对面板去掉「SSH 隧道」行与隧道密码提示；`protocol_version` 与码内 `v` 仍为 1。

### 插件数据

- 新增 `plugin_data` capability，`protocol_version` 仍为 1，旧客户端忽略该能力即可。
- 新增端点（前缀 `/api/plugins/qwenpaw-node-bridge/plugin-data`）：
  - `GET /`：列出当前智能体的 `agent` 作用域数据与 `global` 数据摘要 `{version, items:[{plugin_id, scope, size, etag, updated_at}]}`。
  - `GET /{plugin_id}?scope=agent|global`：返回原始字节（`application/octet-stream`），带基于 sha256 的 `ETag` 与 `Cache-Control: no-store`；不存在时返回结构化 404 `{code:"plugin_data_not_found", message}`。
  - `PUT /{plugin_id}?scope=agent|global`：接收原始字节，单插件上限 16 MiB；更新已有数据必须携带匹配的 `If-Match`，否则 412 `plugin_data_etag_mismatch`；新建可用 `If-None-Match: *`。单个作用域总量上限 64 MiB、插件数上限 200，超限 413 `quota_exceeded`。
  - `DELETE /{plugin_id}?scope=agent|global`：删除数据，返回 `{deleted}`。
- `agent` 作用域按 `X-Agent-Id` 隔离，缺失时返回 400 `agent_id_required`；`global` 作用域不带智能体。数据按 `plugin_data/<sha256(agent_id) 前 32 位>/<plugin_id>` 与 `plugin_data/_global/<plugin_id>` 保存，目录 0700、文件 0600，临时文件加 `os.replace` 原子替换。
- 所有端点沿用敏感端点访问策略；错误文案提供中英文。

### 数据存储

- 新增 `GET /data`：统一列出智能体数据与插件数据 `{version, kinds, items:[{kind, id, label, size, updated_at, ...}]}`，插件条目另带 `plugin_id`、`scope` 与 `agent_id`；删除仍走既有的 `DELETE /agent-data/{id}` 与 `DELETE /plugin-data/{id}?scope=…`。
- 插件数据 `PUT` 的 meta 追加 `agent_id`；旧数据按 `load_config().agents.profiles` 的 id 反查目录 digest，归属不明的旧目录不展示。
- Bridge 设置页的「智能体数据」块升级为「数据存储」，支持按类型与插件筛选。

### 插件配置读取

- 新增 `plugin_config` capability 与 `GET /plugin-config/{plugin_id}`：返回服务端 `config.json` 中该插件的配置 `{version, plugin_id, config, configured}`，供客户端插件配置编辑预先填充；沿用敏感端点访问策略，响应 `Cache-Control: no-store`。
- 已安装但从未保存过配置的插件返回 200 与 `config:{}`、`configured:false`，不再返回 404；`config` 已去掉框架键 `enabled`。只有插件目录与配置行都不存在时返回 404 `plugin_config_not_found`。

### OpenAPI 与 TCP 中继

- 新增 `GET /openapi.json`：返回本插件的 OpenAPI 文档，含 HTTP 端点与 `/ssh`、`/relay/{service}` 的 `x-websocket` 扩展；要求登录或受信任来源。
- 新增 `relay` capability 与通用 TCP 中继：`GET/PUT /relay/settings` 管理服务（`relay_settings.json`，0600，最多 16 条），`POST /relay/{service}/ticket` 签发 60 秒一次性 ticket，`WS /relay/{service}` 以二进制帧转发到配置的 `host:port`；并发上限 8。
- 中继条目支持单条增删改查：`GET/POST /relay/services` 与 `GET/PUT/DELETE /relay/services/{service}`，请求体使用 Pydantic 模型，字段与校验规则同时出现在 OpenAPI 文档里；整表 `PUT /relay/settings` 保留。
- Bridge 设置页新增「TCP 中继」块；设置页的段落说明、配置状态与字段标题改回默认文字颜色，灰色只保留给字段提示、加载中与空态。

### 移除

- 移除离线推送（`push` capability 与推送 channel）：配套插件的职责是服务 QwenPaw Node 本身。
- 移除浏览器控制链路诊断（`browser` capability 与 `/browser/*` 端点）：客户端对应页面已删除。插件日志的脱敏与尾部读取保留。

## v1.0.2 — 2026-12-19

本版为 QwenPaw Node 的智能体本地数据增加按智能体保存与服务端下发能力，并在关于页补充更新入口。

### 智能体本地数据

- 新增 `agent_data` capability，`protocol_version` 仍为 1，旧客户端忽略该能力即可。
- 新增端点（前缀 `/api/plugins/qwenpaw-node-bridge/agent-data`）：
  - `GET /`：列出已保存的智能体数据摘要 `{version, agents:[{agent_id, size, sha256, updated_at}]}`。
  - `PUT /{agent_id}`：接收原始 zip 数据包，按智能体校验后原子保存到插件数据目录的 `agent_data/<sha256(agent_id) 前 32 位>/bundle.zip`，目录 0700、文件 0600，单包上限 64 MiB。
  - `GET /{agent_id}`：下载该智能体的 zip 数据包，返回 `Content-Length`、`ETag` 与 `Cache-Control: no-store`；不存在时返回结构化 404 `{code:"agent_data_not_found", message}`。
  - `DELETE /{agent_id}`：删除该智能体的数据，返回 `{deleted}`。
- 所有端点沿用敏感端点访问策略；错误文案提供中英文，日志只记录智能体 id 与大小。
- Bridge 设置页新增「智能体数据」块，可查看各智能体保存的数据大小与更新时间，刷新并确认删除。

### 关于页更新入口

- 关于页新增「前往更新」与「复制下载链接」两个按钮：前者复制最新发布包链接并跳转到 `/settings/marketplace?tab=plugins`，后者只复制链接；剪贴板不可用时给出提示，跳转不因复制失败而中断。

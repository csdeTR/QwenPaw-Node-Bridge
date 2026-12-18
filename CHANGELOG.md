# 变更记录

本文件记录 QwenPaw Node Bridge 的版本变化。每个 tag 对应本文件顶部第一个 `##` 小节，发布工作流会把该节内容写入 GitHub Release 正文。

## v1.0.2 — 2026-12-19

本版为 QwenPaw Node 的智能体本地数据提供按智能体保存与下发能力，并补上关于页更新入口与发布说明内联。

### 智能体本地数据

- 新增 `agent_data` capability，`protocol_version` 仍为 1，旧客户端忽略该能力即可。
- 新增端点（前缀 `/api/plugins/qwenpaw-node-bridge/agent-data`）：
  - `GET /`：列出已保存的智能体数据摘要 `{version, agents:[{agent_id, size, sha256, updated_at}]}`。
  - `PUT /{agent_id}`：接收原始 zip 数据包，按智能体校验后原子保存到插件数据目录的 `agent_data/<sha256(agent_id)>/bundle.zip`，目录 0700、文件 0600，单包上限 64 MiB。
  - `GET /{agent_id}`：下载该智能体的 zip 数据包，返回 `Content-Length`、`ETag` 与 `Cache-Control: no-store`；不存在时返回结构化 404 `{code:"agent_data_not_found", message}`。
  - `DELETE /{agent_id}`：删除该智能体的数据，返回 `{deleted}`。
- 所有端点沿用敏感端点访问策略；错误文案提供中英文，日志只记录智能体 id 与大小。
- Bridge 设置页新增「智能体数据」块，可查看各智能体保存的数据大小与更新时间，刷新并确认删除。

### 关于页更新入口

- 关于页新增「前往更新」与「复制下载链接」两个按钮：前者复制最新发布包链接并跳转到 `/settings/marketplace?tab=plugins`，后者只复制链接；剪贴板不可用时降级尝试并给出提示，跳转不因复制失败而中断。

### 发布说明

- 新增本文件，发布工作流从第一个 `## <tag>` 小节提取 Release 正文并附上安装包与校验和说明，不再只留下 changelog 超链接；保留自动生成的完整变更对比链接。

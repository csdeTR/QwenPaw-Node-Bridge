# QwenPaw Node Bridge

**简体中文** | [English](README.en.md)

[QwenPaw Node](https://github.com/csdeTR/QwenPaw-Node) 的配套插件，为客户端补上核心 API 没有提供的能力。

插件与客户端是两个独立仓库，版本号各自编号，与客户端版本不一一对应。两端之间的接口约定见 QwenPaw Node 仓库的 [协议文档](https://github.com/csdeTR/QwenPaw-Node/blob/master/docs/protocol.md)，版本变化见本仓库的 [变更记录](https://github.com/csdeTR/QwenPaw-Node-Bridge/blob/master/CHANGELOG.md)。安装、设置与设备配对的完整说明见[在线文档](https://csdetr.github.io/QwenPaw-Node/bridge)。

当前能力包括全文检索、事件流推送、portability 导入转发、数据存储、插件配置读取、SSH 中继、通用 TCP 中继、设备配对（含配对码扩展）、更新检查、OpenAPI 文档与 Bridge 语言设置。

仓库同时维护在 [GitHub](https://github.com/csdeTR/QwenPaw-Node-Bridge) 与 [Gitee](https://gitee.com/csdetr/QwenPaw-Node-Bridge)，两个平台的发行版同步更新。

## 快速开始

在 QwenPaw Web 控制台的「插件」页填入下面的地址即可安装，GitHub 与 Gitee 任选其一：

GitHub：

```
https://github.com/csdeTR/QwenPaw-Node-Bridge/releases/latest/download/qwenpaw-node-bridge.zip
```

Gitee：

```
https://gitee.com/csdetr/QwenPaw-Node-Bridge/releases/download/latest/qwenpaw-node-bridge.zip
```

也可以在命令行安装：

```bash
~/.qwenpaw/venv/bin/qwenpaw plugin install \
  https://gitee.com/csdetr/QwenPaw-Node-Bridge/releases/download/latest/qwenpaw-node-bridge.zip
```

`2.3.0.post1` 的 `plugin install` 只接受解压后的目录，不接受 zip；遇到安装报错时先解压，再对目录执行 `plugin install`。

安装后重启服务端，请求自述端点确认：

```bash
curl -s http://127.0.0.1:8088/api/plugins/qwenpaw-node-bridge/info
```

```json
{"plugin_version":"1.1.0","protocol_version":1,
 "server_version":"2.2.2.post1",
 "capabilities":["info","search","sse","portability","ssh","pairing","update","pairing_v2","pairing_v3","agent_data","plugin_data","plugin_config","relay"]}
```

返回 404 表示未安装；返回 401 只表示服务端开启了登录而请求没有携带令牌，不代表插件不存在。插件加载需要数秒，安装后立刻请求可能仍是 404，稍等片刻再试。

## 从源码打包

从源码打包时，在仓库根目录执行（`plugin validate` 接受目录，不是 zip）：

```bash
zip -r -X qwenpaw-node-bridge.zip plugin.json backend ui README.md \
  -x 'backend/__pycache__/*' 'backend/tests/*'
sha256sum qwenpaw-node-bridge.zip > SHA256SUMS
~/.qwenpaw/venv/bin/qwenpaw plugin validate .
~/.qwenpaw/venv/bin/qwenpaw plugin install .
```

正式发版由 tag 触发的 `.github/workflows/release.yml` 自动打包 zip 并生成 `SHA256SUMS`。

## 许可

本仓库代码按 [MIT 许可](LICENSE)发布，可自由使用、修改与分发，需保留版权声明。

插件运行时依赖 QwenPaw 服务端。本项目为非官方项目，与 QwenPaw 的开发团队没有隶属关系；QwenPaw 的名称与标识归其所有者，此处仅用于说明用途。

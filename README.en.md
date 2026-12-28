# QwenPaw Node Bridge

[简体中文](README.md) | **English**

**English translation. If anything differs, the Chinese [README.md](README.md) is authoritative.**

A companion plugin for [QwenPaw Node](https://github.com/csdeTR/QwenPaw-Node) that fills in capabilities not provided by the core API.

The plugin and the client are two independent repositories with separate versioning that does not correspond one-to-one to the client. The interface contract is described in the [protocol document](https://github.com/csdeTR/QwenPaw-Node/blob/master/docs/protocol.md) in the QwenPaw Node repository, and version changes are listed in this repository's [changelog](https://github.com/csdeTR/QwenPaw-Node-Bridge/blob/master/CHANGELOG.md). Installation, settings and device pairing are described in the [online documentation](https://csdetr.github.io/QwenPaw-Node/bridge) (Simplified Chinese).

Current capabilities include full-text search, event streams, portability import forwarding, data storage, plugin config reading, SSH relay, generic TCP relay, device pairing (including pairing code extensions), update checks, OpenAPI documentation, and Bridge language settings.

The repository is maintained on both [GitHub](https://github.com/csdeTR/QwenPaw-Node-Bridge) and [Gitee](https://gitee.com/csdetr/QwenPaw-Node-Bridge), with releases published to both platforms.

## Quick start

Paste one of the following URLs into the QwenPaw Web Console's Plugins page to install (choose GitHub or Gitee):

GitHub:

```
https://github.com/csdeTR/QwenPaw-Node-Bridge/releases/latest/download/qwenpaw-node-bridge.zip
```

Gitee:

```
https://gitee.com/csdetr/QwenPaw-Node-Bridge/releases/download/latest/qwenpaw-node-bridge.zip
```

Or install from the command line:

```bash
~/.qwenpaw/venv/bin/qwenpaw plugin install \
  https://gitee.com/csdetr/QwenPaw-Node-Bridge/releases/download/latest/qwenpaw-node-bridge.zip
```

On server version `2.3.0.post1`, `plugin install` only accepts an extracted directory, not a zip; if installation fails, extract the archive first and then run `plugin install` against the directory.

After installation, restart the server and check the manifest endpoint:

```bash
curl -s http://127.0.0.1:8088/api/plugins/qwenpaw-node-bridge/info
```

```json
{"plugin_version":"1.0.2","protocol_version":1,
 "server_version":"2.2.2.post1",
 "capabilities":["info","search","sse","portability","ssh","pairing","update","pairing_v2","pairing_v3","agent_data","plugin_data","plugin_config","relay"]}
```

A 404 means the plugin is not installed; a 401 only means the server has login enabled and the request carried no token, not that the plugin is missing. The plugin takes a few seconds to load, so an immediate request after installation may still return 404; retry after a moment.

## Build from source

To build from source, run the following in the repository root (`plugin validate` expects a directory, not a zip):

```bash
zip -r -X qwenpaw-node-bridge.zip plugin.json backend ui README.md \
  -x 'backend/__pycache__/*' 'backend/tests/*'
sha256sum qwenpaw-node-bridge.zip > SHA256SUMS
~/.qwenpaw/venv/bin/qwenpaw plugin validate .
~/.qwenpaw/venv/bin/qwenpaw plugin install .
```

Official releases are packaged into a zip with `SHA256SUMS` by `.github/workflows/release.yml` when a tag is pushed.

## License

This repository is released under the [MIT License](LICENSE); you may use, modify, and distribute it freely provided the copyright notice is retained.

The plugin requires a QwenPaw server at runtime. This is an unofficial project and is not affiliated with the QwenPaw development team; the QwenPaw name and logo belong to their owner and are used here for identification only.

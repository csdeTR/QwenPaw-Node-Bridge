// QwenPaw Node Bridge 的 SSH 设置面板。
//
// 这个文件由 Console 通过 /api/frontend_plugin/... 直接动态 import，没有构建步骤，
// 因此只能写普通 ESM 与 React.createElement，不能写 JSX。
// 宿主注入 window.QwenPaw.host：React、antd、getApiUrl、getApiToken。
const host = window.QwenPaw.host;
const React = host.React;
const antd = host.antd;

// 翻译表按功能分节，键一律是**中文原文**，调用点只写字面量。
// 单文件、无构建步骤，所以译文只能放在本文件顶部；没有相对 import 可用。
// 新增语言时加一节 EN_* 同形的词典，并在 TRANSLATIONS 里合并。

const EN_COMMON = {
  "保存": "Save",
  "取消": "Cancel",
  "删除": "Delete",
  "刷新": "Refresh",
  "添加": "Add",
  "未知": "Unknown",
  "读取中…": "Loading…",
  "未命名": "Untitled",
  "正在读取设置…": "Loading settings…",
};

const EN_PAIRING = {
  "设备配对": "Device pairing",
  "签发手机端登录用的访问令牌，并显示可直接扫描的二维码。":
    "Issue an access token for the phone and show a scannable QR code.",
  "二维码等同于凭据，请勿截图外传。":
    "The QR code is a credential; do not screenshot or share it.",
  "令牌在生成时显示一次，关闭后无法再次查看。服务端开启反向代理的 Basic 验证时，令牌会随请求出现在访问日志中。":
    "The token is shown once and cannot be viewed again. When the server enforces reverse proxy Basic auth, the token appears in access logs with each request.",
  "反代密码与隧道密码会随二维码一起出现，等同凭据。":
    "The reverse proxy password and tunnel password are included in the QR code and are credentials.",
  "有效期": "Validity",
  "到期后需要重新生成。长期令牌不会自动失效，泄露风险最高。":
    "Regenerate after expiry. A long-lived token never expires and carries the highest leak risk.",
  "7 天": "7 days",
  "30 天": "30 days",
  "90 天": "90 days",
  "长期": "Long-lived",
  "服务器地址": "Server addresses",
  "第一条为默认地址；未写协议时按 http 处理，公网地址请写 https://。":
    "The first address is the default; a missing scheme is treated as http, use https:// for public addresses.",
  "服务器名称（可选）": "Server name (optional)",
  "将作为 QwenPaw Node 的实例名称，留空则显示地址":
    "Used as the QwenPaw Node instance name; when empty, the address is shown.",
  "例如：家庭服务器": "For example: home server",
  "别名（可选）": "Alias (optional)",
  "添加地址": "Add address",
  "地址最多 8 条": "At most 8 addresses",
  "直连": "Direct",
  "SSH 隧道": "SSH tunnel",
  "添加隧道": "Add tunnel",
  "隧道最多 3 条": "At most 3 tunnels",
  "隧道主机地址，例如 10.10.0.211":
    "Tunnel host, for example 10.10.0.211",
  "至少填写一个直连地址或 SSH 隧道":
    "Enter at least one direct address or SSH tunnel",
  "隧道主机地址与用户名都必须填写":
    "Both the tunnel host and the username are required",
  "密码认证的隧道需要填写登录密码":
    "Password-authenticated tunnels require a login password",
  "私钥不会写进二维码，扫码后由手机选择本机私钥。":
    "Private keys are never written into the QR code; the phone selects a local key after scanning.",
  "隧道标签（可选）": "Tunnel label (optional)",
  "隧道条数": "Tunnels",
  "填入当前 console 地址": "Use current console address",
  "手机无法访问 localhost 地址，除非通过端口转发":
    "Phones cannot reach a localhost address unless the port is forwarded",
  "仍然使用": "Use anyway",
  "反向代理验证": "Reverse proxy authentication",
  "仅当 nginx/openresty 开启 Basic 验证时需要填写":
    "Required only when nginx or openresty enforces Basic authentication",
  "账号": "Account",
  "密码": "Password",
  "密码随二维码一起下发，不会回显，也不会写进日志。":
    "The password travels in the QR code and is neither shown again nor written to the log.",
  "开启反向代理验证时，账号与密码都必须填写":
    "When reverse proxy authentication is enabled, both the account and the password are required",
  "备注（可选）": "Note (optional)",
  "只写进登记表，便于以后辨认是哪台设备。":
    "Stored only in the registry so the device can be recognized later.",
  "例如：主力手机": "For example: primary phone",
  "生成配对码": "Generate pairing code",
  "配对二维码": "Pairing QR code",
  "二维码图片生成失败，请使用下方令牌。":
    "Failed to render the QR image; use the token below.",
  "访问令牌（仅显示一次）": "Access token (shown once)",
  "复制令牌": "Copy token",
  "摘要": "Summary",
  "模式": "Mode",
  "扫码配对": "Scan to pair",
  "仅令牌": "Token only",
  "配对方式": "Pairing mode",
  "扫码配对：在该页面设置连接信息，生成配对码时作为附加数据写入配对二维码，扫码时可一键填入":
    "Scan to pair: set the connection details on this page; they are written into the pairing QR code and filled in with one scan.",
  "仅令牌：二维码仅包含访问令牌，适合手动填写数据或更新访问令牌时使用":
    "Token only: the QR code contains just the access token, for entering details manually or updating a token.",
  "名称": "Name",
  "地址条数": "Addresses",
  "含反向代理凭据": "Reverse proxy credentials",
  "是": "Yes",
  "否": "No",
  "已签发的令牌": "Issued tokens",
  "暂无记录。服务端未启用 Web 登录时不会签发令牌。":
    "No records yet. Tokens are not issued while the server has Web sign-in disabled.",
  "到期：{date} · 签发：{issued}": "Expires: {date} · Issued: {issued}",
  " · 已吊销": " · Revoked",
  "已吊销": "Revoked",
  "改名": "Rename",
  "吊销": "Revoke",
  "至少填写一个服务器地址": "Enter at least one server address",
  "已吊销该令牌": "Token revoked",
  "名称已更新": "Name updated",
  "已删除该条目": "Entry deleted",
  "令牌已复制": "Token copied",
  "复制失败，请手动选择文本": "Copy failed; select the text manually",
  "当前浏览器不支持自动复制，请手动选择文本":
    "This browser cannot copy automatically; select the text manually",
};

const EN_SSH = {
  "SSH 中继": "SSH relay",
  "配置手机端「Bridge 中继」使用的 SSH 目标。":
    "Configure the SSH target used by the phone's Bridge relay.",
  "SSH 设置已保存": "SSH settings saved",
  "主机地址不能为空": "The host address cannot be empty",
  "用户名不能为空": "The username cannot be empty",
  "密钥认证需要填写服务端私钥路径":
    "Key authentication requires a private key path on the server",
  "当前页面使用 HTTP": "This page uses HTTP",
  "私钥与口令会在明文链路上传输。请改用 HTTPS，或只在可信网络内进行配置。":
    "The private key and passphrase travel over a plaintext link. Use HTTPS, or configure only on a trusted network.",
  "保存后手机端可经配套插件中继到该目标。敏感内容只在客户端通过域名或非 10/172/192 内网地址访问、可能暴露在公网，并且未开启 Web 登录认证、未配置 SSL/HTTPS 时受限；私有内网地址、同时开启登录认证与 HTTPS 的地址，以及「受信任的连接」中的地址都不设限。":
    "After saving, the phone can relay to this target through the plugin. Sensitive content is restricted only when the client reaches the server via a domain or an unusual private address (not 10/172/192), the server may be exposed publicly, and Web sign-in plus SSL/HTTPS are both off. Private addresses, addresses with both sign-in and HTTPS, and trusted connections are never restricted.",
  "主机地址": "Host address",
  "默认 127.0.0.1；填其它主机即表示允许中继到该主机。":
    "Defaults to 127.0.0.1; another host means relaying to that host is allowed.",
  "端口": "Port",
  "用户名": "Username",
  "例如 csdetr": "For example csdetr",
  "认证方式": "Authentication",
  "密钥": "Key",
  "私钥来源": "Private key source",
  "优先使用服务端已有路径，避免在插件目录里多留一份私钥。":
    "Prefer a path that already exists on the server to avoid keeping another copy of the key in the plugin directory.",
  "服务端已有路径": "Existing server path",
  "粘贴私钥": "Paste private key",
  "私钥路径": "Private key path",
  "当前私钥已配置": "A private key is configured",
  "例如 ~/.ssh/id_ed25519": "For example ~/.ssh/id_ed25519",
  "私钥内容": "Private key content",
  "留空表示不修改。粘贴方式会以 0600 权限写入插件数据目录。":
    "Leave blank to keep the current key. Pasted keys are written to the plugin data directory with 0600 permissions.",
  "私钥口令": "Key passphrase",
  "当前口令已配置": "A passphrase is configured",
  "留空表示不修改。": "Leave blank to keep the current value.",
  "已配置": "Configured",
  "未配置": "Not configured",
  "登录密码": "Login password",
  "当前密码已配置": "A password is configured",
  "留空表示不修改。保存后不会回显。":
    "Leave blank to keep the current password. It is never shown again after saving.",
  "目标已配置：{target}": "Target configured: {target}",
  "目标尚未配置。": "The target is not configured yet.",
  "（未填用户名）": "(no username)",
};

const EN_TRUSTED = {
  "受信任的连接": "Trusted connections",
  "与 App 侧配合，决定哪些地址可以下发 SSH 凭据、配对令牌等敏感内容。":
    "Works with the app to decide which addresses may receive sensitive content such as SSH credentials and pairing tokens.",
  "读取受信任的连接失败": "Failed to load trusted connections",
  "保存受信任的连接失败": "Failed to save trusted connections",
  "受信任的连接已保存": "Trusted connections saved",
  "地址不能为空": "The address cannot be empty",
  "该地址已在列表中": "That address is already in the list",
  "App 与 Bridge 两侧都要添加同一地址":
    "Add the same address on both the app and the Bridge",
  "敏感下发是否受限取决于访问方式：开启「Web 登录认证」时，只有携带有效令牌的请求才能通过；未开启认证时，来自私有、回环或组网网段的请求可通过，请求 Host 命中「受信任的连接」的地址也可通过。其余来自公网或无法确认来源的请求会被限制。「受信任的连接」应当用于手动授权私有网络环境的地址，而非作为绕过 QwenPaw Node 安全防护的便利选项。":
    "Sensitive delivery depends only on how the client connects: with Web sign-in enabled, only requests carrying a valid token are allowed; with sign-in disabled, requests from private, loopback or overlay networks are allowed, as are requests whose Host matches a trusted connection. All other requests from the public internet or from unverifiable sources are restricted. Trusted connections are meant to authorize addresses in private networks manually, not as a shortcut around QwenPaw Node's protections.",
  "地址或域名，例如 mynas.easytier.top":
    "Address or domain, for example mynas.easytier.top",
  "还没有添加受信任的连接": "No trusted connections yet",
};

const EN_LOGS = {
  "插件日志": "Plugin log",
  "查看设置变更、SSH 连接与修复动作的最近记录；内容已在服务端脱敏。":
    "Recent settings changes, SSH connections and repair actions; redacted on the server.",
  "1 小时": "1 hour",
  "24 小时": "24 hours",
  "全部": "All",
  "设置": "Settings",
  "配对": "Pairing",
  "更新": "Update",
  "其他": "Other",
  "显示 {visible} / {total} 行": "Showing {visible} / {total} lines",
  "（已截断）": " (truncated)",
  "关键词": "Keyword",
  "当前筛选条件下没有日志。": "No log lines match the current filters.",
  "暂无日志。": "No log lines yet.",
};

const EN_UPDATE = {
  "更新检查设置已保存": "Update check settings saved",
  "发现新版本 {version}": "New version {version} available",
  "发现新版本 {version}，": "Version {version} is available, ",
  "已是最新版本": "Up to date",
  "已是最新版本（最新 {version}）": "Up to date (latest {version})",
  "QwenPaw Node Bridge 有新版本 {version}，可在「关于」块查看":
    "QwenPaw Node Bridge {version} is available; see the About block",
  "检查时间必须是 HH:MM 格式，例如 09:00":
    "The check time must be HH:MM, for example 09:00",
};

const EN_LANGUAGE = {
  "语言": "Language",
  "设置 Bridge 设置页与后端提示使用的语言。":
    "Set the language used by the Bridge settings page and backend messages.",
  "读取语言设置失败": "Failed to load the language setting",
  "保存语言设置失败": "Failed to save the language setting",
  "语言设置已保存": "Language setting saved",
  "语言只影响 Bridge 自己的提示与设置页，不改变 QwenPaw 控制台的语言。":
    "The language only affects the Bridge's own messages and settings page, not the QwenPaw console.",
};

const EN_DATA_STORAGE = {
  "数据存储": "Data storage",
  "查看 Bridge 保存的智能体数据与插件数据。":
    "View agent data and plugin data saved by the Bridge.",
  "读取数据存储失败": "Failed to load data storage",
  "还没有保存任何数据": "No data has been saved yet",
  "当前筛选条件下没有数据": "No data matches the current filter",
  "全部类型": "All types",
  "全部插件": "All plugins",
  "智能体数据": "Agent data",
  "插件数据": "Plugin data",
  "删除智能体数据": "Delete agent data",
  "删除插件数据": "Delete plugin data",
  "将删除 {agent} 在服务端保存的本地数据。":
    "This will delete the local data saved on the server for {agent}.",
  "将删除插件 {plugin} 在服务端保存的数据。":
    "This will delete the data saved on the server for plugin {plugin}.",
  "已删除智能体数据": "Agent data deleted",
  "已删除插件数据": "Plugin data deleted",
  "智能体 {agent}": "Agent {agent}",
  "大小 {size}": "Size {size}",
  "更新于 {time}": "Updated {time}",
};

const EN_RELAY = {
  "TCP 中继": "TCP relay",
  "配置 VNC 等普通 TCP 服务，客户端插件经 WebSocket 转发。":
    "Configure plain TCP services such as VNC; client plugins forward over WebSocket.",
  "客户端插件可通过 OpenAPI 读取本插件的端点，并用一次性 ticket 连接 /relay/{服务名}，把二进制帧转发到这里的 TCP 目标。例如远程桌面插件可把 VNC 画面接到主机。":
    "Client plugins can read this plugin's OpenAPI, connect to /relay/{service} with a one-time ticket and forward binary frames to the TCP target here. For example, a remote desktop plugin can reach the host over VNC.",
  "服务名": "Service name",
  "显示名称": "Display name",
  "添加服务": "Add service",
  "中继设置已保存": "Relay settings saved",
};

const EN_ABOUT = {
  "关于": "About",
  "查看插件与服务端版本，设置每日更新检查。":
    "Plugin and server versions, plus daily update checks.",
  "收起": "Collapse",
  "展开": "Expand",
  "来自 QwenPaw Node Bridge 的设置。每块设置独立保存，改动不会影响其它块。":
    "Settings from QwenPaw Node Bridge. Each block saves independently and does not affect the others.",
  "正在读取版本信息…": "Loading version information…",
  "上次检查失败": "The last check failed",
  "插件版本": "Plugin version",
  "协议版本": "Protocol version",
  "服务端版本": "Server version",
  "仓库": "Repository",
  "最近检查": "Last checked",
  "检查结果": "Check result",
  "查看发行说明": "View release notes",
  "尚未检查": "Not checked yet",
  "自动检查": "Automatic checks",
  "每天在下方时间检查一次；服务在该时间之后启动时，当天会补查一次。":
    "Check once a day at the time below; if the service starts later than that, it catches up once that day.",
  "每日检查时间": "Daily check time",
  "24 小时制，格式 HH:MM，例如 09:00。":
    "24-hour clock, HH:MM, for example 09:00.",
  "Console 提示": "Console notice",
  "打开控制台时，若有新版本会弹一次轻提示。":
    "Show a one-off notice when the console opens and a new version exists.",
  "QwenPaw Node 提示": "QwenPaw Node notice",
  "客户端读取同一份状态，按此开关决定是否提示。":
    "The app reads the same state and decides by this switch whether to notify.",
  "检查更新": "Check for updates",
  "前往更新": "Go to update",
  "复制下载链接": "Copy download link",
  "下载链接已复制": "Download link copied",
  "下载链接已复制，正在前往插件市场":
    "Download link copied; opening the plugin marketplace",
  "复制失败，请手动复制下载链接":
    "Copy failed; copy the download link manually",
  "复制失败，请在插件市场手动粘贴下载链接":
    "Copy failed; paste the download link manually in the plugin marketplace",
};

const TRANSLATIONS = {
  zh: {},
  en: {
    ...EN_COMMON,
    ...EN_PAIRING,
    ...EN_SSH,
    ...EN_TRUSTED,
    ...EN_LOGS,
    ...EN_UPDATE,
    ...EN_LANGUAGE,
    ...EN_DATA_STORAGE,
    ...EN_RELAY,
    ...EN_ABOUT,
  },
};

/** 语言判定：zh* → zh，en* → en，其它回退中文。 */
function currentLang() {
  const lang = String(window.__qwenpawNodeBridgeLang || "zh").toLowerCase();
  if (lang.startsWith("en")) return "en";
  return "zh";
}

function t(text) {
  if (typeof text !== "string" || !text) return text;
  const table = TRANSLATIONS[currentLang()] || {};
  return table[text] || text;
}

/** 翻译 + 占位替换。拼接文案一律走这里：tf("到期：{date}", { date }) */
function tf(text, params) {
  const template = t(text);
  if (!params || typeof template !== "string") return template;
  return template.replace(/\{(\w+)\}/g, (match, key) =>
    Object.prototype.hasOwnProperty.call(params, key) ? String(params[key]) : match,
  );
}

/** 给 antd Select 的 options 过一遍 t()：options 由 antd 直接渲染，不经过 h()。 */
function tl(options) {
  return options.map((option) => ({ ...option, label: t(option.label) }));
}

const LANGUAGE_EVENT = "qwenpaw-node-bridge-language-change";

/** 更新当前语言并通知设置页外壳重渲染。 */
function applyLanguage(language) {
  if (!language) return;
  window.__qwenpawNodeBridgeLang = String(language);
  window.dispatchEvent(new CustomEvent(LANGUAGE_EVENT));
}

// 统一在渲染层翻译：字符串子节点与常见文本属性都过一遍 t()，
// 避免逐条改 100 多处文案，也避免漏掉新增的块。
const TEXT_PROPS = new Set([
  "title",
  "label",
  "description",
  "placeholder",
  "hint",
  "status",
  "message",
  "text",
  "okText",
  "cancelText",
  "content",
  "alt",
]);

const h = (type, props, ...children) => {
  const nextProps = props ? { ...props } : props;
  if (nextProps) {
    for (const key of TEXT_PROPS) {
      if (typeof nextProps[key] === "string") nextProps[key] = t(nextProps[key]);
    }
  }
  const nextChildren = children.map((child) => (typeof child === "string" ? t(child) : child));
  return React.createElement(type, nextProps, ...nextChildren);
};
const { Alert, Button, Card, Divider, Input, InputNumber, Modal, Radio, Select, Space, Switch, Typography, message } = antd;
const Text = Typography.Text;
const Paragraph = Typography.Paragraph;

// 设置菜单图标。宿主对字符串图标只做 <span> 文本渲染，传 React 元素才会按图形画；
// 画一个终端窗口加提示符，和「SSH 中继」这个功能对得上。
function BridgeIcon() {
  return h(
    "svg",
    {
      width: 16,
      height: 16,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: 1.8,
      strokeLinecap: "round",
      strokeLinejoin: "round",
      "aria-hidden": "true",
      style: { display: "block" },
    },
    h("rect", { x: 3, y: 4, width: 18, height: 16, rx: 2.5 }),
    h("path", { d: "M7 10l2.6 2.6L7 15.2" }),
    h("path", { d: "M13 15.4h4" }),
  );
}

// host.getApiUrl 会自行补上 /api 前缀，这里不能再带，否则请求会变成 /api/api/...
const SSH_API_PATH = "/plugins/qwenpaw-node-bridge/ssh/settings";
const PAIRING_API_PATH = "/plugins/qwenpaw-node-bridge/pairing/tokens";
const LOGS_API_PATH = "/plugins/qwenpaw-node-bridge/logs";
const UPDATE_STATUS_PATH = "/plugins/qwenpaw-node-bridge/update/status";
const UPDATE_SETTINGS_PATH = "/plugins/qwenpaw-node-bridge/update/settings";
const UPDATE_CHECK_PATH = "/plugins/qwenpaw-node-bridge/update/check";
const UPDATE_REPO_URL = "https://github.com/csdeTR/QwenPaw-Node-Bridge";
const UPDATE_ZIP_URL =
  "https://github.com/csdeTR/QwenPaw-Node-Bridge/releases/latest/download/qwenpaw-node-bridge.zip";
const MARKETPLACE_PLUGINS_PATH = "/settings/marketplace?tab=plugins";
const AGENT_DATA_PATH = "/plugins/qwenpaw-node-bridge/agent-data";
const DATA_PATH = "/plugins/qwenpaw-node-bridge/data";
const RELAY_SETTINGS_PATH = "/plugins/qwenpaw-node-bridge/relay/settings";
const TRUSTED_ADDRESSES_PATH = "/plugins/qwenpaw-node-bridge/trusted-addresses";
const LANGUAGE_PATH = "/plugins/qwenpaw-node-bridge/language";

async function request(path, method, body, extraHeaders) {
  const headers = Object.assign({}, extraHeaders || {});
  const token = host.getApiToken ? host.getApiToken() : "";
  if (token) headers.Authorization = "Bearer " + token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(host.getApiUrl(path), {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) {
    let detail = text;
    try {
      const parsed = JSON.parse(text);
      detail = parsed.detail || text;
      // 0.5.1 起访问策略错误用 {code, message} 结构返回，别把对象直接当字符串。
      if (detail && typeof detail === "object") {
        detail = detail.message || detail.code || JSON.stringify(detail);
      }
    } catch (_) {
      // 保持原文
    }
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return text ? JSON.parse(text) : {};
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) {
    // 非安全上下文里 clipboard 可能被拒绝，继续尝试降级方案。
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "readonly");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    return ok;
  } catch (_) {
    return false;
  }
}

function Field(props) {
  return h(
    "div",
    { style: { marginBottom: 16 } },
    h("div", { style: { marginBottom: 6, fontWeight: 500 } }, props.label),
    props.status
      ? h(
          Text,
          { strong: true, style: { display: "block", marginBottom: 6, fontSize: 12 } },
          props.status,
        )
      : null,
    props.children,
    props.hint
      ? h(Text, { type: "secondary", style: { display: "block", marginTop: 4, fontSize: 12 } }, props.hint)
      : null,
  );
}

/** TCP 中继：给客户端插件提供 VNC 等普通 TCP 服务的 WebSocket 通道。 */
function RelaySettingsPanel() {
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState("");
  const [services, setServices] = React.useState([]);

  const load = React.useCallback(() => {
    setLoading(true);
    setError("");
    request(RELAY_SETTINGS_PATH, "GET")
      .then((data) => setServices(Array.isArray(data.services) ? data.services : []))
      .catch((err) => setError(String(err.message || err)))
      .finally(() => setLoading(false));
  }, []);

  React.useEffect(() => {
    load();
  }, [load]);

  const update = (index, patch) => {
    setServices((current) =>
      current.map((item, position) => (position === index ? { ...item, ...patch } : item)),
    );
  };

  const add = () => {
    setServices((current) =>
      current.concat({ name: "", host: "127.0.0.1", port: 5900, label: "" }),
    );
  };

  const remove = (index) => {
    setServices((current) => current.filter((_, position) => position !== index));
  };

  async function save() {
    setError("");
    setSaving(true);
    try {
      const data = await request(RELAY_SETTINGS_PATH, "PUT", {
        services: services.map((item) => ({
          name: String(item.name || "").trim(),
          host: String(item.host || "").trim(),
          port: Number(item.port) || 0,
          label: String(item.label || "").trim(),
        })),
      });
      setServices(Array.isArray(data.services) ? data.services : []);
      message.success(t("中继设置已保存"));
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return h("div", null, h(Text, { type: "secondary" }, "正在读取设置…"));
  }

  return h(
    "div",
    null,
    error
      ? h(Alert, {
          type: "error",
          showIcon: true,
          style: { marginBottom: 16 },
          message: error,
        })
      : null,
    h(
      Paragraph,
      null,
      "客户端插件可通过 OpenAPI 读取本插件的端点，并用一次性 ticket 连接 /relay/{服务名}，把二进制帧转发到这里的 TCP 目标。例如远程桌面插件可把 VNC 画面接到主机。",
    ),
    h(
      Space,
      { direction: "vertical", size: 12, style: { width: "100%" } },
      ...services.map((item, index) =>
        h(
          "div",
          {
            key: index,
            style: {
              display: "flex",
              gap: 8,
              alignItems: "flex-end",
              flexWrap: "wrap",
              padding: "8px 12px",
              border: "1px solid rgba(128,128,128,0.25)",
              borderRadius: 8,
            },
          },
          h(
            "div",
            { style: { width: 120 } },
            h("div", { style: { marginBottom: 4, fontSize: 12 } }, t("服务名")),
            h(Input, {
              value: item.name,
              placeholder: "vnc",
              onChange: (event) => update(index, { name: event.target.value }),
            }),
          ),
          h(
            "div",
            { style: { width: 180 } },
            h("div", { style: { marginBottom: 4, fontSize: 12 } }, t("主机地址")),
            h(Input, {
              value: item.host,
              placeholder: "127.0.0.1",
              onChange: (event) => update(index, { host: event.target.value }),
            }),
          ),
          h(
            "div",
            { style: { width: 110 } },
            h("div", { style: { marginBottom: 4, fontSize: 12 } }, t("端口")),
            h(InputNumber, {
              min: 1,
              max: 65535,
              value: item.port,
              style: { width: "100%" },
              onChange: (value) => update(index, { port: value || 0 }),
            }),
          ),
          h(
            "div",
            { style: { width: 140 } },
            h("div", { style: { marginBottom: 4, fontSize: 12 } }, t("显示名称")),
            h(Input, {
              value: item.label,
              placeholder: "VNC",
              onChange: (event) => update(index, { label: event.target.value }),
            }),
          ),
          h(Button, { danger: true, onClick: () => remove(index) }, "删除"),
        ),
      ),
      h(
        Space,
        null,
        h(Button, { onClick: add, disabled: services.length >= 16 }, "添加服务"),
        h(Button, { type: "primary", loading: saving, onClick: save }, "保存"),
      ),
    ),
  );
}

function SshSettingsPanel() {
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState("");
  const [configured, setConfigured] = React.useState(false);
  const [keyConfigured, setKeyConfigured] = React.useState(false);
  const [passwordConfigured, setPasswordConfigured] = React.useState(false);
  const [passphraseConfigured, setPassphraseConfigured] = React.useState(false);
  const [form, setForm] = React.useState({
    host: "127.0.0.1",
    port: 22,
    user: "",
    auth: "key",
    key_source: "file",
    key_path: "",
  });
  const [privateKey, setPrivateKey] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [passphrase, setPassphrase] = React.useState("");

  const update = (patch) => setForm((current) => ({ ...current, ...patch }));

  async function load() {
    setLoading(true);
    setError("");
    try {
      const data = await request(SSH_API_PATH, "GET");
      setForm({
        host: data.host || "127.0.0.1",
        port: data.port || 22,
        user: data.user || "",
        auth: data.auth || "key",
        key_source: data.key_source || "file",
        key_path: data.key_path || "",
      });
      setConfigured(Boolean(data.configured));
      setKeyConfigured(Boolean(data.key_configured));
      setPasswordConfigured(Boolean(data.password_configured));
      setPassphraseConfigured(Boolean(data.passphrase_configured));
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setLoading(false);
    }
  }

  React.useEffect(() => {
    load();
  }, []);

  async function save() {
    setError("");
    if (!form.host.trim()) {
      setError("主机地址不能为空");
      return;
    }
    if (!form.user.trim()) {
      setError("用户名不能为空");
      return;
    }
    if (form.auth === "key" && form.key_source === "file" && !form.key_path.trim()) {
      setError("密钥认证需要填写服务端私钥路径");
      return;
    }
    const body = {
      host: form.host.trim(),
      port: Number(form.port) || 22,
      user: form.user.trim(),
      auth: form.auth,
      key_source: form.key_source,
      key_path: form.key_path.trim(),
    };
    if (privateKey.trim()) body.private_key = privateKey;
    if (password) body.password = password;
    if (passphrase) body.passphrase = passphrase;
    setSaving(true);
    try {
      const data = await request(SSH_API_PATH, "PUT", body);
      setKeyConfigured(Boolean(data.key_configured));
      setPasswordConfigured(Boolean(data.password_configured));
      setPassphraseConfigured(Boolean(data.passphrase_configured));
      setConfigured(Boolean(data.configured));
      setPrivateKey("");
      setPassword("");
      setPassphrase("");
      message.success(t("SSH 设置已保存"));
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return h("div", null, h(Text, { type: "secondary" }, "正在读取设置…"));
  }

  return h(
    "div",
    null,
    location.protocol === "http:"
      ? h(Alert, {
          type: "warning",
          showIcon: true,
          style: { marginBottom: 16 },
          message: "当前页面使用 HTTP",
          description:
            "私钥与口令会在明文链路上传输。请改用 HTTPS，或只在可信网络内进行配置。",
        })
      : null,
    error
      ? h(Alert, {
          type: "error",
          showIcon: true,
          style: { marginBottom: 16 },
          message: error,
        })
      : null,
    h(
      Paragraph,
      null,
      "保存后手机端可经配套插件中继到该目标。敏感内容只在客户端通过域名或非 10/172/192 内网地址访问、可能暴露在公网，并且未开启 Web 登录认证、未配置 SSL/HTTPS 时受限；私有内网地址、同时开启登录认证与 HTTPS 的地址，以及「受信任的连接」中的地址都不设限。",
    ),
    h(
      Space,
      { direction: "vertical", size: 0, style: { width: "100%" } },
      h(
        Field,
        { label: "主机地址", hint: "默认 127.0.0.1；填其它主机即表示允许中继到该主机。" },
        h(Input, {
          value: form.host,
          onChange: (event) => update({ host: event.target.value }),
          placeholder: "127.0.0.1",
        }),
      ),
      h(
        Field,
        { label: "端口" },
        h(InputNumber, {
          min: 1,
          max: 65535,
          value: form.port,
          onChange: (value) => update({ port: value || 22 }),
          style: { width: 160 },
        }),
      ),
      h(
        Field,
        { label: "用户名" },
        h(Input, {
          value: form.user,
          onChange: (event) => update({ user: event.target.value }),
          placeholder: "例如 csdetr",
        }),
      ),
      h(
        Field,
        { label: "认证方式" },
        h(
          Radio.Group,
          {
            value: form.auth,
            onChange: (event) => update({ auth: event.target.value }),
          },
          h(Radio.Button, { value: "key" }, "密钥"),
          h(Radio.Button, { value: "password" }, "密码"),
        ),
      ),
      form.auth === "key"
        ? h(
            "div",
            null,
            h(
              Field,
              {
                label: "私钥来源",
                hint: "优先使用服务端已有路径，避免在插件目录里多留一份私钥。",
              },
              h(
                Radio.Group,
                {
                  value: form.key_source,
                  onChange: (event) => update({ key_source: event.target.value }),
                },
                h(Radio.Button, { value: "file" }, "服务端已有路径"),
                h(Radio.Button, { value: "inline" }, "粘贴私钥"),
              ),
            ),
            form.key_source === "file"
              ? h(
                  Field,
                  {
                    label: "私钥路径",
                    status: keyConfigured ? "当前私钥已配置" : null,
                    hint: "例如 ~/.ssh/id_ed25519",
                  },
                  h(Input, {
                    value: form.key_path,
                    onChange: (event) => update({ key_path: event.target.value }),
                    placeholder: "~/.ssh/id_ed25519",
                  }),
                )
              : h(
                  Field,
                  {
                    label: "私钥内容",
                    hint: "留空表示不修改。粘贴方式会以 0600 权限写入插件数据目录。",
                  },
                  h(Input.TextArea, {
                    value: privateKey,
                    onChange: (event) => setPrivateKey(event.target.value),
                    rows: 6,
                    spellCheck: false,
                    placeholder: "-----BEGIN OPENSSH PRIVATE KEY-----",
                  }),
                ),
            h(
              Field,
              {
                label: "私钥口令",
                status: passphraseConfigured ? "当前口令已配置" : null,
                hint: "留空表示不修改。",
              },
              h(Input.Password, {
                value: passphrase,
                onChange: (event) => setPassphrase(event.target.value),
                autoComplete: "new-password",
                placeholder: passphraseConfigured ? "已配置" : "未配置",
              }),
            ),
          )
        : h(
            Field,
            {
              label: "登录密码",
              status: passwordConfigured ? "当前密码已配置" : null,
              hint: "留空表示不修改。保存后不会回显。",
            },
            h(Input.Password, {
              value: password,
              onChange: (event) => setPassword(event.target.value),
              autoComplete: "new-password",
              placeholder: passwordConfigured ? "已配置" : "未配置",
            }),
          ),
      h(Divider, null),
      h(
        Text,
        { strong: true, style: { display: "block", marginBottom: 12 } },
        configured
          ? tf("目标已配置：{target}", {
              target:
                (form.user || t("（未填用户名）")) + "@" + form.host + ":" + form.port,
            })
          : t("目标尚未配置。"),
      ),
      h(
        Button,
        { type: "primary", loading: saving, onClick: save },
        "保存",
      ),
    ),
  );
}

/**
 * 设备配对面板。
 *
 * 签发一枚移动端访问令牌并画成二维码。二维码里同时带服务器名称、地址与别名、
 * 可选的反向代理 Basic 凭据与令牌，手机扫码即可建立实例。地址行可以是直连地址，
 * 也可以是 SSH 隧道（最多 3 条）：直连写 url，隧道只写主机、端口、用户名与认证
 * 方式，私钥与口令**不进二维码**，由手机端自行选择本机私钥。
 * 令牌只显示一次；名称、别名与反代凭据只进二维码，不落登记表也不写日志。
 */

/** 单次最多几条地址，与后端 PAIRING_MAX_ADDRESSES 一致。 */
const PAIRING_MAX_ADDRESSES = 8;

/** 单次最多几条 SSH 隧道，与后端 PAIRING_MAX_TUNNELS 一致。 */
const PAIRING_MAX_TUNNELS = 3;

/** 一条直连地址行的初始值。隧道行只在切换到「SSH 隧道」后补齐其余字段。 */
const EMPTY_PAIR_ROW = {
  kind: "direct",
  url: "",
  alias: "",
  sshHost: "",
  sshPort: 22,
  sshUser: "",
  sshAuth: "key",
  sshLabel: "",
  sshPass: "",
};

/** 回环主机名。手机连不上它们，除非用户明确知道自己在做端口转发。 */
const LOOPBACK_HOST = /^(localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|\[::1\]|::1)$/i;

/** 取地址里的主机名；未写协议时按 http 解析，解析失败返回空串。 */
function addressHost(url) {
  const text = String(url || "").trim();
  if (!text) return "";
  const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : "http://" + text;
  try {
    return new URL(withScheme).hostname.toLowerCase();
  } catch (_) {
    return "";
  }
}

function isLoopbackAddress(url) {
  return LOOPBACK_HOST.test(addressHost(url));
}

function PairingPanel() {
  const [error, setError] = React.useState("");
  const [issuing, setIssuing] = React.useState(false);
  // 扫码配对把地址与名称写进二维码；仅令牌只写访问令牌，地址在 App 里填写。
  const [mode, setMode] = React.useState("scan");
  const [days, setDays] = React.useState(30);
  const [label, setLabel] = React.useState("");
  const [name, setName] = React.useState("");
  // 地址不预填当前 console 地址：那是服务端页面自身的地址，手机未必可达。
  // 每行可以是直连地址，也可以是 SSH 隧道；两者按行序混排进二维码。
  const [rows, setRows] = React.useState([{ ...EMPTY_PAIR_ROW }]);
  const [proxyEnabled, setProxyEnabled] = React.useState(false);
  const [basicUser, setBasicUser] = React.useState("");
  const [basicPassword, setBasicPassword] = React.useState("");
  const [issued, setIssued] = React.useState(null);
  const [items, setItems] = React.useState([]);
  const [editing, setEditing] = React.useState(null);
  const [listed, setListed] = React.useState(false);
  // 已确认过「仍然使用」的回环主机。确认一次即可，不逐条重复打断。
  const loopbackAcknowledged = React.useRef(new Set());

  const updateRow = (index, patch) => {
    setRows((current) =>
      current.map((row, position) => (position === index ? { ...row, ...patch } : row)),
    );
  };

  const addRow = (url) => {
    if (rows.length >= PAIRING_MAX_ADDRESSES) {
      message.warning(t("地址最多 8 条"));
      return;
    }
    setRows([...rows, { ...EMPTY_PAIR_ROW, url: url || "" }]);
  };

  const addTunnelRow = () => {
    if (rows.length >= PAIRING_MAX_ADDRESSES) {
      message.warning(t("地址最多 8 条"));
      return;
    }
    if (rows.filter((row) => row.kind === "ssh").length >= PAIRING_MAX_TUNNELS) {
      message.warning(t("隧道最多 3 条"));
      return;
    }
    setRows([...rows, { ...EMPTY_PAIR_ROW, kind: "ssh" }]);
  };

  /** 切换某行的类型。隧道条数有上限，超出的切换直接拦下，不丢已填字段。 */
  const changeKind = (index, kind) => {
    const row = rows[index];
    if (!row || row.kind === kind) return;
    if (
      kind === "ssh" &&
      rows.filter((item) => item.kind === "ssh").length >= PAIRING_MAX_TUNNELS
    ) {
      message.warning(t("隧道最多 3 条"));
      return;
    }
    updateRow(index, { kind });
  };

  const removeRow = (index) => {
    if (rows.length <= 1) return;
    setRows(rows.filter((_, position) => position !== index));
  };

  /** 回环地址确认。返回 false 表示用户放弃，调用方直接中止。 */
  function confirmLoopback(addresses) {
    const pending = addresses.filter(
      (address) =>
        isLoopbackAddress(address) &&
        !loopbackAcknowledged.current.has(addressHost(address)),
    );
    if (!pending.length) return Promise.resolve(true);
    return new Promise((resolve) => {
      antd.Modal.confirm({
        title: t("手机无法访问 localhost 地址，除非通过端口转发"),
        content: h(
          "div",
          { style: { whiteSpace: "pre-wrap" } },
          pending.join("\n"),
        ),
        okText: t("仍然使用"),
        cancelText: t("取消"),
        onOk: () => {
          pending.forEach((address) => loopbackAcknowledged.current.add(addressHost(address)));
          resolve(true);
        },
        onCancel: () => resolve(false),
      });
    });
  }

  async function fillCurrentAddress() {
    const origin = typeof window !== "undefined" && window.location ? window.location.origin : "";
    if (!origin) {
      message.warning(t("至少填写一个服务器地址"));
      return;
    }
    if (!(await confirmLoopback([origin]))) return;
    if (rows.some((row) => row.kind === "direct" && row.url.trim() === origin)) {
      message.info(t("该地址已在列表中"));
      return;
    }
    if (!rows.length) {
      setRows([{ ...EMPTY_PAIR_ROW, url: origin }]);
      return;
    }
    if (rows[0].kind === "direct" && !rows[0].url.trim()) {
      updateRow(0, { url: origin });
      return;
    }
    addRow(origin);
  }

  async function loadList() {
    try {
      const data = await request(PAIRING_API_PATH, "GET");
      setItems(Array.isArray(data.items) ? data.items : []);
      setListed(true);
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  React.useEffect(() => {
    loadList();
  }, []);

  async function issue() {
    setError("");
    const scanning = mode === "scan";
    // 空白行不提交：直连行按 url 判空，隧道行按 host 与 user 判空。
    // 直连与隧道按行序混排，`index` 是这一行在整体列表中的位置。
    const filled = scanning
      ? rows
          .map((row) =>
            row.kind === "ssh"
              ? {
                  kind: "ssh",
                  host: row.sshHost.trim(),
                  port: Number(row.sshPort) || 22,
                  user: row.sshUser.trim(),
                  auth: row.sshAuth,
                  label: row.sshAuth === "key" ? row.sshLabel.trim() : "",
                  password: row.sshAuth === "password" ? row.sshPass : "",
                }
              : {
                  kind: "direct",
                  url: row.url.trim()
                    ? /^[a-z][a-z0-9+.-]*:\/\//i.test(row.url.trim())
                      ? row.url.trim()
                      : "http://" + row.url.trim()
                    : "",
                  alias: row.alias.trim(),
                },
          )
          .filter((entry) =>
            entry.kind === "ssh" ? entry.host || entry.user : entry.url,
          )
      : [];
    if (scanning && !filled.length) {
      setError(t("至少填写一个直连地址或 SSH 隧道"));
      return;
    }
    if (filled.some((entry) => entry.kind === "ssh" && (!entry.host || !entry.user))) {
      setError(t("隧道主机地址与用户名都必须填写"));
      return;
    }
    if (
      filled.some(
        (entry) =>
          entry.kind === "ssh" &&
          entry.auth === "password" &&
          !String(entry.password || "").trim(),
      )
    ) {
      setError(t("密码认证的隧道需要填写登录密码"));
      return;
    }
    const directEntries = [];
    const tunnelEntries = [];
    filled.forEach((entry, index) => {
      if (entry.kind === "ssh") {
        tunnelEntries.push({
          index,
          host: entry.host,
          port: entry.port,
          user: entry.user,
          auth: entry.auth,
          label: entry.label,
          password: entry.password,
        });
      } else {
        directEntries.push(entry);
      }
    });
    if (scanning && proxyEnabled && (!basicUser.trim() || !basicPassword)) {
      setError(t("开启反向代理验证时，账号与密码都必须填写"));
      return;
    }
    if (scanning && !(await confirmLoopback(directEntries.map((entry) => entry.url)))) return;
    setIssuing(true);
    try {
      const data = await request(PAIRING_API_PATH, "POST", {
        expires_in_days: days,
        label: label.trim(),
        token_only: !scanning,
        name: scanning ? name.trim() : "",
        addresses: directEntries.map((entry) => entry.url),
        aliases: directEntries.map((entry) => entry.alias),
        tunnels: tunnelEntries,
        basic_user: scanning && proxyEnabled ? basicUser.trim() : "",
        basic_password: scanning && proxyEnabled ? basicPassword : "",
      });
      setIssued(data);
      // 密码已经进了二维码，界面上的副本没有必要留着。
      setBasicPassword("");
      setRows((current) =>
        current.map((row) =>
          row.kind === "ssh" ? { ...row, sshPass: "" } : row,
        ),
      );
      await loadList();
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setIssuing(false);
    }
  }

  async function revoke(jti) {
    setError("");
    try {
      await request(PAIRING_API_PATH + "/" + encodeURIComponent(jti) + "/revoke", "POST");
      message.success(t("已吊销该令牌"));
      await loadList();
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  async function rename(jti, label) {
    setError("");
    try {
      await request(PAIRING_API_PATH + "/" + encodeURIComponent(jti), "PATCH", { label });
      message.success(t("名称已更新"));
      setEditing(null);
      await loadList();
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  async function remove(jti) {
    setError("");
    try {
      await request(PAIRING_API_PATH + "/" + encodeURIComponent(jti), "DELETE");
      message.success(t("已删除该条目"));
      await loadList();
    } catch (err) {
      setError(String(err.message || err));
    }
  }

  function copyToken() {
    if (!issued || !issued.token) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(issued.token).then(
        () => message.success(t("令牌已复制")),
        () => setError(t("复制失败，请手动选择文本")),
      );
    } else {
      setError(t("当前浏览器不支持自动复制，请手动选择文本"));
    }
  }

  function expiryText(epochSeconds) {
    if (!epochSeconds) return t("未知");
    const date = new Date(epochSeconds * 1000);
    if (Number.isNaN(date.getTime())) return t("未知");
    const pad = (n) => String(n).padStart(2, "0");
    return (
      date.getFullYear() +
      "-" +
      pad(date.getMonth() + 1) +
      "-" +
      pad(date.getDate()) +
      " " +
      pad(date.getHours()) +
      ":" +
      pad(date.getMinutes())
    );
  }

  const qrValue = issued && issued.payload ? issued.payload : "";
  // 仅令牌模式隐藏地址、名称、反代与备注：这些字段都不会进配对码。
  const scanning = mode === "scan";

  return h(
    "div",
    null,
    error ? h(Alert, { type: "error", showIcon: true, message: error, style: { marginBottom: 16 } }) : null,
    h(
      Alert,
      {
        type: "warning",
        showIcon: true,
        style: { marginBottom: 16 },
        message: "二维码等同于凭据，请勿截图外传。",
        description: h(
          "div",
          null,
          h(
            "div",
            null,
            "令牌在生成时显示一次，关闭后无法再次查看。服务端开启反向代理的 Basic 验证时，令牌会随请求出现在访问日志中。",
          ),
          h("div", null, "反代密码与隧道密码会随二维码一起出现，等同凭据。"),
        ),
      },
    ),
    h(
      Field,
      {
        label: "配对方式",
        hint: h(
          "div",
          null,
          h("div", null, t("扫码配对：在该页面设置连接信息，生成配对码时作为附加数据写入配对二维码，扫码时可一键填入")),
          h("div", null, t("仅令牌：二维码仅包含访问令牌，适合手动填写数据或更新访问令牌时使用")),
        ),
      },
      h(
        Radio.Group,
        {
          value: mode,
          onChange: (event) => setMode(event.target.value),
          optionType: "button",
        },
        h(Radio.Button, { value: "scan" }, "扫码配对"),
        h(Radio.Button, { value: "token" }, "仅令牌"),
      ),
    ),
    h(
      Field,
      { label: "有效期", hint: "到期后需要重新生成。长期令牌不会自动失效，泄露风险最高。" },
      h(
        Radio.Group,
        {
          value: days,
          onChange: (event) => setDays(event.target.value),
          optionType: "button",
        },
        h(Radio.Button, { value: 7 }, "7 天"),
        h(Radio.Button, { value: 30 }, "30 天"),
        h(Radio.Button, { value: 90 }, "90 天"),
        h(Radio.Button, { value: 0 }, "长期"),
      ),
    ),
    scanning
      ? h(
          Field,
          {
            label: "服务器名称（可选）",
            hint: "将作为 QwenPaw Node 的实例名称，留空则显示地址",
          },
          h(Input, {
            value: name,
            maxLength: 64,
            placeholder: "例如：家庭服务器",
            onChange: (event) => setName(event.target.value),
          }),
        )
      : null,
    scanning
      ? h(
          Field,
          {
            label: "服务器地址",
            hint: "第一条为默认地址；未写协议时按 http 处理，公网地址请写 https://。",
          },
          h(
            Space,
            { direction: "vertical", size: 8, style: { width: "100%" } },
            ...rows.map((row, index) =>
              h(
                "div",
                {
                  key: index,
                  style: {
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                    padding: "8px 0",
                    borderBottom: "1px solid rgba(0,0,0,0.06)",
                  },
                },
                h(
                  "div",
                  { style: { display: "flex", gap: 8, alignItems: "center" } },
                  h(
                    Radio.Group,
                    {
                      size: "small",
                      value: row.kind,
                      optionType: "button",
                      onChange: (event) => changeKind(index, event.target.value),
                    },
                    h(Radio.Button, { value: "direct" }, "直连"),
                    h(Radio.Button, { value: "ssh" }, "SSH 隧道"),
                  ),
                  h("div", { style: { flex: 1 } }),
                  h(
                    Button,
                    {
                      danger: true,
                      size: "small",
                      disabled: rows.length <= 1,
                      onClick: () => removeRow(index),
                    },
                    "删除",
                  ),
                ),
                row.kind === "ssh"
                  ? h(
                      Space,
                      { wrap: true, size: 8 },
                      h(Input, {
                        value: row.sshHost,
                        placeholder: "隧道主机地址，例如 10.10.0.211",
                        style: { width: 260 },
                        onChange: (event) =>
                          updateRow(index, { sshHost: event.target.value }),
                      }),
                      h(InputNumber, {
                        min: 1,
                        max: 65535,
                        value: row.sshPort,
                        style: { width: 110 },
                        onChange: (value) => updateRow(index, { sshPort: value || 22 }),
                      }),
                      h(Input, {
                        value: row.sshUser,
                        placeholder: "用户名",
                        style: { width: 150 },
                        onChange: (event) =>
                          updateRow(index, { sshUser: event.target.value }),
                      }),
                      h(
                        Radio.Group,
                        {
                          size: "small",
                          value: row.sshAuth,
                          onChange: (event) =>
                            updateRow(index, { sshAuth: event.target.value }),
                        },
                        h(Radio.Button, { value: "key" }, "密钥"),
                        h(Radio.Button, { value: "password" }, "密码"),
                      ),
                      row.sshAuth === "password"
                        ? h(Input.Password, {
                            value: row.sshPass,
                            maxLength: 128,
                            autoComplete: "new-password",
                            placeholder: "密码",
                            style: { width: 180 },
                            onChange: (event) =>
                              updateRow(index, { sshPass: event.target.value }),
                          })
                        : h(Input, {
                            value: row.sshLabel,
                            maxLength: 64,
                            placeholder: "隧道标签（可选）",
                            style: { width: 180 },
                            onChange: (event) =>
                              updateRow(index, { sshLabel: event.target.value }),
                          }),
                    )
                  : h(
                      Space,
                      { wrap: true, size: 8 },
                      h(Input, {
                        value: row.url,
                        placeholder: "http://192.168.1.10:8088",
                        style: { width: 300 },
                        onChange: (event) => updateRow(index, { url: event.target.value }),
                      }),
                      h(Input, {
                        value: row.alias,
                        maxLength: 64,
                        placeholder: "别名（可选）",
                        style: { width: 180 },
                        onChange: (event) =>
                          updateRow(index, { alias: event.target.value }),
                      }),
                    ),
              ),
            ),
            h(
              Space,
              { wrap: true },
              h(Button, { onClick: () => addRow("") }, "添加地址"),
              h(Button, { onClick: addTunnelRow }, "添加隧道"),
              h(Button, { onClick: fillCurrentAddress }, "填入当前 console 地址"),
            ),
            h(
              Text,
              { type: "secondary", style: { display: "block", marginTop: 6, fontSize: 12 } },
              "私钥不会写进二维码，扫码后由手机选择本机私钥。",
            ),
          ),
        )
      : null,
    scanning
      ? h(
          Field,
          {
            label: "反向代理验证",
            hint: "仅当 nginx/openresty 开启 Basic 验证时需要填写",
          },
          h(Switch, {
            checked: proxyEnabled,
            onChange: (checked) => setProxyEnabled(Boolean(checked)),
          }),
        )
      : null,
    scanning && proxyEnabled
      ? h(
          "div",
          null,
          h(
            Field,
            { label: "账号" },
            h(Input, {
              value: basicUser,
              maxLength: 128,
              autoComplete: "off",
              onChange: (event) => setBasicUser(event.target.value),
            }),
          ),
          h(
            Field,
            {
              label: "密码",
              hint: "密码随二维码一起下发，不会回显，也不会写进日志。",
            },
            h(Input.Password, {
              value: basicPassword,
              maxLength: 128,
              autoComplete: "new-password",
              onChange: (event) => setBasicPassword(event.target.value),
            }),
          ),
        )
      : null,
    h(
      Field,
      { label: "备注（可选）", hint: "只写进登记表，便于以后辨认是哪台设备。" },
      h(Input, {
        value: label,
        maxLength: 64,
        onChange: (event) => setLabel(event.target.value),
        placeholder: "例如：主力手机",
      }),
    ),
    h(Button, { type: "primary", loading: issuing, onClick: issue }, "生成配对码"),
    issued
      ? h(
          "div",
          { style: { marginTop: 20 } },
          h("div", { style: { fontWeight: 500, marginBottom: 8 } }, "配对二维码"),
          qrValue && antd.QRCode
            ? h(antd.QRCode, { value: qrValue, size: 200 })
            : issued.qrcode_img
              ? h("img", {
                  alt: "配对二维码",
                  width: 200,
                  src: "data:image/png;base64," + issued.qrcode_img,
                })
              : h(Text, { type: "danger" }, "二维码图片生成失败，请使用下方令牌。"),
          h(
            "div",
            { style: { marginTop: 12 } },
            h("div", { style: { fontWeight: 500, marginBottom: 6 } }, "摘要"),
            issued.token_only
              ? h(AboutRow, { label: "模式" }, t("仅令牌"))
              : h(
                  "div",
                  null,
                  h(AboutRow, { label: "名称" }, issued.name || t("未命名")),
                  h(AboutRow, { label: "地址条数" }, String(issued.address_count || 0)),
                  h(AboutRow, { label: "隧道条数" }, String(issued.tunnel_count || 0)),
                  h(
                    AboutRow,
                    { label: "含反向代理凭据" },
                    issued.has_credentials ? t("是") : t("否"),
                  ),
                ),
          ),
          h(
            Text,
            { strong: true, style: { display: "block", margin: "12px 0 6px" } },
            "访问令牌（仅显示一次）",
          ),
          h(Input.TextArea, { rows: 3, readOnly: true, value: issued.token || "" }),
          h(
            Button,
            { style: { marginTop: 8 }, onClick: copyToken },
            "复制令牌",
          ),
        )
      : null,
    h(Divider, null),
    h(
      "div",
      { style: { display: "flex", alignItems: "center", marginBottom: 8 } },
      h("div", { style: { fontWeight: 500 } }, "已签发的令牌"),
      h(
        Button,
        { type: "link", size: "small", onClick: loadList, style: { marginLeft: 8 } },
        "刷新",
      ),
    ),
    listed && items.length === 0
      ? h(Text, { type: "secondary" }, "暂无记录。服务端未启用 Web 登录时不会签发令牌。")
      : null,
    items.length
      ? h(
          "div",
          null,
          ...items.map((item) =>
            h(
              "div",
              {
                key: item.jti,
                style: {
                  display: "flex",
                  alignItems: "center",
                  padding: "8px 0",
                  borderBottom: "1px solid rgba(0,0,0,0.06)",
                },
              },
              h(
                "div",
                { style: { flex: 1 } },
                h("div", null, item.label || "未命名"),
                h(
                  Text,
                  { type: "secondary", style: { fontSize: 12 } },
                  tf("到期：{date} · 签发：{issued}", {
                    date: expiryText(item.expires_at),
                    issued: expiryText(item.issued_at),
                  }) + (item.revoked ? t(" · 已吊销") : ""),
                ),
              ),
              editing && editing.jti === item.jti
                ? h(
                    "div",
                    { style: { display: "flex", alignItems: "center", gap: 8 } },
                    h(Input, {
                      size: "small",
                      value: editing.label,
                      maxLength: 64,
                      style: { width: 160 },
                      onChange: (event) =>
                        setEditing({ jti: item.jti, label: event.target.value }),
                    }),
                    h(
                      Button,
                      {
                        type: "primary",
                        size: "small",
                        onClick: () => rename(item.jti, editing.label.trim()),
                      },
                      "保存",
                    ),
                    h(Button, { size: "small", onClick: () => setEditing(null) }, "取消"),
                  )
                : item.revoked
                  ? h(
                      "div",
                      { style: { display: "flex", alignItems: "center", gap: 8 } },
                      h(Text, { type: "danger", style: { fontSize: 12 } }, "已吊销"),
                      h(
                        Button,
                        { danger: true, size: "small", onClick: () => remove(item.jti) },
                        "删除",
                      ),
                    )
                  : h(
                      "div",
                      { style: { display: "flex", alignItems: "center", gap: 8 } },
                      h(
                        Button,
                        {
                          size: "small",
                          onClick: () => setEditing({ jti: item.jti, label: item.label || "" }),
                        },
                        "改名",
                      ),
                      h(
                        Button,
                        { danger: true, size: "small", onClick: () => revoke(item.jti) },
                        "吊销",
                      ),
                    ),
            ),
          ),
        )
      : null,
  );
}

// 插件日志的行首格式由后端 handler 决定：`2026-11-21 10:00:00,123 LEVEL 正文`。
// 续行（堆栈、多行文本）没有时间戳，沿用上一行的时间与分类。
const LOG_TIMESTAMP = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2}),(\d{3})/;

// 时间段与功能点的取值。0 表示不限时间；分类值同时用作 Select 的 key。
const LOG_RANGE_OPTIONS = [
  { value: 1, label: "1 小时" },
  { value: 24, label: "24 小时" },
  { value: 168, label: "7 天" },
  { value: 0, label: "全部" },
];

const LOG_CATEGORY_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "settings", label: "设置" },
  { value: "ssh", label: "SSH" },
  { value: "pairing", label: "配对" },
  { value: "update", label: "更新" },
  { value: "other", label: "其他" },
];

// 分类只看关键字。顺序有意义：`SSH settings updated` 既是 SSH 也是设置，
// 归到 SSH 更能说明是哪块在动。
function classifyLogLine(line) {
  const lower = line.toLowerCase();
  if (lower.includes("ssh relay") || lower.includes("ssh settings")) return "ssh";
  if (lower.includes("pairing")) return "pairing";
  if (lower.includes("[update]")) return "update";
  if (lower.includes("registered") || lower.includes("settings updated")) return "settings";
  return "other";
}

// 把原始行变成可筛选的条目。时间解析成本地时间：日志由服务端本地时钟写入，
// 客户端与服务端通常同机或同时区。
function buildLogEntries(lines) {
  let lastAt = 0;
  let lastCategory = "other";
  return lines.map((line) => {
    const match = LOG_TIMESTAMP.exec(line);
    if (!match) {
      return { text: line, at: lastAt, category: lastCategory, timestamped: false };
    }
    const at = new Date(
      Number(match[1]),
      Number(match[2]) - 1,
      Number(match[3]),
      Number(match[4]),
      Number(match[5]),
      Number(match[6]),
      Number(match[7]),
    ).getTime();
    lastAt = Number.isNaN(at) ? lastAt : at;
    lastCategory = classifyLogLine(line);
    return { text: line, at: lastAt, category: lastCategory, timestamped: true };
  });
}

/**
 * 插件日志面板。
 *
 * 只看最近若干行，不做下载；内容由后端按行脱敏，前端不再二次处理。
 * 筛选全在前端做：一次取回 300 行，切换筛选条件不重新请求。
 */
function LogsPanel() {
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState("");
  const [lines, setLines] = React.useState([]);
  const [truncated, setTruncated] = React.useState(false);
  const [rangeHours, setRangeHours] = React.useState(0);
  const [category, setCategory] = React.useState("all");
  const [keyword, setKeyword] = React.useState("");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await request(LOGS_API_PATH + "?lines=300", "GET");
      setLines(Array.isArray(data.lines) ? data.lines : []);
      setTruncated(Boolean(data.truncated));
    } catch (e) {
      setError(String(e && e.message ? e.message : e));
    } finally {
      setLoading(false);
    }
  };

  React.useEffect(() => {
    load();
  }, []);

  const entries = buildLogEntries(lines);
  const cutoff = rangeHours > 0 ? Date.now() - rangeHours * 3600 * 1000 : 0;
  const needle = keyword.trim().toLowerCase();
  const visible = entries.filter((entry) => {
    if (cutoff > 0 && (!entry.at || entry.at < cutoff)) return false;
    if (category !== "all" && entry.category !== category) return false;
    if (needle && !entry.text.toLowerCase().includes(needle)) return false;
    return true;
  });

  return h(
    "div",
    null,
    h(
      Space,
      { style: { marginBottom: 12 }, wrap: true },
      h(Button, { size: "small", loading, onClick: load }, "刷新"),
      h(
        Text,
        { type: "secondary", style: { fontSize: 12 } },
        tf("显示 {visible} / {total} 行", {
          visible: visible.length,
          total: lines.length,
        }) + (truncated ? t("（已截断）") : ""),
      ),
    ),
    h(
      "div",
      {
        style: {
          display: "flex",
          flexWrap: "wrap",
          gap: 8,
          marginBottom: 12,
        },
      },
      h(Select, {
        size: "small",
        value: rangeHours,
        options: tl(LOG_RANGE_OPTIONS),
        style: { width: 120 },
        onChange: (value) => setRangeHours(value),
      }),
      h(Select, {
        size: "small",
        value: category,
        options: tl(LOG_CATEGORY_OPTIONS),
        style: { width: 120 },
        onChange: (value) => setCategory(value),
      }),
      h(Input, {
        size: "small",
        allowClear: true,
        value: keyword,
        placeholder: "关键词",
        style: { width: 200 },
        onChange: (event) => setKeyword(event.target.value),
      }),
    ),
    error
      ? h(Alert, { type: "error", showIcon: true, message: error, style: { marginBottom: 12 } })
      : null,
    h(
      "pre",
      {
        style: {
          maxHeight: 360,
          overflow: "auto",
          background: "transparent",
          border: "1px solid rgba(127,127,127,0.28)",
          color: "inherit",
          padding: 12,
          borderRadius: 8,
          fontSize: 12,
          lineHeight: 1.5,
          whiteSpace: "pre-wrap",
          wordBreak: "break-all",
          margin: 0,
        },
      },
      visible.length
        ? visible.map((entry) => entry.text).join("\n")
        : lines.length
          ? "当前筛选条件下没有日志。"
          : "暂无日志。",
    ),
  );
}

// 页面加载时只弹一次新版本提示。模块级标记：切换分块、重新加载数据都不会重复弹。
let updateNoticeShown = false;

function formatEpochText(epochSeconds) {
  if (!epochSeconds) return t("尚未检查");
  const date = new Date(epochSeconds * 1000);
  if (Number.isNaN(date.getTime())) return t("尚未检查");
  const pad = (n) => String(n).padStart(2, "0");
  return (
    date.getFullYear() +
    "-" +
    pad(date.getMonth() + 1) +
    "-" +
    pad(date.getDate()) +
    " " +
    pad(date.getHours()) +
    ":" +
    pad(date.getMinutes())
  );
}

function AboutRow(props) {
  return h(
    "div",
    { style: { display: "flex", gap: 12, marginBottom: 6, fontSize: 13 } },
    h("div", { style: { width: 96 } }, h(Text, { type: "secondary" }, props.label)),
    h("div", { style: { flex: 1 } }, props.children),
  );
}

/**
 * 「关于」块：版本信息、每日检查设置与手动检查。
 *
 * 检查由服务端定时任务执行（每天 HH:MM，启动时若已过点会补查），这里只读写
 * 设置并触发一次立即检查；请求失败时保留上次成功结论，`error` 单独显示。
 */
function formatBytes(size) {
  const value = Number(size || 0);
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  return (value / 1024 / 1024).toFixed(1) + " MB";
}

/** 数据存储：查看 Bridge 保存的智能体数据与插件数据，按类型与插件筛选。 */
function DataStoragePanel() {
  const [kinds, setKinds] = React.useState([]);
  const [items, setItems] = React.useState([]);
  const [kind, setKind] = React.useState("all");
  const [pluginId, setPluginId] = React.useState("all");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");

  const load = React.useCallback(() => {
    setLoading(true);
    setError("");
    request(DATA_PATH, "GET")
      .then((data) => {
        setKinds(Array.isArray(data.kinds) ? data.kinds : []);
        setItems(Array.isArray(data.items) ? data.items : []);
      })
      .catch((err) => setError(String(err.message || err || t("读取数据存储失败"))))
      .finally(() => setLoading(false));
  }, []);

  React.useEffect(() => {
    load();
  }, [load]);

  const pluginOptions = [];
  items.forEach((item) => {
    if (item.kind !== "plugin") return;
    if (!pluginOptions.includes(item.plugin_id)) pluginOptions.push(item.plugin_id);
  });

  const filtered = items.filter((item) => {
    if (kind !== "all" && item.kind !== kind) return false;
    if (kind === "plugin" && pluginId !== "all" && item.plugin_id !== pluginId) return false;
    return true;
  });

  const remove = (item) => {
    const isAgent = item.kind === "agent";
    const name = isAgent ? item.label : item.plugin_id;
    Modal.confirm({
      title: isAgent ? t("删除智能体数据") : t("删除插件数据"),
      content: isAgent
        ? tf("将删除 {agent} 在服务端保存的本地数据。", { agent: name })
        : tf("将删除插件 {plugin} 在服务端保存的数据。", { plugin: name }),
      okText: t("删除"),
      cancelText: t("取消"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          if (isAgent) {
            await request(AGENT_DATA_PATH + "/" + encodeURIComponent(item.id), "DELETE");
          } else {
            const query = "?scope=" + encodeURIComponent(item.scope || "agent");
            await request(
              "/plugins/qwenpaw-node-bridge/plugin-data/" + encodeURIComponent(item.plugin_id) + query,
              "DELETE",
              undefined,
              item.agent_id ? { "X-Agent-Id": item.agent_id } : undefined,
            );
          }
          message.success(isAgent ? t("已删除智能体数据") : t("已删除插件数据"));
          await load();
        } catch (err) {
          message.error(String(err.message || err));
        }
      },
    });
  };

  const kindLabels = { agent: "智能体数据", plugin: "插件数据" };
  const kindOptions = [{ value: "all", label: t("全部类型") }].concat(
    kinds.map((value) => ({ value, label: t(kindLabels[value] || value) })),
  );
  const filteredEmpty = items.length > 0;

  return h(
    "div",
    null,
    error
      ? h(Alert, {
          type: "error",
          showIcon: true,
          message: error,
          style: { marginBottom: 12 },
        })
      : null,
    h(
      Space,
      { direction: "vertical", size: 10, style: { width: "100%" } },
      h(
        Space,
        { wrap: true },
        h(Button, { loading: loading, onClick: load }, "刷新"),
        h(Select, {
          value: kind,
          style: { width: 160 },
          options: kindOptions,
          onChange: (value) => {
            setKind(value);
            if (value !== "plugin") setPluginId("all");
          },
        }),
        kind === "plugin"
          ? h(Select, {
              value: pluginId,
              style: { width: 220 },
              options: [{ value: "all", label: t("全部插件") }].concat(
                pluginOptions.map((value) => ({ value, label: value })),
              ),
              onChange: setPluginId,
            })
          : null,
      ),
      loading
        ? h(Text, { type: "secondary" }, "读取中…")
        : filtered.length === 0
          ? h(
              Text,
              { type: "secondary" },
              filteredEmpty ? t("当前筛选条件下没有数据") : t("还没有保存任何数据"),
            )
          : h(
              Space,
              { direction: "vertical", size: 8, style: { width: "100%" } },
              ...filtered.map((item) =>
                h(
                  "div",
                  {
                    key: item.kind + ":" + item.id,
                    style: {
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 12,
                      padding: "8px 12px",
                      border: "1px solid rgba(128,128,128,0.25)",
                      borderRadius: 8,
                    },
                  },
                  h(
                    "div",
                    null,
                    h(
                      "div",
                      { style: { display: "flex", alignItems: "center", gap: 8 } },
                      h(Text, { strong: true }, item.kind === "agent" ? item.label : item.plugin_id),
                      h(
                        Text,
                        { type: "secondary", style: { fontSize: 12 } },
                        t(kindLabels[item.kind] || item.kind),
                      ),
                    ),
                    h(
                      Text,
                      { type: "secondary", style: { fontSize: 12 } },
                      tf("大小 {size}", { size: formatBytes(item.size) }) +
                        " · " +
                        tf("更新于 {time}", { time: item.updated_at || "未知" }) +
                        (item.kind === "plugin" && item.agent_id
                          ? " · " + tf("智能体 {agent}", { agent: item.agent_id })
                          : ""),
                    ),
                  ),
                  h(
                    Button,
                    {
                      size: "small",
                      danger: true,
                      onClick: () => remove(item),
                    },
                    "删除",
                  ),
                ),
              ),
            ),
    ),
  );
}

function AboutPanel() {
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [checking, setChecking] = React.useState(false);
  const [error, setError] = React.useState("");
  const [status, setStatus] = React.useState(null);
  const [form, setForm] = React.useState({
    enabled: true,
    check_time: "09:00",
    notify_console: true,
    notify_client: true,
  });

  const update = (patch) => setForm((current) => ({ ...current, ...patch }));

  async function load() {
    setLoading(true);
    setError("");
    try {
      const data = await request(UPDATE_STATUS_PATH, "GET");
      setStatus(data);
      setForm({
        enabled: Boolean(data.enabled),
        check_time: data.check_time || "09:00",
        notify_console: Boolean(data.notify_console),
        notify_client: Boolean(data.notify_client),
      });
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setLoading(false);
    }
  }

  React.useEffect(() => {
    load();
  }, []);

  async function save() {
    setError("");
    if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(form.check_time.trim())) {
      setError(t("检查时间必须是 HH:MM 格式，例如 09:00"));
      return;
    }
    setSaving(true);
    try {
      await request(UPDATE_SETTINGS_PATH, "PUT", {
        enabled: form.enabled,
        check_time: form.check_time.trim(),
        notify_console: form.notify_console,
        notify_client: form.notify_client,
      });
      message.success(t("更新检查设置已保存"));
      await load();
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setSaving(false);
    }
  }

  async function checkNow() {
    setError("");
    setChecking(true);
    try {
      const data = await request(UPDATE_CHECK_PATH, "POST");
      setStatus(data);
      if (data.update_available) {
        message.success(tf("发现新版本 {version}", { version: data.latest_version || "" }));
      } else {
        message.info(t("已是最新版本"));
      }
    } catch (err) {
      // 先刷新状态（服务端已把错误写进 state），再显示本次请求的错误：
      // load() 会清空 error，顺序反过来会被立刻抹掉。
      const text = String(err.message || err);
      await load();
      setError(text);
    } finally {
      setChecking(false);
    }
  }

  async function copyUpdateLink() {
    const ok = await copyText(UPDATE_ZIP_URL);
    if (ok) {
      message.success(t("下载链接已复制"));
    } else {
      message.warning(t("复制失败，请手动复制下载链接"));
    }
  }

  async function goUpdate() {
    const ok = await copyText(UPDATE_ZIP_URL);
    if (ok) {
      message.success(t("下载链接已复制，正在前往插件市场"));
    } else {
      message.warning(t("复制失败，请在插件市场手动粘贴下载链接"));
    }
    window.location.assign(MARKETPLACE_PLUGINS_PATH);
  }

  if (loading && !status) {
    return h("div", null, h(Text, { type: "secondary" }, "正在读取版本信息…"));
  }

  const resultText = () => {
    if (!status) return t("未知");
    if (status.update_available) {
      return h(
        "span",
        null,
        tf("发现新版本 {version}，", { version: status.latest_version || "" }),
        h(
          "a",
          {
            href: status.latest_url || UPDATE_REPO_URL,
            target: "_blank",
            rel: "noreferrer",
          },
          "查看发行说明",
        ),
      );
    }
    if (status.latest_version) {
      return tf("已是最新版本（最新 {version}）", {
        version: status.latest_version,
      });
    }
    return status.checked_at ? t("已是最新版本") : t("尚未检查");
  };

  return h(
    "div",
    null,
    error
      ? h(Alert, {
          type: "error",
          showIcon: true,
          message: error,
          style: { marginBottom: 12 },
        })
      : null,
    status && status.error
      ? h(Alert, {
          type: "warning",
          showIcon: true,
          message: "上次检查失败",
          description: status.error,
          style: { marginBottom: 12 },
        })
      : null,
    h(
      AboutRow,
      { label: "插件版本" },
      (status && status.plugin_version) || "未知",
    ),
    h(
      AboutRow,
      { label: "协议版本" },
      status && status.protocol_version ? String(status.protocol_version) : "未知",
    ),
    h(
      AboutRow,
      { label: "服务端版本" },
      (status && status.server_version) || "未知",
    ),
    h(
      AboutRow,
      { label: "仓库" },
      h(
        "a",
        {
          href: (status && status.repo_url) || UPDATE_REPO_URL,
          target: "_blank",
          rel: "noreferrer",
        },
        UPDATE_REPO_URL,
      ),
    ),
    h(
      AboutRow,
      { label: "最近检查" },
      formatEpochText(status && status.checked_at),
    ),
    h(AboutRow, { label: "检查结果" }, resultText()),
    h(Divider, null),
    h(
      Field,
      {
        label: "自动检查",
        hint: "每天在下方时间检查一次；服务在该时间之后启动时，当天会补查一次。",
      },
      h(Switch, {
        checked: form.enabled,
        onChange: (checked) => update({ enabled: Boolean(checked) }),
      }),
    ),
    h(
      Field,
      { label: "每日检查时间", hint: "24 小时制，格式 HH:MM，例如 09:00。" },
      h(Input, {
        value: form.check_time,
        style: { width: 160 },
        placeholder: "09:00",
        onChange: (event) => update({ check_time: event.target.value }),
      }),
    ),
    h(
      Field,
      { label: "Console 提示", hint: "打开控制台时，若有新版本会弹一次轻提示。" },
      h(Switch, {
        checked: form.notify_console,
        onChange: (checked) => update({ notify_console: Boolean(checked) }),
      }),
    ),
    h(
      Field,
      { label: "QwenPaw Node 提示", hint: "客户端读取同一份状态，按此开关决定是否提示。" },
      h(Switch, {
        checked: form.notify_client,
        onChange: (checked) => update({ notify_client: Boolean(checked) }),
      }),
    ),
    h(
      Space,
      { wrap: true },
      h(Button, { type: "primary", loading: saving, onClick: save }, "保存"),
      h(Button, { loading: checking, onClick: checkNow }, "检查更新"),
      h(Button, { onClick: goUpdate }, "前往更新"),
      h(Button, { onClick: copyUpdateLink }, "复制下载链接"),
    ),
  );
}

/** 受信任的连接：与 App 侧配合，决定敏感下发是否放行。 */
function TrustedAddressesPanel() {
  const [items, setItems] = React.useState([]);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [hostInput, setHostInput] = React.useState("");

  const load = React.useCallback(() => {
    setLoading(true);
    request(TRUSTED_ADDRESSES_PATH, "GET")
      .then((data) => setItems(Array.isArray(data.items) ? data.items : []))
      .catch((error) => message.error(error.message || t("读取受信任的连接失败")))
      .finally(() => setLoading(false));
  }, []);

  React.useEffect(() => {
    load();
  }, [load]);

  const persist = async (next) => {
    setSaving(true);
    try {
      const data = await request(TRUSTED_ADDRESSES_PATH, "PUT", { items: next });
      setItems(Array.isArray(data.items) ? data.items : next);
      message.success(t("受信任的连接已保存"));
      return true;
    } catch (error) {
      message.error(error.message || t("保存受信任的连接失败"));
      return false;
    } finally {
      setSaving(false);
    }
  };

  const add = async () => {
    const hostValue = hostInput.trim();
    if (!hostValue) {
      message.warning(t("地址不能为空"));
      return;
    }
    const key = hostValue.toLowerCase();
    if (items.some((item) => item.host === key)) {
      message.warning(t("该地址已在列表中"));
      return;
    }
    if (await persist([...items, { host: hostValue }])) {
      setHostInput("");
    }
  };

  const remove = async (target) => {
    await persist(items.filter((item) => item.host !== target));
  };

  return h(
    "div",
    null,
    h(Alert, {
      type: "info",
      showIcon: true,
      style: { marginBottom: 16 },
      message: "App 与 Bridge 两侧都要添加同一地址",
      description:
        "敏感下发是否受限取决于访问方式：开启「Web 登录认证」时，只有携带有效令牌的请求才能通过；未开启认证时，来自私有、回环或组网网段的请求可通过，请求 Host 命中「受信任的连接」的地址也可通过。其余来自公网或无法确认来源的请求会被限制。「受信任的连接」应当用于手动授权私有网络环境的地址，而非作为绕过 QwenPaw Node 安全防护的便利选项。",
    }),
    h(
      Space,
      { direction: "vertical", size: 12, style: { width: "100%" } },
      h(
        Space,
        { wrap: true },
        h(Input, {
          value: hostInput,
          onChange: (event) => setHostInput(event.target.value),
          placeholder: "地址或域名，例如 mynas.easytier.top",
          style: { width: 320 },
        }),
        h(Button, { type: "primary", loading: saving, onClick: add }, "添加"),
      ),
      loading
        ? h(Text, { type: "secondary" }, "读取中…")
        : items.length === 0
          ? h(Text, { type: "secondary" }, "还没有添加受信任的连接")
          : h(
              Space,
              { direction: "vertical", size: 8, style: { width: "100%" } },
              ...items.map((item) =>
                h(
                  "div",
                  {
                    key: item.host,
                    style: {
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      padding: "8px 12px",
                      border: "1px solid rgba(128,128,128,0.25)",
                      borderRadius: 8,
                    },
                  },
                  h(Text, { strong: true }, item.host),
                  h(
                    Button,
                    { size: "small", danger: true, onClick: () => remove(item.host) },
                    "删除",
                  ),
                ),
              ),
            ),
    ),
  );
}

/** 语言：保存后立即按新语言重渲染；可选值来自后端 GET /language。 */
function LanguagePanel() {
  const [language, setLanguage] = React.useState(
    String(window.__qwenpawNodeBridgeLang || "zh"),
  );
  const [supported, setSupported] = React.useState(["zh", "en"]);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    request(LANGUAGE_PATH, "GET")
      .then((data) => {
        if (data && data.language) setLanguage(String(data.language));
        if (data && Array.isArray(data.supported) && data.supported.length) {
          setSupported(data.supported.map(String));
        }
      })
      .catch((error) => message.error(error.message || t("读取语言设置失败")))
      .finally(() => setLoading(false));
  }, []);

  const save = async (next) => {
    setSaving(true);
    try {
      const data = await request(LANGUAGE_PATH, "PUT", { language: next });
      const applied = String((data && data.language) || next);
      setLanguage(applied);
      applyLanguage(applied);
      message.success(t("语言设置已保存"));
    } catch (error) {
      message.error(error.message || t("保存语言设置失败"));
    } finally {
      setSaving(false);
    }
  };

  return h(
    Space,
    { direction: "vertical", size: 12, style: { width: "100%" } },
    h(
      Text,
      null,
      "语言只影响 Bridge 自己的提示与设置页，不改变 QwenPaw 控制台的语言。",
    ),
    h(Select, {
      value: language,
      loading,
      disabled: saving,
      style: { width: 220 },
      onChange: save,
      // 显示名用各语言自己的写法（zh 显示「简体中文」，en 显示 English），不做互译。
      options: supported.map((code) => ({
        value: code,
        label: { zh: "简体中文", en: "English" }[code] || code,
      })),
    }),
  );
}

/**
 * 插件设置页外壳。
 *
 * 菜单项只有一个（「QwenPaw Node Bridge」），页内按功能分块：目前只有 SSH 中继，
 * 后续要加检索、数据存储等设置时，在 BLOCKS 里追加一项即可，不用再注册路由。
 * `id` 用作锚点与折叠状态，改名会丢失用户已展开与否的偏好，因此保持稳定。
 */
const BLOCKS = [
  {
    id: "pairing",
    title: "设备配对",
    description: "签发手机端登录用的访问令牌，并显示可直接扫描的二维码。",
    render: () => h(PairingPanel),
  },
  {
    id: "dataStorage",
    title: "数据存储",
    description: "查看 Bridge 保存的智能体数据与插件数据。",
    render: () => h(DataStoragePanel),
  },
  {
    id: "ssh",
    title: "SSH 中继",
    description: "配置手机端「Bridge 中继」使用的 SSH 目标。",
    render: () => h(SshSettingsPanel),
  },
  {
    id: "relay",
    title: "TCP 中继",
    description: "配置 VNC 等普通 TCP 服务，客户端插件经 WebSocket 转发。",
    render: () => h(RelaySettingsPanel),
  },
  {
    id: "trusted",
    title: "受信任的连接",
    description: "与 App 侧配合，决定哪些地址可以下发 SSH 凭据、配对令牌等敏感内容。",
    render: () => h(TrustedAddressesPanel),
  },
  {
    id: "logs",
    title: "插件日志",
    description: "查看设置变更、SSH 连接与修复动作的最近记录；内容已在服务端脱敏。",
    render: () => h(LogsPanel),
  },
  {
    id: "language",
    title: "语言",
    description: "设置 Bridge 设置页与后端提示使用的语言。",
    render: () => h(LanguagePanel),
  },
  {
    id: "about",
    title: "关于",
    description: "查看插件与服务端版本，设置每日更新检查。",
    render: () => h(AboutPanel),
  },
];

function BridgeSettingsPage() {
  const [openId, setOpenId] = React.useState(BLOCKS[0] ? BLOCKS[0].id : null);

  // 语言切换后重渲染整个设置页；文案在 h() 的渲染层统一翻译。
  const [, setLanguageTick] = React.useState(0);
  React.useEffect(() => {
    const onChange = () => setLanguageTick((value) => value + 1);
    window.addEventListener(LANGUAGE_EVENT, onChange);
    return () => window.removeEventListener(LANGUAGE_EVENT, onChange);
  }, []);

  // 页面加载时读一次状态，有新版本就弹一次轻提示。放在外壳而不是「关于」块里：
  // 块只有展开时才挂载，放在块里会导致没展开就永远不提示。
  React.useEffect(() => {
    request(UPDATE_STATUS_PATH, "GET")
      .then((status) => {
        if (!status || !status.update_available || !status.notify_console) return;
        if (updateNoticeShown) return;
        updateNoticeShown = true;
        message.info(
          tf("QwenPaw Node Bridge 有新版本 {version}，可在「关于」块查看", {
            version: status.latest_version || "",
          }),
        );
      })
      .catch(() => {
        // 更新状态读不到不影响设置页其它分块。
      });
  }, []);

  return h(
    "div",
    null,
    h(
      Paragraph,
      { style: { marginBottom: 16 } },
      "来自 QwenPaw Node Bridge 的设置。每块设置独立保存，改动不会影响其它块。",
    ),
    h(
      Space,
      { direction: "vertical", size: 16, style: { width: "100%" } },
      ...BLOCKS.map((block) =>
        h(
          Card,
          {
            key: block.id,
            title: block.title,
            extra: h(
              Button,
              {
                type: "link",
                size: "small",
                onClick: () => setOpenId((current) => (current === block.id ? null : block.id)),
              },
              openId === block.id ? "收起" : "展开",
            ),
          },
          h(
            Text,
            { style: { display: "block", marginBottom: openId === block.id ? 16 : 0 } },
            block.description,
          ),
          openId === block.id ? block.render() : null,
        ),
      ),
    ),
  );
}

// 语言优先级与后端一致：Bridge 语言 → Console 语言 → 中文。
// 当前只有 zh，读取失败也不影响界面。
request(LANGUAGE_PATH, "GET")
  .then((data) => (data && data.language ? String(data.language) : null))
  .catch(() => null)
  .then((lang) => {
    if (lang) {
      applyLanguage(lang);
      return;
    }
    return request("/settings/language", "GET").then((data) => {
      const fallback = data && (data.language || data.value);
      if (fallback) applyLanguage(fallback);
    });
  })
  .catch(() => {
    // 旧版核心可能没有这个端点，保持默认中文。
  });

if (!window.__qwenpawNodeBridgeSshRoute) {
  window.__qwenpawNodeBridgeSshRoute = true;
  window.QwenPaw.registerRoutes("qwenpaw-node-bridge", [
    {
      path: "/plugin/qwenpaw-node-bridge/ssh",
      label: "QwenPaw Node Bridge",
      // 2.3.0 的 registerRoutes 读顶层 title 生成路由 meta；2.2.2 读 meta.title。
      // 两处都给，跨版本都能显示正确的浏览器标题（缺省会回落成路径末段 “Ssh”）。
      title: "QwenPaw Node Bridge",
      meta: { title: "QwenPaw Node Bridge" },
      icon: h(BridgeIcon),
      component: BridgeSettingsPage,
      priority: 10,
    },
  ]);
}

export {};

# 自动更新（UPDATE）

> 适用版本：**桌面客户端 v0.1.1 起（Windows NSIS 安装包）；已发布 0.1.6**。源码 / Docker 部署不走这条通道。
> 本文记录机制、配置、更新源的实测结果、发布流程与签名密钥的保管方式。

## 1. 用户看到什么

- **启动时自动检查**：桌面客户端启动后读 `config.update.auto_check`（默认 `true`），在后台检查一次；
  发现新版本只弹通知「QualiQuery vX 可用」，**不会静默下载或安装**。自动检查失败不打扰用户
  （网络不可达或清单尚未发布时静默）；手动检查会显示各源失败原因。
- **设置 → 更新** tab（仅桌面端出现）：
  - 当前版本、平台、当前更新通道与更新源；
  - **检查更新** → **下载更新** → **立即安装并重启**；
  - **探测可用更新源**：对 GitHub 直连与内置镜像逐个请求更新清单，显示是否可达、延迟、清单里的版本；
  - 下载时显示进度与「正在校验更新包签名…」。
- **安装前验签**：下载的安装包由 `tauri-plugin-updater` 用内嵌在桌面壳的公钥
  （`tauri.conf.json → plugins.updater.pubkey`）验证 minisign 签名；失败或字节被改动都会被拒绝。
  通过后才允许点「立即安装」。Windows 上由 NSIS 安装器接管：应用退出，安装完成后自动拉起新版本。
- **用户数据不动**：配置、数据库、证据都在 `%APPDATA%\io.qualiquery.desktop`；安装器只覆盖程序目录。

> ⚠️ **v0.1.0 没有更新器**：0.1.0 用户需要手动安装一次 v0.1.1 或更高（当前 v0.1.4）；v0.1.1 起才能自动升级。
> v0.1.4 已发布新的清单与安装包；真实「旧版 → 新版」的应用内自动升级仍需在 Windows 客户端上实测（0.1.1→0.1.4）。

## 2. 配置：`update` 分组

`config.yml` 新增一个顶层分组（`GET/PUT /api/config` 可读写，`editable` 已包含 `update`）：

```yaml
update:
  auto_check: true          # 启动后自动检查一次（只通知，不静默安装）
  channel: stable           # 目前只支持 stable
  mirror: auto              # auto | direct | ghproxy.net | gh-proxy.com
  endpoint: ''              # 可选：https:// 开头的自定义更新清单；非空时完全覆盖内置源
```

| 字段 | 说明 |
| --- | --- |
| `auto_check` | `false` 时启动不检查，仍可在「设置 → 更新」手动检查。 |
| `channel` | 目前只有 `stable`；其他值会被后端配置校验拒绝（预留 beta 通道）。 |
| `mirror` | `auto`：GitHub 直连优先，失败依次回退 `ghproxy.net` → `gh-proxy.com`。`direct`：只用 GitHub。也可固定某一个镜像。 |
| `endpoint` | 自建 / 企业内网更新源：填**完整清单 URL**（≤500 字符，必须 `https://`）。填写后只试这一个源，不再回退内置镜像。 |

- 桌面端「更新」tab 的操作按钮直接用**当前表单里未保存的值**，改完源无需先点「保存配置」；
  点「保存配置」才写入 `config.yml` 让下次启动沿用。
- 服务端 profile（浏览器 / Docker / 源码）不显示这个 tab；即使 `config.yml` 有 `update` 分组也不会被用来更新。
- 浏览器里的「更新」没有后端执行者：更新是在 Tauri 壳（Rust）里完成的，前端通过 Tauri IPC 调 `desktop_update_*` 命令。

## 3. 更新源与回退

### 3.1 候选顺序（`mirror: auto`）

1. `direct` → `https://github.com/QualiQuery/QualiQuery/releases/latest/download/latest.json`
2. `ghproxy.net` → `https://ghproxy.net/https://github.com/QualiQuery/QualiQuery/releases/latest/download/latest-ghproxy-net.json`
3. `gh-proxy.com` → `https://gh-proxy.com/https://github.com/QualiQuery/QualiQuery/releases/latest/download/latest-gh-proxy-com.json`

每个镜像有**专属清单**：清单里的安装包 URL 也带有同前缀
（`https://ghproxy.net/https://github.com/.../QualiQuery_0.1.4_x64-setup.exe`）。
这样「检查」和「下载」走同一个源；某个镜像只代理附件不代理清单（或反之）时不会半路卡住。
下载失败会在同一个 `auto` 顺序里换下一个源；每个候选都用同一把公钥验签，**换源不会降低校验要求**。

### 3.2 2026-12-23 实测（本机上海电信/家宽，探针只验证 Release 的 `SHA256SUMS.txt`）

| 候选 | 结果 | 耗时 | 备注 |
| --- | --- | ---: | --- |
| GitHub 直连 | ✅ 200，哈希匹配 | 3.61 s | 内置，首选 |
| ghproxy.net | ✅ 200，哈希匹配 | 3.14 s | 内置，第一回退 |
| gh-proxy.com | ✅ 200，哈希匹配 | 0.79 s | 内置，第二回退 |
| ghfast.top | ❌ DNSError | 0.13 s | 未内置 |
| ghproxy.cc | ❌ DNSError | 0.14 s | 未内置 |
| gh.llkk.cc | ❌ 超时 | 21.32 s | 未内置 |
| github.moeyy.xyz | ❌ DNSError | 0.14 s | 未内置 |
| hub.gitmirror.com | ❌ DNSError | 0.12 s | 未内置 |

> 探针脚本：`.probe/probe_mirrors.py`（本地，not tracked）。期望哈希取自 v0.1.0 Release 的
> `SHA256SUMS.txt`：`5897FD65…C5E375`。**公共镜像随地域、时间波动**，这里的结果只代表当时本机；
> 客户端「设置 → 更新 → 探测可用更新源」可随时复测。只内置实测通过的镜像，且始终优先官方直连。

## 4. 更新清单（latest.json）

0.1.6 的 Tauri v2 更新清单使用以下格式。该次构建的 `notes` 为空，完整变更见[发行说明](RELEASE-NOTES-0.1.6.md)。

```json
{
  "version": "0.1.6",
  "notes": "",
  "pub_date": "2027-01-01T08:05:50Z",
  "platforms": {
    "windows-x86_64-nsis": {
      "signature": "<QualiQuery_0.1.6_x64-setup.exe.sig 的内容>",
      "url": "https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.6/QualiQuery_0.1.6_x64-setup.exe",
      "sha256": "…（附加审计字段，供人工核对）"
    },
    "windows-x86_64": { "…同上…": "…" }
  }
}
```

- `windows-x86_64-nsis` 与 `windows-x86_64` 都写（Tauri 先找带 bundle type 的键，再回退通用键）。
- `sha256` 是给发布者 / 安全研究者做完整性对账的附加字段；**客户端强制校验的是 minisign 签名**
  （签名覆盖整个安装包字节）；手动下载的用户还可对照 `SHA256SUMS.txt`。
- 自定义更新源只需要产出一份同样格式的 `latest.json`，并把安装包放在其 `url` 可下载的位置。
- **必须把 `.sig` 与 `latest.json` 上传到**「最新一个 GitHub Release」的 assets 中（`latest/download` 路径才会解析到它）。

### 4.1 生成和验证

从仓库根目录运行。先按下一节配置更新签名密钥。若已接入 Windows 代码签名，请使用[带证书的构建命令](CODE-SIGNING.md)替换第一行。

```powershell
.\scripts\desktop-build.ps1 -Bundles nsis
python scripts/check_desktop_bundle.py
uv run --locked --extra desktop python scripts/make-latest-json.py --version 0.1.6 --notes-file docs/RELEASE-NOTES-0.1.6.md
```

版本号和说明文件随本次发布替换。脚本通过 `cryptography` 核对客户端公钥标识、安装器签名及可信注释签名，要求注释包含唯一、匹配的版本号。新构建客户端开启 `requireSignedVersion`。原有 0.1.5 安装器的签名已包含版本号，已安装的客户端配置不会随仓库修改而改变。

如果显式提供 `--sha256sums`，校验文件必须存在且包含正确的安装器条目。校验和错误返回 3，缺少安装器、签名无效或镜像参数不合法返回 2。校验未通过时不改写清单。每次发布都应使用新的输出目录，避免误传上一次的文件。

默认在 `dist/update` 输出直连及两个镜像文件。使用 `--mirrors` 不附带参数可只生成直连清单。用 `--pub-date` 指定 UTC 发布时间，`--out-dir` 指定输出目录。

## 5. 签名密钥

客户端信任的公钥见 `apps/desktop/src-tauri/tauri.conf.json` 的 `plugins.updater.pubkey`。私钥仅由发布者保管，存放在仓库外并离线备份。构建时向 Tauri CLI 提供 `TAURI_SIGNING_PRIVATE_KEY`，如有口令则另设 `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`。GitHub Actions 使用同名 Secrets。不要把值写进脚本、提交、日志或文档。

更换公钥前要规划旧客户端的迁移。私钥丢失或泄漏时暂停自动更新，通过可信渠道发布新公钥与手动安装说明。

## 6. 发布与验收

按[发布清单](PUBLISH.md)核对三份清单，确保每个 URL 指向本次版本、签名与下载内容对应。只发布新版本，保留旧版本所有资产。公开后复查 `releases/latest/download/latest.json` 与最终文件是否一致。

0.1.6 的[签名核验记录](CODE-SIGNING.md)与[安装验收范围](INSTALL-CHECKLIST.md)分别记录文件核验和运行测试。客户端从界面发起下载、退出、重新启动的完整路径仍需交互验收。

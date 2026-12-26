# 自动更新（UPDATE）

> 适用版本：**桌面客户端 v0.1.1 起（Windows NSIS 安装包）；当前 0.1.3**。源码 / Docker 部署不走这条通道。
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

> ⚠️ **v0.1.0 没有更新器**：0.1.0 用户需要手动安装一次 v0.1.1 或更高（当前 v0.1.3）；v0.1.1 起才能自动升级。
> v0.1.3 已发布新的清单与安装包；真实「旧版 → 新版」的应用内自动升级仍需在 Windows 客户端上实测（0.1.1→0.1.3）。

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
（`https://ghproxy.net/https://github.com/.../QualiQuery_0.1.3_x64-setup.exe`）。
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

Tauri v2 static manifest 格式：

```json
{
  "version": "0.1.3",
  "notes": "…与 docs/RELEASE-NOTES-0.1.3.md 相同…",
  "pub_date": "2026-12-26T13:50:00Z",
  "platforms": {
    "windows-x86_64-nsis": {
      "signature": "<QualiQuery_0.1.3_x64-setup.exe.sig 的内容>",
      "url": "https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.3/QualiQuery_0.1.3_x64-setup.exe",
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

### 4.1 生成

```powershell
# 构建（需要 TAURI_SIGNING_PRIVATE_KEY；见 §5）
.\scripts\desktop-build.ps1 -Bundles nsis
# 生成 dist/update/latest.json、latest-ghproxy-net.json、latest-gh-proxy-com.json
$py = 'E:\ProgramData\Miniconda3\envs\qualiquery\python.exe'
& $py scripts\make-latest-json.py --version 0.1.3 --notes-file docs\RELEASE-NOTES-0.1.3.md
```

- 脚本校验安装包与 `<exe>.sig` 存在；若安装包旁或仓库根有 `SHA256SUMS.txt` 且含该文件名，核对 SHA256，不一致返回 3；
- `--mirrors 'ghproxy.net=https://ghproxy.net/' 'gh-proxy.com=https://gh-proxy.com/'`（默认这两个）生成镜像专属清单；
  不传镜像用 `--mirrors`（空列表）只生成 `latest.json`；
- `--pub-date` 可指定清单时间（默认当前 UTC 时间）；`--out-dir` 默认 `dist/update`（已 gitignore）。

## 5. 签名密钥

- 本次生成的密钥对（minisign/Ed25519，2026-12-23）：
  - 私钥：保存在**仓库外**的受限目录（由构建者本机保管，无口令；**不入库、不写进文档或日志、不外传**）；
  - 公钥：其全文已写入 `apps/desktop/src-tauri/tauri.conf.json` 的 `plugins.updater.pubkey`（可公开）。
- 建议给私钥加口令并做离线备份；如果导入了 CI secret，口令放 `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`。
- 构建签名：给 Tauri CLI 设环境变量 `TAURI_SIGNING_PRIVATE_KEY=<私钥文件路径或内容>`；
  `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` 为空（当前密钥未设口令）。
- **GitHub Actions（`desktop-release`）**：把私钥内容配到仓库 Secrets 名 `TAURI_SIGNING_PRIVATE_KEY`，
  workflow 在 build 步骤 `env:` 中传入即可；不要把私钥写进 workflow 文件。
- **只要私钥泄漏或丢失**：泄漏 = 立刻停用此公钥（新版本换公钥，老版本无法自动迁到新密钥，需公告让用户手动装一次）；
  丢失 = 已装 v0.1.3 的用户再也无法验证新包，只能手动下载安装。请离线备份私钥。
- 公钥不可变：换 key 后旧客户端不能自动升级到用新 key 签的包。密钥轮换是 breaking change，要慎重。

## 6. 发布步骤（v0.1.1 首次带更新器，v0.1.3 同流程）

1. 在发布仓 `E:\QualiQuery-release`（不是开发仓）提交本次代码，打 tag `v0.1.3`，推 main + tag；
2. 在开发仓（或干净 checkout）用上面的 env 执行 `scripts\desktop-build.ps1 -Bundles nsis`，产物：
   `apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.3_x64-setup.exe` 及同名 `.sig`；
3. 更新 `SHA256SUMS.txt`（安装包 SHA256），执行 `scripts/make-latest-json.py`；
4. GitHub Release `v0.1.3` 上传：`QualiQuery_0.1.3_x64-setup.exe`、`.exe.sig`、
   `latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`、`SHA256SUMS.txt`；
5. 确认 Release 是 `latest`（非 draft / prerelease），再验证 `releases/latest/download/latest.json` 可访问；
6. **不要覆盖 / 删除旧版本（v0.1.0 / v0.1.1）的资产**，每个版本另发新 Release。

> 注意：`latest.json` 里的 `url` 指向 `releases/download/v0.1.3/...` 固定版本 URL；
> 后续版本需要在新 Release 里放新的 `latest*.json`（`releases/latest` 会随最新 Release 自动指向它）。

## 7. 已验证 / 未验证

- ✅ 后端 `update` 配置校验（非法 endpoint / mirror / channel 被拒）、`/api/config.editable` 暴露、示例配置可解析；
- ✅ `make-latest-json.py`：清单格式、镜像前缀、SHA256 不一致拒绝、缺 `.sig` 拒绝（`tests/test_update_config.py`，12 项）；
- ✅ 全量测试 **428 passed**（2026-12-26 重跑）、`ruff` 全绿、前端 `vue-tsc --noEmit && vite build` 通过；
- ✅ Rust release 编译通过：桌面壳接入 `tauri-plugin-updater 2.14.1` + `tauri-plugin-process 2.4.0`；
- ✅ v0.1.3 NSIS 安装包出包：33,036,746 B / 31.51 MiB，SHA256
  `D29A27516039384100015067EF1ED24D7606B15CDCC0A9EE5966DE2BA5B52464`；产出 `.exe.sig` 与三份清单；
- ✅ `.exe.sig` 用 `tauri.conf.json` 的公钥独立验签通过，trusted comment 验签通过，改动 1 字节即验签失败；
- ✅ 打包后 sidecar 冒烟：`/api/health` 返回 `version=0.1.3, sources=12`，`/api/config` 的 `update` 分组可读写、非法值被拒；
- ⚠️ **未验证**：真正从旧版到新版的自动升级（需要下一版）——本机没有干净 Windows VM，也不应对用户机器做未经确认的安装；
  `tauri-plugin-updater` 的完整 NSIS `/UPDATE` 流程（退出 → 替换 → 自动重启）待下一版发布时实测。
  已针对该流程做了两处防护：调用 `update.install()` 前应用会退出（`on_before_exit` 钩子先停 sidecar 避免锁文件）；
  下载阶段的请求超时放宽到 10 分钟（检查清单仍为 15 秒）。
- ⚠️ 安装包仍未做 Windows Authenticode 代码签名（SmartScreen 提示可能依旧），
  更新器 minisign 签名只保证「内容来自本项目且未被改动」，不等同于代码签名。

# Windows 安装验收

## 0.1.7

[托管 Windows 验收](https://github.com/QualiQuery/QualiQuery/actions/runs/53256324436)通过全新安装、从 0.1.4 升级、保留无关文件、已安装的 MCP 调用与卸载。此结果对应 NSIS 安装器，未覆盖 MSI 交互安装、SmartScreen 或重启。测试机在一次性环境中选择清理数据。保留数据卸载仍需按下方清单另测。

## 当前源码的额外验收

- [ ] 在包含空格和中文的目录安装。确认退出码为 0，且当前用户的 `Software\Microsoft\Windows\CurrentVersion\Uninstall\QualiQuery` 中版本号、安装路径和卸载命令均指向新安装。无法登记时应提示失败，静默模式返回非零值。
- [ ] 完全退出已有实例，用可写的绝对路径设置 `QUALIQUERY_HOME`。预先放入 `profile.yml`，确认启动后此文件保持原样，`/api/config` 的 `profile` 为 `desktop`，WebView2 在指定目录的 `webview` 下创建数据。
- [ ] 在全新会话中取消自定义目录，确认默认配置目录和 WebView2 均可用。打开 `/demo`，执行查询，退出后再启动，确认历史可读。
- [ ] 保留数据卸载，核对进程退出、端口释放、程序文件和对应卸载项消失。重装后检查历史，确认其他 MCP 客户端的配置和数据仍可使用。

## 0.1.6

本版安装器为 `QualiQuery_0.1.6_x64-setup.exe`，共 31,688,545 字节。[托管 Windows 测试](https://github.com/QualiQuery/QualiQuery/actions/runs/53110009773)覆盖 NSIS 全新安装、从 0.1.4 原地升级、旧网页资源清理、已安装 MCP 和卸载。MSI 仅核对了文件哈希与构建来源。交互界面、SmartScreen 和实际重启仍需在独立系统确认。

## 0.1.5 历史记录

0.1.5 正式安装器为 `QualiQuery_0.1.5_x64-setup.exe`，共 33,047,370 字节。

原安装器 SHA256 为 `3703bb843906ab560c37fc2e9af24d2370f771221a67de694e518254d1acc7d0`。[安装前验证文件](CODE-SIGNING.md)。

- [GitHub 托管 Windows 测试](https://github.com/QualiQuery/QualiQuery/actions/runs/53099721209)通过了全新安装、卸载、先卸载 0.1.4 再安装 0.1.5。检查覆盖注册表、安装路径、Web 入口、冻结服务版本与 MCP 调用。测试机使用临时数据，自动化卸载带清理数据参数。
- [原地升级测试](https://github.com/QualiQuery/QualiQuery/actions/runs/53099054235)确认正式包从 0.1.4 升级后服务可用，但卸载后仍有旧的 `_up_\web-dist` 静态资源。新构建会按旧安装包的文件清单清理，保留其他文件。请勿递归删除安装目录。
- 以下手动检查需另用没有开发工具的 Windows 10/11 虚拟机，覆盖交互界面、WebView2、用户数据、快捷方式和 SmartScreen。托管 runner 的静默流程不能验证这些项目。

---

## 0. 准备

| 项 | 要求 |
| --- | --- |
| 系统 | Windows 10 21H2+ / Windows 11，**未预装** Python、Node、Rust |
| 权限 | 普通用户（非管理员）先测一遍；再用管理员测一遍 |
| 网络 | 能访问 `127.0.0.1` 与目标政府站（安装本身不需要联网） |
| 快照 | 装前打一个干净快照，便于反复 |

```powershell
# 校验安装包（应与发布页一致）
Get-FileHash .\QualiQuery_0.1.6_x64-setup.exe -Algorithm SHA256
# 5ECBBCE3DB13CC937BFE34E4CB98F2CE5742ED0908D7DCB17F50E503AD25ABAB
```

## 1. 安装

- [ ] 双击 `setup.exe` → 出现安装向导 → 选择安装目录 → 完成
- [ ] 安装过程**不**要求安装 Python / .NET / WebView2 之外的东西
- [ ] 若系统缺 WebView2：安装器应给出明确提示或自动安装（记录实际行为）
- [ ] 安装完成后开始菜单出现 QualiQuery，桌面快捷方式（若有）可启动

## 2. 首次启动

- [ ] 双击图标 → 3 秒内出现主窗口（首次可能稍慢，记录秒数：____）
- [ ] 默认页是「一键全查」，不是空白页/报错页
- [ ] 顶栏「12 个数据源」pill 有 tooltip 内容（不是空白；数字来自当前 `/api/health.sources`）
- [ ] 托盘出现图标；右键菜单有「打开主窗口 / 复制本地地址 / 查看日志 / 退出」
- [ ] 查一条 `baidu.com`：15–30s 内有结果；「未取到」区块列出了被拦截/需人工的口径

## 3. 关闭到托盘 vs 退出

- [ ] 点窗口右上角 × → 窗口消失、**进程仍在**（任务管理器可见 `qualiquery-desktop.exe`）
- [ ] 托盘左键点击 → 窗口回来
- [ ] 托盘右键 → 退出 → 进程消失、端口释放（`Get-NetTCPConnection -LocalPort 17823` 无结果）

## 4. 开机自启

- [ ] 设置 →「启动」→ 打开「开机自启」→ 保存
- [ ] 检查注册表：`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 下出现 `QualiQuery`
      （管理员安装时可能在 `HKLM`，记录实际位置：____）
- [ ] 注销/重启 → 登录后**不弹窗口**，托盘有图标（`--minimized` 生效）
- [ ] 关闭自启 → 注册表项消失

## 5. 端口与配置

- [ ] 设置 →「系统」：**没有** 监听地址 / 端口 / 托管 Web UI 三项
- [ ] 尝试 PUT 一个 `system.host=0.0.0.0`（可用设置页的高级 JSON）→ 返回 `restart_required:false`，
      重启后仍是 127.0.0.1（桌面端锁定回环）
- [ ] 若 17823 被别的程序占用：启动应给出可读错误，而不是静默失败（记录行为）

## 6. 升级

- [ ] 保留上一版安装，直接运行新版 `setup.exe`
- [ ] 覆盖安装成功；**数据不丢**：历史记录（查询历史）仍在
- [ ] 版本号更新（设置/关于或 `/api/health` 的 version）
- [ ] 设置 →「更新」tab：显示当前版本 v0.1.6；「探测可用更新源」能列出 GitHub 直连与镜像结果
- [ ] 未来版本：在「设置 → 更新」点「检查更新 → 下载更新 → 立即安装并重启」，确认验签与自动重启（v0.1.0 没有更新器，不能从 0.1.0 自动升级）

## 7. 卸载

- [ ] 设置 → 应用 → QualiQuery → 卸载
- [ ] 程序目录删除；开始菜单项删除；托盘进程已退出
- [ ] `%APPDATA%\io.qualiquery.desktop` 与 `%LOCALAPPDATA%\QualiQuery` 的行为（保留 or 删除）——
      记录实际行为；**保留用户数据**更友好，但必须可手动删干净
- [ ] 注册表无残留 `QualiQuery` 项

## 8. 记录表（填完贴进发布说明）

| 项 | 结果 | 备注 |
| --- | --- | --- |
| 首次启动耗时 | ____ s | |
| 安装是否要求管理员 | 是 / 否 | |
| WebView2 处理方式 | 自带 / 提示 / 失败 | |
| 关闭到托盘 | 通过 / 失败 | |
| 自启注册表位置 | HKCU / HKLM | |
| 升级后数据保留 | 是 / 否 | |
| 卸载残留 | 无 / 有（列路径） | |

---

## 已知不在本清单范围

- macOS / Linux 桌面包（当前只发 Windows NSIS）
- 多用户同时登录同一台机器的场景
- 企业域环境下的软件限制策略（AppLocker / SmartScreen 拦截需单独验证）

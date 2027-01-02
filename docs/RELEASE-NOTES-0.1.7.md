# QualiQuery 0.1.7 · 网信办备案分列与 Windows 启动修复

[Windows x64 安装器](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery_0.1.7_x64-setup.exe) · [便携 ZIP](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-0.1.7-portable-windows-x64.zip) · [虚构报告](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-demo.html) · [PyPI](https://pypi.org/project/qualiquery/0.1.7/) · [九种客户端接入指南](https://github.com/QualiQuery/QualiQuery/blob/v0.1.7/docs/MCP.md)

## AI 可以分别读取登记主体和产品

网信办记录新增 `subject_name`（登记主体）和 `product_name`（算法、模型或服务名）。单查、批量、主体报告和 Markdown 使用相同的字段。原有 `scope` 继续保留。来源缺少独立字段时，QualiQuery 不会按标点猜测公司名称，也不会把产品名称当成主体命中。

更新后，先用下面的命令检查 MCP。首次运行会下载依赖，自检使用离线示例。

```bash
uvx --from "qualiquery[mcp]==0.1.7" qualiquery mcp-doctor --json
```

已固定旧版本的客户端请把 `--from` 后的包版本改为 `0.1.7`，重启后调用 `quali_demo`。在网信办记录中核对这两个名称，再用 `quali_plan` 预览真实查询范围。此版也修复了从仓库内虚拟环境安装 MCP 时的路径判断。

## Windows

- 服务程序随附 `qualiquery-runtime` 目录，启动时无需将 Python 运行库解压到系统临时目录。请保留同目录的运行库和 `web-dist`。
- 原生窗口支持用绝对路径指定 `QUALIQUERY_HOME`，保留已有的 `profile.yml`。若窗口无法启动，可在安装目录运行 `.\qualiquery-server.exe --browser auto`，输入 `q` 回车退出。浏览器模式只监听本机回环地址。
- NSIS 安装器会复核安装路径、版本和卸载命令。卸载后若仍存在指向该副本的卸载项，程序会报告失败。此检查不能解除系统写入限制。

## 下载验证

请对照本次 Release 的 `SHA256SUMS.txt` 和 `SHA256SUMS-portable.txt` 验证下载。应用内更新使用 Tauri 签名，GitHub 构建证明可核对产物来源。Windows 文件没有 Authenticode 发布者证书，系统可能显示未知发布者。

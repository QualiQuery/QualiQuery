# 发布操作清单（0.1.0）

> 目标：把第一版推上 GitHub，并让首页在 10 秒内说得清「这是什么、给谁用、怎么装」。
> 当前状态：代码与文档已冻结，`E:\QualiQuery-release` 是干净的单提交仓库（300 文件，`.git` 3.5 MB）。

---

## 0. 为什么有两个仓库

| 目录 | 用途 | 大小 |
| --- | --- | --- |
| `E:\QualiQuery` | 开发仓库，**完整 41 次提交历史** | `.git` ≈ 398 MB（历史里塞过 PyInstaller 产物） |
| `E:\QualiQuery-release` | **发布用**，单提交 + `v0.1.0` tag | 300 文件 / `.git` 3.5 MB |

历史里的 `tmp_dist/`、`tmp_build/` 有 30+ MB 的 `qualiquery-server.exe` 与 `.pkg` blob。
**不要直接推开发仓库**——第一次 `git push` 会把 398 MB 推上去，且之后改不回来（除非 force-push 并通知所有已 clone 的人）。

## 1. 填仓库地址

```powershell
cd E:\QualiQuery-release
python scripts/set-repo-url.py https://github.com/<你的账号>/<仓库名>
git diff        # 只会改 server.json 的 homepage / repository.url
git add -A; git commit -m "chore: 填写仓库地址"
```

## 2. 建空仓库并推送

在 GitHub 上新建仓库（**不勾** README / .gitignore / LICENSE，因为这里已经有了），然后：

```powershell
cd E:\QualiQuery-release
git remote add origin https://github.com/<你的账号>/<仓库名>.git
git push -u origin main
git push origin v0.1.0
```

推完检查：仓库首页应该渲染 README 的 demo.gif；Actions 里 CI 自动跑起来（pytest + ruff + 前端构建 + 能力矩阵校验）。

## 3. 发 Release

1. GitHub → Releases → **Draft a new release**
2. Tag 选已有 `v0.1.0`
3. 标题：`QualiQuery 0.1.0`
4. 正文：直接复制 [`docs/RELEASE-NOTES-0.1.0.md`](RELEASE-NOTES-0.1.0.md) 全文
5. 上传 Assets：
   - `QualiQuery_0.1.0_x64-setup.exe`（25.5 MB，从 `apps/desktop/src-tauri/target/release/bundle/nsis/` 取）
   - `SHA256SUMS.txt`
6. 勾选 `Set as the latest release` → Publish

**发布前必须确认**：exe 的 SHA256 与 `SHA256SUMS.txt`、Release 正文里写的一致。
不一致说明包是旧代码打的，别发。

## 4. 仓库设置（都是免费且值得做的）

| 位置 | 设置 |
| --- | --- |
| Settings → General → Features | 勾 Issues、Discussions（收反馈用） |
| Settings → General → Social preview | 传一张 1280×640 的截图（用 `docs/screenshots/entity/real-03-result.png` 裁） |
| Settings → Topics | `china` `gov-data` `compliance` `fastapi` `vue` `mcp` `due-diligence` `osint`（挑 8–10 个） |
| Settings → Branches | `main` 保护：要求 CI 通过才能合并 |
| About | 填 Description + 勾 Topics，链接 Website 留空 |

## 5. 发布帖（比代码更影响传播）

`docs/LAUNCH.md` 里已有骨架。发布帖的关键是**第一屏不要写免责声明**，先给结论：

- 一句话是什么：输入公司名，输出一张带时间戳和证据链的资质矩阵
- 一个硬数字：21 个口径、20 个可用、25.5 MB 安装包、337 测试
- 一张真实结果图（不是架构图）
- 明确的边界：三个口径要浏览器、软著未接入、查不到 ≠ 没有
- 诚实的技术细节：瑞数为什么没逆（有独立报告），比"全都支持"更让人信

发布顺序建议：GitHub Release → 即刻/知乎（技术向长文）→ V2EX（`/go/create`，标题别夸张）→ 少数派（如果要，一周后）。

## 6. 发布后 72 小时

盯这三类 issue：

1. **「某个口径查不到」**——大概率源站改版，不是安装问题。先跑 `python scripts/field_coverage.py` 看当前可用率。
2. **「Windows 装不上 / 被杀软报毒」**——未签名 exe 的常见问题，回复里给 SHA256 与 VirusTotal 链接。
3. **「能不能加 XX 省」**——是 roadmap，不是 bug，指到 `docs/DESIGN.md` 的覆盖边界。

## 7. 仍未做（诚实清单，别在发布帖里说成已完成）

- 安装包未在干净 Windows 虚拟机上验「安装 → 升级 → 卸载」，清单在 [`INSTALL-CHECKLIST.md`](INSTALL-CHECKLIST.md)
- 三个口径需要浏览器内核（源码 `pip install -e ".[browser]"` 可用，安装包与 Docker 不内置）
- 软著查询未接入（源站整站维护）
- 增值电信实时查询需人工输 7 位码

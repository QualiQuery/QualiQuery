# -*- mode: python ; coding: utf-8 -*-
"""QualiQuery 桌面 sidecar 的 PyInstaller 配方（体积优先）。

为什么不用命令行参数：可排除项一多，``desktop-build.ps1`` 里那一行会变成几百字符
的 ``--exclude-module`` 串，既没法注释也容易漏。配方写在 spec 里能按组解释。

三条原则：

1. **不做功能裁剪**：排除的都是「本程序任何路径都不会碰到」的模块（GUI、
   测试框架、构建期工具、用不到的图片编解码器）；
2. **显式兜底而不是依赖推断**：``numpy`` 已从源码移除（验证码求解器改成纯 Python），
   仍然显式 exclude——不然 sqlalchemy 这类库里的可选 import 会把它连带拖进来；
3. **不用 UPX**：Windows 上 UPX 压过的 exe 是杀软重点误报对象，压缩交给 NSIS 的
   solid LZMA（安装包那一步）。这里只做「少塞东西」。

构建：``python -m PyInstaller scripts\\qualiquery-server.spec``
（``desktop-build.ps1`` 会带上 ``--distpath``/``--name`` 一起调）
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
WEB_DIST = ROOT / "apps" / "web" / "dist"
ENTRY = str(ROOT / "scripts" / "desktop_server.py")
SKILL_FILE = SRC / "qualiquery" / "skills" / "qualiquery" / "SKILL.md"

# ------------------------------------------------------------------ 排除清单
EXCLUDED_MODULES = [
    # 1) 历史最重的一块：numpy 会把 numpy.libs 里 19.5MB 的 OpenBLAS 整个带进来。
    #    验证码求解器已改纯 Python，这里显式排除，防止被别的库的可选 import 带回来。
    "numpy",
    "numpy.linalg",
    "numpy.fft",
    "numpy.random",
    # 2) GUI：服务端进程没有窗口
    "tkinter",
    "_tkinter",
    "tcl",
    "tk",
    "PIL._imagingtk",
    "PIL.ImageTk",
    # 3) 测试框架：只有构建环境里有，运行时绝不需要
    "pytest",
    "_pytest",
    "pytest_asyncio",
    "pluggy",
    "iniconfig",
    "py",
    "pytest_cov",
    # 3.5) uvicorn[standard] 的加速件：本进程既不开 --reload 也不用 WebSocket
    #      （实时推送走 SSE），缺了 uvicorn 会自动退回 h11 / NoOp 实现。
    "watchfiles",
    "websockets",
    "wsproto",
    "httptools",
    # 4) 构建期工具：exe 里不需要打包器自己
    "setuptools",
    "pkg_resources",
    "pip",
    "wheel",
    "distutils",
    "_distutils_hack",
    "PyInstaller",
    # 5) 图片编解码器：只解验证码的 PNG/JPEG，别的格式白背体积。
    #    PIL 的 ``Image.init()`` 对每个插件的 ImportError 都容错，缺了只是不认这种格式。
    "PIL._avif",  # 7.5MB
    "PIL.AvifImagePlugin",
    "PIL._imagingft",  # 2.1MB：字体渲染，本程序不往图上写字
    "PIL.ImageFont",
    "PIL.ImageDraw",
    "PIL.ImageDraw2",
    "PIL._imagingcms",
    "PIL.ImageCms",
    "PIL._imagingmorph",
    "PIL.ImageMorph",
    "PIL.ImageQt",
    "PIL._imagetk",
    # 6) 明显用不到的标准库大头
    "smtplib",
    "smtpd",
    "xmlrpc",
    "pydoc",
    "doctest",
    "pdb",
    "lib2to3",
    "curses",
    "bcrypt",  # 不引密码哈希；security 模块用的是 hashlib
    # 7) 可选依赖与只会用到一种方言的部分
    #    openpyxl 虽是延迟导入（`parse_roster_xlsx` 里的函数内 import），但 PyInstaller
    #    的静态分析照样会跟进去——不在这里排除，它 176 个模块（0.79MB 源码）就会进包。
    #    排除后运行时 `import openpyxl` 抛 ImportError，正好被适配器转成
    #    SourceUnavailable("未安装 openpyxl，无法解析名录附件：pip install openpyxl")。
    "openpyxl",
    #    `core/db.py` 把库地址写死成 `sqlite+aiosqlite:///`，别的方言永远不会被用到。
    "sqlalchemy.dialects.mysql",
    "sqlalchemy.dialects.mariadb",
    "sqlalchemy.dialects.postgresql",
    "sqlalchemy.dialects.oracle",
    "sqlalchemy.dialects.mssql",
    "sqlalchemy.dialects.sybase",
]

a = Analysis(
    [ENTRY],
    pathex=[str(SRC)],
    binaries=[],
    # 不内嵌 web-dist：桌面壳启动 sidecar 时会把 resource_dir/web-dist 通过
    # QUALIQUERY_WEB_DIST 传进来（见 src-tauri/src/main.rs），main.py 优先用它；
    # 再内嵌一份等于同一个 1.2MB 目录在安装包里存两遍（这里 zlib 一份、NSIS 一份）。
    # 实测内嵌这份占 417,871 B，去掉后桌面端行为不变（网页服务版走 pip 安装，不含这段）。
    # `qualiquery mcp-install` reads the packaged SKILL.md via
    # Path(__file__).parent / "skills" / "qualiquery" / "SKILL.md"; include the
    # single small file so the bundled Python code can install the Skill too.
    datas=[(str(SKILL_FILE), "qualiquery/skills/qualiquery")],
    hiddenimports=[
        "aiosqlite",
        "sqlalchemy.dialects.sqlite.aiosqlite",
        *collect_submodules("qualiquery.adapters"),  # 适配器按目录动态发现
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_MODULES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="qualiquery-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # 杀软误报的主要来源，明确关掉
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

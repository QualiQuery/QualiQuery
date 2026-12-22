"""生成 GitHub Social preview（1280×640）。

为什么单独做而不是拿结果截图裁：社交卡片在群里/推特里只显示 ~600px 宽，
截图里的表格文字全糊成一团。这张图只放：品牌 + 一句话 + 三个硬数字 + 一个矩阵小样。

用法：
    python scripts/make-social-preview.py
产物：docs/brand/social-preview.png（1280×640，PNG）
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "brand" / "social-preview.png"
ICON = (ROOT / "apps" / "web" / "public" / "brand" / "icon.svg").read_text(encoding="utf-8")

ROWS = [
    ("工信部", "京ICP证030173号", "备案", "ok"),
    ("网信办", "算法备案 · 生成式 AI", "备案", "ok"),
    ("药监局", "粤深食药监械经营许…", "许可", "warn"),
    ("海关", "高级认证企业", "信用", "ok"),
    ("知识产权", "专利公布公告 ×3", "专利", "ok"),
]

ROWS_HTML = "\n".join(
    f"""      <div class="row">
        <span class="org">{org}</span>
        <span class="no">{no}</span>
        <span class="tag {cls}">{kind}</span>
      </div>"""
    for org, no, kind, cls in ROWS
)

HTML = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    width: 1280px; height: 640px; overflow: hidden;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
    background: #0F222B; color: #EAF2F5; position: relative;
  }}
  .bg {{
    position: absolute; inset: 0;
    background:
      radial-gradient(760px 460px at 92% -6%, rgba(191,138,69,0.26), transparent 62%),
      radial-gradient(820px 520px at 2% 108%, rgba(44,110,143,0.50), transparent 62%),
      linear-gradient(158deg, #142B36 0%, #0F222B 58%, #0A1820 100%);
  }}
  .grid {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(234,242,245,0.05) 1px, transparent 1px),
      linear-gradient(90deg, rgba(234,242,245,0.05) 1px, transparent 1px);
    background-size: 56px 56px;
    mask-image: radial-gradient(940px 600px at 34% 42%, #000 28%, transparent 90%);
  }}
  .wrap {{
    position: relative; height: 100%; padding: 52px 60px;
    display: grid; grid-template-columns: 1fr 372px; gap: 40px; align-items: center;
  }}
  .left {{ display: flex; flex-direction: column; justify-content: space-between; height: 100%; }}
  .top {{ display: flex; align-items: center; gap: 20px; }}
  .logo {{ width: 92px; height: 92px; flex: 0 0 auto; }}
  .logo svg {{ width: 92px; height: 92px; display: block; filter: drop-shadow(0 10px 22px rgba(0,0,0,0.45)); }}
  .brand h1 {{ font-size: 50px; line-height: 1; letter-spacing: -0.6px; font-weight: 800; }}
  .brand h1 .b {{ color: #D7A15C; }}
  .brand p {{ margin-top: 10px; font-size: 17px; color: #9FB6C0; letter-spacing: 0.3px; }}

  .mid {{ padding-top: 6px; }}
  .mid h2 {{ font-size: 37px; line-height: 1.32; font-weight: 700; letter-spacing: -0.2px; }}
  .mid h2 em {{ font-style: normal; color: #D7A15C; }}
  .mid .sub {{ margin-top: 16px; font-size: 18px; color: #A8C0CA; line-height: 1.5; }}

  .stats {{ display: flex; gap: 12px; }}
  .stat {{
    background: rgba(255,255,255,0.05); border: 1px solid rgba(234,242,245,0.11);
    border-radius: 12px; padding: 12px 16px; min-width: 128px;
  }}
  .stat b {{ display: block; font-size: 27px; line-height: 1.05; font-weight: 800; }}
  .stat b i {{ font-style: normal; font-size: 15px; color: #9FB6C0; font-weight: 600; }}
  .stat span {{ display: block; margin-top: 5px; font-size: 13px; color: #8FA8B2; }}
  .stat.accent {{ border-color: rgba(191,138,69,0.42); background: rgba(191,138,69,0.10); }}
  .stat.accent b {{ color: #E7BE84; }}

  /* 右侧矩阵小样：暗示"一张表"，不塞真数据 */
  .card {{
    background: linear-gradient(180deg, rgba(22,44,55,0.92), rgba(15,34,43,0.92));
    border: 1px solid rgba(234,242,245,0.13);
    border-radius: 18px; padding: 18px 18px 14px;
    box-shadow: 0 26px 60px rgba(0,0,0,0.42);
  }}
  .card .hd {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }}
  .card .hd b {{ font-size: 16px; font-weight: 700; color: #EAF2F5; }}
  .card .hd span {{ font-size: 12px; color: #7F98A3; }}
  .row {{
    display: grid; grid-template-columns: 62px 1fr 46px; align-items: center; gap: 8px;
    padding: 9px 4px; border-top: 1px solid rgba(234,242,245,0.07);
  }}
  .row .org {{ font-size: 13px; color: #9FB6C0; }}
  .row .no {{ font-size: 13.5px; color: #E4EDF1; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }}
  .row .tag {{
    font-size: 11px; text-align: center; border-radius: 6px; padding: 3px 0;
    background: rgba(44,110,143,0.22); color: #9CC9DF; border: 1px solid rgba(44,110,143,0.5);
  }}
  .row .tag.warn {{ background: rgba(191,138,69,0.16); color: #E7BE84; border-color: rgba(191,138,69,0.45); }}
  .card .ft {{ margin-top: 12px; padding-top: 10px; border-top: 1px solid rgba(234,242,245,0.07); font-size: 11.5px; color: #7F98A3; display: flex; justify-content: space-between; }}
</style></head>
<body>
  <div class="bg"></div><div class="grid"></div>
  <div class="wrap">
    <div class="left">
      <div class="top">
        <div class="logo">{ICON}</div>
        <div class="brand">
          <h1>Quali<span class="b">Query</span></h1>
          <p>国内资质证照查询的「一站式聚合层」</p>
        </div>
      </div>

      <div class="mid">
        <h2>输入一家企业的名字，<br>输出一张<em>带时间戳和证据链</em>的资质矩阵。</h2>
        <p class="sub">ICP 备案 · 算法与生成式 AI 备案 · 公安联网<br>食品与医疗器械 · 海关 · 文旅广电 · 专利</p>
      </div>

      <div class="stats">
        <div class="stat accent"><b>21<i> 个</i></b><span>查询口径</span></div>
        <div class="stat"><b>9<i> 家</i></b><span>监管机构</span></div>
        <div class="stat"><b>25.5<i> MB</i></b><span>安装包</span></div>
        <div class="stat"><b>339</b><span>测试全绿</span></div>
      </div>
    </div>

    <div class="card">
      <div class="hd"><b>资质矩阵</b><span>2026-12-22 18:22</span></div>
{ROWS_HTML}
      <div class="ft"><span>来源 · 抓取时间 · 状态依据</span><span>21 口径</span></div>
    </div>
  </div>
</body></html>
"""

with sync_playwright() as pw:
    try:
        browser = pw.chromium.launch(channel="msedge")
    except Exception:
        browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
    page.set_content(HTML)
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT))
    browser.close()

print("wrote", OUT, round(OUT.stat().st_size / 1024, 1), "KB")

# 瑞数（Ruishu）签名机制侦察报告

> 目标：把 `nmpa_device` / `customs_credit` / `patent` 三个「需要浏览器」的数据源改成纯 HTTP。
> 结论：**挡路的不是应用层签名，是传输层的瑞数 VM。单逆签名达不到目的。**
> 侦察时间：2026-12-22 11:30–12:00（本地）｜只读，未改任何适配器。

---

## 1. 实测：三个源的第一道关都是瑞数

```
GET https://datasearch.nmpa.gov.cn/datasearch/home-index.html        → 412  3050 B
GET https://www.nmpa.gov.cn/datasearch/home-index.html               → 412  3050 B
GET https://datasearch.nmpa.gov.cn/datasearch/data/nmpadata/search…  → 412  3333 B
GET https://credit.customs.gov.cn/                                   → 412  2579 B
GET https://credit.customs.gov.cn/ccppserver/ccpp/queryList          → 412  2524 B
GET http://epub.cnipa.gov.cn/                                        → 202  2795 B（$_ts）
```

`qy.nmpa.gov.cn` 已不解析（DNSError），没有旧版旁路。

响应里的瑞数特征（三个站一致，随机名不同）：

```html
<meta id="13JnD7t9MzWf" content="4Kcy7WTefl_FUHa_ojsmhgG2rBRXCfOBjcA3.GELmUKs19uTfIz0uLc5PkhSK4zTQNwdPUFbTWnPHRGTHetRiNUuA79Wiu4hNnC0om5LWFq" r='m'>
<script src="/fpqQrgG7L6po/eaKJbLE9bqof.e17ed02.js"></script>   <!-- 263,796 B -->
<script>$_ts=window['$_ts'];if(!$_ts)$_ts={};$_ts.nsd=94351;$_ts.cd="qEpJrrQl…"</script>
<script>_$dH();</script>
```

- `meta[id]`：初始密文，每次请求都变
- `/随机路径/随机名.hash.js`：**263 KB 的 VM 加载器**，变量名全随机（`_$ax` / `_$lr` / `_$cG`）
- 内联脚本：把服务端下发的 `$_ts.cd`（加密种子）挂到全局
- `_$dH()`：触发 VM 计算 cookie

抓下来的加载器里**搜不到任何明文 API 名**（`document.cookie` / `navigator` / `appendChild` / `setTimeout` 全部 0 命中）——字符串都在 VM 的编码表里，靠运行时解密。

## 2. 关键区分：应用层签名 ≠ 唯一的关

NMPA 的适配器注释里写着「过了 412 还会被 `sign or timestamp is empty` 挡回」，于是很容易以为「把 md5 sign 逆出来就行」。**这个判断是错的**：

```
顺序是：瑞数（传输层 cookie / 动态头） → 应用层 sign / timestamp / token
```

瑞数没过，请求根本到不了应用层。所以只逆 sign 拿不到任何数据；要纯 HTTP，必须连瑞数一起复刻，或者绕过它。

- **NMPA 的 sign**：`js/ajax.js` + `js/util.js`，jsjiami v6 混淆，是 md5 类摘要 —— 这部分**可逆、工作量小**。
- **瑞数 VM**：这是另一件事，见下。

## 3. quickjs 实验：跑不起来

思路：不逆 VM，直接把站点自己的挑战脚本放进 **quickjs**（原生模块仅 0.79 MB）执行，让瑞数自己算 cookie。这样既不用浏览器，也不用静态去混淆。

实验环境（`.probe/try_ruishu2.py`）：

| 提供的 | 内容 |
| --- | --- |
| `window` / `self` / `top` | 指向全局 |
| `navigator` | UA、platform、languages、hardwareConcurrency、plugins… |
| `document` | cookie 读写、createElement、getElementById、addEventListener… |
| `screen` / `location` / `history` | 常见字段 + reload 打桩 |
| `setTimeout` / `requestAnimationFrame` | 入队，不自动执行 |
| 未实现的对象 | 记录访问路径的惰性代理（不返回可调用对象，避免条件恒真死循环） |

结果：

```
seed ok; $_ts keys: nsd,cd
loader: FAILED -> TypeError: cannot read property '_$jJ' of undefined
    at _$eh (<input>) …
call: FAILED   -> ReferenceError: '_$dH' is not defined
document.cookie => ''
访问过的浏览器 API：0 条
```

**0 条 API 访问**说明它还没开始探测环境就崩了——VM 在初始化阶段依赖某个由**上一段脚本**（或真实页面的脚本执行顺序）建立的全局对象。第一版用「万能 Proxy」曾让它跑进去过，但立刻进入死循环（代理让所有条件恒真）。

结论：**quickjs 路线不是「补几个 API」就能通的**。要么把 VM 初始化链路完整复刻（等于逆 VM），要么放弃。

## 4. 成本与风险

| 路线 | 工作量 | 维护 | 风险 |
| --- | --- | --- | --- |
| 静态逆瑞数 VM（去混淆 + 复刻指纹） | 数天～数周，且要逐版本重做 | 瑞数每 1–2 个月换版本，**每次都要重来** | 高：对抗性绕过，击中站点反爬核心 |
| quickjs 执行挑战脚本 | 需先解决 VM 初始化依赖，估计 1–2 天，且未证明可行 | 中 | 中高：依赖站点脚本路径与执行顺序 |
| 保留浏览器（现状） | 0 | 低 | 低：等价于用户自己在页面里搜 |

## 5. 建议

1. **不要**只为「去掉浏览器依赖」去逆瑞数——投入产出比最差，而且它把项目从「礼貌读公开页」推到「对抗风控」。
2. 若要减小体积，可以只在**源码安装**保留 `[browser]` extra，桌面版明确标注「该口径需浏览器内核，未内置」（已实现）。
3. 若一定要桌面版可用，成本最低的其实是**加体积**（Playwright + 内核 ≈ +100MB），而不是逆签名。

---

附：侦察脚本保留在 `.probe/recon_*.py`、样本在 `.probe/recon/`（未入库）。复现：

```powershell
python .probe\recon_sign.py      # 三站首访 + cookie + 特征
python .probe\recon_ruishu.py    # 抓挑战页与加载器
python .probe\try_ruishu2.py     # quickjs 执行实验（当前结果：初始化即失败）
```

# 实测报告：ICP 快应用 / 违法违规 · vatsc 双渠道 · 元接口一致性

- 时间：2026-12-20 14:39–15:00（Asia/Shanghai）
- 环境：后端 `http://127.0.0.1:8000`（uvicorn，`qualiquery` conda 环境）
- 方法：所有后端查询用 `mode=force_refresh` 绕缓存；`raw` 行是用项目自带 `Transport` + 滑块求解器直接打上游 `hlwicpfwc.miit.gov.cn`，只改 payload，用来把「适配器解析问题」和「上游返回问题」分开。
- 上游原始响应已存档在临时脚本输出（`%TEMP%\qq_probe*.out`），未写入仓库。

## 1. 实测总表

| # | 口径 / 渠道 | 输入 | ok | 耗时 | 条数 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | miit/icp_kapp | `微信`（FIELD-COVERAGE 原输入） | ✅ | 1448ms | 0 | 输入不是快应用名，0 条属正常 |
| 2 | miit/icp_kapp | `快手`（后端全链路） | ✅ | 2230ms | 1 | **正常**，`京ICP备15023266号`，scope=`快手` |
| 3 | miit/icp_kapp（raw） | `抖音` unitName+serviceType=8 | ✅ | 1368ms | 2 | **正常**，主体 OPPO广东移动通信（`粤ICP备08130115号-67K`） |
| 4 | miit/icp_kapp（raw） | `京东` unitName+serviceType=8 | ✅ | 1289ms | 0 | 正常无记录（该主体无快应用备案） |
| 5 | miit/icp_kapp（raw） | `快手` 改用 serviceName 字段 | ❌ | 1626ms | 0 | 上游 `10002 参数为空` → `unitName` 是唯一正确字段 |
| 6 | miit/icp_black | `baidu.com`（原输入） | ✅ | 1396ms | 0 | **假 0 条**：适配器解析错，见 §2.2 |
| 7 | miit/icp_black（raw, bweb） | `baidu.com` / `example.com` / 随机 `*.top` | ✅ | 1157–1600ms | 0 | 上游返回**单对象** `blackListLevel=2`，无 `list` |
| 8 | miit/icp_black（raw, bapp） | `快手` / `抖音` serviceType=8 | ✅ | 1185–1509ms | 0 | 同上，单对象 `blacklistLevel=2` |
| 9 | miit/vatsc · cq_credit | `91500107663584502W` | ✅ | 438ms | 1 | `渝A2.B2-20040018`，valid，2023-08-25 → 2028-05-25 |
| 10 | miit/vatsc_batch | `B1-20263548` | ✅ | 0ms（墙钟 159ms） | 1 | 青海熠弘算科技，`status=valid` 但 issued/expires 全空 |
| 11 | miit/vatsc_batch | `重庆市通信产业服务有限公司` | ✅ | 0ms（墙钟 1854ms） | 0 | 57,392 条索引未命中 |
| 12 | nmpa/medical_device | `不存在的测试公司XYZ有限公司` | ❌ | 47838ms | 0 | `blocked`：`ReferenceError: pajax is not defined` |
| 13 | miit/icp_web | 空字符串 `""` | ❌ 422 | 10ms | — | FastAPI 英文校验错误，无操作指引 |
| 14 | GET /api/index/stats | — | ✅ | 12ms | — | `60483 = 57392+97+2994`，**自洽** |
| 15 | GET /api/sources | — | ✅ | 15ms | — | 12 个源；3 个索引源 health 全 0，**与实际不符** |
| 16 | GET /api/cache/stats | — | ✅ | 9ms | 24 条 | 只有 entries+sources，**没有命中率**；重复查 cq 实测命中（`cached=true, elapsed=0`） |

## 2. 两个 0 条渠道的判定

### 2.1 `icp_kapp`（快应用）→ **正常无记录（参数映射正确）**

上游原始证据（`serviceType=8`，`unitName="快手"`）：

```json
{"code":200,"success":true,"params":{"total":1,"list":[{"dataId":29637699,
 "serviceLicence":"京ICP备15023266号-159K","serviceName":"","serviceType":8,
 "unitName":"北京快手科技有限公司","updateRecordTime":"2025-08-04 16:53:57"}]}}
```

- 后端全链路同一输入返回 1 条，`scope=快手`、`license_no=京ICP备15023266号`——说明**详情补全把 `serviceName` 填回来了**，整条链路没有坏。
- 反向验证：把字段从 `unitName` 换成 `serviceName`（`serviceType` 仍为 8），上游直接报 `{"code":10002,"msg":"参数为空"}`。所以现行映射（`unitName` + `serviceType=8`）与官方查询类型一致，**不是参数错误**。
- 因此 FIELD-COVERAGE 里 `微信` 0 条的原因是：**输入不是已备案的快应用名**（微信不做快应用），属正常无记录。`京东` 同样 0 条，也属正常无记录（其主体名下无快应用备案）。
- 建议：仅需把快应用渠道的示例输入/提示改成「快应用名称，如 快手/抖音」，并在 caveat 里写明「返回行里 `serviceName` 为空、需详情补全」。

### 2.2 `icp_black`（违法违规）→ **解析错误（P0），不是"正常无记录"**

上游对**任何**输入都返回一个**单对象**（不是分页列表）：

```json
// blackListDomain/queryByCondition/  {"domainName":"example.com"}
{"code":200,"success":true,"params":{"accessLicence":"","blackListLevel":2,
 "cancelLicence":"","domainName":"example.com","id":"","title":""}}

// blackListDomain/queryByCondition_appAndMini/  {"serviceName":"快手","serviceType":8}
{"code":200,"success":true,"params":{"blacklistLevel":2,"serviceName":"快手",
 "serviceType":8,"unitName":"","blacklistReasonContent":"", ...}}
```

而适配器 `src/qualiquery/adapters/miit_icp/__init__.py:72` 只认列表：

```python
rows = (data.get("params") or {}).get("list") or (data.get("params") or {}).get("records") or []
```

→ `params` 是 dict 且没有 `list` 键，`rows` 恒为 `[]`，**无论上游是否命中黑名单，`icp_black` 都返回 0 条**；`_to_draft(..., is_black=True)` 的 `REVOKED` 状态也永远不会出现。所以：

- 参数映射正确（`domainName` / `serviceName + serviceType`），但**返回结构解析错误**；
- 本次 5 个样本拿到 `blackListLevel=2`，连「不存在的随机域名 `zz-no-such-site-2026.top`」也是 2，可判定 **2 = 未列入**；但这只能说明样本确实无记录，不能证明渠道可用——任何真被列入的域名也会被丢弃。
- 修复方向：把 `params` 单对象转成 1 条 `LicenseDraft`，`blackListLevel != 2` 时 `status=REVOKED`，`scope=domainName/serviceName`，payload 保留 `title`、`accessLicence`、`cancelLicence`、`blacklistReasonContent`；`list` 为空不再代表「无记录」。

## 3. `vatsc_batch`（历史名单）与 `vatsc/cq_credit`（当前有效）是否矛盾

- 同一 USCC `91500107663584502W`：`cq_credit` 返回 `渝A2.B2-20040018`，`valid`，2023-08-25 发证，2028-05-25 到期。
- 用该企业名 `重庆市通信产业服务有限公司` 查 `vatsc_batch`：**57,392 条索引里 0 命中**。原因是口径不同——`渝A2.B2-*` 是**省级**（重庆通信管理局）许可，`vatsc_batch` 抓的是**工信部《许可证发放名单》批次公告**（部级/跨地区）。**两渠道覆盖不重叠，无法对同一张证交叉验证**，目前也**没有出现互相矛盾**的实例。
- 但存在结构性误导（P1）：`vatsc_batch` 每条记录硬编码 `status=VALID` 且 `issued_at/expires_at` 为空（`adapters/vatsc_batch/__init__.py:146`）。实测 `B1-20263548` 返回 `status=valid`、日期全空——一个 2020 年的批次证也会显示「有效」，与实时渠道的「当前有效」在 UI 上无法区分。建议该渠道单独用 `status="batch_only"`/不输出 status，并在记录里带批次号。

## 4. 元接口与实际是否一致

| 接口 | 返回 | 实际 | 结论 |
| --- | --- | --- | --- |
| `/api/index/stats` | `entries=60483`，`vatsc_batch=57392 / nrta=97 / customs_credit=2994` | 三项相加正好 60483；查询分别能命中（B1-20263548 命中 1 条） | ✅ 一致 |
| `/api/sources` | 索引型三源 `health.total=0, ok_rate=0.0, last_ok=null` | 索引里分别有 57,392 / 97 / 2,994 条，且查询成功 | ❌ 不一致（P1） |
| `/api/cache/stats` | `entries=24, sources=[8 个]`，无命中率/过期数 | 重复查 cq 得 `cached=true, elapsed_ms=0`，缓存**确实生效** | ⚠️ 能自证条目数，但**无法验证命中率**；且索引命中被标成 `cached=true/elapsed_ms=0`，与「缓存」混淆 |

补充：索引型源（`vatsc_batch`/`nrta_radio_tv`/`customs_credit`）走 `core/service.py:87` 提前返回，**没有调用 `record_call`**，所以 health 永远是 0——与「这三个源一次都没成功过」在字面上等价，容易被误读。

## 5. 问题清单

### P0

**P0-1 `icp_black` 恒返回 0 条（解析错误，非数据问题）**
```bash
# 上游原始结构（能看到 blackListLevel=2，但没有 list）
curl -s "http://127.0.0.1:8000/api/icp/bweb?search=example.com"
# 速查通道：恒 records=[]
curl -s -X POST http://127.0.0.1:8000/api/quick/miit/icp_black \
  -H "Content-Type: application/json" -d '{"value":"example.com","mode":"force_refresh"}'
```
修复：`params` 单对象 → 1 条记录；`blackListLevel` 映射 status，保留 `title/reasonContent`。

**P0-2 `nmpa/medical_device` 实查必失败，缓存掩盖故障**
```bash
curl -s -X POST http://127.0.0.1:8000/api/quick/nmpa/medical_device \
  -H "Content-Type: application/json" \
  -d '{"value":"深圳迈瑞生物医疗电子股份有限公司","mode":"force_refresh"}'
# → ok:false, error.kind=blocked, 47.8s,
#   message="药监局数据查询被拒：code=None message='ReferenceError: pajax is not defined'"
```
FIELD-COVERAGE 里 8ms/3 条是**缓存命中**，不是实查成功。用真实公司名 `深圳迈瑞生物医疗电子股份有限公司` 复跑同样失败：29,116ms，`blocked` / `查询返回空信封`；同一个源两次实查的错误文案还不一样（`ReferenceError: pajax is not defined` vs `查询返回空信封`）。两次输入一真一假都失败，可以判定**失败与关键词无关，是页面/上游稳定性问题**。需要把错误分类从 `blocked` 改为 `adapter_error/upstream_changed`，并暂停该源的「可用」展示。

### P1

**P1-1 `vatsc_batch` 历史记录一律 `status=valid`、无有效期**（见 §3）。复现：
```bash
curl -s -X POST http://127.0.0.1:8000/api/quick/miit/vatsc_batch \
  -H "Content-Type: application/json" -d '{"value":"B1-20263548"}'
# → status:"valid", issued_at:null, expires_at:null
```

**P1-2 索引型源 health 恒 0，与索引数据矛盾**（见 §4）。复现：
```bash
curl -s http://127.0.0.1:8000/api/sources | python -c "import sys,json;d=json.load(sys.stdin);[print(i['id'],i['health']) for i in d['items'] if i['channel']=='index']"
curl -s http://127.0.0.1:8000/api/index/stats
```

**P1-3 空输入只给英文 422，不告诉用户该填什么**
```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8000/api/quick/miit/icp_web \
  -H "Content-Type: application/json" -d '{"value":""}'
# 422 {"detail":[{"type":"string_too_short","loc":["body","value"],
#   "msg":"String should have at least 1 character",...}]}
```
同一路径的 `value="   "`（纯空格）会通过校验，进入适配器再变成 `10002 参数为空`——两条错误形态不一致。

**P1-4 索引型源 `elapsed_ms` 恒 0，墙钟 0.16–1.9s**（`vatsc_batch` 实测 159ms/1854ms）。前端会显示「0ms」，与真实耗时差 3 个数量级。

### P2

- **P2-1** `/api/cache/stats` 无命中率、无过期条目统计（只有 `entries/sources`），无法回答「缓存命中如何」。
- **P2-2** 索引命中被标 `cached=true`+`elapsed_ms=0`，语义上与 QueryCache 命中混淆（`core/service.py:99/116`）。
- **P2-3** `icp_black` 的 `bweb` 只认域名；用户输入应用名时既不报错也无提示，应给「网站请填域名，APP/小程序/快应用请改用对应违规类型」。
- **P2-4** `icp_kapp` 列表行 `serviceName` 恒空，`scope` 完全依赖 detail 补全；detail 失败时记录 `scope=None` 但 `confidence` 仍 0.8，前端会出现一行全空的记录。

## 6. 错误文案改进建议（原文 vs 建议）

| # | 场景 | 原文 | 建议 |
| --- | --- | --- | --- |
| 1 | icp_web 空值 | `422 {"detail":[{"type":"string_too_short","loc":["body","value"],"msg":"String should have at least 1 character","input":"","ctx":{"min_length":1}}]}` | `400 {"error":{"kind":"bad_request","message":"请输入要查询的域名（如 baidu.com）或备案号；网站备案按域名最准"}}` |
| 2 | nmpa 实查失败 | `药监局数据查询被拒：code=None message='ReferenceError: pajax is not defined'` | `{"kind":"upstream_changed","message":"药监局查询页面脚本异常（上游改版），本次未取到数据。可改用许可证编号查，或稍后重试；已有缓存结果仍可查看。"}` 并把源标记为「降级/维护中」 |
| 3 | 违法违规 0 条 | `{"ok":true,"records":[]}`（读起来像「未列入黑名单」） | 修复后输出单条记录：`{"scope":"example.com","status":"valid","blacklist_level":2,"note":"未列入违法违规名单"}`；若 level≠2 则 `status:"revoked"` + 原因 |
| 4 | 索引未命中 | `hint:"本地索引 57392 条中未命中。该渠道是历史批次快照，可用 qualiquery index vatsc_batch 扩大扫描范围"`（已较好） | 补一句口径：「省级许可（如 渝A2.B2-*）不在部级发放名单内，请改用实时查询」 |
| 5 | vatsc 证号查询 | `captcha_required: 需要输入验证码（服务端已保留会话）` | 补下一步：「请把验证码图片返回给用户，再带 `code`+`ticket` 重发；或改用统一社会信用代码走重庆旁路」 |

## 7. 复现与限制

- 原始 payload 探针脚本：`%TEMP%\qq_probe.py`、`qq_probe3.py`、`qq_probe4.py`（临时文件，未入仓库；用 `E:\ProgramData\Miniconda3\envs\qualiquery\python.exe` 运行）。
- 未能取得正样本的项：`icp_black` 未找到一条 `blackListLevel != 2` 的真实被通报域名，所以「2=未列入」是从「不存在的随机域名也是 2」反推的；建议后续拿一份公开通报域名做一次正样本校验。
- 进程状态：14:39 起测的进程是 PID 54572；14:58 左右后端被重启为 PID 47864（`/api/health` 200）。重启窗口内第一次 `nmpa` 真实公司名复跑被拒（WinError 10061），重启完成后复跑成功拿到 `查询返回空信封`（见 P0-2）。
- `miit/vatsc` 实时查询仍为 `captcha_required`（与 lead 的结论一致，本次未重复测）。

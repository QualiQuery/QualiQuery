# ICP_Query → QualiQuery 移植规格（代理池 / IPv6 / 批量 / MCP / 任务管理）

来源：`E:\ICP_Query` v0.7.6（`src/python/icpApi.py:36`），只读。目标：`src/qualiquery`（`net/transport.py`、`core/jobs.py`、`core/config.py` 已存在）。
本文件只写"目标模块怎么接"，不复述查询链路。字段名/默认值逐字取源码；`【不确定】` 表示未实测。

| 参考实现 | 目标落点 | 处置 |
|---|---|---|
| `proxy_pool.py` 200 行 | 新增 `net/egress.py` + `Transport(proxy=)` | 移植算法、换接口 |
| `ipv6_pool.py` 361 行 + `ymicp.py:142,184-256` | 同上，`Transport(interface=)` | 移植挂载/维护、换绑定机制 |
| `batch_routes.py` 402 行 | `core/jobs.py` JobManager | 重写为"批 = N 个 Job" |
| `mcp_server.py` 138 行 | 新增 `qualiquery/mcp_server.py` | 薄壳，直接移植 |
| `task_manager.py` 93 行 | 并入 JobManager | **删除，不移植** |

---

## 1. 代理池 `proxy_pool.py` → `net/egress.py`

### 1.1 参数（`core/config.py:ExtraApiCfg` 字段名已一致）
| 字段 | 默认 | 源码行为 |
|---|---|---|
| `url` | `None` | 提取接口，纯文本，任意换行/空白分隔 `ip:port` |
| `extra_interval` | `3` | 维护循环 sleep 秒；启动即执行一次 `_update()` |
| `timeout` | `100` | **代理寿命基准（秒）**，不是 HTTP 超时 |
| `timeout_drop` | `8` | 提前丢弃秒数 |
| — | — | 有效 TTL = `max(1, timeout - timeout_drop)` = **92**，即 `TTLCache(maxsize=pool_num, ttl=92)` |
| `check_proxy` | `True` | 入库前探活：`GET http://ifconfig.me/ip`，每代理新建 session（`TCPConnector(ssl=False)`，超时 `proxy_timeout`） |
| `proxy_timeout` | `0.5` | 探活超时 |
| `check_proxy_num` | `20` | 探活并发 `Semaphore(20)` |
| `auto_maintenace` | `True` | 见 §1.5。**拼写就是 `auto_maintenace`**，别"修正"成 maintenance，否则配置失配 |
| `pool_num` | `100` | `len(pool_cache) >= pool_num` 即停止补充 |

池元素：`pool_cache[address] = endtime`。`address` 是**不带 scheme** 的 `ip:port`；`endtime` 是入库时刻 `datetime.now().timestamp()`（float）。取用时才拼 `"http://"`（7 字符，这是 §1.4 那个切片 bug 的来源）。

### 1.2 维护循环
```python
async def cron_update(self):                 # 由 start() 里 create_task 拉起
    while True:
        await self._update()
        await asyncio.sleep(self.period)     # period = extra_interval

async def _update(self):
    async with self._update_lock:
        if len(pool_cache) >= self.number:   # 池满直接返回，不发请求
            return
        res = await session.get(self.proxy_url)          # 复用 session，超时 system.http_client_timeout
        proxy_list = [p.strip() for p in res.split("\n") if p.strip()]
        if not proxy_list: return                        # 日志"提取到的 IP 为 0"
        endtime = datetime.now().timestamp()
        if config.proxy.extra_api.check_proxy: await self._check_and_add_proxies(proxy_list, endtime)
        else: 逐条 pool_cache[addr] = endtime，边加边判 pool_num
```
要点：只有未满才提取；**从不主动删旧**，过期全交给 TTLCache 淘汰。探活成功才写池，失败仅记日志。

### 1.3 `getproxy()`：随机，不是轮换
```python
while True:
    valid = [k for k, exp in pool_cache.items() if exp > now]   # TTL 之外再按 endtime 过滤
    if valid: return f"http://{random.choice(valid)}"
    if elapsed > 30: raise TimeoutError("等待代理超时")          # 30 硬编码
    await asyncio.sleep(0.1)
```
无游标、无权重、无粘性：同一次批量里相邻两次查询可能拿到不同出口。等待 30s 未兑现 → `TimeoutError`，路由层不捕获 → 中间件兜成 `{"code":500,"msg":...}`。形参 `num=1` **未使用**，永远只返回 1 个。

### 1.4 剔除
1. 隐式：TTLCache 到期消失 + `getproxy` 的 `exp > now` 二次过滤。
2. 显式（仅批量路径）：上游 `message` 含 `请求验证码时失败` 时删当前代理——`if proxy and proxy[7:] in pool_cache: del pool_cache[proxy[7:]]`。
**移植必须改**：`[7:]` 假设代理串永远是 `http://` 开头；一旦出现认证前缀、`https://`、`socks5://` 就静默不删。目标应让 `pick()` 返回 `ProxyEntry(addr, scheme, expire_at)`，按对象标记/删除。

### 1.5 `auto_maintenace` 的真实语义（易误解）
它不控制"要不要维护"，而控制"谁去提取"：

| 取值 | 行为 | 启停条件 |
|---|---|---|
| `true` | 进程内 ProxyPool 常驻，查询时 `await proxypool.getproxy()` 随机取 | `icpApi.py:104-116`：仅当 `local_ipv6_pool.enable=false` **且** `tunnel.url is None` **且** `extra_api.url` 非空且 `is_valid_url()` **且** `auto_maintenace` 才挂 startup 钩子 |
| `false` | 不建池，每次查询现场 `GET extra_api.url` 取列表首个/随机一个拼 `http://` | 同上钩子整体不启动 |

即 `false` 时 `timeout/timeout_drop/check_proxy/pool_num/extra_interval` 全部失效，退化为逐次现取。目标实现建议保留此语义但拆成显式 `mode: "pool" | "on_demand"`，别用一个暗示"维护"的布尔名承载"取用方式"。

### 1.6 → 目标映射
- `jobs.py:157` 现在是一次作业一个固定 `Transport(proxy=...)`，批量/重试需要**每次尝试重选**。最小改动：在 `run_one()` 里 `proxy = await egress.pick()` 后再建 Transport（现有代码形状本就如此）。
- 失败回灌：`transport._classify` 抛 `SourceBlocked` 时 `egress.mark_bad(entry)`。参考实现只在"验证码失败"时删，真正该删的是被 WAF 拦的出口——这是**有意偏离**，需在代码注释里写明。
- 探活别走 `Transport`（会经过 `limiter.lease(host)`，污染 ifconfig.me 的限速桶），用裸 client，等价于参考实现的独立 session。

---

## 2. IPv6 池 `ipv6_pool.py`（+ `ymicp.py` 的轮换）

### 2.1 挂载
参数：`enable=false` / `pool_num=88` / `check_interval=1` / `ipv6_network_card="eth0"`（Windows 填"以太网"）。

1. `get_local_ipv6_addresses()`：Linux `ip -6 addr show` 取 `inet6 ... scope global`；Windows `netsh interface ipv6 show addresses` 取含 `公用/手动/Public/Manual` 的行。过滤 `is_public_ipv6`：**不以** `fe80`/`fc00`/`fd00` 开头即视为公网（仅前缀判断）。
2. 前缀 = `":".join(addr.split(":")[0:4])`，即 /64 硬编码。
3. 新地址 = `f"{prefix}:{g[:4]}:{g[4:8]}:{g[8:12]}:{g[12:16]}"`，`g = uuid4().hex`。
4. 落地：Linux `ip -6 addr add <addr> dev <card>`；Windows `netsh interface ipv6 add address <card> <addr> store=active skipassource=true`。
5. 每次只加 1 个 → `await asyncio.sleep(0.5)` → 重读系统地址表做差集确认；`max_attempts = count * 3`，失败重试。

### 2.2 可用性校验：实际没做
`initialize()` 的 `verify_and_add` 在 `is_public_ipv6` 通过后**直接**写入 `active_addresses`；真正的连通性校验 `_verify_ipv6_address()`（绑地址请求 `https://ifconfig.me/ip` 并比对）整段被注释（`ipv6_pool.py:76-84`）。日志"✓ IPv6地址可用"只代表网段判断通过——移植时要么恢复校验，要么改措辞，别照抄这句谎。

### 2.3 轮换索引（不在池里）
池与查询出口是**两套**：
- 池：`active_addresses: dict[addr, last_verified_time]`；`get_random_address()` = `random.choice`，无游标。
- 查询：`beian` 构造时快照 `self.local_ipv6_addresses = get_local_ipv6_addresses()`（`ymicp.py:142`），用**自增索引**轮换：
```python
while attempts < len(addrs) * 2:                 # 最多两轮
    ip = addrs[self.ipv6_index]
    self.ipv6_index = (self.ipv6_index + 1) % len(addrs)
    if ip not in self._blocked_ip_cache:          # TTLCache(ttl=300, maxsize=1000)
        self._last_used_ipv6_index = (self.ipv6_index - 1) % len(addrs)
        return ip
```
整段在 `asyncio.Lock` 内推进，避免并发取到同一地址；全被拦 → 返回 `None`，请求退化直连（日志"所有 IPv6 地址都被拦截"）。

### 2.4 清理时机
`maintenance_loop`：`while True: await sleep(check_interval); await maintain_pool()`，异常后 `sleep(5)` 续跑。顺序固定三步：
1. `_cleanup_invalid_addresses()`：重读系统地址表，`active` 中已不存在的删除；
2. `_check_prefix_change()`：首个地址前 64 位变化 → **清空整个 active**，再把同前缀地址重载（旧地址全废）；
3. 不足 `pool_num` 才补差额；**多余地址从不移除**。
启动时若一个公网地址都没有：`initialize()` 返回 False，`app['ipv6_pool']=None`，服务继续跑（不致命）。

### 2.5 必须修的关键缺陷
`app['ipv6_pool']` **从未被查询路径读取**（全仓库仅 `ipv6_pool.py` 自引用）。后果：池子补出的新地址进不了 `beian` 的启动快照（只有重启才生效）；前缀变化/失效清理对出口毫无影响；`pool_num=88` 时实际可能只有启动那一刻的 3~5 个地址在用。
目标版必须让池成为唯一地址源：`Egress` 持有 IPv6 池，`pick()` 从池取，`beian` 不再自带快照。

### 2.6 绑定机制要换
参考实现（aiohttp）：`TCPConnector(local_addr=(ipv6, 0), ...)`（`ymicp.py:217-226`）。
目标 `net/transport.py` 用 curl_cffi，其 `AsyncSession.__init__` **没有** `local_addr`，但有 `interface`（= `CURLOPT_INTERFACE`，见 `curl_cffi/session.py:192,217`）：
```python
Transport(interface="2408:xxxx::1")     # 需在 Transport.__init__ 新增并透传给 AsyncSession
```
【不确定】`CURLOPT_INTERFACE` 传 IPv6 字面量的跨平台行为（Linux 通常可行，Windows 常报 `INTERFACE_FAILED`）；需两平台各测一次。若不通，这一路改用支持 `local_addr` 的客户端，不要为统一传输层牺牲出口能力。

---

## 3. 批量 `batch_routes.py` → `core/jobs.py`

### 3.1 端点与入参（逐字）
| 方法 + 路径 | 入参 | 备注 |
|---|---|---|
| `POST /create/task` | `{"task": str, "data": [str], "type": "web", "querynum": 20}` | `type` 缺省 `"web"`；`querynum` 缺省 `20`（前端上限 50） |
| `GET /query/task?taskname=` | — | 进度（本版本实际不可用，见 §3.3） |
| `POST /delete/task` | `{"task": str}` | 取消 |
| `GET /batch/tasks?limit=20&offset=0&status=` | — | 列表；`status` ∈ `running/completed/failed`，实际只写前两个 |
| `GET /batch/task/{task_name}` | — | 详情，附 `result_data` |
| `GET /batch/task/delete/{task_name}` | — | 删库 + 删结果文件 |

`taskname` 由前端生成 `` `icp_${type}_${timestamp}` ``（`index.html:1722`）；服务端不生成、不校验格式，只查重（同名 → `{"code":409,"message":"任务已存在"}`）。
校验顺序（顺序本身有语义，别重排）：`type ∈ config.risk_avoidance.allow_type` 否则 405 → `len(data)==0` 400 → 按 `prohibit_suffix` 过滤 → 过滤后为空 400 → 查重 409 → 写库 `status='running'` → `asyncio.create_task`。

### 3.2 并发模型
- 单任务一把 `asyncio.Semaphore(searnum)`，`searnum = int(data.get("querynum", 20))`；**任务间无全局上限**（10 任务 × 20 = 200 并发直冲上游）。
- 每关键词一个 `process_app()` 协程；分页在其内部**串行**（第 1..n 页顺序抓）。
- 两层重试：整轮 `while < config.captcha.retry_times`（默认 10）+ 页内 `page_retry_count < retry_times`。
- 目标：`config.system.global_concurrency`（默认 6）是 `JobManager` 的全局闸门，**必须**用它兜住批量，否则重现上述问题。

### 3.3 进度上报
字段（`GET /query/task` body，逐字）：`code=200`、`curpro`、`numpro`、`tasktype`、`progress=int(curpro/numpro*100)`、`query_keywords`、`data`。
- `curpro` 只在**成功**时 +1（`batch_routes.py:146`），失败不计 → `progress` 永远到不了 100；
- 前端 `monitorBatchTask` 仅在 `progress >= 100` 时 break（`index.html:1765`）→ 有失败项即死循环轮询；
- 任务完成后 `app["tasks"][name]` 不删除，再次查询仍返回旧进度。

**该端点在本版本不可用**：`/query/{path}`（`query_routes.py:21`）注册早于 `/query/task`（`batch_routes.py:231`），aiohttp 按注册顺序匹配且 `{path}` 会吞掉 `task`。实测（aiohttp 3.9.0）`GET /query/task` 命中 `query/{path}`，返回 `{"code":102,"msg":"不是支持的查询类型"}`。目标直接改用 `GET /api/batches/{id}`，别复活此路径。
目标映射：`core/events.py` 的 SSE 已是现成通道，进度由子作业状态聚合（`done/total`、`per_source`）算出，不要维护独立计数器。

### 3.4 结果存储
三处且互不一致：
1. 内存 `request.app["tasks"][taskname]`：`curpro/numpro/domains/query_keywords/appname/cancelled/completed`；`domains` 是**二维数组**（每关键词一个元素，元素是该关键词全部记录）。
2. 文件 `batch_results/{task_name}_{unix_ts}.json`，键 `task_name/task_type/total_count/completed_count/query_keywords/result`；仅在"任务仍在 `app["tasks"]`"时写（`finally` 里判存在）→ 取消后不落盘。
3. DB `batch_task_history`：`total_count/completed_count/success_count/status='completed'/result_file/finish_time`。
`success_count = sum(1 for item in task.domains if item and len(item) > 0)`，但空结果会塞占位行（§3.5），故 `len(item)>0` 恒真 → `success_count` 等于 `completed_count`，**该字段无信息量**。
目标：`license_records` 已逐条落库（`jobs.py:194-216`），不需要 JSON 文件；导出从 DB 查。若确需"每批一文件"，放 `store.data_dir` 下，别用 CWD 相对路径。

### 3.5 失败与重试语义
- 分页硬编码 `page_size = 26`（官方单页上限）；终止条件 `len(all_results) >= total` 或 `len(current_list) < page_size`。
- 违法违规四类（`bapp/bweb/bkapp/bmapp`）**不分页**，一次调用。
- 空结果填占位行（让导出表有行）：`web` → `contentTypeName,domain,domainId,leaderName,limitAccess,mainId,mainLicence,natureName,serviceId,serviceLicence,unitName,updateRecordTime` 全 `None` 且 `domain=关键词`；`app/mapp/kapp` → 19 字段全 `None` 且 `serviceName=关键词`（`cityId,countyId,dataId,leaderName,mainId,mainLicence,mainUnitAddress,mainUnitCertNo,mainUnitCertType,natureId,natureName,provinceId,serviceId,serviceLicence,serviceName,serviceType,unitName,updateRecordTime,version`）；违规类 → `{'blacklistLevel': None, 'serviceName': 关键词}`。
- `code==500`：`message` 含 `请求验证码时失败` → 剔除代理；含 `当前访问已被创宇盾拦截` → 仅记日志；**已拿到部分数据就不重试**，把 `data` 改写为 `{"code":200,"params":{"list":all_results,"total":len(all_results)}}` 当成功收尾。
- 目标：把"部分成功"显式建模为 `Job.state="partial"`（现成），参考实现是伪装成 200。每条记录应带真实 `source_state`，不要伪造成功。

### 3.6 取消
`POST /delete/task` → `task.cancelled=True` → `task_manager.remove_task(name)`（`cancel()`）→ `del app["tasks"][name]`。
取消检查点共 4 处：`process_app` 入口、整轮重试每轮、分页循环每轮。已写入 DB 的行**不回滚**，`status` 永远停在 `running`（无 `cancelled/failed` 状态），重启后也无 `reap_orphans` 等价物清理。
目标：`reap_orphans()` 已有；补 `cancelled`（`Job.state` 是自由字符串）或 `error.kind="cancelled"`。

### 3.7 导出
服务端**无**导出端点。前端用 CDN 的 SheetJS（`index.html:1296`，`https://unpkg.com/xlsx/dist/xlsx.full.min.js`）在浏览器拼 xlsx，JSON 用 `Blob` 直存；批量详情导出走 `GET /batch/task/{task_name}` 取 `result_data`。
目标若需服务端导出：复用 licenses 查询 + `?format=xlsx`，别在前端塞 1MB CDN 库。

---

## 4. MCP `mcp_server.py`

| 工具 | 参数 schema | 返回 |
|---|---|---|
| `icp_query_types` | 无 | `json.dumps({"allow_type": [...]})`，取自 `config.risk_avoidance.allow_type` |
| `icp_query` | `type: str`（必填）、`search: str`（必填）、`page_num: int\|None=1`、`page_size: int\|None=10` | 上游原始 dict 的 JSON 字符串（`default=str` 兜底） |

错误码（返回体内部，非 HTTP 状态）：`search` 空 → `{"code":101,"message":"search 不能为空"}`；不在 8 类内 → `{"code":102,"message":"不支持的类型: ...","allow_type":[...]}`；被配置禁止 → `{"code":102,"message":"类型未被配置允许: ...","allow_type":[...]}`；异常 → `{"code":500,"message":str(e)}`。
- 黑名单四类（`b*`）忽略 `page_num/page_size`，只传关键词。
- 每次调用**新建** `beian()` 并在 `finally` 里 `cleanup()`；不复用会话 → 每次都重新过验证码。
- stdio 模式 stdout 留给协议，日志必须走 stderr（`icpApi.py:177`）。
- MCP **完全绕过** HTTP 认证（无 token 校验）；绑 `0.0.0.0:16182` 等于开了个免鉴权查询口。

| 模式 | 命令 | 关键设置 |
|---|---|---|
| stdio | `python mcp_server.py` / `python icpApi.py --mcp` | `mcp.run(transport="stdio")` |
| HTTP | `python mcp_server.py --http [--host] [--port]` / `icpApi.py --mcp-http` | `mcp.settings.host="0.0.0.0"`、`.port=config.mcp.port(16182)`、`.streamable_http_path="/mcp"` → `transport="streamable-http"`；mcp>=1.27 起 host/port 必须写 settings |
| 随主服务 | `config.mcp.enable=true` | `icpApi.py:135-150` 起 daemon 线程跑 `run_http`，与主服务同进程、不同端口 |

→ 目标映射：`FastMCP("QualiQuery")`；工具内直接 `await manager.submit(target, ["miit_icp"], params={"icp_type": type, "pageNum": page_num, "pageSize": page_size})` 再等 `Job.state`（比直接调 adapter 更省事，限速/落库/证据全复用）。`miit_icp` 的 `default_params()` 已是 `{"icp_type": "web", "pageNum": 1, "pageSize": 10}`，参数一一对应。建议加 `QUALIQUERY_MCP_TOKEN` 环境变量鉴权；端口别用 16182（同机并跑会撞）。

---

## 5. 任务管理 `task_manager.py`

现状（93 行全部语义）：
- key = 任务名字符串（批量是 `icp_{type}_{ts}`）；`_tasks` 是 **`weakref.WeakValueDictionary`**，值是 `asyncio.Task` → 无强引用时条目自己消失（`app["tasks"]` 里是另一份引用，不是同一个）。
- `_semaphores: dict[str, Semaphore]` 由 `get_semaphore(name, limit)` 懒建，但**批量代码没用它**（自己 new 了一个），属死代码。
- `_shutdown_event: asyncio.Event` 只用于防重入。
- 状态机：没有。状态散在三处：`app["tasks"][n].cancelled`（内存布尔）、`task.completed`（内存，完成时才设）、DB `batch_task_history.status`（`running`→`completed`），三者无同步。
- 取消：`remove_task()` = 未 done 则 `cancel()` 再 `del`；`shutdown()` 遍历所有 key 调 `remove_task`，`await sleep(1)`，置 `_shutdown_event`。
- 信号：`setup_signal_handlers()` 注册 `SIGINT`/`SIGTERM`；handler 内 `loop.create_task(shutdown())`，外层 `wait_for(..., timeout=5.0)`，`finally: sys.exit(0)`；日志 "收到关闭信号，程序停止"。
- 但它**未必生效**：`web.run_app(handle_signals=True)` 会在 `AppRunner.setup()` 里 `loop.add_signal_handler(SIGINT/SIGTERM, _raise_graceful_exit)`（`aiohttp/web_runner.py:287-293`），`add_signal_handler` **优先于** `signal.signal`。故 Linux 上第一个 Ctrl+C 走 aiohttp 的 `GracefulExit`，task_manager 的 handler 根本不执行；Windows 上 `add_signal_handler` 抛 `NotImplementedError` 被 `pass`，才落到 `signal.signal` 的 handler——第一次 Ctrl+C 即在 task 里 `sys.exit(0)`，`SystemExit` 冒出事件循环直接结束进程（`web.py:545` 只兜 `GracefulExit`/`KeyboardInterrupt`）。
- 结论：横幅那句"按两次 Ctrl + C 可以退出程序"（`icpApi.py:199`）描述的是 **aiohttp 在 Linux 的行为**，与 `task_manager.py` 无关；该文件里没有任何按键计数。**别把这句话当成信号设计来移植。**

→ 目标映射（`core/jobs.py` + uvicorn）：
- `JobManager._tasks` 已是 `dict[str, Task]` + `add_done_callback` 自清理 → **不要**移植 `WeakValueDictionary`（长任务上会莫名丢句柄）。
- key 用 `job_id`（`j_{uuid4().hex[:16]}`）；用户可见 `task_name` 只作展示/查重，别当主键——参考实现的 `task_name UNIQUE` 让同名任务永久 409。
- 状态机直接用 `queued → running → done|partial|failed`，补 `cancelled`；取消 = `task.cancel()` + `error={"kind":"cancelled"}`，并让 `reap_orphans` 认识它。
- 信号交给 uvicorn（第一次 SIGINT = graceful，第二次 = 强制），**不要**自己 `signal.signal` 覆盖——那样反而丢掉"两次退出"。`lifespan` 里的 `dispose_db()` 负责收尾。
- 停机时正在跑的批量必须 `cancel()` 后 `await asyncio.gather(..., return_exceptions=True)`，否则 SQLite 写入被撕。

---

## 6. 落地顺序
1. `net/egress.py` 先只做 extra_api 的 pool / on_demand 两模式，`Transport(proxy=)` 已就绪；
2. IPv6 按 §2.6 做一次双平台实测，不通就**先不接**（别硬塞）；
3. 批量：`Job` 加 `batch_id` + `POST /api/batches`，进度走 SSE，取消补 `cancelled`；
4. MCP 最后做，它只是 API 的薄壳。

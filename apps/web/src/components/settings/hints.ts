/**
 * 设置页字段的「一行说明」。
 *
 * 为什么单独放这里而不是 utils/config.ts：utils 是给全站复用的**元数据**（分组名、
 * 中文标签、枚举），改动面大；这里的文案只服务设置页的紧凑行，随页面一起演进。
 * 没写说明的字段不显示第二行（行高仍由 CSS 的 min-height 兜住，不会忽高忽低）。
 */
export const FIELD_HINTS: Record<string, string> = {
  // ---- 系统 ----
  'system.host': '本机监听地址，0.0.0.0 表示对外可访问',
  'system.port': 'Web 服务端口，改动后需重启',
  'system.http_client_timeout': '单次上游请求的超时时间',
  'system.web_ui': '由后端直接托管前端静态文件',
  'system.detail_concurrency': '同时进行的详情页请求数',
  'system.global_concurrency': '所有上游请求的总并发上限',
  'system.data_dir': '日志、历史与证据的落盘根目录',
  'system.timezone': '日志与时间戳使用的时区',
  'system.max_workers': '后台任务的工作进程数',
  'system.allow_origins': '允许跨域访问的来源列表',

  // ---- 验证码 ----
  'captcha.enable': '查询前先自动过滑块验证码',
  'captcha.enabled': '查询前先自动过滑块验证码',
  'captcha.save_failed_img': '失败的验证码图留档，便于排查',
  'captcha.save_failed_image': '失败的验证码图留档，便于排查',
  'captcha.save_failed_img_path': '失败验证码图的保存目录',
  'captcha.retry_times': '同一张验证码失败后的重试次数',
  'captcha.max_attempts': '同一张验证码失败后的重试次数',
  'captcha.solver': '默认使用的求解器类型',
  'captcha.session_ttl_minutes': '会话复用时长，过期即重新登录',
  'captcha.slider': '滑块求缺口的具体参数',
  'captcha.slider.downscale': '图片缩小倍数，越小越准也越慢',
  'captcha.slider.top_k': '每张图保留的候选缺口数量',
  'captcha.slider.min_side_ratio': '小图被裁掉后的最小边长占比',
  'captcha.slider.ratio_low': '候选框宽高比下限',
  'captcha.slider.ratio_high': '候选框宽高比上限',
  'captcha.slider.early_exit_ratio': '置信度高于此值直接返回，不再比对',

  // ---- 代理 ----
  'proxy.local_ipv6_pool': '从本机 IPv6 网段随机取出口',
  'proxy.local_ipv6_pool.enable': '启用本地 IPv6 出口池',
  'proxy.local_ipv6_pool.pool_num': '池中保留的出口数量',
  'proxy.local_ipv6_pool.check_interval': '出口可用性检查间隔',
  'proxy.local_ipv6_pool.ipv6_network_card': '绑定出口的网卡名',
  'proxy.tunnel': '固定隧道代理，所有请求走同一个出口',
  'proxy.tunnel.url': 'socks5 / http 代理地址；留空表示不使用',
  'proxy.extra_api': '从第三方代理 API 拉取动态出口',
  'proxy.extra_api.url': '代理 API 地址；留空表示不使用',
  'proxy.extra_api.extra_interval': '多久拉取一批新出口',
  'proxy.extra_api.timeout': '单次拉取接口的超时时间',
  'proxy.extra_api.timeout_drop': '超过该秒数未响应的出口直接丢弃',
  'proxy.extra_api.check_proxy': '拉回来的出口先验活再用',
  'proxy.extra_api.proxy_timeout': '验活请求的超时时间',
  'proxy.extra_api.check_proxy_num': '每批验活的样本数',
  'proxy.extra_api.auto_maintenace': '池子低于阈值时自动补充',
  'proxy.extra_api.pool_num': '池中保留的出口数量',
  'proxy.rotation': '多个出口之间的切换策略',

  // ---- 风控 ----
  'risk_avoidance.allow_type': '只允许这些入口类型发起查询',
  'risk_avoidance.prohibit_suffix': '命中这些后缀的域名直接跳过',
  'risk_avoidance.enabled': '启用风控规避策略',
  'risk_avoidance.per_host_qps': '单个 host 每秒最多几次请求',
  'risk_avoidance.jitter_ms': '请求前的随机抖动，抹平节奏',
  'risk_avoidance.cooldown_after_block_seconds': '被目标站封禁后暂停多久',
  'risk_avoidance.max_concurrency': '风控视角下的最大并发',

  // ---- 日志 ----
  'log.dir': '日志文件所在目录',
  'log.file_head': '日志文件名前缀',
  'log.backup_count': '按大小轮转后保留的份数',
  'log.save_log': '把日志写入文件',
  'log.output_console': '同时输出到标准输出',
  'log.buffer_size': '写入前在内存里累积的行数',
  'log.level': '输出级别，DEBUG 最详细',
  'log.json': '以 JSON 行格式输出，便于采集',
  'log.retention_days': '日志保留天数',

  // ---- 历史 ----
  'history.save_query_history': '保存每次查询的结果快照',
  'history.max_rows': '历史表保留的最大行数',
  'history.retention_days': '历史记录保留天数',
  'history.save_payload': '额外保存上游原始响应',

  // ---- 认证 ----
  'auth.enable': '开启后界面与接口都需要登录',
  'auth.enabled': '开启后界面与接口都需要登录',
  'auth.secret': '会话签名密钥，改动会让已登录用户失效',
  'auth.session_hours': '登录状态保持时长',
  'auth.users': '可登录的账号列表',
  'auth.username': '登录用户名',
  'auth.password': '登录密码；显示 ******** 时留空即沿用原值',
  'auth.token_ttl_hours': 'API Token 的有效期',

  // ---- MCP ----
  'mcp.enable': '随主服务启动内嵌 MCP HTTP（仅本机 127.0.0.1，DSH 默认走它）',
  'mcp.enabled': '随主服务启动内嵌 MCP HTTP（仅本机 127.0.0.1，DSH 默认走它）',
  'mcp.port': 'MCP 服务监听端口',

  // ---- 缓存 ----
  'cache.default_ttl_days': '查询结果默认缓存天数',
  'cache.index_refresh_hours': '索引类数据（数据源清单等）的刷新周期',
  'cache.evidence_keep_months': '证据文件保留月数',
  'cache.enabled': '启用查询结果缓存',
  'cache.ttl_seconds': '查询结果缓存秒数',

  // ---- 启动（仅桌面客户端；由 Tauri 壳层执行，服务端 profile 下不渲染） ----
  'behavior.close_to_tray': '点关闭按钮只收进系统托盘，不退出程序；托盘左键还原窗口',
  'behavior.autostart': '登录系统后自动启动，启动时直接进托盘',

  // ---- 导出 / 通知 / 界面（EXTRA_GROUP_LABELS 里预留的未知分组） ----
  'export.dir': '导出文件存放目录',
  'notify.enable': '任务完成 / 失败时发送通知',
  'ui.theme': '界面默认主题',
}

/** 取一个字段的一行说明；未知字段返回空串（该行只显示名称，行高不变） */
export function fieldHint(path: string): string {
  return FIELD_HINTS[path] ?? ''
}

/**
 * 名称兜底表：utils/config 的 FIELD_LABELS 里没有、直接掉到 key 上会很难看的字段。
 * 只补这里，不改 utils/config.ts（那个文件全站复用，改动面更大）。
 */
export const FIELD_NAMES: Record<string, string> = {
  'captcha.slider': '滑块求解',
  'behavior.close_to_tray': '关闭窗口时最小化到托盘',
  'behavior.autostart': '开机自启',
}

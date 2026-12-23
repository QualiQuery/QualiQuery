"""配置系统：YAML 文件 + pydantic 校验 + 原子写。

字段与默认值对齐参考项目 ``ICP_Query/config.yml``（保证行为兼容），
另加本项目需要的 ``cache`` 段。
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

from qualiquery.core.security import is_hashed

# --------------------------------------------------------------------------
# 运行 profile：同一份代码跑两种形态
# --------------------------------------------------------------------------
# - ``server``（默认）：网页服务端。对外监听地址 / 端口 / 托管 Web UI 是真实配置项。
# - ``desktop``：Tauri 桌面客户端。壳层固定 ``--host 127.0.0.1 --port 17823`` 拉起本进程，
#   这跟「对外提供网页服务」是两件事，所以监听相关的三项在这里一律只读。
#
# 由壳层通过环境变量注入，缺失 / 拼错都按 ``server`` 处理——宁可多显示三项，
# 也不要让服务端误以为自己是被托管的客户端。
PROFILE_ENV = "QUALIQUERY_PROFILE"
PROFILE_SERVER = "server"
PROFILE_DESKTOP = "desktop"

_DESKTOP_PROFILE_ALIASES = {"desktop", "client", "app", "tauri"}

#: 视为「本机回环」的监听地址
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

#: 出现这些口令一律拒绝启用认证（太小、太常见，等于没设）。
_WEAK_PASSWORDS = {
    "admin123",
    "admin",
    "password",
    "12345678",
    "123456789",
    "qualiquery",
    "changeme",
}

#: 数据目录里的 profile 标记文件（按顺序取第一个存在的）。
#: 主要给「双击 exe / 从开始菜单启动」用：那条路径上没有环境变量可继承，
#: Tauri 壳层会在装配数据目录时写下 ``profile: desktop``。
_PROFILE_MARKER_FILES = ("profile.yml", "profile.yaml", "desktop.yaml")


def _profile_from_marker(home: Path) -> str | None:
    """读数据目录里的 profile 标记；没有 / 读不动都返回 ``None``。"""
    for name in _PROFILE_MARKER_FILES:
        path = home / name
        if not path.is_file():
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(data, dict):
            value = str(data.get("profile") or "").strip().lower()
            if value:
                return value
    return None


def active_profile(home: Path | None = None) -> str:
    """当前进程的 profile：``desktop`` 或 ``server``。

    优先级：``QUALIQUERY_PROFILE`` 环境变量 > 数据目录里的 profile 标记文件 > ``server``。
    最后这个默认值是安全的一侧：服务端最多多看到三个「这不归客户端管」的字段，
    桌面端则可能把监听配置暴露给用户改。
    """
    raw = (os.environ.get(PROFILE_ENV) or "").strip().lower()
    if raw:
        return PROFILE_DESKTOP if raw in _DESKTOP_PROFILE_ALIASES else PROFILE_SERVER
    marked = _profile_from_marker(home or find_home())
    if marked:
        return PROFILE_DESKTOP if marked in _DESKTOP_PROFILE_ALIASES else PROFILE_SERVER
    return PROFILE_SERVER


def is_desktop_profile(home: Path | None = None) -> bool:
    return active_profile(home) == PROFILE_DESKTOP


class SliderCfg(BaseModel):
    """缺口滑块求解参数：按站点微调，不写死在算法里（DESIGN §6.2）。"""

    downscale: int = 2
    top_k: int = 3
    min_side_ratio: float = 0.25
    ratio_low: float = 0.7
    ratio_high: float = 1.4
    early_exit_ratio: float = 0.5


class CaptchaCfg(BaseModel):
    enable: bool = True
    save_failed_img: bool = False
    save_failed_img_path: str = "data/failed_captcha"
    retry_times: int = 3
    slider: SliderCfg = Field(default_factory=SliderCfg)


class Ipv6PoolCfg(BaseModel):
    enable: bool = False
    pool_num: int = 88
    check_interval: int = 1
    ipv6_network_card: str = "eth0"


class TunnelCfg(BaseModel):
    url: str | None = None


class ExtraApiCfg(BaseModel):
    url: str | None = None
    extra_interval: int = 3
    timeout: int = 100
    timeout_drop: int = 8
    check_proxy: bool = True
    proxy_timeout: float = 0.5
    check_proxy_num: int = 20
    auto_maintenace: bool = True
    pool_num: int = 100


class ProxyCfg(BaseModel):
    local_ipv6_pool: Ipv6PoolCfg = Field(default_factory=Ipv6PoolCfg)
    tunnel: TunnelCfg = Field(default_factory=TunnelCfg)
    extra_api: ExtraApiCfg = Field(default_factory=ExtraApiCfg)


class RiskCfg(BaseModel):
    allow_type: list[str] = Field(
        default_factory=lambda: ["web", "app", "mapp", "kapp", "bweb", "bapp", "bmapp", "bkapp"]
    )
    prohibit_suffix: list[str] = Field(default_factory=list)


class SystemCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    http_client_timeout: int = 30
    web_ui: bool = True
    detail_concurrency: int = 5
    global_concurrency: int = 6


class BehaviorCfg(BaseModel):
    """桌面壳层的行为开关（托盘 / 开机自启）。

    属于「客户端怎么表现」，不是服务端能力：server profile 下前端不渲染这一分组。
    真正的执行方是 Tauri 壳层（它直接读 ``config.yml`` 的这一段）。
    """

    close_to_tray: bool = True
    autostart: bool = False


class UpdateCfg(BaseModel):
    """桌面客户端自动更新（server profile 下前端不渲染这一分组）。

    - ``auto_check``：启动后是否自动检查一次更新（只提示，不静默安装）。
    - ``channel``：发行通道；当前只发布稳定版，保留字段为后续 beta 通道用。
    - ``mirror``：更新源选择。``auto`` 直连优先，失败后依次尝试实测可用的 GitHub 加速镜像。
    - ``endpoint``：自定义 updater 清单地址（完整 URL，https）；非空时完全覆盖内置源。
    """

    auto_check: bool = True
    channel: Literal["stable"] = "stable"
    mirror: Literal["auto", "direct", "ghproxy.net", "gh-proxy.com"] = "auto"
    endpoint: str = ""

    @field_validator("endpoint")
    @classmethod
    def _validate_endpoint(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            return ""
        if len(cleaned) > 500 or not cleaned.lower().startswith("https://"):
            raise ValueError("update.endpoint 必须为空，或是以 https:// 开头的更新清单 URL（≤500 字符）")
        return cleaned


class LogCfg(BaseModel):
    dir: str = "logs"
    file_head: str = "qualiquery"
    backup_count: int = 7
    save_log: bool = False
    output_console: bool = True
    buffer_size: int = 1000


class HistoryCfg(BaseModel):
    save_query_history: bool = True
    max_rows: int = 20000


class UserCfg(BaseModel):
    username: str
    password: str


class AuthCfg(BaseModel):
    enable: bool = False
    secret: str = "change-me"
    session_hours: int = 72
    users: list[UserCfg] = Field(default_factory=lambda: [UserCfg(username="admin", password="admin123")])


class McpCfg(BaseModel):
    enable: bool = False
    port: int = 16182


class CacheCfg(BaseModel):
    """索引与观测的保鲜期（DESIGN §4.3）。"""

    default_ttl_days: int = 30
    index_refresh_hours: int = 24
    evidence_keep_months: int = 6


class AppConfig(BaseModel):
    system: SystemCfg = Field(default_factory=SystemCfg)
    behavior: BehaviorCfg = Field(default_factory=BehaviorCfg)
    update: UpdateCfg = Field(default_factory=UpdateCfg)
    captcha: CaptchaCfg = Field(default_factory=CaptchaCfg)
    proxy: ProxyCfg = Field(default_factory=ProxyCfg)
    risk_avoidance: RiskCfg = Field(default_factory=RiskCfg)
    log: LogCfg = Field(default_factory=LogCfg)
    history: HistoryCfg = Field(default_factory=HistoryCfg)
    auth: AuthCfg = Field(default_factory=AuthCfg)
    mcp: McpCfg = Field(default_factory=McpCfg)
    cache: CacheCfg = Field(default_factory=CacheCfg)

    model_config = {"extra": "ignore"}


def find_home() -> Path:
    """定位项目根目录：显式环境变量 > 向上查找 pyproject.toml > 当前目录。"""
    if env := os.environ.get("QUALIQUERY_HOME"):
        return Path(env).resolve()
    here = Path.cwd().resolve()
    for candidate in (here, *here.parents):
        marker = candidate / "pyproject.toml"
        if marker.is_file() and "qualiquery" in marker.read_text(encoding="utf-8", errors="ignore").lower():
            return candidate
    return here


class ConfigStore:
    """配置文件读写。``raw`` 保留磁盘上的原始结构，避免把未知字段吃掉。"""

    #: desktop profile 下不允许通过配置接口改动的 ``system`` 字段
    DESKTOP_LOCKED_SYSTEM_FIELDS = ("host", "port", "web_ui")

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or find_home()
        self.path = self.home / "config.yml"
        self.raw: dict[str, Any] = {}
        self.cfg: AppConfig = AppConfig()
        self.load()

    # ---- 读 ----
    def load(self) -> AppConfig:
        if self.path.is_file():
            data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        else:
            data = {}
            self.save(data)
        self.raw = data if isinstance(data, dict) else {}
        self.cfg = self._apply_profile(AppConfig(**self.raw))
        return self.cfg

    def _apply_profile(self, cfg: AppConfig) -> AppConfig:
        """把 profile 的硬约束盖到读出来的配置上（目前只有 desktop 的监听地址）。"""
        if is_desktop_profile(self.home) and cfg.system.host not in _LOOPBACK_HOSTS:
            # 桌面端由壳层决定监听，磁盘上残留的公网地址在这里纠正，
            # 避免界面显示 0.0.0.0 这种「看起来在对外服务」的值。
            cfg.system.host = "127.0.0.1"
        return cfg

    def _lock_desktop_system(self, merged: dict[str, Any]) -> dict[str, Any]:
        """desktop profile：忽略对 host/port/web_ui 的修改，沿用当前生效值。"""
        if not is_desktop_profile(self.home):
            return merged
        locked = dict(merged)
        system = locked.get("system")
        effective = dict(system) if isinstance(system, dict) else {}
        current = self.cfg.system
        kept = {
            "host": current.host,
            "port": current.port,
            "web_ui": current.web_ui,
        }
        effective.update(kept)
        locked["system"] = effective
        return locked

    @property
    def data_dir(self) -> Path:
        path = self.home / "data"
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ---- 写 ----
    def save(self, patch: dict[str, Any] | None = None, *, merge: bool = True) -> AppConfig:
        """校验后原子写入。写前备份 ``config.yml.bak``。"""
        merged = _deep_merge(self.raw, patch or {}) if merge else (patch or {})
        merged = self._lock_desktop_system(merged)
        validated = AppConfig(**merged)
        text = yaml.safe_dump(
            validated.model_dump(mode="json"), allow_unicode=True, sort_keys=False, default_flow_style=False
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_file():
            shutil.copy2(self.path, self.path.with_suffix(".yml.bak"))
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".config-", suffix=".yml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.raw = validated.model_dump(mode="json")
        self.cfg = validated
        return self.cfg

    def public(self) -> dict[str, Any]:
        """对外暴露的配置（密码始终以哈希形式给出，不含明文）。"""
        data = self.cfg.model_dump(mode="json")
        for user in data.get("auth", {}).get("users", []):
            if not is_hashed(str(user.get("password", ""))):
                user["password"] = "********"
        return data


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


store = ConfigStore()
config: AppConfig = store.cfg


def reload_config() -> AppConfig:
    global config
    config = store.load()
    return config


def validate_runtime_security(host: str | None = None) -> None:
    """Reject the dangerous combination of public bind + disabled auth.

    Local development deliberately stays frictionless. The moment a user asks
    uvicorn to bind a public interface, however, silently exposing query
    history, evidence and configuration is an unacceptable release default.
    Set ``QUALIQUERY_ALLOW_INSECURE_PUBLIC=1`` only for an intentional
    temporary demo network.
    """
    effective_host = host or config.system.host
    public_bind = effective_host not in _LOOPBACK_HOSTS and effective_host not in ("", None)
    if public_bind and not config.auth.enable and os.environ.get("QUALIQUERY_ALLOW_INSECURE_PUBLIC") != "1":
        raise RuntimeError(
            "拒绝以未启用认证的配置绑定公网地址。请先设置 auth.enable=true 并配置强密码，"
            "或仅在临时演示环境显式设置 QUALIQUERY_ALLOW_INSECURE_PUBLIC=1。"
        )
    if config.auth.enable and (not config.auth.secret or config.auth.secret in {"change-me", "secret"} or len(config.auth.secret) < 32):
        raise RuntimeError("auth.secret 太弱：请使用至少 32 个字符的随机密钥。")
    # 默认账号是 admin/admin123。用户一旦 enable=true 却忘了改口令，
    # 等于把「认证」变成一道假门——公开部署时比不启用认证更危险（让人误以为已保护）。
    if config.auth.enable:
        weak = [
            user.username
            for user in config.auth.users
            if not user.password
            or len(user.password) < 8
            or user.password.lower() in _WEAK_PASSWORDS
        ]
        if weak:
            raise RuntimeError(
                f"auth.users 里这些账号还在用默认/弱口令：{', '.join(weak)}。"
                "请改成至少 8 位的独立口令（不要用 admin123 / password 之类）。"
            )

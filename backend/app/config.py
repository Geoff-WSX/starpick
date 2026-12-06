"""配置加载与启动强校验。

- 加载 config.yaml
- 从环境变量 / 本地 .env 读取 GITHUB_TOKEN（绝不从 config 文件读取密钥）
- 启动校验：分类非空、阈值范围、端口合法、token 格式
- 错误早失败：校验失败抛出 ConfigError，启动脚本可据此定位
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import paths

# 路径层（app/paths.py）：开发模式与历史行为完全一致（backend/ 下），打包后切到用户数据目录。
# 以下是模块级常量（测试 monkeypatch 依赖这些名字），数值统一由 paths 解析。
BASE_DIR = paths.backend_dir()          # backend/（开发）；打包后为只读资源根
DEFAULT_CONFIG_PATH = paths.config_path()
RUNTIME_TOKEN_FILE = paths.runtime_token_path()   # 前端设置页写入（权限 600）
GITEE_TOKEN_FILE = paths.gitee_token_path()       # Gitee Token 独立文件（格式与 GitHub 不同源）

TOKEN_PATTERN = re.compile(r"(ghp_|github_pat_|gho_|ghu_)[A-Za-z0-9_]+")

# 已实现客户端的平台标识（新增平台时同步 app/platforms/__init__.py 的注册表与这里）
KNOWN_SOURCES: frozenset[str] = frozenset({"github", "codeberg", "gitee"})

# Gitee 私人令牌的最小长度：官方令牌是 32 位十六进制串，这里只做宽松的长度下限，
# 不做字符集限制（历史上出现过不同形态），真正的有效性由首次 API 调用验证。
_GITEE_TOKEN_MIN_LEN = 16


def is_valid_token(token: str) -> bool:
    """Token 格式校验：GitHub 个人访问令牌前缀。"""
    return bool(token and TOKEN_PATTERN.fullmatch(token.strip()))


def is_valid_gitee_token(token: str) -> bool:
    """Gitee 令牌格式校验（宽松：只查长度与无空白）。

    Gitee 令牌没有 GitHub 那样的固定前缀，无法用正则严格校验；校验过严会把
    合法令牌拒之门外，过松则让明显的手滑（粘贴成用户名）被写进文件。
    折中：≥16 位且不含空白字符，实际有效性等首次搜索请求来验证。
    """
    t = (token or "").strip()
    return len(t) >= _GITEE_TOKEN_MIN_LEN and not any(c.isspace() for c in t)


def set_runtime_token(cfg: Config, token: str) -> str:
    """保存并热生效 Token（写 .runtime_token，优先级高于环境变量）。"""
    token = token.strip()
    if not is_valid_token(token):
        raise ConfigError("Token 格式非法：应以 ghp_ / github_pat_ / gho_ / ghu_ 开头")
    cfg.runtime_token = token
    try:
        RUNTIME_TOKEN_FILE.write_text(token + "\n", encoding="utf-8")
        try:
            RUNTIME_TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    except OSError as exc:
        raise ConfigError(f"写入运行时 Token 文件失败: {exc}") from exc
    return token


def clear_runtime_token(cfg: Config) -> None:
    """清除运行时 Token（回退到环境变量配置，若存在）。"""
    cfg.runtime_token = ""
    try:
        RUNTIME_TOKEN_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def set_gitee_token(cfg: Config, token: str) -> str:
    """保存并热生效 Gitee Token（写 .gitee_token；无环境变量回退来源）。"""
    token = token.strip()
    if not is_valid_gitee_token(token):
        raise ConfigError("Gitee Token 格式非法：至少 16 位且不含空格")
    cfg.gitee_token = token
    try:
        GITEE_TOKEN_FILE.write_text(token + "\n", encoding="utf-8")
        try:
            GITEE_TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    except OSError as exc:
        raise ConfigError(f"写入 Gitee Token 文件失败: {exc}") from exc
    return token


def clear_gitee_token(cfg: Config) -> None:
    """清除 Gitee Token（该平台后续采集会被跳过）。"""
    cfg.gitee_token = ""
    try:
        GITEE_TOKEN_FILE.unlink(missing_ok=True)
    except OSError:
        pass


class ConfigError(Exception):
    """配置校验失败。message 中携带可定位的具体配置项。"""


def _load_env_file(path: Path) -> None:
    """加载 .env 文件（仅设置尚未存在的环境变量，避免覆盖真实环境变量）。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _resolve_env_ref(value: Any) -> Any:
    """解析 ${ENV_NAME} 引用；未设置时原样保留字符串并在校验阶段报错。"""
    if isinstance(value, str):
        m = re.fullmatch(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", value.strip())
        if m:
            return os.environ.get(m.group(1), "")
    return value


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8000
    static_dir: Path = paths.default_static_dir()

    discovery_created_hours: int = 72   # 发现轮回看窗口：只搜最近 N 小时内创建的新仓库
    timezone: str = "Asia/Shanghai"
    misfire_grace_seconds: int = 3600
    # 项目自动更新检查：每隔 N 小时自动跑一轮（0 = 关闭，仅手动触发）。
    # 每轮只查「最久未检查优先」的 batch 条，滚动轮询全库，避免一次打满 API 配额。
    auto_update_hours: int = 6
    auto_update_batch: int = 30

    token: str = ""
    runtime_token: str = ""   # 前端设置页保存的 Token（热生效，优先于环境变量）
    # Gitee 私人令牌（前端设置页保存）：Gitee 搜索接口匿名不可用，无此 Token 时该平台被跳过
    gitee_token: str = ""
    search_rate_per_minute: int = 10
    core_rate_per_hour: int = 60
    request_timeout: int = 15
    retry_max: int = 3
    mirror_enabled: bool = True
    mirror_prefixes: list[str] = field(
        default_factory=lambda: ["https://gh-proxy.com/", "https://ghproxy.net/"]
    )
    per_category_top: int = 5
    concurrency: int = 6
    # update_batch_size 已于 2026-11 删除：它是「定时增量检查每轮 N 条」的参数，
    # 但定时更新检查早已废弃（2026-10-24 起全手动、limit=None 检查全库）。
    # 留着这个键只会让人以为改了有效果。旧 config.yaml 里残留的同名键被忽略。

    min_stars: int = 500
    max_inactive_days: int = 90
    zh_weight: float = 1.2
    # require_zh 已于 2026-11 删除：它从未被任何筛选/入库逻辑消费。
    # 「中文友好」始终只做排序加权（见 zh_weight），require_zh=true 无任何效果。
    # 旧 config.yaml 里残留的同名键被忽略。

    # ---- 多平台来源（2026-11 起） ----
    # 各平台星数量级差异极大：Codeberg 全站最高约 7k，绝大多数项目 < 500 星，
    # 套用 GitHub 的 min_stars 会把 Codeberg 候选全部过滤掉。故按来源分别配置阈值。
    # enabled_sources 只影响采集轮跑哪些平台；github 必在其中（存量数据来源）。
    enabled_sources: list[str] = field(default_factory=lambda: ["github"])
    source_min_stars: dict[str, int] = field(
        default_factory=lambda: {"github": 200, "codeberg": 20, "gitee": 100}
    )

    re_recommend_on_major_update: bool = True
    rounds_retention: int = 90
    skip_existing_days: int = 7   # 已采集且 README 完整的项目，N 天内跳过详情抓取（只拉新项目）

    categories: dict[str, list[str]] = field(default_factory=dict)

    # ---- 派生 ----
    @property
    def effective_token(self) -> str:
        """生效 Token：前端运行时配置优先，其次环境变量/.env。"""
        return self.runtime_token or self.token

    @property
    def has_token(self) -> bool:
        return bool(self.effective_token)

    @property
    def search_rate(self) -> int:
        # 有 token 时 GitHub 将搜索配额提升到 30/min，无需用户手动改
        return 30 if self.has_token else self.search_rate_per_minute

    @property
    def core_rate(self) -> int:
        return 5000 if self.has_token else self.core_rate_per_hour


def load_config(path: Path | str | None = None) -> Config:
    if path is None:
        # 打包模式首次运行：把随包默认 config.yaml 种到用户数据目录（开发模式为空操作）
        paths.ensure_user_config()
        path = paths.config_path()
    else:
        path = Path(path)
    if not path.exists():
        raise ConfigError(f"配置文件不存在: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"config.yaml 解析失败: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml 根节点必须是映射")

    _load_env_file(paths.env_file_path())
    cfg = Config()
    # 运行时 Token（前端设置页保存）优先：重启后仍保留
    if RUNTIME_TOKEN_FILE.exists():
        saved = RUNTIME_TOKEN_FILE.read_text(encoding="utf-8").strip()
        if is_valid_token(saved):
            cfg.runtime_token = saved

    # Gitee Token 独立文件（无环境变量回退：Gitee 无标准 env 约定）
    try:
        if GITEE_TOKEN_FILE.exists():
            saved_gitee = GITEE_TOKEN_FILE.read_text(encoding="utf-8").strip()
            if is_valid_gitee_token(saved_gitee):
                cfg.gitee_token = saved_gitee
    except OSError:
        pass  # 读不到就当未配置（该平台被跳过，不影响其它平台采集）

    def _get(section: str, key: str, default: Any) -> Any:
        sec = raw.get(section, {})
        return sec.get(key, default) if isinstance(sec, dict) else default

    # server
    cfg.host = str(_get("server", "host", cfg.host))
    cfg.port = int(_get("server", "port", cfg.port))
    static = _get("server", "static_dir", str(cfg.static_dir))
    # 相对路径以 backend/ 为基准解析（../frontend/dist → 项目根/frontend/dist）
    cfg.static_dir = (BASE_DIR / static).resolve() if not Path(static).is_absolute() else Path(static).resolve()
    if paths.is_frozen() and not cfg.static_dir.exists():
        # 打包场景：随包 config.yaml 的相对路径指向源码布局，回退到包内前端产物
        bundled = paths.default_static_dir()
        if bundled.exists():
            cfg.static_dir = bundled

    # schedule（其余时段键保留：发现轮窗口/时区/维护任务容忍窗口）
    cfg.discovery_created_hours = int(_get("schedule", "discovery_created_hours", cfg.discovery_created_hours))
    cfg.timezone = str(_get("schedule", "timezone", cfg.timezone))
    cfg.misfire_grace_seconds = int(_get("schedule", "misfire_grace_seconds", cfg.misfire_grace_seconds))
    # 项目自动更新检查（0 = 关闭，退回纯手动）
    cfg.auto_update_hours = int(_get("schedule", "auto_update_hours", cfg.auto_update_hours))
    cfg.auto_update_batch = int(_get("schedule", "auto_update_batch", cfg.auto_update_batch))

    # github
    gh = raw.get("github", {}) if isinstance(raw.get("github", {}), dict) else {}
    token_env = str(gh.get("token_env", "GITHUB_TOKEN"))
    cfg.token = _resolve_env_ref(os.environ.get(token_env, ""))
    cfg.search_rate_per_minute = int(gh.get("search_rate_per_minute", cfg.search_rate_per_minute))
    cfg.core_rate_per_hour = int(gh.get("core_rate_per_hour", cfg.core_rate_per_hour))
    cfg.request_timeout = int(gh.get("request_timeout", cfg.request_timeout))
    cfg.retry_max = int(gh.get("retry_max", cfg.retry_max))
    cfg.mirror_enabled = bool(gh.get("mirror_enabled", cfg.mirror_enabled))
    # 兼容旧配置单值 mirror_prefix 与新配置 mirror_prefixes 列表
    raw_prefixes = gh.get("mirror_prefixes", gh.get("mirror_prefix", cfg.mirror_prefixes))
    if isinstance(raw_prefixes, str):
        cfg.mirror_prefixes = [raw_prefixes] if raw_prefixes.strip() else []
    elif isinstance(raw_prefixes, list):
        cfg.mirror_prefixes = [str(p).strip() for p in raw_prefixes if str(p).strip()]
    else:
        cfg.mirror_prefixes = []
    cfg.per_category_top = int(gh.get("per_category_top", cfg.per_category_top))
    cfg.concurrency = int(gh.get("concurrency", cfg.concurrency))

    # filter
    flt = raw.get("filter", {}) if isinstance(raw.get("filter", {}), dict) else {}
    cfg.min_stars = int(flt.get("min_stars", cfg.min_stars))
    cfg.max_inactive_days = int(flt.get("max_inactive_days", cfg.max_inactive_days))
    cfg.zh_weight = float(flt.get("zh_weight", cfg.zh_weight))

    # dedup
    dd = raw.get("dedup", {}) if isinstance(raw.get("dedup", {}), dict) else {}
    cfg.re_recommend_on_major_update = bool(dd.get("re_recommend_on_major_update", cfg.re_recommend_on_major_update))
    cfg.rounds_retention = int(dd.get("rounds_retention", cfg.rounds_retention))
    cfg.skip_existing_days = int(dd.get("skip_existing_days", cfg.skip_existing_days))

    # sources：多平台采集开关与各平台星数阈值
    src = raw.get("sources", {}) if isinstance(raw.get("sources", {}), dict) else {}
    if "enabled" in src:
        raw_enabled = src.get("enabled")
        if isinstance(raw_enabled, list):
            cfg.enabled_sources = [str(s).strip() for s in raw_enabled if str(s).strip()]
        elif isinstance(raw_enabled, str):
            cfg.enabled_sources = [s.strip() for s in raw_enabled.split(",") if s.strip()]
    # github 必须在列表里：存量库与「发现轮」都依赖 GitHub，移除会让首页数据停更
    if "github" not in cfg.enabled_sources:
        cfg.enabled_sources.insert(0, "github")
    raw_thresholds = src.get("min_stars")
    if isinstance(raw_thresholds, dict):
        merged = dict(cfg.source_min_stars)
        for key, val in raw_thresholds.items():
            try:
                merged[str(key)] = int(val)
            except (TypeError, ValueError):
                # 非法值静默忽略（保留默认阈值），具体报错留给 validate 的统一校验
                pass
        cfg.source_min_stars = merged

    # categories
    cats = raw.get("categories", {})
    if isinstance(cats, dict):
        for name, kws in cats.items():
            if isinstance(kws, list):
                cfg.categories[str(name)] = [str(k) for k in kws if str(k).strip()]

    validate(cfg)
    return cfg


def validate(cfg: Config) -> None:
    errors: list[str] = []
    if not cfg.categories:
        errors.append("categories: 至少需要 1 个分类")
    for name, kws in cfg.categories.items():
        if not kws:
            errors.append(f"categories.{name}: 关键词列表为空")
    if cfg.port < 1 or cfg.port > 65535:
        errors.append(f"server.port: {cfg.port} 超出合法端口范围 (1-65535)")
    if cfg.discovery_created_hours < 1 or cfg.discovery_created_hours > 720:
        errors.append("schedule.discovery_created_hours: 必须在 1-720 之间")
    if cfg.auto_update_hours < 0 or cfg.auto_update_hours > 168:
        errors.append("schedule.auto_update_hours: 必须在 0-168 之间（0=关闭自动检查）")
    if cfg.auto_update_batch < 1 or cfg.auto_update_batch > 200:
        errors.append("schedule.auto_update_batch: 必须在 1-200 之间")
    if cfg.min_stars < 0:
        errors.append("filter.min_stars: 必须 >= 0")
    if cfg.max_inactive_days < 1:
        errors.append("filter.max_inactive_days: 必须 >= 1")
    if cfg.retry_max < 0:
        errors.append("github.retry_max: 必须 >= 0")
    if cfg.concurrency < 1 or cfg.concurrency > 32:
        errors.append("github.concurrency: 建议范围 1-32")
    # sources：平台标识必须是已实现的客户端（拼错会让采集静默跳过该平台）
    for src_name in cfg.enabled_sources:
        if src_name not in KNOWN_SOURCES:
            errors.append(
                f"sources.enabled: 未知平台「{src_name}」"
                f"（支持：{', '.join(sorted(KNOWN_SOURCES))}）"
            )
    for src_name, threshold in cfg.source_min_stars.items():
        if threshold < 0:
            errors.append(f"sources.min_stars.{src_name}: 必须 >= 0")
    if cfg.effective_token and not is_valid_token(cfg.effective_token):
        errors.append("github.token_env: 引用的 Token 格式非法（应以 ghp_/github_pat_ 等开头）")
    if errors:
        raise ConfigError("配置校验失败，请检查以下项：\n- " + "\n- ".join(errors))

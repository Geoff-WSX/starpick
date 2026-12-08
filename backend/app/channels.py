"""其它安装渠道探测（npm / Flathub）与 HN 发现渠道链接提取（2026-12 落地）。

两个用途共用「URL → GitHub owner/repo」归一化：

1. **enrichment**：给已入库项目挂「npm 包 / Flatpak 应用」安装渠道。匹配必须
   **反查包元数据指回本仓库**（npm 的 `links.repository`、Flathub appstream 的
   `urls.vcs_browser`）——只按名字匹配会被同名抢注包误配（npm 上叫 vue 的包
   指向 vuejs/core 而非 vuejs/vue，这类情况必须判不匹配）。
2. **发现渠道**：Show HN 帖子里的 github.com 直链（实测近 30 天 points>10 的帖
   约 24% 直链仓库），喂给现有发现轮管线，主键仍是 GitHub full_name。

分发站不当主来源（无 star/README/full_name，见 AGENTS.md 平台选型节）；
这里只做渠道标注与新库发现，不碰数据模型主键。

网络：npm / Flathub / HN 均免密钥可直连，走独立 requests（不占 GitHub 配额，
也不进采集限流器——与 `_check_app_update` 独立请求同一先例）。
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

import requests

_TIMEOUT = 10

log = logging.getLogger(__name__)

# github.com 下这些一级路径不是仓库（topics/features/orgs/…），提取时排除
_RESERVED_SEGMENTS = {
    "topics", "features", "settings", "orgs", "marketplace", "about",
    "login", "auth", "collections", "sponsors", "explore", "notifications",
    "pulls", "issues", "search", "trending", "codespaces", "apps",
}


def github_full_name_from_url(url: str) -> str | None:
    """任意形态的 GitHub 仓库 URL → 小写 `owner/repo`；非仓库链接返回 None。

    覆盖形态：git+https 前缀、.git 后缀、尾斜杠、www 主机、blob/tree 子路径
    （取前两段）、大小写差异。非 github.com / 段数不足 / 保留路径一律 None。
    """
    raw = (url or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^git\+", "", raw)
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    host = (parsed.netloc or "").lower()
    if host not in ("github.com", "www.github.com"):
        return None
    segs = [s for s in parsed.path.split("/") if s]
    if len(segs) < 2:
        return None
    owner, repo = segs[0], segs[1]
    if owner.lower() in _RESERVED_SEGMENTS:
        return None
    repo = re.sub(r"\.git$", "", repo)
    if not repo or not re.fullmatch(r"[A-Za-z0-9_.\-]+", repo):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", owner):
        return None
    return f"{owner}/{repo}".lower()


def extract_github_repos(hits: list[dict]) -> list[str]:
    """HN 搜索结果 → 去重保序的 GitHub 仓库名列表（只认 url 字段的直链）。"""
    repos: list[str] = []
    seen: set[str] = set()
    for h in hits or []:
        fn = github_full_name_from_url(h.get("url") or "")
        if fn and fn not in seen:
            seen.add(fn)
            repos.append(fn)
    return repos


# HelloGitHub 月刊条目行：`1、[名字](跟踪链接或直链)：中文描述……`
# 跟踪链接形态（实测 128 期）：[x](https://hellogithub.com/periodical/statistics/click?target=https://github.com/o/r)
_HG_ENTRY_RE = re.compile(
    r"^\s*\d+、\[(?P<name>[^\]]*)\]\([^)]*?(?P<url>https://github\.com/[^)\s]+)\)"
    r"\s*[:：]\s*(?P<desc>.*)$"
)


def extract_hellogithub_entries(markdown: str) -> list[dict]:
    """HelloGitHub 月刊 markdown → [{repo, name, desc}]（去重保序）。

    描述取月刊的**中文策展文案**——比 GitHub 英文 description 更适配中文关键词
    复检（`_match_categories`）。尾部「来自 [@xx](…) 的分享」是署名噪音，剥掉。
    非条目链接（用户页 /periodical/user/、图片 raw.githubusercontent、
    HelloGitHub 自家仓库）天然不匹配条目行格式或被主机校验挡掉。
    """
    entries: list[dict] = []
    seen: set[str] = set()
    for line in (markdown or "").splitlines():
        m = _HG_ENTRY_RE.match(line)
        if not m:
            continue
        fn = github_full_name_from_url(m.group("url"))
        if not fn or fn in seen or fn.split("/")[0] == "521xueweihan":
            continue  # 排除 HelloGitHub 主编自家仓库（img 资源库等）
        seen.add(fn)
        desc = re.sub(r"来自\s*\[.*$", "", m.group("desc") or "").strip()
        entries.append({
            "repo": fn,
            "name": (m.group("name") or "").strip(),
            "desc": desc[:300],
        })
    return entries


def _npm_repo_of(hit: dict) -> str | None:
    pkg = hit.get("package") or {}
    return github_full_name_from_url(((pkg.get("links") or {}).get("repository") or ""))


def npm_channel_for(full_name: str, repo_name: str,
                    session: requests.Session | None = None) -> dict | None:
    """npm 渠道：搜索包名并反查 repository 指回本仓库才认。

    返回 {"package", "monthly"}（月下载量来自搜索响应）；无匹配返回 None。
    **网络/解析异常向上抛**——调用方（回填）据此保持未探标记下次重试；
    吞掉异常会把「网络抖动」写成「确无渠道」，永久错过重试。
    """
    sess = session or requests
    resp = sess.get(
        "https://registry.npmjs.org/-/v1/search",
        params={"text": repo_name, "size": 5}, timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    objects = (resp.json() or {}).get("objects") or []
    target = (full_name or "").lower()
    for obj in objects:
        if _npm_repo_of(obj) != target:
            continue
        pkg = obj.get("package") or {}
        downloads = (obj.get("downloads") or {}).get("monthly")
        return {
            "package": pkg.get("name") or "",
            "monthly": int(downloads) if downloads else 0,
        }
    return None


def flathub_channel_for(full_name: str, repo_name: str,
                        session: requests.Session | None = None) -> dict | None:
    """Flathub 渠道：搜索应用名，再取 appstream 的 `urls.vcs_browser` 反查本仓库。

    搜索结果本身**没有仓库字段**（实测），必须二次请求 appstream；最多查 3 个
    候选，控制成本。返回 {"app_id", "name"}；无匹配返回 None。
    搜索请求的网络异常向上抛（同 npm_channel_for）；单个候选的 appstream
    抓取失败只跳过该候选（搜索已成功，不算整轮失败）。
    """
    sess = session or requests
    target = (full_name or "").lower()
    # 注意：Flathub 搜索是 POST（GET 返 405，实测踩过）
    resp = sess.post(
        "https://flathub.org/api/v2/search",
        json={"query": repo_name, "page": 1, "per_page": 5},
        timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    hits = (resp.json() or {}).get("hits") or []
    for hit in hits[:3]:
        app_id = hit.get("app_id") or ""
        if not app_id:
            continue
        try:
            meta = sess.get(
                f"https://flathub.org/api/v2/appstream/{app_id}", timeout=_TIMEOUT,
            )
            meta.raise_for_status()
            urls = (meta.json() or {}).get("urls") or {}
        except Exception:
            continue
        if github_full_name_from_url(urls.get("vcs_browser") or "") == target:
            return {"app_id": app_id, "name": hit.get("name") or app_id}
    return None


def probe_channels(full_name: str, repo_name: str, language: str,
                   platforms: list[str],
                   breaker: dict | None = None) -> tuple[dict, list[str]]:
    """按项目特征探测可用渠道（不做无谓请求）。

    返回 `(channels, failed)`：failed 是本轮**网络类失败**的渠道名列表
    （调用方据此保持未探标记下次重试）。

    - npm：仅 JS/TS 语言项目（其它语言的包名匹配率极低）
    - Flathub：仅 platforms 含 Linux 的项目（Flatpak 是 Linux 生态）
    - `breaker`（可选）：{渠道名: 连续失败次数}。某渠道连续失败达到
      `_BREAKER_THRESHOLD` 后**本轮跳过**该渠道（不发请求、不计失败）——
      实测 flathub 挂掉时 800 个 Linux 项目 × 10s 超时 ÷ 并发 4 ≈ 启动卡 30
      分钟；熔断后几秒跳过整批。
    """
    out: dict = {}
    failed: list[str] = []
    lang = (language or "").lower()
    if lang in ("javascript", "typescript") and not _breaker_open(breaker, "npm"):
        try:
            npm = npm_channel_for(full_name, repo_name)
            if npm:
                out["npm"] = npm
            _breaker_ok(breaker, "npm")
        except Exception:
            failed.append("npm")
            _breaker_fail(breaker, "npm")
    if "Linux" in (platforms or []) and not _breaker_open(breaker, "flathub"):
        try:
            flat = flathub_channel_for(full_name, repo_name)
            if flat:
                out["flathub"] = flat
            _breaker_ok(breaker, "flathub")
        except Exception:
            failed.append("flathub")
            _breaker_fail(breaker, "flathub")
    return out, failed


_BREAKER_THRESHOLD = 8


def _breaker_open(breaker: dict | None, name: str) -> bool:
    return bool(breaker) and breaker.get(name, 0) >= _BREAKER_THRESHOLD


def _breaker_ok(breaker: dict | None, name: str) -> None:
    if breaker is not None:
        breaker[name] = 0


def _breaker_fail(breaker: dict | None, name: str) -> None:
    if breaker is None:
        return
    breaker[name] = breaker.get(name, 0) + 1
    if breaker[name] == _BREAKER_THRESHOLD:
        log.warning(
            "渠道 %s 连续失败 %d 次，本轮剩余项目跳过该渠道",
            name, _BREAKER_THRESHOLD,
        )

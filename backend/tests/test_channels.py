"""安装渠道（npm/Flathub）与 HN 链接提取测试（2026-12 新增）。

核心契约：**反查包元数据指回本仓库才认匹配**——只按名字匹配会被同名抢注包
误配（npm 上叫 vue 的包指向 vuejs/core 而非 vuejs/vue）。
"""
import json


from app import channels
from app.collector import Collector
from app.config import Config
from app.db import Database


class FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class FakeSession:
    """记录调用的 requests 替身：get/post 按 URL 分发到预设响应。"""

    def __init__(self, gets=None, posts=None):
        self.gets = gets or {}
        self.posts = posts or {}
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(("GET", url))
        for key, payload in self.gets.items():
            if key in url:
                return FakeResp(payload)
        raise AssertionError(f"未预设的 GET: {url}")

    def post(self, url, **kw):
        self.calls.append(("POST", url))
        for key, payload in self.posts.items():
            if key in url:
                return FakeResp(payload)
        raise AssertionError(f"未预设的 POST: {url}")


# ---------------- URL 归一化 ----------------

def test_github_full_name_from_url_forms():
    f = channels.github_full_name_from_url
    assert f("https://github.com/Org/Repo") == "org/repo"
    assert f("git+https://github.com/org/repo.git") == "org/repo"
    assert f("https://www.github.com/org/repo/") == "org/repo"
    # blob/tree 子路径取前两段
    assert f("https://github.com/org/repo/blob/main/README.md") == "org/repo"
    # 非仓库链接一律 None
    assert f("https://github.com/topics/video") is None
    assert f("https://github.com/org") is None
    assert f("https://gitlab.com/org/repo") is None
    assert f("https://example.com/org/repo") is None
    assert f("") is None
    assert f("not a url at all") is None


def test_extract_github_repos_dedup_and_order():
    hits = [
        {"url": "https://github.com/a/one"},
        {"url": "https://github.com/A/One"},          # 大小写归一后重复
        {"url": "https://example.com/x"},             # 非 github 丢弃
        {"url": "https://github.com/b/two"},
        {"url": None},
    ]
    assert channels.extract_github_repos(hits) == ["a/one", "b/two"]


# ---------------- npm 反查匹配 ----------------

def _npm_search(repo_url, monthly=1234, pkg="the-pkg"):
    return {"objects": [{
        "package": {"name": pkg, "links": {"repository": repo_url}},
        "downloads": {"monthly": monthly},
    }]}


def test_npm_channel_matches_by_reverse_lookup():
    sess = FakeSession(gets={"registry.npmjs.org": _npm_search(
        "git+https://github.com/Org/Repo.git")})
    got = channels.npm_channel_for("org/repo", "Repo", session=sess)
    assert got == {"package": "the-pkg", "monthly": 1234}


def test_npm_channel_rejects_name_squat():
    """包名相同但 repository 指向别的仓库 → 不匹配（vue 包指向 vuejs/core 实测形态）。"""
    sess = FakeSession(gets={"registry.npmjs.org": _npm_search(
        "https://github.com/other/core")})
    assert channels.npm_channel_for("org/repo", "Repo", session=sess) is None


# ---------------- Flathub 反查匹配 ----------------

def _flathub_search(app_id="org.example.App"):
    return {"hits": [{"app_id": app_id, "name": "Example App"}]}


def test_flathub_channel_matches_via_vcs_browser():
    sess = FakeSession(
        posts={"flathub.org/api/v2/search": _flathub_search()},
        gets={"appstream/org.example.App": {
            "urls": {"vcs_browser": "https://github.com/Org/Repo"}},
        },
    )
    got = channels.flathub_channel_for("org/repo", "Repo", session=sess)
    assert got == {"app_id": "org.example.App", "name": "Example App"}


def test_flathub_channel_rejects_without_vcs_link():
    """appstream 没有 vcs_browser（如 VLC）→ 不匹配，宁可漏不可错。"""
    sess = FakeSession(
        posts={"flathub.org/api/v2/search": _flathub_search()},
        gets={"appstream/org.example.App": {"urls": {"vcs_browser": None}}},
    )
    assert channels.flathub_channel_for("org/repo", "Repo", session=sess) is None


def test_probe_channels_gating(monkeypatch):
    """门控：npm 只探 JS/TS、Flathub 只探含 Linux 的项目，避免无谓请求。"""
    calls = []
    monkeypatch.setattr(
        channels, "npm_channel_for",
        lambda *a, **k: calls.append("npm") or None)
    monkeypatch.setattr(
        channels, "flathub_channel_for",
        lambda *a, **k: calls.append("flathub") or None)

    # Python + 无 Linux：两个渠道都不该被调用
    got, failed = channels.probe_channels("org/repo", "Repo", "Python", ["Windows"])
    assert got == {} and failed == []
    assert calls == []

    # TypeScript + Linux：两个渠道都探
    channels.probe_channels("org/repo", "Repo", "TypeScript", ["Linux"])
    assert calls == ["npm", "flathub"]


# ---------------- 启动回填 ----------------

def _seed(db, full_name, language="JavaScript", platforms=None):
    db.upsert_project({
        "full_name": full_name, "name": full_name.split("/")[1], "owner": "org",
        "description": "desc", "homepage": "", "stars": 500,
        "language": language, "pushed_at": "2026-09-01T00:00:00Z",
        "html_url": f"https://github.com/{full_name}", "topics": [],
        "platforms": platforms or ["Linux"], "system_requirements": [],
        "download_url": "", "zh_friendly": 0,
        "category": "影视", "major_version": "",
        "first_seen_at": "2026-10-08 00:00:00", "last_recommended_at": "2026-10-08 00:00:00",
        "last_round_id": 1, "readme": "", "assets": [],
    })
    return db.project_exists(full_name)["id"]


def test_backfill_install_channels_writes_and_retries(tmp_path, monkeypatch):
    """命中写 JSON、无渠道写 '{}'、探测异常保持 ''（下次启动重试）。"""
    db = Database(tmp_path / "ch.db")
    ok_id = _seed(db, "org/with-npm")
    none_id = _seed(db, "org/no-channel")
    fail_id = _seed(db, "org/net-fail")

    def fake_probe(full_name, name, language, platforms, breaker=None):
        if full_name == "org/with-npm":
            return {"npm": {"package": "with-npm", "monthly": 42}}, []
        if full_name == "org/net-fail":
            raise RuntimeError("boom")
        return {}, []

    monkeypatch.setattr("app.collector.probe_channels", fake_probe)
    col = Collector(Config(), db, client=None)
    col.backfill_install_channels()

    got = {r["id"]: r["install_channels"] for r in db._conn.execute(
        "SELECT id, install_channels FROM projects")}
    assert json.loads(got[ok_id]) == {"npm": {"package": "with-npm", "monthly": 42}}
    assert got[none_id] == "{}"      # 探过、确无渠道
    assert got[fail_id] == ""        # 失败保持未探，下次启动重试
    db.close()


# ---------------- HelloGitHub 月刊解析 ----------------

HG_MD = """
## 内容
> **以下为本期内容**｜每月 **28** 号更新

### C 项目
1、[astroterm](https://hellogithub.com/periodical/statistics/click?target=https://github.com/da-luce/astroterm)：终端里的天文馆。这是一款 C 语言终端星图工具。来自 [@某人](https://hellogithub.com/user/abc) 的分享
2、[direct-link](https://github.com/org/direct)：直链形态的描述。

### 干扰项
- [用户页](https://hellogithub.com/user/abc)：不应计入
3、[自家仓库](https://hellogithub.com/periodical/statistics/click?target=https://github.com/521xueweihan/HelloGitHub)：应被排除
![图](https://raw.githubusercontent.com/521xueweihan/img5/main/x.png)
"""


def test_extract_hellogithub_entries():
    """跟踪链接/直链都收；用户页/图片/自家仓库不收；署名噪音剥掉。"""
    es = channels.extract_hellogithub_entries(HG_MD)
    assert [e["repo"] for e in es] == ["da-luce/astroterm", "org/direct"]
    assert es[0]["name"] == "astroterm"
    assert es[0]["desc"].startswith("终端里的天文馆。")
    assert "来自" not in es[0]["desc"]          # 署名已剥
    assert es[1]["desc"] == "直链形态的描述。"


def test_extract_hellogithub_entries_empty():
    assert channels.extract_hellogithub_entries("") == []
    assert channels.extract_hellogithub_entries(None) == []


def test_probe_channels_breaker_skips_after_threshold(monkeypatch):
    """熔断：渠道连续失败 N 次后本轮跳过（不再发请求、不计失败）。

    背景：flathub 挂掉时 800 个 Linux 项目 × 10s 超时 ÷ 并发 4 ≈ 启动卡 30 分钟
    （2026-12 实测日志连续 ConnectTimeout）。熔断后整批秒级跳过。
    """
    calls = []

    def failing(full_name, repo_name, session=None):
        calls.append(full_name)
        raise RuntimeError("net down")

    monkeypatch.setattr(channels, "npm_channel_for", failing)
    breaker: dict = {}
    for _ in range(channels._BREAKER_THRESHOLD + 3):
        got, failed = channels.probe_channels(
            "org/repo", "Repo", "TypeScript", [], breaker=breaker)
    # 前 THRESHOLD 次真发请求；熔断打开后不再发
    assert len(calls) == channels._BREAKER_THRESHOLD
    # 熔断后：不计失败（failed 空），调用方不会误以为「本轮失败待重试」
    got, failed = channels.probe_channels(
        "org/repo", "Repo", "TypeScript", [], breaker=breaker)
    assert (got, failed) == ({}, [])
    assert len(calls) == channels._BREAKER_THRESHOLD

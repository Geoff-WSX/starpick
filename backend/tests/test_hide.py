"""「不感兴趣」隐藏测试：列表/计数/精选排除 + 显示已隐藏恢复入口 + 端点契约。

背景（2026-12）：推荐系统原先没有用户反馈入口——分类不准时用户唯一手段是
「清除分类项目」整批删（不可逆）。hidden 标记让用户逐个排除，且可恢复。
"""
import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.db import Database


def _seed(db, full_name="org/app-a", stars=5000, cat="影视"):
    db.upsert_project({
        "full_name": full_name, "name": full_name.split("/")[1], "owner": "org",
        "description": "A tool for watching shows", "homepage": "", "stars": stars,
        "language": "Python", "pushed_at": "2026-09-01T00:00:00Z",
        "html_url": f"https://github.com/{full_name}", "topics": ["tool"],
        "platforms": ["Windows"], "system_requirements": [],
        "download_url": "", "zh_friendly": 0,
        "category": cat, "major_version": "2",
        "first_seen_at": "2026-10-08 00:00:00", "last_recommended_at": "2026-10-08 00:00:00",
        "last_round_id": 1, "readme": "# App", "assets": [],
    })
    return db.project_exists(full_name)["id"]


@pytest.fixture()
def hclient(tmp_path, monkeypatch):
    from app import main

    cfg = Config()
    cfg.categories = {"影视": ["追剧"], "开发": ["cli"]}
    cfg.static_dir = tmp_path / "no-dist"
    monkeypatch.setattr("app.main.load_config", lambda: cfg)
    db = Database(tmp_path / "hide.db")
    monkeypatch.setattr("app.main.Database", lambda path: db)
    monkeypatch.setattr("app.main.Collector", lambda cfg, db: None)
    ids = {
        "a": _seed(db, "org/app-a", stars=5000),
        "b": _seed(db, "org/app-b", stars=800),
        "c": _seed(db, "org/app-c", stars=300, cat="开发"),
    }
    with TestClient(main.app) as tc:
        yield tc, db, ids
    db.close()
    main.state.cfg = None
    main.state.db = None


def test_hide_excludes_from_list_and_counts(hclient):
    client, db, ids = hclient
    # 默认列表含全部 3 个
    body = client.get("/api/projects").json()
    assert body["total"] == 3

    resp = client.post(f"/api/projects/{ids['b']}/hidden", json={"hidden": True})
    assert resp.status_code == 200 and resp.json()["hidden"] is True

    body = client.get("/api/projects").json()
    assert body["total"] == 2
    assert ids["b"] not in [p["id"] for p in body["items"]]

    # 分类计数同步排除（首页 chip 不数隐藏项目）
    counts = client.get("/api/categories").json()["counts"]
    assert counts["影视"] == 1   # 原 2 个（a+b），b 隐藏后剩 a

    # stats 总数同步排除（前端「共 N 个项目」与自动刷新信号）
    assert client.get("/api/stats").json()["total_projects"] == 2


def test_show_hidden_returns_only_restore_view(hclient):
    client, db, ids = hclient
    client.post(f"/api/projects/{ids['b']}/hidden", json={"hidden": True})

    body = client.get("/api/projects?show_hidden=1").json()
    # 恢复视图返回的是「已隐藏」集合，不是全库
    assert body["total"] == 1
    assert [p["id"] for p in body["items"]] == [ids["b"]]
    assert body["items"][0]["hidden"] is True


def test_unhide_restores(hclient):
    client, db, ids = hclient
    client.post(f"/api/projects/{ids['b']}/hidden", json={"hidden": True})
    resp = client.post(f"/api/projects/{ids['b']}/hidden", json={"hidden": False})
    assert resp.status_code == 200 and resp.json()["hidden"] is False
    assert client.get("/api/projects").json()["total"] == 3


def test_hide_excludes_from_picks_and_similar(hclient):
    client, db, ids = hclient
    from app.picker import pick_daily

    # 与 a 同分类、star 量级相近 → 隐藏前应出现在 a 的相似推荐里
    d = _seed(db, "org/app-d", stars=4000)
    sim = client.get(f"/api/projects/{ids['a']}/similar").json()
    assert d in [p["id"] for p in sim["items"]]

    client.post(f"/api/projects/{d}/hidden", json={"hidden": True})
    sim = client.get(f"/api/projects/{ids['a']}/similar").json()
    assert d not in [p["id"] for p in sim["items"]]

    # 精选候选池排除隐藏项目
    picks = pick_daily(db, pick_date="2026-12-07")
    assert d not in [p["project_id"] for p in picks]


def test_hide_unknown_project_404(hclient):
    client, db, ids = hclient
    resp = client.post("/api/projects/999999/hidden", json={"hidden": True})
    assert resp.status_code == 404


def test_has_zh_readme_flag(hclient):
    """中文文档徽标的数据来源：readme_zh 非空 → has_zh_readme=True。"""
    client, db, ids = hclient
    with db._lock:
        db._conn.execute(
            "UPDATE projects SET readme_zh='# 中文' WHERE id=?", (ids["a"],))
        db._conn.commit()
    items = {p["id"]: p for p in client.get("/api/projects").json()["items"]}
    assert items[ids["a"]]["has_zh_readme"] is True
    assert items[ids["b"]]["has_zh_readme"] is False

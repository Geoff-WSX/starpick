"""列表搜索测试：关键词分词 AND（2026-12）。

背景：原实现把整个关键词当一个 LIKE 串，「视频 下载」这种带空格的查询几乎
恒空（实测整串 1 命中 vs 分词 13 命中）——用户输入习惯是空格分隔关键词。
"""
from app.db import Database


def _seed(db, full_name, description):
    db.upsert_project({
        "full_name": full_name, "name": full_name.split("/")[1], "owner": "org",
        "description": description, "homepage": "", "stars": 500,
        "language": "Python", "pushed_at": "2026-09-01T00:00:00Z",
        "html_url": f"https://github.com/{full_name}", "topics": [],
        "platforms": [], "system_requirements": [], "download_url": "",
        "zh_friendly": 0, "category": "影视", "major_version": "",
        "first_seen_at": "2026-10-08 00:00:00", "last_recommended_at": "2026-10-08 00:00:00",
        "last_round_id": 1, "readme": "", "assets": [],
    })


def test_search_keyword_tokenized_and(tmp_path):
    db = Database(tmp_path / "s.db")
    _seed(db, "org/both", "video tool with a downloader panel")  # 两词分散出现
    _seed(db, "org/only-video", "video player for movies")        # 只含 video
    _seed(db, "org/only-dl", "downloader for podcasts")           # 只含 downloader

    rows, total = db.search_projects(keyword="video downloader")
    names = {r["name"] for r in rows}
    assert names == {"both"}, f"分词 AND 应只命中两词俱在的项目，实际 {names}"
    assert total == 1

    # 单词查询不受影响
    rows, total = db.search_projects(keyword="player")
    assert {r["name"] for r in rows} == {"only-video"}
    db.close()


def test_search_keyword_contiguous_still_matches(tmp_path):
    """连续短语仍然命中（分词后每段都满足）。"""
    db = Database(tmp_path / "s.db")
    _seed(db, "org/phrase", "a video downloader suite")
    rows, _ = db.search_projects(keyword="video downloader")
    assert {r["name"] for r in rows} == {"phrase"}
    db.close()


def test_search_keyword_token_cap(tmp_path):
    """超过 5 段只取前 5 段（防 WHERE 子句被超长输入撑爆）：第 6 段不参与过滤。"""
    db = Database(tmp_path / "s.db")
    _seed(db, "org/x", "a b c d e")
    # 第 6 段 zz 不在描述里：若有上限则忽略 zz 命中；若无上限则漏
    rows, total = db.search_projects(keyword="a b c d e zz")
    assert total == 1
    db.close()

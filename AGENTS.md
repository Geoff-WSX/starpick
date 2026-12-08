# AGENTS.md — STARPICK（QuanWangSouSuo）

STARPICK 是一个多平台开源项目发现与下载引导工具：用户在采集中心手动触发搜索 GitHub、Codeberg、Gitee 项目，按分类入库（SQLite），FastAPI 提供 JSON API 并托管 Vue3 前端构建产物。**采集仍为纯手动触发；调度器跑四个后台任务：数据库备份、应用自更新检查（6h）、项目 release 自动检查（6h 一轮 30 个）、每日精选刷新（8:00，纯本地）；采集仍手动。**

## 技术栈

- 后端：Python 3.10+ / FastAPI / uvicorn / APScheduler / SQLite（WAL 模式，`backend/history.db`）/ requests
- 前端：Vue 3 + TypeScript + Vite（无 UI 组件库，自定义 CSS 主题变量，深空暗色为默认 + 日/夜切换）
- 前后端仅通过 JSON API 交互；生产模式下前端 `dist/` 由 FastAPI 静态托管（SPA fallback）

## 常用命令

```bash
# 一键启动（自动建 backend/.venv、装依赖、构建前端、开浏览器）
./start.sh                      # 服务地址 http://127.0.0.1:8000，停止用 pkill -f 'uvicorn app.main:app'

# 后端测试（220 项，2026-12-08 实测全绿；必须用 venv 里的 python）
cd backend && .venv/bin/python -m pytest tests -q
cd backend && .venv/bin/python -m pytest tests/test_collector.py -q   # 单文件更快迭代

# 前端构建（含 vue-tsc 类型检查）——改完前端必须重新 build，后端托管的是 dist/
cd frontend && npm run build

# 前端开发模式（热更新，API 代理到 127.0.0.1:8000）
cd frontend && npm run dev      # http://localhost:5173
```

## 改动约定

- 最小局部修改，不做顺手重构；一次会话解决一个明确问题；预计要动超过 3 个文件时先给方案再动手。
- 改前端后必须 `npm run build`；改后端后跑 `pytest`；连续 2 次测试失败即停下报告，不要继续叠加改动。

## Git 与远端

- 仓库 `https://github.com/Geoff-WSX/starpick`（分支 `main`，已公开）。**2026-10-24 版本重置：v1.0.0~v1.3.0 均为测试版，其 Release（含资产）与 tag 已全部删除，正式版从 v1.0 起步；v1.3（2026-10-29）已发布，当前 Latest=v1.3**；tag 触发 Windows CI 自动产 setup.exe 上 Release，macOS dmg 手动补传。Windows 分支不在同一仓库（见 FORK.md），不要往这个仓库里塞 Windows 专有内容（start.bat 已删）。
- **直连 `github.com` 会被墙，但 `api.github.com` 可以直连**——现象是 `gh` 建库/查 API 一切正常、`git push` 却超时（或报 HTTP2 framing error）。本仓库 `.git/config` 已写死 `http.proxy=http://127.0.0.1:7890` 与 `http.version=HTTP/1.1`，推送/拉取前确认本机代理在运行；凭据走 `credential.helper='!gh auth git-credential'`（Token 从 gh 钥匙串取，不落盘，不要改成把 Token 写进 URL）。
- 永不提交：`history.db*`、`backend/data/`（备份目录）、`logs/`、`*.log*`、`.runtime_token`、`frontend/dist/`、`node_modules/`、`.venv/`、`*.tsbuildinfo`、编译产物 `frontend/vite.config.js` 与其 `.d.ts`。推前自查：`git ls-files | grep -Ei '\.env$|runtime_token|\.db|node_modules|dist/|\.log'` 应无输出。

## 目录结构与分层规则

三层单向依赖：**采集只写库 → API 只读库 → 前端只调 API**。不要让 API 层直接触发采集逻辑（走 `POST /api/run` + 防重入锁），不要让前端绕过 API 访问其他来源。

```
backend/
├── config.yaml          # 全部可调配置（启动强校验，非法配置拒绝启动）
├── app/
│   ├── main.py          # FastAPI 入口 + 路由 + APScheduler 调度 + 静态托管
│   ├── config.py        # 配置加载/强校验 + runtime token 热更新
│   ├── db.py            # SQLite 连接、schema 迁移、全部查询方法
│   ├── github_api.py    # GitHub 客户端：限流令牌队列/分级重试/镜像 failover
│   ├── collector.py     # 采集流水线：防重入/去重/并发抓取/进度快照
│   ├── requirements.py  # 平台推断/系统要求提取/中文检测
│   ├── desktop.py       # 桌面壳：pywebview 窗口 + 程序化 uvicorn
│   ├── paths.py         # 数据/资源路径层（冻结/开发双模式）
│   └── picker.py        # 每日精选
└── tests/               # pytest 单元/契约测试（220 项）
frontend/src/
├── views/               # ProjectList（榜单+采集中心入口）、ProjectDetail（详情）
├── components/          # AppHeader/BaseSelect/CollectModal/CategoryCleanupModal/DownloadPicker/FavoritesModal/RoundsModal/SettingsModal/UpdatesModal/ProjectCard
├── composables/         # 组合式复用逻辑
├── api.ts               # 所有后端调用集中在此
└── router.ts
packaging/               # 桌面打包：spec/双平台构建脚本/Inno 配置
```

## 前端样式约定

- 全部样式集中在 `frontend/src/style.css`（组件不写 scoped style）；颜色一律走主题变量（`--accent` / `--accent-deep` / `--accent-weak` / `--on-accent` 等），日/夜两套在 `[data-theme="light"]` 下覆盖，禁止硬编码色值。
- 按钮统一 `.btn` 基底（含透明 1px 边框，保证同排按钮高度一致）+ 变体：`.dl` 实底主操作、`.ghost` 描边次级、`.prompt` 浅橙底次级（复制安装提示词专用）、`.small` 小号。
- 弹窗统一 `.modal-overlay` + `.modal` 骨架（`DownloadPicker` 用 `.picker-mask/.picker` 类名，但遮罩/圆角/动画等视觉参数已与 modal 对齐——改一处要对照另一处）。

## 分类清除（2026-10-23 落地）

「功能菜单 → 清除分类项目」批量删除存量项目（用户误采不想要的分类），动这块前先读约束：

- **匹配规则**：主分类 `category=?` **或** 附加分类数组命中——`db._category_tag_blob()` 把 JSON 数组剥成 `,A,B,` 标签串后 Python 侧精确比对（`json.dumps` 默认分隔符带空格，`LIKE` 粗筛 `%,名,%` 落空的历史 bug 就出在这；LIKE 只做预筛，**前缀同名分类（音乐 vs 音乐与阅读）靠标签串边界防误伤**）。
- **收藏永不删**：命中项目里收藏的只把命中分类从附加字段摘除（`_cleanup_category_refs`），主分类不动。
- **采集互斥**：`rounds` 表有 running → `POST /api/categories/cleanup` 返 409；预览接口 `preview-cleanup` 始终可用并带 `running` 标志（弹窗据此显示警告+禁选）。
- **不做删除前备份**：目前没有恢复入口，备份无法回滚（已试过快照剔除方案，因 `_backup_clean_snapshot` 在 `Database` 非重入锁内调 `self.backup()` 死锁而废弃）。若重做该功能，备份必须**在锁外**取快照。日常备份仍由启动/每日 3:05 定时任务维护。
- 级联清理无外键的 `health_snapshots`/`daily_picks`/`notifications` 中被删项目的行（其中 `daily_picks` 时间列叫 `created_at` 不叫 `picked_at`）。
- 测试 `tests/test_category_cleanup.py`（8 项；夹具沿用 test_favorites.py 的 monkeypatch 模式）。

## 列表自动刷新与安装包检测进度（2026-10-24 落地）

- 采集落库/安装包探测回填后列表 30s 内自动更新：`AppHeader` 的既有轮询附带 `GET /api/stats`，**三个信号任一变化**即 `window.dispatchEvent('starpick:projects-changed')` → `ProjectList.silentReload()` 静默重拉：`total_projects`（采集增删）、`assets_ready`（探测出安装包）、`assets_pending`（探测结论为「确无 release」——前两者都不动，只有它减一，漏了它卡片「检测中」态翻不掉）。
- **silentReload 的守卫**：仅第一页且无分类/关键词/新增/平台筛选时生效（翻页深处/带筛选不打扰，避免跳页）；无变化判定用签名 `id:assets数:probed位` 逐项拼接比对——**别改成 Set 包含判定**（新项目 star 少排尾页时第一页 id 完全一致但 total 已变，Set 判定会误判"无变化"，实测踩过）。
- **安装包三态**：`assets 非空`→「下载版本 · N 个」；`assets 空且 assets_probed`→只有复制提示词；`assets 空且未探测`→「安装包检测中…」标签（`.probe-chip` 样式，点击经 `starpick:open-collect` 事件由 AppHeader 打开采集中心）。`assets_probed` 已进 `_LIST_COLS` 与 `ProjectOut`，详情页主按钮同三态。
- 顶栏状态行在有未探测项目时显示「安装包检测 已完成/总数」，未配 Token 追加限速提示；全部探测完自动隐藏。
- 三个 window 级事件名是全局契约，广播端与监听端要同时改：`starpick:projects-changed` / `starpick:open-collect` / `starpick:favorite-changed`（2026-11 新增，detail 是 `{id, favorite}`——同一项目既有精选条入口又有列表卡片入口，一处点收藏另一处必须同步，两处都监听并就地翻转，不重拉接口）。

## 平台筛选（2026-10-27 落地）

- 筛选区「平台」组：Windows/macOS/Linux/Android/iOS/Web/Docker，与分类平级可叠加，URL 参数 `platform`，再点同平台取消。
- 后端 `search_projects(platform=...)` 用 **带引号 LIKE `%"Windows"%`** 精确匹配 platforms JSON 数组——裸 LIKE 会让 Web 命中 Windows，测试锁定了该行为。
- 语言组「中文」是**中文友好口径**（`zh=1`，含简介英文但中文友好的项目，2026-12 实测 589 个），不是简介语言判定；「英文」才是 `lang=en`。组内严格单选（`isLangActive`）。
- **中文友好 ≠ 有中文 README**：全库仅 188 个项目真有 `readme_zh`，其余是「简介中文、README 英文」。两个口径不同，别把「中文友好」当「有中文文档」去"修复"或改判定逻辑（`detect_zh_friendly` 判的是简介/README 含中文，语义没错，是标签容易误读）。

## 多平台采集（2026-11 落地，GitHub / Codeberg / Gitee）

- **架构**：`backend/app/platforms/` 是平台抽象层。`PlatformClient` 契约只有三方法——`search_repositories(keywords, min_stars, ...)` / `get_readme(bare_name)` / `get_latest_release(bare_name)`，返回**统一 GitHub 语义**字典（`stars`/`topics`/`assets`…），让 collector 下游（复检/打分/入库/回填）不感知平台差异。新增平台 = 加一个 `platforms/xxx.py` + 在 `config.KNOWN_SOURCES` 与 `build_platform_clients` 注册。
- **两类搜索模式（别一刀切）**：`collector._run` 按平台分派——
  - **关键词模式**（github / gitee）：逐分类调 `client.search_repositories(keywords, ...)`，召回率最高；
  - **榜单模式**（codeberg）：只拉一次全站高星榜，再本地分发给各分类（`preloaded=`）。理由见下条。
  曾把「非 GitHub 一律走榜单」写成 `else` 分支，导致 Gitee 被传入空关键词、白跑一轮返回 0 结果。
- **Codeberg 必须按「全站高星榜」采，不能按分类关键词**：实测按分类关键词只能捞到 1~12 星的课程/练习仓库，而真正的高星项目（zig 6993★、forgejo 5768★、Gadgetbridge 2016★）与 12 个分类关键词几乎不重合。所以 `CodebergClient.search_repositories` **忽略 keywords**、按 star 倒序翻页拉榜单，交给 collector 的 `_match_categories` 本地归类，归不上的丢弃。
- **`full_name` 的双形态（关键）**：平台内部调用用**裸名** `owner/repo`；入库主键用**限定名** `source:owner/repo`（GitHub 不加前缀，保持与存量一致）。这正是为了绕开 `projects.full_name` 的 UNIQUE 约束——`forgejo/forgejo` 在 GitHub 与 Codeberg 同时存在，是两个独立项目。转换用 `platforms.qualify` / `split_qualified`；前端用 `api.ts` 的 `bareFullName()` **剥掉前缀再展示**（曾把 `codeberg:ziglang/zig` 直接印在卡片标题上，是 bug）。

- **`source` 列**：`_SCHEMAS` 末尾追加，默认 `'github'`（存量免回填）。`_LIST_COLS`、`ProjectOut`、`FavoriteOut`、`list_projects_for_update` 都要带上它，否则前端/更新检查拿不到来源。
- **Codeberg 必须按「全站高星榜」采，不能按分类关键词**：实测按分类关键词只能捞到 1~12 星的课程/练习仓库，而真正的高星项目（zig 6993★、forgejo 5768★、Gadgetbridge 2016★）与 12 个分类关键词几乎不重合。所以 `CodebergClient.search_repositories` **忽略 keywords**、按 star 倒序翻页拉榜单，交给 collector 的 `_match_categories` 本地归类，归不上的丢弃。collector 侧对非 GitHub 平台**一次拉取、分发到各分类**（`_search_category(preloaded=...)`），避免同一榜单被拉 12 次。
- **榜单模式的两条坑**：① 空分类模式（某分类没有可编译关键词）若走「全部通过」，会让每个分类收下整份榜单 → `preloaded` 非空且无模式时直接返回空；② 同一项目可命中多个分类，**不要按 full_name 去重**——`_store` 靠重复候选把后续分类并入「附加分类」，去重会破坏跨界标注（有测试锁定）。
- **星数阈值必须分平台**：`sources.min_stars`（github 200 / codeberg 20 / gitee 100）。Codeberg 全站最高约 7k 星，套用 GitHub 的 200 会全量误杀。`_source_min_stars()` 处理手动覆盖：`None`=用各平台默认，`0`=不限，`>0`=所有平台统一。
- **镜像必须按来源旁路**：`canMirror()` → 只有 github 能拼 gh-proxy 前缀。涉及 4 处——`DownloadPicker.mirrorUrl`、`ProjectDetail.mirrorUrl`、`installPrompt.ts`（非 GitHub **整段跳过**「GitHub 访问加速」）、`resolveReadme` 的 raw 图片链接。给 Codeberg 链接拼镜像前缀只会得到 404。
- **`_to_candidate` 的 stars 兼容**：GitHub API 字段是 `stargazers_count`，平台客户端统一映射成 `stars`。只读前者会让所有非 GitHub 候选恒 0 星（已修，勿再改回）。
- **Codeberg API 实测约束**：搜索 `q` 是短语匹配（`video player` 返 0）、中文关键词无索引（`q=视频` 恒空）、`limit` 上限 50、限流 2000 次/10 分钟（比 GitHub 匿名宽松得多）；README 走 `/api/v1/repos/{owner}/{repo}/raw/README.md` 自动用默认分支且不占配额；无 `/releases/latest` 端点，要从 `/releases` 数组里挑非 draft/prerelease 的第一条。
- **前端来源筛选组**：位置在「平台」之后，整组仅在库内存在非 GitHub 项目时渲染（`/api/categories` 附带 `sources` 计数决定）。GitHub 项目**不显示来源徽标**（存量约两千个 GitHub 项目标了只是噪音），只有非 GitHub 才出现 `.source-badge`。
- **Gitee 专属约束（2026-11 接入）**：
  - **搜索必须 Token**：匿名调 `/search/repositories` 返回**空数组 `[]`（HTTP 200，不是报错）**，带无效 Token 才返 401。所以 `build_platform_clients` 在 `cfg.gitee_token` 为空时**根本不实例化** Gitee（否则白跑一轮静默得 0 结果），前端通过 `missing_source_requirements()` → `/api/categories` 的 `sources_missing` 拿到原因，chip 显示黄色感叹号。
  - **Token 独立文件**：`backend/.gitee_token`（`paths.gitee_token_path()`，权限 600）。不能与 `.runtime_token` 共用——Gitee 令牌没有 `ghp_` 类前缀，共用会让 GitHub 的格式校验直接拒绝。**两个文件都必须在 .gitignore 里**（曾漏掉 `.gitee_token`，有泄漏风险）。Token 存/清后要调 `collector.rebuild_platform_clients()` 重建字典，否则热更新不生效。
  - **只有搜索要鉴权**：仓库详情、README raw、releases 全部**匿名可读**，且**带失效 token 反而 401**（实测：匿名 200 / 假 token 401）。所以 `get_readme` / `get_latest_release` / `_default_branch` 都传 `auth=False`，避免 token 过期连带打断安装包探测。
  - **README 必须按默认分支取**：Gitee 上 `3.0`、`dev` 这类非 main/master 分支极常见，硬编码 main/master 会大量 404。`_default_branch()` 查一次仓库详情并缓存。
  - **无 topics 字段**：列表与详情的 `topics` 都是 null，分类匹配只能靠「名称 + 简介」，召回率天然低于 GitHub。
  - **Release assets 多是源码包**：公开 API 只给自动生成的 `<tag>.zip` / `<tag>.tar.gz`，真二进制附件要登录态（匿名 `/releases/attachments` 返 40001）。`_is_source_archive()` 按 `/archive/refs/` URL 特征 + 「名字就是版本号」形态过滤，避免把源码压缩包当安装包装给用户（Gitee 客户端层过滤，不动通用 `_is_meta_asset`，因为 `.zip` 在 GitHub 上也可能是便携版）。
  - **鉴权错误必须往上抛**：`search_repositories` 在「一条没搜到 + 有 auth 错误」时 `raise`，`_search_category` 对 `kind=="auth"` 也 `raise`，`collect_once` 有专门的 `except PlatformError` 把原文写进轮次 error。否则用户看到的是「本轮未搜索到任何候选」，会误判成 Gitee 没数据。
- **已知遗留（关键词表）**：Codeberg 高星项目命中率低（9 个测试项目仅 3 个能归类）。~~`dnkl/foot` 因含 `emulator` 被误归「游戏」~~ —— 已于 2026-11 用负关键词机制修复，见下节。

## 分类匹配：负关键词机制（2026-11 落地）

分类准确性的核心问题不是「词不够多」，而是**同一个英文词在不同领域含义完全不同**。
裸词 `emulator` 同时指「终端模拟器」（alacritty/ghostty/wezterm 各 6 万星）和
「游戏机模拟器」（rpcs3/pcsx2/RetroArch）。补正面词治不了歧义，只能加负词。

**语法**：分类关键词以 `!` 前缀表示排除项，命中任一则该分类整体不成立（负词优先于正面词）。

**编译函数**：`compile_category_patterns()`（模块级纯函数）——`Collector._category_patterns`
只是先合并 DB 里的自定义分类再调它。独立出来是为了让**离线脚本能在不改配置、不连库**
的前提下模拟词表改动的影响面。

**多词英文必须相邻匹配**（`_phrase_pattern`）：曾用「各词独立出现」的宽松 AND，
`open source game` 因此把 godot（描述 "3D game engine" + topics "open-source"）
判进「游戏」，一次性抢走 70 个「游戏开发」项目。相邻匹配（词间允许空格/连字符/
下划线）才是短语的原意。

**现有负词一览**（改词表前先看这里，都是踩过坑的）：

| 分类 | 负词 | 挡的是什么 |
|---|---|---|
| 游戏 | `!terminal` `!ssh` `!aws local` `!x86 pc` `!cpu emulator` | 终端/AWS/主机模拟器 → 47/140 误判 |
| 游戏 | `!game engine` `!game framework` `!game server` `!game backend` `!game development` | 引擎/框架属「游戏开发」 |
| 游戏 | `!color scheme` `!theme` | retro 是设计圈常用词（gruvbox 等） |
| 加速工具 | `!mirror of` `!source code mirror` `!read-only mirror` `!official mirror` `!github mirror` `!git-ified` `!mirror repository` | `mirror` 英文首要含义是代码镜像仓库，误收 22 个（FFmpeg/git/postgres/chromium/CMake） |
| 视频工具 | `!manga` `!comic` `!torrent` `!漫画` `!小说` `!novel` | `downloader` 太泛，误收 17 个漫画/小说下载器 |
| 阅读 | `!股票` `!stock` `!舆情` `!trend monitor` | `新闻` 会被股票分析/舆情监控命中 |
| 影视 | `!animation engine` `!动画引擎` | `anime` 词形变体命中 `animation` |
| 创作 | `!algorithm` `!数据结构` | 中文子串 `动画` 命中「动画图解算法」（hello-algo） |

**负词必须够精确**——实测踩过：`!x86` 误杀 "PlayStation 1 emulator for **x86**-64"、
`!shell` 误杀 "**Shell** script to set up RetroPie"、`!aws` 误杀 "**Amazon** Games
launcher"、`!design system` 误杀 "coordination system"、裸词 `gaming` 抢走 70 个
游戏开发项目。只用不会与目标项目共现的词组。

**存量数据修复**：改词表不会自动改库（主分类一经入库就固定）。三个一次性脚本，
一律先 dry-run 再 `--apply`：

| 脚本 | 作用 |
|---|---|
| `fix_game_misclassification.py` | 「游戏」分类内按描述特征改归（终端→开发/配色→设计） |
| `clean_stale_secondary.py` | 全库摘除失去证据的**附加分类**（内置分类；自定义分类跳过） |
| `fix_category_drift.py` | 五类词表漂移的存量迁移（代码镜像→开发、漫画下载→阅读 等） |

**修复心法**：宁可留着看不顺眼，也不要乱迁。试过「迁到首个命中分类」，结果
streamlink/owncast/mediapipe 四个影视工具被判进「开发」——因为「开发」收了
cli/framework/awesome 这类通用词，全库 28% 都能命中它。所以只做「描述明确说明
它是什么」的特征路由，给不出归属的一律不动。

**证据支持率不是准确率**：全库约 21% 项目主分类零关键词证据，但归属是对的
（如效率工具里的 n8n、uv、brew 都是真实效率/开发工具，只是词表没覆盖）。别拿
「零命中 = 错分类」去清库。

## 平台选型调研结论（2026-11 实测，避免重复踩坑）

已接入：**GitHub / Codeberg / Gitee**。下列平台全部经真实请求验证，结论是不接，**不要因为「看着像就该支持」重新调研**（除非对方 API 有变更公告）：

| 平台 | 实测结果 | 不接原因 |
|---|---|---|
| **AtomGit**（开放原子） | `/api/v5/search?q=&type=repo` **匿名可搜且支持中文**（`q=视频` 报 total=4516，能搜到 MoneyPrinterTurbo 等中文项目） | **分页失效 + 排序失效**：`page=1/2/3` 返回完全相同的数据、每页固定 10 条；试过 `sort`/`sort_by`/`order_by`/`sort_field`/`sort=star_count`/`sort=stars` 六种写法全部与默认一致。等于每关键词最多 10 条且无法取高星——作为发现源不可用。另：README raw 返回 HTML 页面（非 markdown）、无 Release API（端点 404/401） |
| **GitLink**（新一代开源平台） | 所有 API 路径非法 | `/api/repos`、`/api/repos/search` 等返回 **HTML 页面（HTTP 200 假成功）** 或 `{"status":404}`；无可用 JSON API |
| **CNB**（cnb.cool） | 搜索需鉴权 | `api.cnb.cool/v1/search` 返 401；`cnb.cool/api/search` 返 404 HTML 页面 |
| **GitCode** | 与 AtomGit 同源 | `api.gitcode.com` 直接转发 AtomGit 的鉴权逻辑，同样 401 |
| **gitea.com** | 技术上完全可用（匿名搜索 / README 200 / Gitea 系 API） | **数据量太小**：全站最高仅 409 星（xorm/xorm），头部分布远低于 STARPICK 的推荐门槛 |
| **GitLab**（gitlab.com） | 技术最完整（匿名搜索 / raw README / Release 带 assets_links 全可用） | **直连被墙**，必须走代理——与 GitHub 同一个痛点，加了不解决任何问题。若将来有国内镜像可重新评估 |
| **SourceHut** | 308 重定向，无搜索 API | — |
| **Framagit** | 连不上 | — |
| **Bitbucket** | `/2.0/repositories` 搜索端点 404 | — |
| **SourceForge** | 直连 403（反爬拦截） | — |
| **Flathub / Snapcraft / Docker Hub / HuggingFace / npm / PyPI / F-Droid** | 部分可访问 | **定位不符**：这些是「软件分发站 / 包仓库 / 模型库」，不是代码托管。没有 star、没有 README 主体、`full_name` 概念不成立，「下载即用的软件」这个核心定位也无法映射。**当主来源**接进来只会污染数据模型——但 2026-12 实测它们可作 enrichment 源（见下节） |

关键判别方法（以后再遇到候选平台，先跑这三步）：
1. `curl` 搜索端点看返回的是 **JSON 还是 HTML**——假 200 返回 HTML 是常见陷阱（GitLink / CNB 都这样）
2. **翻页比对**：`page=1` 与 `page=2` 是否返回不同数据（AtomGit 就死在这里）
3. **星数量级抽样**：`sort=stars` 取前 10 条看最高星，低于 ~500 的平台对 STARPICK 没有推荐价值（Codeberg 是特例——它有 6993 星的 zig，且走「全站榜单」而非关键词搜索）

### 非托管类免费检索源（2026-12 实测）

上表拒绝分发站是拒绝**当主来源**。另两种用法不推翻该结论：**发现渠道**（提取
GitHub 链接喂现有管线，主键不变）与 **enrichment 源**（给存量项目挂安装渠道/下载量）。

| 源 | 实测 | 用途判定 |
|---|---|---|
| **HN Algolia（Show HN）** | GET JSON 免密钥、翻页有效；近 30 天 points>10 仅 **24% 直链 github.com**（其余指向官网/博客，repo 在正文里） | ✅ 发现渠道（只收直链 + points 门槛） |
| **npm registry** | `/-/v1/search` 免密钥，带月下载量 | ✅ enrichment（JS 项目挂 npm 渠道） |
| **Flathub v2** | 搜索是 **POST**（GET 返 405），免密钥 | ✅ enrichment（Linux 挂 Flatpak 渠道） |
| Snapcraft | 免密钥但需 `Snap-Device-Series: 16` 头 | ⚠️ enrichment 候选 |
| FSF 自由软件目录 | MediaWiki API 免密钥、翻页有效；条目链 homepage/VCS 不一定 GitHub | ⚠️ 补充发现源 |
| PyPI | 单包 JSON 有、**搜索仅网页** | ⚠️ 只能按名匹配 |
| Reddit r/selfhosted | 公开 `.json` 但**直连被墙**，需代理 | ⚠️ 代理恢复后复测 |
| Docker Hub / F-Droid / HuggingFace | 直连被墙（11 月记录「部分可访问」） | 低优先 enrichment |
| libraries.io | **401 强制 API key**（早年免密钥） | ❌ 除非申请 key |
| AlternativeTo | 403 Cloudflare 人机验证 | ❌ |
| OSS Insight | **API 已于 2026-12-04 关停**（410 gone） | ❌ 死了，别再试 |
| trendshift / OpenHub / Product Hunt | 无公开 API / 需 key / 需 OAuth | ❌ |

## 界面国际化（2026-10-29 落地，v1.3 起）

- **中英切换**：顶栏语言按钮（日夜按钮旁，显示目标语言「EN/中」），localStorage `starpick-lang` 记忆，`<html lang>` 同步。
- **机制**：`useI18n` composable（`t()`/`currentLang`/`toggleLang`）+ `src/i18n/zh.ts`/`en.ts` 语言包。键缺失回退中文包；`cat_` 前缀键（分类名映射）无英文时回退中文原名（自定义分类）。
- **分类映射**：数据层分类名是中文，界面用 `t('cat_' + c)`；自定义分类英文名来自 `/api/categories` 的 `custom_en`（取首个英文关键词），前端 `registerCustomCategoryEn` 动态注册。
- **注意**：改语言包时 zh/en **必须同步**；追加键用 python 脚本（`s[:-1]+新键+\n}\n`）易产生双 `}`，追加后检查尾部；含换行的键用模板串。
- **后端数据双语**：通知标题（新项目收录/有新版）、历史轮次 error（进程重启等）、系统要求前缀（内存/GPU等）都是后端存的中文数据——前端 `mapXxx()` 按已知文案映射，不要改后端存储格式。
- **函数 label**：下拉选项（BaseSelect）label 可为 `string | (() => string)`，国际化用函数，显示处 `typeof l === 'function' ? l() : l`。
- **安装提示词**：`installPrompt.ts` 按 `currentLang` 分派 `buildInstallPromptZh/En`，英文模式生成英文指令。

## 设置「关于」分组与应用自更新（2026-10-20 落地，2026-10-28 扩展）

- `SettingsModal.vue` 是**选项卡**结构（`tab`/`about`/`models` 三页，`.settings-tabs/.settings-tab` 样式在 style.css）：配置页=Token+限流，关于页=版本/检查更新/一键更新，模型中转站页=推荐列表（芯谷 AI 国内/国外，注册跳转 + 整行可点，数据硬编码前端常量 `MODEL_SOURCE_LINKS`）。新增设置项先进对应选项卡。
- `GET /api/settings` 返回 `version` / `repo_url` / `app_update` / `deployment`（`desktop`=打包壳 / `web`=源码网页服务，按 `paths.is_frozen()` 判定）；`POST /api/app/update-check` 手动触发（后台线程 + `app_update_checking` 防重入）。结果缓存在 `state.app_update`（内存态，不入库），status 取值 `none/up_to_date/newer/unknown`。
- **部署形态区分更新引导**：`deployment=web` 时「发现新版本」不显示下载安装包链接，只提示 git pull 重启；`deployment=desktop` 时显示「下载并自动更新」+「手动下载」降级链接。
- **Windows 一键自动更新（2026-10-28，v1.2 起生效）**：`POST /api/app/update-download`（仅 frozen+win32 可用，返回最新 setup.exe 直链，走独立 requests 不走采集限流器）→ 前端调桌面壳桥 `pywebview.api.update_and_exit(url, name)` → `desktop.py` 下载到临时目录 → 停内嵌服务（`_stop_uvicorn`）→ `subprocess` 以 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` 启动安装器 → 进程退出。installer.iss 已加 `CloseApplications=yes` 支持静默覆盖。v1.2 起安装器已含该配置，一键更新生效。
- `GITHUB_REPO = "Geoff-WSX/starpick"` 常量在 `backend/app/main.py`（设置页「关于」与更新检查共用）；仓库换了要同步改。
- **检查更新绝不能走 `GithubClient`/`get_latest_release`**：那个走采集限流器（匿名 60 次/小时），全量扫荡期间会排队数分钟卡死手动检查——必须保持 `_check_app_update()` 的独立 requests 请求（超时 8s，任何失败归 `unknown`）。仓库公开后匿名即可查到 Release；当前 token（`github_pat_` fine-grained）反而读不到私有仓库 Release 的历史遗留问题，公开后无所谓。
- 版本比较用 `_parse_tag_version`（v 前缀剥离 + 数字元组比较；非语义化 tag → `unknown` 并原样显示 latest_tag）。改 `APP_VERSION` 时注意：本地版本低于线上 latest Release 时，旧版安装包会真弹「发现新版本」。
- 对应测试 `backend/tests/test_app_update.py`（13 项：fake requests 模块自带异常体系给 `_check_app_update` 的 except 捕获，勿换成真 requests 异常类）。

## 数据库迁移规则（重要）

- Schema 变更**只能**在 `backend/app/db.py` 的 `_SCHEMAS` 列表**末尾追加**新条目；版本号自动按列表顺序递增，已应用的条目绝不能改动（`schema_version` 表记录了已执行版本）。
- 迁移逐条执行 DDL（故意不用 `executescript`，避免隐式 COMMIT 破坏回滚）；新迁移必须是幂等安全的追加（`ALTER TABLE ADD COLUMN` / `CREATE TABLE IF NOT EXISTS`）。
- `Database` 内部用 `threading.Lock`（不可重入）：`_migrate` 持锁期间调用的 backfill 方法（如 `_backfill_favorite_groups`）**不得再次加锁**。
- 列表查询只取 `_LIST_COLS` 列，避免拖读 readme 等大字段；新增展示字段时同步更新 `_LIST_COLS`。

## README 多语言变体（全语言采集）

详情页的语言版本不是「抓原文 + 中文」那么简单，动这块前先读这段：

- **列的含义**：`readme`（原文）、`readme_zh`、`readme_en` 各占一列；**其它语言全部塞在 `readme_variants`**（JSON：语言键 → 正文）。空串 = 还没做过全语言采集，`'{}'` = 跑过了但确实只有中/英。中/英不重复写进 JSON。
- **语言清单来自 README 自己**：`github_api.extract_variant_links` 从 README 正文的切换链接解析真实路径（含子目录、GitHub blob 绝对链接），`variant_lang` 归一到 `zh`/`zh-Hant`/`en`/其它语言代码（`README.dev.md` 之类非语言后缀不算）。探测走**镜像 HEAD**（`_VARIANT_PROBE_WORKERS=4` 并发、`_VARIANT_MAX_LANGS=64` 上限），不消耗 API 配额；一轮之后再从抓到的变体正文补一轮新语种（中文版常比英文版多列几个语种）。
- **入库取并集**：`db._merge_variant_jsons` 让同语言以新内容为准、库内已有而本轮没采到的语言保留。镜像会偶发连接重置，**不要**把这里改成整列覆盖，否则一次抖动就丢内容。单一语言正文截断 `_VARIANT_MAX_CHARS=400_000`。
- **补齐与重探**：启动时 `Collector.backfill_variants()` 跑两类——`list_projects_missing_all_variants()`（`readme_variants=''`，迁移上线前的存量）与 `list_projects_retry_variants(cutoff)`（超过 `_VARIANT_RETRY_DAYS=30` 天没探过，全库重扫一遍兜镜像抖动和上游新增语种）。探到就盖 `ml_variants_at`、失败留空下次重试。
- **前端**：README 里的语言切换链接由 `ProjectDetail.vue` 渲染成 `data-lang`/`data-variant` 的内链（事件委托在 `onReadmeClick`），**库内有内容就直接切（零请求）**，没有才调 `GET /api/projects/{id}/readme-variant` 按需抓（返回 `truncated` 标记）。`variantLang()` 是后端 `variant_lang()` 的镜像表，**两张表要一起改**。
- **语言切换链接三种形态都要覆盖（2026-10-28 三次踩坑）**：① Markdown `[文字](path)`；② **徽章嵌套** `[![xx](badge)](path)`（旧正则 `[^\]]*` 遇嵌套 `](` 截断，须用 `\[((?:[^\[\]]|\[[^\]]*\])*)\]`）；③ **HTML `<a href>`**（transformers 等）。三种都必须在 `resolveReadme` 转成 `data-lang` 内链，否则点击跳相对路由 `/project/i18n/...` 变空白页。标签文本要清洗（徽章/HTML 标签剥成纯文字）。
- **语言码表要含区域双码**：`README.pt-BR.md`→`ptbr`、`ja-JP`→`jajp`、`en-US`→`enus` 及非标准码（`hd` 印地语）必须进 `OTHER_LANG_CODES`，否则识别不了 → 点击跳原页面。
- **详情页默认中文**：有 `readme_zh` 的项目进入详情默认选「中文」tab（`readmeLangs` watch 中 `!userPickedLang && readmeLang==='default' && 有zh` 才切）；用户手动切换后 `userPickedLang=true` 尊重选择，重进页面恢复默认中文。
- 现状量级（2026-12 全库）：1876 个有 README 的项目里 87 个声明了中/英之外的语言、375 个语言版本入库；另有 188 个项目有 `readme_zh`（与「中文友好」589 是两套口径，见「平台筛选」节）。

## 配置与密钥

- 所有配置集中在 `backend/config.yaml`，改后需重启；启动时强校验，报错会定位具体配置键。
- **定时采集配置键已删除（2026-10-24）**：`interval_hours`/`full_sweep_hour`/`update_interval_hours`/`catchup_threshold_rounds` 不再存在；升级用户的旧 config.yaml 里残留这些键会被静默忽略，不要因为"键还在旧文件里"就恢复定时逻辑。现存 schedule 键：`discovery_created_hours`/`timezone`/`misfire_grace_seconds`/`auto_update_hours`/`auto_update_batch`。
- `GITHUB_TOKEN` 只允许两个来源：`backend/.env`（已 gitignore）或前端设置页保存的 runtime token（`backend/.runtime_token`，热生效）。**绝不写入 config.yaml、绝不入库、绝不提交**。
- 无 Token 时为匿名限流（搜索 10 次/分钟、core 60 次/小时），手动全量一轮 15-30 分钟属正常，限流器自动排队，不要为此"修复"。

## 已知陷阱

- **改前端后忘记 build**：`start.sh` 只在 `dist/index.html` 缺失时才构建；已构建过则改源码后必须手动 `npm run build`（或用 dev 模式调试）。
- **端口 8000 已占用**：`start.sh` 检测到会直接打开浏览器而不重复启动；重启服务先 `pkill -f 'uvicorn app.main:app'`。
- GitHub raw 直连常被重置：README/图片/下载链接走镜像 failover（gh-proxy.com → ghproxy.net → 直连/API 兜底），镜像前缀列表在 config.yaml `github.mirror_prefixes`，不要硬编码。
- **`.app.tar.gz` 是 macOS 包，不是 Linux**：Tauri/Electron 的 macOS 应用发 `Clash.Verge_x.y.z_aarch64.app.tar.gz` 作自动更新包。`_ASSET_PLATFORMS` 里这条规则**必须排在 `.tar.gz` 之前**，否则会被判成 Linux——实测 8 个项目因此错标（EcoPaste/tiez-clipboard/autoclip 等纯 macOS 软件出现在「Linux」筛选下）。`tests/test_requirements.py::test_infer_platforms_app_targz_is_macos` 锁定此行为。
- **「按资产推断平台」和「按 README 兜底」不能混用于批量回填**：README 兜底会把 JS 库（shaka-player/blockly）因正文提到 "Linux" 判成 Linux，比现状更错。历史 `platforms` 与重算结果有 65 处分歧，其中只有 8 处是 `.app.tar.gz` 修复造成的；**只回填自己改动负责的那部分**，其余留原样。
- **通知裁剪必须按类型分配额，不能全局按 id 截断**：采集一轮写几百条 `collect` 通知，全局保留最近 500 条会把 `update`（有新版）通知整批挤掉——实测库里 500 条全是 collect、update 为 0，同时有 454 个项目标记了 `has_update=1`。`prune_notifications(keep=400, keep_update=200)` 按 type 各自保留；回归测试在 `test_notifications.py::test_prune_keeps_update_notifications`。
- 采集有防重入原子锁 + 启动时自动清理遗留 running 轮次；调试采集卡死先看 `logs/kazumi.log`（单行 JSON 结构化日志，5MB×5 轮转）和 `backend/uvicorn.log`。
- **笔记本休眠会让后台任务延迟**（2026-11 起三个定时任务：数据库备份 / 应用自更新 / 项目 release 自动检查；采集仍全手动）：macOS 休眠时 `time.monotonic()` 冻结，APScheduler 的等待线程据此计时，睡眠期间连维护性 DarkWake 也不检查任务。`_run_sleep_watchdog`（挂钟/单调钟差值判休眠）+ 剩余任务 `misfire_grace_time=None`（唤醒后 coalesce 补跑一次）兜底，改动前先读 `backend/tests/test_scheduler.py`。
- 历史上的定时采集轮次（discovery/full/full-startup 等 source）仍存在于 rounds 表与采集历史弹窗里，`RoundsModal` 的来源标签是给旧数据渲染的，不要删。
- `backend/history.db*`、`logs/`、`frontend/dist/`、`node_modules/` 均已 gitignore，不要提交或手改。
- **详情页直开/刷新必定是深色**：已修（2026-10-18 定位，2026-10-23 在 `main.ts` 挂载前读 `localStorage` 主题落地）。`index.html` 仍硬编码 `data-theme="dark"` 作为首帧兜底，属预期勿改。
- **8000 端口的服务身份要先确认再操作**：`lsof -ti tcp:8000` + `ps` 看是 `uvicorn app.main:app`（开发服务，库 `backend/history.db`）还是 `/Applications/StarPick.app/Contents/MacOS/StarPick`（桌面壳，库 `~/Library/Application Support/StarPick/history.db`）。**桌面壳检测到 8000 被占会直接连占端口的服务开窗口**——验证安装包时如果开发服务还在跑，看到的"应用"其实是开发服务的页面；测试库里插数据前先确认服务用的是哪个库文件。
- **空白库的桌面壳 ≠ 坏了**：安装包首次启动用全新空库（`~/Library/Application Support/StarPick/`），项目列表为空是正常的，第一轮采集后才有数据。
- **详情接口响应会随语言数变大**：`/api/projects/{id}` 会带上全部语言正文（supabase 41 种语言约 600 KB 未压缩；列表接口走 `_LIST_COLS` 不返回这些大字段）。改详情接口时别顺手把语言字段塞进列表接口。
- **浏览器自动化点长详情页会超时**：README 很长时 Playwright 的 `click()` 常超时（即使 `force: true`），改用 `locator.evaluate((el) => el.click())` 派发真实 DOM 点击触发 Vue 事件委托；页面里 `.markdown-body` 有多个（release 说明 + README），README 是最后一个。
- **会话顶部注入的约束可能来自另一个项目**：`~/AGENTS.md` 写的是「街头美食社交平台」（React + Ant Design + Express + Prisma + MySQL），会被当作 workspace 约束注入到本仓库的会话里。那套规则（如「后端只允许改 backend/src/」）与本仓库布局不符，**一律以本文件为准**。
- **push 失败先查代理**：`git push` 报 `SSL_ERROR_SYSCALL`/`Failed to connect to 127.0.0.1 port 7890` 时，先 `lsof -iTCP:7890 -sTCP:LISTEN` 确认代理进程、`curl -x http://127.0.0.1:7890 https://api.github.com` 探活；代理挂了就等恢复再推（提交在本地不丢），别反复重试或改代理配置。直连 `api.github.com` 始终可用，可作远端状态核验。
- **浏览器自动化点击失效**：页面内 `evaluate("el.click()")` 派发的 DOM click 偶发不触发 Vue 事件（弹窗按钮尤其），改用 Playwright 原生 `getByRole(...).click()`；弹窗里「设置」按钮只在首页 AppHeader 存在，详情页没有。
- **仓库顶层不该再出现 Windows 专有内容**：start.bat 已于 2026-10-28 删除；立项文档移入 docs/。品牌统一为 **STARPICK/starpick**，旧名「GitHub 好项目发现器」「拾星」已全仓清除，不要再引入。

## 双机分叉约定（见 FORK.md）

本机（Mac）与 Windows 旧电脑的项目**独立演进、互不同步**。不要把 Windows 分支（v13）的功能描述当作本机现状，也不要主动"对齐"两边；合并只能由用户显式发起。

## 桌面打包（packaging/，2026-10 落地）

桌面壳 = pywebview 窗口 + 程序化 uvicorn（`backend/app/desktop.py`），窗口只是本地服务的浏览器；动打包前先读这节的契约：

- **路径层是唯一入口**：所有数据/资源路径必须走 `backend/app/paths.py`（数据目录、日志、备份、config/token/.env、静态目录）。`is_frozen()` 区分双模式：开发模式的行为常量与旧版字节级一致；冻结模式数据在 macOS `~/Library/Application Support/StarPick`、Windows `%APPDATA%\StarPick`（可 `STARPICK_DATA_DIR` 覆盖）。不要再写 `Path(__file__)` 推路径（Windows 不兼容），也不要在 paths.py 之外 pack 资源探测。
- **随包资源布局与探测标记**：PyInstaller spec（`packaging/starpick.spec`，双平台共用）把前端产物放 `frontend_dist/`、默认配置放 `config.yaml`；`paths.resource_dir()` 靠这两个标记探资源根（macOS 实测在 `Contents/Frameworks`，勿硬编码）。Windows 的 zoneinfo 依赖 tzdata 数据文件（已在 requirements.txt），漏打包会在采集启动时崩。
- **自检机制（CI 冒烟与打包验收依赖）**：`--selftest` 无窗口起服务→探活→校验静态页→退出。`STARPICK_SELFTEST=1` 会关闭启动补跑采集（空库 + 真 token 的组合绝不能发真实网络请求）；`STARPICK_SELFTEST_REPORT=<path>` 把输出写文件（Windows `console=False` 的 exe 在 CI 里 stdout 是 NUL，不写文件什么都看不到）；`STARPICK_SELFTEST_WEBVIEW=1` 额外校验 GUI 栈可导入。改 desktop/main/config 三者之一要复跑 `test_desktop.py` + `test_paths.py`。
- **回环请求绝不走系统代理**：本机探测（/health、自检 GET）必须用 `desktop._urlopen_local()`（`ProxyHandler({})`）——macOS urllib 会读系统代理设置（Clash/表哥云），127.0.0.1 请求被转给代理后桌面壳会误报"启动失败"。WKWebView 自身直连回环，不受影响。
- **构建入口与产物**：macOS `./packaging/macos/build_macos.sh [版本号]` → `packaging/dist/StarPick.app` + `StarPick-<版本>-arm64.dmg`（本地构建，构建用 `packaging/.venv-build`，勿用 Anaconda base——PyInstaller 不支持）；Windows `packaging/windows/build_windows.ps1` + `installer.iss`（Inno Setup，Per-user 无 UAC）→ CI `.github/workflows/build-windows.yml`（windows-latest 自带 Inno Setup 6，产物 `StarPick-*-setup.exe` + `selftest-report.txt`；tag `v*` 触发自动传 Release；要拿 `selftest-report.txt`/setup.exe 复盘用 `gh run download <run-id>`）。本机 PyInstaller 无法交叉编译 Windows 包，Windows 产物只能 CI 出；**验证 CI 包别解 Inno**——`gh run view --log` 的 `Compressing:` 行就是完整文件清单，版本读 setup.exe 内 UTF-16 版本资源（本机 innoextract 装不上，别再折腾）。
- **版本号四处同步**：spec `VERSION`、`installer.iss` `MyAppVersion`、`app.main.APP_VERSION`、**README 下载表文件名**（+ git tag 共五处）；改一处要同步其余（v1.0/v1.1/v1.2 已走通全流程，v1.2 曾漏改 README 文件名被用户发现）。桌面壳窗口标题由 `desktop.py _window_title()` 生成（`STARPICK vX.Y.Z`）。
- **macOS dmg 要手动补传 Release**：CI 只产 Windows setup.exe；macOS 包打完要 `gh release upload vX.Y.Z packaging/dist/StarPick-<版本>-arm64.dmg`（v1.0 起一直如此，v1.2 也补传过）。用户"从 GitHub 下载安装"的前提是线上资产齐全。
- **卸载/升级保留数据**：Inno `[UninstallDelete]` 特意不删数据目录；v1.0.0→v1.1.0 实测可原地升级。

## 采集分类匹配契约（2026-10-25 修复后）

- **英文多词关键词必须短语化**：`build_category_queries` 对多词英文加引号——不加引号会被 GitHub 拆成裸词 OR（"game framework"→game OR framework），裸词 framework/engine 曾把 40% 的库错分类（tensorflow 进游戏开发、storybook 进加速工具）。
- **全量扫荡有本地复检**：搜索结果逐条过 `_category_patterns`（名称+简介+topics），不命中被搜分类的关键词即丢弃（`_run` 内 `_match_categories`）——GitHub 词干匹配的误伤（"streamed from disk" 的 MoE 引擎进影视）被这层拦下。
- **本地匹配规则**（`_english_word_pattern`）：≥5 字母英文词带词形变体（agent→agents）；≤4 字母严格词边界（rag 不得命中 storage/rags）；域代码（m3u8/yt-dlp/tvbox）子串匹配；中文关键词子串。**改动前先跑 test_collector 的复检用例**。
- **关键词表红线**：影视不放裸词 `streaming`（词干误伤 ML 项目），用 `video streaming` 短语；`开发` 收 framework/runtime/sdk 等通用开发词是有意为之（开发框架类归开发）。
- 存量库 2026-10-25 做过一次手术：327 个按关键词证据迁移 + 57 个高星人工认领（colibri→AI工具 等），无关键词证据但语义合理的保留原类——不要按「关键词不命中=删」清库。

## 每日精选去重（2026-11 修复后）

`picker.pick_daily` 的候选池**必须排除最近 N 天已精选过的项目**。原实现只按
`stars >= 20` 过滤，候选池固定 + 评分固定 → 每天算出同一批 Top 5（实测
2026-11-07/08/09 三天完全相同，库里 11-04 与 11-05 也完全相同）。

- 窗口逐级回退：30 → 14 → 7 → 0 天，取第一个「剩余候选 >= count*3」的窗口；
  池子太小时退回不排除，保证永远能出榜。
- `db.list_pickable(min_stars, exclude_picked_since)` / `db.pickable_count()` 两个方法
  各带排除参数；**留空 `exclude_picked_since` = 老行为**（「换一批」和旧测试依赖它）。
- 回归测试 `test_notifications.py::test_daily_picks_vary_across_days`：第一天必须
  `save_daily_pick` 落库，第二天才会被排除——不落库的两次调用本来就应该相同。

## 已删除的死配置键（2026-11）

改 `config.yaml` 前先看这两个**曾经存在但从未生效**的键，不要再加回去：

| 键 | 为什么删 |
|---|---|
| `github.update_batch_size` | 是「定时增量检查每轮 N 条」的参数，但定时更新检查早在 2026-10-24 废弃（全手动、`limit=None` 检查全库） |
| `filter.require_zh` | 从未被任何筛选/入库逻辑消费；「中文友好」始终只做排序加权（`zh_weight`） |

两者都只出现在 `config.py` 的读入与校验里。旧用户的 config.yaml 里若残留同名键，
`load_config` 会静默忽略（不报错也不生效）——不要因为「键还在」就以为功能存在。

## 项目 release 自动检查（2026-11 落地）

已入库项目的 release 更新检查**会自动跑**（采集仍全手动，别把两者混了）：

- `schedule.auto_update_hours`（默认 6，`0` = 关闭）控制频率，`auto_update_batch`（默认 30，范围 1-200）控制每轮条数。
- **每轮只查「最久未检查优先」的 N 条，不是全库**。全库检查 2008 次请求会撞匿名配额（60 次/小时）排队几十分钟；滚动轮询每天 4 轮 × 30 = 120 次，配额完全够，全库轮完约 9-17 天。
- **与手动检查互斥**：`check_updates` 内部 `_acquire_update` 原子锁，定时轮撞上手动全库检查时直接 `skipped`，不并发打同一批仓库。
- **启动补跑**：`_update_catchup_needed(rounds, hours)` 判断上次 `started_at` 距今是否已超间隔（无记录/脏数据都算需要补跑），需要则 60 秒后先跑一轮——没有它，频繁重启的用户永远等不到第一次（IntervalTrigger 首次触发在 hours 之后）。
- 异常不冒泡：`_project_update_job` 内部捕获并 log，不让调度器反复重试。

## 每日精选 UI 与收藏联动（2026-11 落地）

- **卡片三行结构**：`pick-top`（排名 + 新版徽标 + 星数）/ `pick-name`（项目名独占整行）/ `pick-meta`（分类彩标 + `@owner` + 收藏）。原单行 flex 会把名称压到十几字符（tensorflow → "tensor…"），且丢掉后端已返回的 `owner`。
- **收藏图标统一为书签 SVG（`.fav-btn`）**，不用星星：两处都紧挨 `★ 399.2k` 星数，并排两个星星用户分不清哪个可点。列表卡片用 `.fav-btn`（28px 圆形），精选条用 `.fav-btn.bare`（16px 无边框）。**改图标时两处一起改**。
- **`get_latest_daily_pick()` / `pick_shuffle()` 必须带 `is_favorite` 与 `has_update`**（子查询取，不改 schema），否则精选条的收藏星标和新版徽标没数据。
- 日期显示相对时间（`pick_today` / `pick_days_ago`），「换一批」后显示 `pick_shuffled` 而不是沿用旧日期。

## 发现渠道与安装渠道 enrichment（2026-12 落地）

**HN Show HN 进发现轮**（`collector._hn_github_repos`）：免密钥、可直连、不占
GitHub 配额。常量 `_HN_MIN_POINTS=20 / _HN_LOOKBACK_HOURS=168 / _HN_MAX_PAGES=2`
（HN 发帖节奏稀，72h 窗口捞不到几条，故独立于 discovery_created_hours）。
只收 github.com 直链（实测约 24% 的帖）；**points 门槛替代 star 门槛**——
`hn_vetted` 候选在 `_filter_stars` 里跳过（Show HN 新库几天龄够不到 min_stars，
社区点赞就是质量信号；有测试锁定 5 星项目能入库）。任一页拉取失败即停，
已拿到的照用——HN 是加分渠道，不能拖垮发现轮。

**项目级溯源 `found_via`（v23 列）**：记「最初从哪个发现渠道听说的」，取值
`search`（关键词/榜单采集，存量默认）/ `hn` / `hellogithub`。与 `source`（托管
平台，决定用哪个客户端抓数据）是两回事——HN/月刊只是线索，项目本体仍是
GitHub 仓库，`source` 不变，**来源筛选组里不会出现 HN/HelloGitHub**。**只在
INSERT 写入**（upsert 的 UPDATE 分支不含此列），star 翻倍再推荐等更新路径
不改写溯源（有测试锁定）。卡片上非 search 渠道显示虚线徽标（Show HN /
HelloGitHub，品牌名不翻译），tooltip 说明「发现渠道，非托管来源」。

**HelloGitHub 月刊进发现轮**（`collector._fetch_hellogithub_issue`，2026-12）：
中文人工策展榜单，与「中文友好」定位同受众。要点：

- 月刊 markdown 在 `521xueweihan/HelloGitHub` 的 `content/HelloGitHubNN.md`，
  走 **api.github.com contents + raw Accept 头**（可直连）；raw.githubusercontent
  常被重置，别用。每期 2 次 core 配额（目录 + 原文）。
- 条目链接包在**点击跟踪跳转**里：`[名](https://hellogithub.com/periodical/
  statistics/click?target=https://github.com/o/r)`——解析器直接抓 target 里的
  github URL；用户页/图片/主编自家仓库（owner=521xueweihan）排除。
- **分类用月刊的中文策展描述**（拼上 GitHub 描述）：实测前 15 条过中文关键词
  复检命中 11 条，比英文 description 信号强得多。
- 策展即质量信号：`hg_vetted` 同 `hn_vetted` 绕过 `_filter_stars`。
- `_HG_MAX_REPOS=15` 单轮上限：每期约 40 条，全跑要 40 次 get_repository 配额。

**安装渠道 enrichment**（`app/channels.py` + `projects.install_channels` v22 列）：
给存量项目挂 npm 包 / Flathub 应用，详情页「其它安装方式」点击复制安装命令。

- **匹配必须反查包元数据指回本仓库**：npm 看 `links.repository`、Flathub 看
  appstream 的 `urls.vcs_browser`，归一化后等于本项目 full_name 才认。只按名字
  匹配会被同名抢注误配（npm 的 vue 包指向 vuejs/core 而非 vuejs/vue）。
  Flathub 搜索响应**没有仓库字段**，必须二次请求 appstream（最多 3 个候选）；
  且搜索是 **POST**（GET 返 405）。
- **门控省请求**：npm 只探 JS/TS、Flathub 只探 platforms 含 Linux（`probe_channels`）。
- **列约定同 readme_variants**：`''`=未探（启动回填重试），`'{}'`=探过确无渠道。
  网络失败保持 `''` 且只记一行 warning（不打 traceback，否则逐项目超时淹日志）。
- 启动后台线程 `backfill-channels` 并发 4 回填；不占 GitHub 配额（独立 requests）。
- **不进 `_LIST_COLS`**：仅详情页消费，列表接口不拖这个字段。

## 「不感兴趣」隐藏与中文文档徽标（2026-12 落地）

- `projects.hidden`（v21 迁移）：用户级单项目排除标记，补的是「推荐系统没有用户反馈
  入口」——此前分类不准时用户唯一手段是「清除分类项目」整批删（不可逆）。
- **只影响展示面**：列表/搜索/精选/相似推荐/分类计数/来源计数/stats 总数默认排除
  hidden；`search_projects(show_hidden=True)` 是**仅隐藏视图**（筛选区「隐藏 /
  显示已隐藏」chip，URL 参数 `hidden=1`），不是「含隐藏的全集」。
- 不删数据、不动收藏、不影响后台更新检查（取消隐藏后数据仍是新的）。
- 前端契约：`ProjectCard` emit `hide` 事件 → `ProjectList.onCardHide` 调 API 后
  **就地 splice**（隐藏/恢复都意味着该卡不再属于当前视图）；别改成整表重拉（会闪）。
- **中文徽标两套口径分开显示**：`has_zh_readme`（真带中文 README，`_LIST_COLS` 里用
  表达式 `(readme_zh IS NOT NULL AND readme_zh != '')` 算出）显示实底绿「中文文档」；
  否则 `zh_friendly` 显示描边「中文友好」。两个徽标不要合并——这正是「中文友好 ≠
  有中文 README」（589 vs 188）误读的展示层修复。
- 测试 `tests/test_hide.py`（6 项）：列表/计数/精选/相似排除、仅隐藏视图、恢复、
  不存在项目 404、has_zh_readme 标记。

## 健壮性与 CI（2026-12 落地）

- **采集轮网络失败不再误报「零候选」**：`_search_category` 的 GitHub 分支原来把每个
  查询的 `GitHubError` 记 log 后继续，全失败就攒出空列表、整轮以「本轮未搜索到任何
  候选（网络/限流导致）」收尾——round #73 实测 1 秒零候选，真信号只在日志里。
  现在**某分类全部查询失败即上抛最后一个异常**（走 collect_once 兜底落库原文）；
  部分查询成功仍带部分结果继续。与 Gitee 鉴权上抛是同一类修复。
- **渠道回填熔断**（`channels._BREAKER_THRESHOLD=8`）：某渠道连续失败 8 次后本轮
  跳过（不发请求、不计失败）。背景：flathub 挂掉时 800 个 Linux 项目 × 10s 超时
  ÷ 并发 4 ≈ 启动卡 30 分钟（实测日志连续 ConnectTimeout）。`probe_channels`
  返回 `(channels, failed)` 二元组，failed 非空时该行保持未探下次重试。
- **搜索关键词分词 AND**：`search_projects` 把 keyword 按空白拆段（上限 5 段），
  每段独立 LIKE 再取交集。整串 LIKE 让「视频 下载」几乎恒空（实测 1 vs 分词 13）。
  注意分词**不做词形变体**（downloader 不匹配 downloading），与分类匹配的
  `_english_word_pattern` 语义不同，别混。
- **每日精选与采集轮解耦**：独立定时任务 `_daily_pick_job`（每天 8:00，纯本地
  零网络）；且**失败轮不刷精选**（collect_once 里加了 status==success 守卫——
  round #73 实测失败轮也换了榜）。调度器现四个任务：备份 / 应用自更新 /
  项目更新检查 / 每日精选。
- **CI 测试门**：`.github/workflows/tests.yml`（pytest 3.10+3.12 矩阵 +
  vue-tsc build）。此前只有 build-windows.yml 打包冒烟，回归全靠本地自觉。
  测试全离线（fake client / monkeypatch），CI 不需要密钥与配额。
- **测试里别 monkeypatch `main.state.db`**：monkeypatch 的 undo 晚于 fixture
  teardown（fixture 先 close db 并置 None，undo 再把闭掉的 db 塞回 state.db），
  会污染后续测试文件（实测炸过 test_collector 多语言用例：
  `sqlite3.ProgrammingError: Cannot operate on a closed database`）。
  fclient 的 lifespan 已注入 state，直接用。

## 延伸阅读

- `README.md` — 功能全貌、API 一览、故障排查表（2026-10-28 已重写为「适用人群优先」视角，同步现状；顶部有 `README_EN.md` 英文版切换链接，改功能/数字时**两份要同步**）
- `FORK.md` — 双机分叉基线与约定
- `docs/下拉框排查经验库.md` — 前端下拉框问题排查经验
- `docs/Windows-1.1.0-安装包实测清单.md` — Windows 包人工实测验收清单（含原地升级路径与错误场景判读；文件名版本号随发布更新，留意实际存在哪个版本）
- `docs/提交文案-开源清单.md` — awesome-mac / HelloGitHub / 1c7 三个清单的 issue 提交文案（可直接复制）。**故意不含 awesome-selfhosted**：其 CONTRIBUTING 明文禁止 AI 代写条目，且要求首次发布满 4 个月（v1.0 为 2026-10-24，2027-02 后再考虑）
- `docs/可行性分析报告.md` / `docs/生产级优化方案.md` — 立项分析与优化路线（2026-10-28 移入 docs/；历史文档，标题仍为旧名「starpick」，含定时采集/7 分类等过时内容，仅供参考勿当真实现依据）

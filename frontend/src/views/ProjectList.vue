<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ProjectCard from '../components/ProjectCard.vue'
import {
  addFavorite,
  fetchDailyPick,
  fetchShufflePick,
  fetchCategories,
  fetchProjects,
  removeFavorite,
  setProjectHidden,
  SOURCE_LABELS,
  type DailyPick,
  type DailyPickItem,
  type Project,
} from '../api'
import AppHeader from '../components/AppHeader.vue'
import { t, registerCustomCategoryEn } from '../composables/useI18n'

const route = useRoute()
const router = useRouter()

// ---- 状态：以 URL query 为唯一数据源（刷新/前进后退/分享链接均保留筛选） ----
const projects = ref<Project[]>([])
const total = ref(0)
const pageSize = 20

const q = route.query
const category = ref(typeof q.category === 'string' ? q.category : '')
const keyword = ref(typeof q.keyword === 'string' ? q.keyword : '')
const lang = ref(typeof q.lang === 'string' ? q.lang : '')
const onlyNew = ref(typeof q.new === 'string' ? q.new : '')
const onlyZh = ref(typeof q.zh === 'string' ? q.zh : '')
const platform = ref(typeof q.platform === 'string' ? q.platform : '')
const source = ref(typeof q.source === 'string' ? q.source : '')
// 「显示已隐藏」：恢复入口。默认列表排除 hidden 项目，打开后才返回它们
const showHidden = ref(typeof q.hidden === 'string' ? q.hidden : '')
const sort = ref(typeof q.sort === 'string' ? q.sort : 'stars')
const page = ref(parseInt(typeof q.page === 'string' ? q.page : '1', 10) || 1)
const loading = ref(false)
const loadingMore = ref(false)
const error = ref('')

// 分类列表：内置分类 + 自定义分类（自定义分类采集后自动出现在首页筛选）
// chip 上附带各分类项目数（'全部' 显示总数，加载后填充）
const CATEGORIES = ref<string[]>(['', '影视', '视频工具', '游戏', '游戏开发', '开发', 'AI工具', '效率工具', '加速工具', '设计', '创作', '音乐', '阅读'])
const categoryCounts = ref<Record<string, number>>({})
// 来源平台计数：仅在库内存在非 GitHub 项目时用于渲染「来源」筛选组
const sourceCounts = ref<Record<string, number>>({})
fetchCategories()
  .then((r) => {
    const list = r.categories ?? []
    CATEGORIES.value = ['', ...list]
    categoryCounts.value = r.counts ?? {}
    sourceCounts.value = r.sources ?? {}
    if (r.custom_en) registerCustomCategoryEn(r.custom_en)
  })
  .catch(() => { /* 后端暂不可用：保留内置兜底 */ })

/** 来源筛选组：库里只有 GitHub 项目时整组不渲染（升级后不该多出恒为单选的筛选） */
const showSourceFilter = computed(() =>
  Object.keys(sourceCounts.value).some((s) => s !== 'github'),
)
const LANGS = [
  { value: '', label: () => t('filter_all_lang') },
  { value: 'zh', label: () => t('filter_zh') },
  { value: 'en', label: () => t('filter_en') },
]
// 平台筛选：值与入库的 platforms JSON 数组取值一致（requirements 推断），与分类平级的独立维度
const PLATFORMS = ['Windows', 'macOS', 'Linux', 'Android', 'iOS', 'Web', 'Docker']
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

// 最近一次列表查询条件（详情页返回时恢复）
const LIST_QUERY_KEY = 'listQuery'

/** 把当前筛选状态写入 URL query（省略默认值，保持链接干净） */
function applyQuery() {
  const query: Record<string, string> = {}
  if (category.value) query.category = category.value
  if (keyword.value.trim()) query.keyword = keyword.value.trim()
  if (lang.value) query.lang = lang.value
  if (onlyNew.value) query.new = onlyNew.value
  if (onlyZh.value) query.zh = onlyZh.value
  if (platform.value) query.platform = platform.value
  if (source.value) query.source = source.value
  if (showHidden.value) query.hidden = showHidden.value
  if (sort.value !== 'stars') query.sort = sort.value
  if (page.value > 1) query.page = String(page.value)
  router.replace({ query })
}

/** 是否有任一筛选生效（空态文案与「清除筛选」按钮用） */
function hasActiveFilters() {
  return Boolean(category.value || keyword.value.trim() || lang.value || onlyNew.value || onlyZh.value || platform.value || source.value || showHidden.value)
}

/** 一键清除全部筛选回全部列表 */
function clearFilters() {
  router.replace({ query: {} })
}

// ---- 数据加载：append=true 追加下一页（触底），false 替换（筛选/搜索/翻页/URL 变化） ----
async function loadProjects(append = false) {
  if (append) loadingMore.value = true
  else loading.value = true
  error.value = ''
  try {
    const data = await fetchProjects({
      category: category.value || undefined,
      keyword: keyword.value.trim() || undefined,
      lang: lang.value || undefined,
      new: onlyNew.value || undefined,
      zh: onlyZh.value || undefined,
      platform: platform.value || undefined,
      source: source.value || undefined,
      show_hidden: showHidden.value || undefined,
      page: page.value,
      page_size: pageSize,
      sort: sort.value,
    })
    if (append) {
      const seen = new Set(projects.value.map((p) => p.id))
      const fresh = data.items.filter((p) => !seen.has(p.id))
      projects.value = [...projects.value, ...fresh]
    } else {
      projects.value = data.items
    }
    total.value = data.total
  } catch (e) {
    error.value = e instanceof Error ? e.message : t('detail_load_fail')
  } finally {
    if (append) loadingMore.value = false
    else loading.value = false
  }
}

// ---- URL query 变化（点击筛选 / 搜索 / 翻页 / 刷新 / 前进后退 / 直接改地址）→ 同步状态并加载 ----
function saveSnapshot(pageOverride?: number) {
  try {
    const snapshot: Record<string, string> = {}
    for (const key of ['category', 'keyword', 'lang', 'new', 'zh', 'platform', 'source', 'hidden', 'sort']) {
      const v = route.query[key]
      if (typeof v === 'string' && v) snapshot[key] = v
    }
    const p = pageOverride ?? (typeof route.query.page === 'string' ? route.query.page : '')
    if (p && Number(p) > 1) snapshot.page = String(p)
    sessionStorage.setItem(LIST_QUERY_KEY, JSON.stringify(snapshot))
  } catch { /* 隐私模式忽略 */ }
}

watch(
  () => route.query,
  () => {
    const q2 = route.query
        category.value = typeof q2.category === 'string' ? q2.category : ''
        keyword.value = typeof q2.keyword === 'string' ? q2.keyword : ''
        lang.value = typeof q2.lang === 'string' ? q2.lang : ''
        onlyNew.value = typeof q2.new === 'string' ? q2.new : ''
        onlyZh.value = typeof q2.zh === 'string' ? q2.zh : ''
        platform.value = typeof q2.platform === 'string' ? q2.platform : ''
        source.value = typeof q2.source === 'string' ? q2.source : ''
        showHidden.value = typeof q2.hidden === 'string' ? q2.hidden : ''
        sort.value = typeof q2.sort === 'string' ? q2.sort : 'stars'
    page.value = parseInt(typeof q2.page === 'string' ? q2.page : '1', 10) || 1
    // 同步会话记忆：任何 URL 变化都记录，详情页返回可恢复（含直接改地址/刷新场景）
    saveSnapshot()
    loadProjects(false)
  },
  { immediate: true },
)

// ---- 滚动触底自动加载下一页 ----
const sentinel = ref<HTMLElement | null>(null)
let io: IntersectionObserver | null = null

function loadMore() {
  if (loadingMore.value || loading.value) return
  if (page.value >= totalPages.value) return
  const next = page.value + 1
  // 关键：不用 router.replace（会触发 scrollBehavior 强制回顶 + 整表重渲染），
  // 直接 history.replaceState 改 URL 页码，再手动追加数据，滚动位置保持不动。
  const url = new URL(window.location.href)
  url.searchParams.set('page', String(next))
  window.history.replaceState({}, '', url)
  page.value = next
  saveSnapshot(next)
  loadProjects(true)
}

// ---- 采集落库后静默刷新：AppHeader 轮询发现项目总数变化时广播此事件 ----
// 无 loading 闪烁：仅当前在第一页且无筛选/搜索时重拉第一页（新项目按现排序插进列表），
// 处于翻页深处/带筛选时不打扰（重拉会跳页、且筛选集合可能没命中新项目）。
async function silentReload() {
  if (loading.value || loadingMore.value) return
  if (page.value !== 1 || category.value || keyword.value.trim() || onlyNew.value || onlyZh.value || platform.value || source.value || showHidden.value) return
  try {
    const data = await fetchProjects({
      lang: lang.value || undefined,
      zh: onlyZh.value || undefined,
      platform: platform.value || undefined,
      source: source.value || undefined,
      page: 1,
      page_size: pageSize,
      sort: sort.value,
    })
    // 签名含各项目 assets 数与探测标记：assets 后台探测回填不改总数、不动排序，
    // 但卡片要在「检测中 → 下载版本/无安装包」之间翻转；纯浏览量等无关变化仍不打扰 DOM
    const sig = (items: { id: number; assets: unknown[]; assets_probed?: boolean }[]) =>
      items.map((p) => `${p.id}:${p.assets.length}:${p.assets_probed ? 1 : 0}`).join(',')
    if (data.total === total.value && sig(data.items) === sig(projects.value)) return
    projects.value = data.items
    total.value = data.total
  } catch { /* 下次轮询再试 */ }
}

onMounted(() => {
  if (!('IntersectionObserver' in window)) return
  io = new IntersectionObserver(
    (entries) => {
      if (entries[0]?.isIntersecting) loadMore()
    },
    { rootMargin: '400px' },
  )
  // 哨兵出现（列表渲染 / 追加后重建）时绑定观察
  watch(
    sentinel,
    (el) => {
      if (el) {
        io?.disconnect()
        io?.observe(el)
      }
    },
    { flush: 'post' },
  )
  window.addEventListener('starpick:projects-changed', silentReload)
})
onUnmounted(() => {
  io?.disconnect()
  window.removeEventListener('starpick:projects-changed', silentReload)
})

// ---- 交互：只改状态并写 URL（加载由上面的 watch 统一触发，避免双重请求） ----
function selectCategory(c: string) {
  category.value = c
  page.value = 1
  applyQuery()
}

// 「中文」走中文友好口径（zh=1，比简介语言判定更全）；「英文」仍按简介语言。组内单选。
/** 语言组激活态：''（全部）只在整组无选择时亮——选中文时 lang 为空但 zh=1，不能两个同亮 */
function isLangActive(v: string) {
  if (v === '') return !lang.value && onlyZh.value !== '1'
  if (v === 'zh') return onlyZh.value === '1'
  return lang.value === v
}

function selectLang(l: string) {
  if (l === 'zh') {
    const on = onlyZh.value === '1'
    onlyZh.value = on ? '' : '1'
    lang.value = ''
  } else {
    lang.value = l
    onlyZh.value = ''   // 单选：切到其它语言时取消中文
  }
  page.value = 1
  applyQuery()
}

// 「新增」独立条件：与分类/语言互不干扰，点击开关
function selectNew() {
  onlyNew.value = onlyNew.value ? '' : 'new'
  page.value = 1
  applyQuery()
}

// 「显示已隐藏」开关：恢复被标记「不感兴趣」的项目的唯一入口
function selectShowHidden() {
  showHidden.value = showHidden.value ? '' : '1'
  page.value = 1
  applyQuery()
}

// 卡片「不感兴趣」/「取消隐藏」：隐藏或恢复后该卡片都不再属于当前视图
// （正常列表不含 hidden、隐藏列表不含已恢复），就地移除比重拉整表即时。
async function onCardHide(p: Project) {
  try {
    await setProjectHidden(p.id, !p.hidden)
  } catch { /* 失败保持原状 */ return }
  const idx = projects.value.findIndex((x) => x.id === p.id)
  if (idx >= 0) projects.value.splice(idx, 1)
  total.value = Math.max(0, total.value - 1)
}

function selectPlatform(p: string) {
  platform.value = platform.value === p ? '' : p   // 点同一个平台 = 取消
  page.value = 1
  applyQuery()
}

/** 来源平台筛选（同样支持点第二次取消）；'全部' 传空串 */
function selectSource(s: string) {
  source.value = source.value === s ? '' : s
  page.value = 1
  applyQuery()
}

// 来源 chip 只列库内实际存在的平台（GitHub 恒显示，其余有数据才出现）
const SOURCE_CHIPS = computed(() =>
  Object.keys(sourceCounts.value)
    .filter((s) => (sourceCounts.value[s] ?? 0) > 0)
    .sort((a, b) => {
      // GitHub 固定排首位，其余按项目数降序
      if (a === 'github') return -1
      if (b === 'github') return 1
      return (sourceCounts.value[b] ?? 0) - (sourceCounts.value[a] ?? 0)
    }),
)

// ---- 排序下拉：自绘组件（原生 select 弹出 UI 不可控） ----
const SORT_OPTIONS = [
  { value: 'stars', label: () => t('sort_stars') },
  { value: 'recent', label: () => t('sort_recent') },
  { value: 'new', label: () => t('sort_new') },
]
const sortOpen = ref(false)
const sortLabel = computed(() => SORT_OPTIONS.find((o) => o.value === sort.value)?.label() ?? t('sort_stars'))

function toggleSort() {
  sortOpen.value = !sortOpen.value
}

function pickSort(v: string) {
  sortOpen.value = false
  if (sort.value !== v) {
    sort.value = v
    page.value = 1
    applyQuery()
  }
}

// 点击其它区域关闭排序菜单
function onDocClick(e: MouseEvent) {
  if (sortOpen.value && !(e.target as HTMLElement).closest('.sort-select')) {
    sortOpen.value = false
  }
}
onMounted(() => document.addEventListener('click', onDocClick))
onUnmounted(() => document.removeEventListener('click', onDocClick))

// ---- 实时搜索：输入即搜（防抖 300ms），无需点击搜索按钮 ----
let debounceTimer: ReturnType<typeof setTimeout> | undefined
watch(keyword, () => {
  if (debounceTimer) clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    page.value = 1
    applyQuery()
  }, 300)
})

// 回车立即搜索（跳过防抖），同时清掉挂起的防抖定时器避免重复请求
function searchNow() {
  if (debounceTimer) clearTimeout(debounceTimer)
  page.value = 1
  applyQuery()
}

// 清空输入框：同步清 URL 并聚焦回输入框
const searchInput = ref<HTMLInputElement | null>(null)
function clearKeyword() {
  if (debounceTimer) clearTimeout(debounceTimer)
  keyword.value = ''
  page.value = 1
  applyQuery()
  searchInput.value?.focus()
}

function hasKeyword(): boolean {
  return keyword.value.trim().length > 0
}

// 与 GitHub 一致：使用 k 缩写（不使用万）
function formatK(n: number): string {
  if (n >= 1000) {
    const v = n / 1000
    return (Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1).replace(/\.0$/, '')) + 'k'
  }
  return String(n)
}

// ---- 每日精选 ----
const dailyPick = ref<DailyPick | null>(null)
const shuffleLoading = ref(false)
/** 「换一批」后的标记：日期不再代表这批项目的来源日 */
const pickShuffled = ref(false)

async function loadDailyPick() {
  try {
    dailyPick.value = await fetchDailyPick()
  } catch { /* 无精选则隐藏 */ }
}

// 「换一批」：随机抽取 5 个替换当前展示（不落库）
async function shufflePick() {
  if (shuffleLoading.value) return
  shuffleLoading.value = true
  try {
    dailyPick.value = await fetchShufflePick()
    pickShuffled.value = true
  } catch { /* 保持原内容 */ } finally {
    shuffleLoading.value = false
  }
}

/** 精选条日期展示：今日 / N 天前 / 随机一批。
 *
 * 原来直接印 `2026-11-05` —— 用户得自己心算「这是几天前？」
 * 而且是 UTC 日期，跨时区可能差一天。改用相对时间更好读。
 */
const pickDateLabel = computed(() => {
  if (pickShuffled.value) return t('pick_shuffled')
  const d = dailyPick.value?.pick_date
  if (!d) return ''
  const today = new Date()
  const target = new Date(d + 'T00:00:00')
  const days = Math.round((today.setHours(0, 0, 0, 0) - target.getTime()) / 86400000)
  if (days <= 0) return t('pick_today')
  return t('pick_days_ago').replace('{n}', String(days))
})

/** 分类色（与 ProjectCard 同一张表；精选条的分类标签也用彩色，一眼可分） */
const CATEGORY_COLORS: Record<string, string> = {
  影视: '#f472b6', 视频工具: '#e879f9', 游戏: '#a78bfa', 游戏开发: '#818cf8',
  开发: '#38bdf8', AI工具: '#34d399', 效率工具: '#fbbf24', 加速工具: '#fb923c',
  设计: '#fb7185', 创作: '#f43f5e', 音乐: '#2dd4bf', 阅读: '#22d3ee',
}
function catColor(c: string): string {
  return CATEGORY_COLORS[c] ?? 'var(--text-dim)'
}

// 精选条收藏：与列表卡片同一套接口，状态就地更新
const favBusyId = ref<number | null>(null)
async function togglePickFavorite(p: DailyPickItem, ev: Event) {
  ev.preventDefault()          // 卡片是 router-link，别跳详情页
  ev.stopPropagation()
  if (favBusyId.value !== null) return
  favBusyId.value = p.id
  try {
    if (p.is_favorite) {
      await removeFavorite(p.id)
      p.is_favorite = false
    } else {
      await addFavorite(p.id)
      p.is_favorite = true
    }
    // 广播收藏变更：同一项目可能同时出现在精选条和下方列表卡片里，
    // 不通知的话另一处仍显示旧状态（实测踩到）。
    window.dispatchEvent(new CustomEvent('starpick:favorite-changed', {
      detail: { id: p.id, favorite: p.is_favorite },
    }))
  } catch { /* 忽略：状态不变即反馈失败 */ } finally {
    favBusyId.value = null
  }
}

/** 收藏变更事件：同步精选条与列表卡片的收藏态（同项目的两个入口） */
function onFavoriteChanged(e: Event) {
  const { id, favorite } = (e as CustomEvent<{ id: number; favorite: boolean }>).detail
  const hit = dailyPick.value?.items.find((it) => it.id === id)
  if (hit) hit.is_favorite = favorite
}

onMounted(() => {
  loadDailyPick()
  // 收藏在别处变更（list 卡片 / 精选条 / 收藏弹窗）时同步精选条状态
  window.addEventListener('starpick:favorite-changed', onFavoriteChanged)
})
onUnmounted(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
  window.removeEventListener('starpick:favorite-changed', onFavoriteChanged)
})
</script>

<template>
  <div class="container">
    <AppHeader />

    <!-- 每日精选 -->
    <div v-if="dailyPick && dailyPick.items.length" class="picks-strip">
      <div class="picks-head">
        <div class="picks-title">
          <span>{{ t('daily_pick') }}</span>
          <span v-if="pickDateLabel" class="picks-date">{{ pickDateLabel }}</span>
        </div>
        <button class="picks-shuffle" :disabled="shuffleLoading" @click="shufflePick">
          <span class="picks-shuffle-icon" :class="{ spinning: shuffleLoading }">↻</span>
          {{ shuffleLoading ? t('loading') : t('shuffle') }}
        </button>
      </div>
      <div class="picks-list">
        <router-link
          v-for="p in dailyPick.items"
          :key="p.id"
          :to="`/project/${p.id}`"
          class="pick-card"
        >
          <div class="pick-top">
            <span class="pick-rank">#{{ p.rank }}</span>
            <span v-if="p.has_update" class="pick-new" :title="t('pick_new_ver')">↑</span>
            <span class="pick-stars">★ {{ formatK(p.stars) }}</span>
          </div>
          <div class="pick-name" :title="p.full_name">{{ p.name }}</div>
          <div class="pick-meta">
            <span class="pick-cat" :style="{ color: catColor(p.category), borderColor: catColor(p.category) }">
              {{ t('cat_' + p.category) }}
            </span>
            <span class="pick-owner" :title="p.full_name">@{{ p.owner }}</span>
            <!-- 收藏用书签图标（与列表卡片同一套 .fav-btn）：第一行已有 ★ 星数，
                 两个星星并排会像重复。`bare` 是去边框的紧凑变体。 -->
            <button
              class="fav-btn pick-fav bare"
              :class="{ on: p.is_favorite }"
              :disabled="favBusyId === p.id"
              :title="p.is_favorite ? t('card_fav_remove_tip') : t('card_fav_tip')"
              :aria-label="p.is_favorite ? t('card_fav_remove_tip') : t('card_fav_tip')"
              @click="togglePickFavorite(p, $event)"
            >
              <svg class="fav-btn-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z" />
              </svg>
            </button>
          </div>
        </router-link>
      </div>
    </div>

    <!-- 统计 -->
    <!-- 筛选：分类 / 语言 / 新增 分组显示，搜索独立一行 -->
    <div class="filters">
      <div class="filter-group">
        <span class="filter-label">{{ t('filter_category') }}</span>
        <button
          v-for="c in CATEGORIES"
          :key="c"
          class="chip"
          :class="{ active: category === c }"
          @click="selectCategory(c)"
        >
          {{ c ? t('cat_' + c) : t('filter_all') }}<span class="chip-count">{{ c ? (categoryCounts[c] ?? '') : total }}</span>
        </button>
      </div>
      <div class="filter-group">
        <span class="filter-label">{{ t('filter_lang') }}</span>
        <button
          v-for="l in LANGS"
          :key="l.value"
          class="chip lang-chip"
          :class="{ active: isLangActive(l.value) }"
          :title="l.value === 'zh' ? t('filter_zh_friendly_tip') : undefined"
          @click="selectLang(l.value)"
        >
          {{ l.label() }}
        </button>
      </div>
      <div class="filter-group">
        <span class="filter-label">{{ t('filter_new') }}</span>
        <button class="chip new-chip" :class="{ active: onlyNew === 'new' }" @click="selectNew">
          {{ t('filter_new_only') }}
        </button>
      </div>
      <!-- 恢复入口：被标记「不感兴趣」的项目只在这里可见/可恢复 -->
      <div class="filter-group">
        <span class="filter-label">{{ t('filter_hidden_group') }}</span>
        <button class="chip" :class="{ active: showHidden === '1' }" @click="selectShowHidden">
          {{ t('filter_show_hidden') }}
        </button>
      </div>
      <div class="filter-group">
        <span class="filter-label">{{ t('filter_platform') }}</span>
        <button
          v-for="p in PLATFORMS"
          :key="p"
          class="chip platform-chip"
          :class="{ active: platform === p }"
          @click="selectPlatform(p)"
        >
          {{ p }}
        </button>
      </div>
      <!-- 来源平台组：库里只有 GitHub 项目时整组不渲染（存量用户不该多出单选筛选） -->
      <div v-if="showSourceFilter" class="filter-group">
        <span class="filter-label">{{ t('filter_source') }}</span>
        <button
          class="chip source-chip"
          :class="{ active: source === '' }"
          @click="selectSource('')"
        >
          {{ t('filter_all') }}<span class="chip-count">{{ total }}</span>
        </button>
        <button
          v-for="s in SOURCE_CHIPS"
          :key="s"
          class="chip source-chip"
          :class="{ active: source === s }"
          @click="selectSource(s)"
        >
          {{ SOURCE_LABELS[s] ?? s }}<span class="chip-count">{{ sourceCounts[s] ?? '' }}</span>
        </button>
      </div>
    </div>
    <div class="search-row">
      <span class="filter-label">{{ t('filter_search') }}</span>
      <div class="search-box">
        <input ref="searchInput" v-model="keyword" class="search-input" :placeholder="t('search_placeholder')" @keyup.enter="searchNow" />
      </div>
      <button v-if="hasKeyword()" class="search-clear" :title="t('search_clear')" @click="clearKeyword">×</button>
    </div>

    <!-- 排序 -->
    <div class="sort-row">
      <span>{{ t('sort_label') }}</span>
      <div class="sort-select" :class="{ open: sortOpen }" @click="toggleSort">
        <span class="sort-value">{{ sortLabel }}</span>
        <span class="sort-caret" aria-hidden="true"></span>
        <div v-if="sortOpen" class="sort-menu">
          <button
            v-for="o in SORT_OPTIONS"
            :key="o.value"
            class="sort-option"
            :class="{ active: sort === o.value }"
            @click="pickSort(o.value)"
          >
            {{ o.label() }}
          </button>
        </div>
      </div>
      <span>{{ t('total_projects').replace('{n}', String(total)) }}</span>
    </div>

    <div v-if="error" class="error-banner">{{ error }}</div>

    <!-- 列表 -->
    <div v-if="loading" class="empty">{{ t('loading') }}</div>
    <div v-else-if="projects.length === 0" class="empty">
      <template v-if="hasActiveFilters()">
        {{ t('empty_no_match') }}
        <button class="link-btn" @click="clearFilters">{{ t('view_all') }}</button>
      </template>
      <template v-else-if="onlyNew === 'new'">{{ t('empty_no_new') }}</template>
      <template v-else-if="showHidden === '1'">{{ t('empty_no_hidden') }}</template>
      <template v-else>{{ t('empty_no_projects') }}</template>
    </div>
    <div v-else class="grid">
      <ProjectCard v-for="p in projects" :key="p.id" :project="p" @hide="onCardHide" />
    </div>

    <!-- 触底自动加载：滚动到列表底部自动追加下一页 -->
    <div v-if="total > projects.length" ref="sentinel" class="load-more">
      <span class="hint">{{ loadingMore ? t('loading') : t('loaded_part').replace('{a}', String(projects.length)).replace('{b}', String(total)) }}</span>
    </div>
    <div v-else-if="projects.length > 0" class="load-more">
      <span class="hint">{{ t('loaded_all').replace('{n}', String(total)) }}</span>
    </div>
  </div>
</template>

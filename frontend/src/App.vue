<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import {
  Activity, Archive, ArrowDownToLine, ArrowUpFromLine, Check, ChevronDown, CircleAlert, CircleCheck, Clock3, Download,
  Frame, FolderOpen, Globe, Grid2x2, HardDrive, Heart, Images, Layers, ListFilter, Maximize, Menu, Minus, PanelRightOpen, Pause,
  PawPrint, Play, Plus, RotateCcw, Scan, Search, SquareDashed, X,
} from 'lucide-vue-next'
import AssetGrid from './AssetGrid.vue'
import AssetInspector from './AssetInspector.vue'
import CardDialog from './CardDialog.vue'
import DialogShell from './DialogShell.vue'
import ReviewDialog from './ReviewDialog.vue'
import TaskDialog from './TaskDialog.vue'
import UploadDialog from './UploadDialog.vue'
import { appUrl, backgrounds, bytes, number, request, sourceLabel } from './api'

const views = [
  ['all', '全部素材', Images, 'total'], ['pending', '待审核', Clock3, 'pending'], ['selected', '已选中', CircleCheck, 'selected'],
  ['favorites', '已收藏', Heart, 'favorites'], ['rejected', '已淘汰', Archive, 'rejected'],
  ['duplicates', '疑似重复', Layers, 'duplicates'], ['anomalies', '透明异常', Scan, 'anomalies'], ['hd', '高清素材', Frame, 'hd'],
]
const sidebarFilters = [['sources', 'source', '素材来源', Globe], ['breeds', 'breed', '猫咪品种', PawPrint]]
const stats = [['素材总数', 'total'], ['已下载', 'downloaded'], ['待审核', 'pending'], ['已选中', 'selected'], ['已淘汰', 'rejected'], ['重复图片', 'duplicates'], ['磁盘占用', 'disk_bytes']]
const view = ref('all')
const filters = reactive({ source: '', breed: '', grade: '', stars: '', artStyle: '', group: '', sort: 'newest' })
const search = ref('')
const queryText = ref('')
const data = shallowRef([])
const total = ref(0)
const overview = shallowRef({ filters: {} })
const selected = shallowRef(new Set())
const active = shallowRef(null)
const openInspector = ref(true)
const mobileInspector = ref(false)
const sidebarOpen = ref(false)
const boxMode = ref(false)
const grid = ref(null)
const loaded = ref(false)
const loading = ref(true)
const moreLoading = ref(false)
const busy = ref(false)
const taskBusy = ref(false)
const importing = ref(false)
const patchBusy = ref(false)
const popup = ref('')
const review = ref(null)
const composed = shallowRef(null)
const toast = ref(null)
const toastElement = ref(null)
const error = ref('')
const tasks = shallowRef([])
const taskId = ref(null)
const taskProgress = ref(false)
const sources = shallowRef([])
const config = shallowRef({ keywords: [], limit: 300 })
const licenses = ref([])
const undo = shallowRef(null)
const importReport = ref(null)
const chunk = 160
let requestVersion = 0
let toastTimer, eventStream, refreshTimer, searchTimer
let rangeAnchor = null

function preference(key, fallback) {
  try { return JSON.parse(localStorage.getItem(`cat-png:${key}`)) ?? fallback } catch { return fallback }
}
const background = ref(preference('background', 'checker'))
const custom = ref(preference('custom', '#768573'))
const size = ref(preference('size', 194))
const navExpanded = reactive({ sources: true, breeds: false })
for (const [key, value] of [['background', background], ['custom', custom], ['size', size]]) {
  watch(value, (next) => { try { localStorage.setItem(`cat-png:${key}`, JSON.stringify(next)) } catch { /* storage unavailable */ } })
}

const query = computed(() => Object.fromEntries(Object.entries({ view: view.value, ...filters, q: queryText.value }).filter(([, value]) => value)))
const viewLabel = computed(() => filters.group ? '疑似重复分组' : views.find(([id]) => id === view.value)?.[1])
const applied = computed(() => sidebarFilters.filter(([, key]) => filters[key]).map(([, key, label]) => [key, label, key === 'source' ? sourceLabel(filters[key]) : filters[key]]))
const activeTask = computed(() => tasks.value.find((task) => ['queued', 'running', 'pausing', 'paused'].includes(task.status)))
const reviewAsset = computed(() => review.value?.queue[review.value.index])
const sourceCount = computed(() => overview.value.filters?.sources?.length ?? 0)
const emptyView = computed(() => view.value === 'all' && !queryText.value && !applied.value.length && !filters.grade && !filters.stars && !filters.artStyle && !overview.value.total ? 'library-empty' : view.value)

function flash(message, type = 'ok') {
  clearTimeout(toastTimer)
  toast.value = { message, type }
  toastTimer = setTimeout(() => { toast.value = null }, type === 'error' ? 9000 : 3200)
}
watch(toastElement, (element) => element?.showPopover?.(), { flush: 'post' })
function failure(problem) { flash(problem.message, 'error') }
function assetPage(offset, limit, params = query.value) {
  return request(`/api/assets?${new URLSearchParams({ ...params, offset, limit })}`)
}
async function loadOverview() { overview.value = await request('/api/overview') }
async function reloadAssets(reset = false) {
  const version = ++requestVersion
  const target = reset ? chunk : Math.max(chunk, data.value.length)
  const params = query.value
  if (reset) {
    active.value = null
    data.value = []
    total.value = 0
    grid.value?.resetScroll()
  }
  error.value = ''
  loading.value = true
  try {
    const first = await assetPage(0, Math.min(1000, target), params)
    const items = [...first.items]
    while (version === requestVersion && items.length < Math.min(first.total, target)) {
      const page = await assetPage(items.length, Math.min(1000, target - items.length), params)
      if (!page.items.length) break
      items.push(...page.items)
    }
    if (version !== requestVersion) return
    data.value = items
    total.value = first.total
    active.value = (active.value && items.find((asset) => asset.id === active.value.id)) || items[0] || null
    loaded.value = true
  } catch (problem) {
    if (version === requestVersion) error.value = problem.message
  } finally {
    if (version === requestVersion) loading.value = false
  }
}
async function more() {
  if (loading.value || moreLoading.value || data.value.length >= total.value) return
  const version = requestVersion
  moreLoading.value = true
  try {
    const { items, total: count } = await assetPage(data.value.length, chunk)
    if (version === requestVersion) {
      const known = new Set(data.value.map(({ id }) => id))
      data.value = [...data.value, ...items.filter(({ id }) => !known.has(id))]
      total.value = count
      if (!items.length) total.value = data.value.length
    }
  } catch (problem) { failure(problem) } finally { moreLoading.value = false }
}

function refresh() {
  return Promise.all([loadOverview().catch(failure), reloadAssets()])
}

watch(search, (text) => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => { queryText.value = text.trim() }, 210)
})
watch(query, () => {
  selected.value = new Set()
  rangeAnchor = null
  reloadAssets(true)
})

function selectView(id) {
  view.value = id
  filters.group = ''
  sidebarOpen.value = false
}
function selectFilter(key, value) {
  filters[key] = filters[key] === value ? '' : value
  sidebarOpen.value = false
}
function groupView(group) {
  selectView('duplicates')
  filters.source = filters.breed = filters.grade = filters.stars = filters.artStyle = ''
  search.value = queryText.value = ''
  filters.group = group
  filters.sort = 'quality'
  mobileInspector.value = false
}
function toggle(id) {
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
  rangeAnchor = id
}
function box(ids, additive) {
  selected.value = new Set(additive ? [...selected.value, ...ids] : ids)
}
function openAsset(asset, event) {
  if (event.shiftKey) {
    const left = data.value.findIndex(({ id }) => id === (rangeAnchor || active.value?.id))
    const right = data.value.findIndex(({ id }) => id === asset.id)
    if (left >= 0 && right >= 0) box(data.value.slice(Math.min(left, right), Math.max(left, right) + 1).map(({ id }) => id), true)
    else toggle(asset.id)
    return
  }
  if (event.ctrlKey || event.metaKey) return toggle(asset.id)
  active.value = asset
  rangeAnchor = asset.id
  openInspector.value = mobileInspector.value = true
}
function setSize(value) { size.value = Math.max(120, Math.min(340, Number(value))) }
function cycleBackground() {
  const index = backgrounds.findIndex(({ id }) => id === background.value)
  background.value = backgrounds[(index + 1) % backgrounds.length].id
}
function replaceAsset(asset) {
  data.value = data.value.map((item) => item.id === asset.id ? asset : item)
  if (active.value?.id === asset.id) active.value = asset
  if (review.value) {
    const index = review.value.queue.findIndex((item) => item.id === asset.id)
    if (index >= 0) review.value.queue[index] = asset
  }
}
async function patch(asset, changes, acknowledge = false, record = true) {
  if (!asset || patchBusy.value) return null
  patchBusy.value = true
  try {
    const autoRate = record && changes.status === 'selected' && changes.rating === undefined && !asset.rating
    const body = autoRate ? { ...changes, auto_rate: true } : changes
    const previous = Object.fromEntries(Object.keys(changes).filter((key) => key !== 'auto_rate').map((key) => [key, asset[key]]))
    const saved = await request(`/api/assets/${encodeURIComponent(asset.id)}`, { method: 'PATCH', body })
    if (autoRate && saved.rating !== asset.rating && !('rating' in previous)) previous.rating = asset.rating
    if (record) undo.value = { id: asset.id, previous }
    replaceAsset(saved)
    if (acknowledge) flash('卡面信息已保存')
    else if (autoRate && saved.rating > 0) flash(`已选中 · 随机分配 ${saved.rating} 星`)
    if (Object.keys(changes).some((key) => ['status', 'favorite', 'breed', 'name', 'rating'].includes(key))) await refresh()
    return saved
  } catch (problem) { failure(problem); return null } finally { patchBusy.value = false }
}
async function undoPatch() {
  if (!undo.value || patchBusy.value) return
  const { id, previous } = undo.value
  const before = review.value?.queue.find((item) => item.id === id) || data.value.find((item) => item.id === id) || { id }
  const saved = await patch(before, previous, false, false)
  if (!saved) return
  undo.value = null
  const index = review.value?.queue.findIndex((item) => item.id === id)
  if (index >= 0) review.value.index = index
  flash('已撤销上一次操作')
}
function favorite(asset) { patch(asset, { favorite: !asset.favorite }) }
async function batch(changes) {
  if (busy.value || !selected.value.size) return
  busy.value = true
  try {
    const { updated } = await request('/api/assets/batch', { method: 'POST', body: { ids: [...selected.value], patch: changes } })
    popup.value = ''
    selected.value = new Set()
    await refresh()
    flash(changes.status === 'selected' && changes.auto_rate
      ? `已选中 ${number(updated)} 张素材（未评星已随机 1–4 星）`
      : `已更新 ${number(updated)} 张素材`)
  } catch (problem) { failure(problem) } finally { busy.value = false }
}

function openReview(asset = active.value, single = false, initialAlpha = false) {
  if (!asset) return
  const queue = single ? [asset] : [...data.value]
  const index = queue.findIndex((item) => item.id === asset.id)
  if (index < 0) return
  undo.value = null
  review.value = { queue, index, total: single ? 1 : Math.max(total.value, queue.length), params: { ...query.value }, single, initialAlpha, fetching: false }
}
async function stepReview(step) {
  const current = review.value
  if (!current || current.fetching || current.single || current.index + step < 0) return false
  if (current.index + step >= current.queue.length && current.queue.length < current.total) {
    current.fetching = true
    try {
      const seen = new Set(current.queue.map(({ id }) => id))
      for (let offset = 0; review.value === current; offset += chunk) {
        const page = await assetPage(offset, chunk, current.params)
        const unseen = page.items.filter(({ id }) => !seen.has(id))
        if (unseen.length) {
          current.queue.push(...unseen)
          if (offset + page.items.length >= page.total) current.total = current.queue.length
          else current.total = Math.max(current.total, current.queue.length + page.total - offset - page.items.length)
          break
        }
        if (!page.items.length || offset + page.items.length >= page.total) {
          current.total = current.queue.length
          break
        }
      }
    } catch (problem) { failure(problem); return false } finally { current.fetching = false }
  }
  if (review.value !== current || current.index + step >= current.queue.length) return false
  current.index += step
  return true
}
async function reviewPatch(changes, move = false) {
  const current = review.value
  if (current?.fetching) return
  const saved = await patch(reviewAsset.value, changes)
  if (saved && move && review.value === current && !await stepReview(1) && current.index + 1 >= current.total) flash('已审核到当前队列的最后一张')
}
async function closeReview() {
  const id = reviewAsset.value?.id
  review.value = null
  const asset = data.value.find((item) => item.id === id)
  if (asset) { active.value = asset; await nextTick(); grid.value?.showAsset(id) }
}
function closeInspector() { openInspector.value = mobileInspector.value = false }
function setInspector() {
  const compact = window.matchMedia('(max-width: 1050px)').matches
  const next = compact ? !mobileInspector.value : !openInspector.value
  openInspector.value = mobileInspector.value = next
}

function updateTask(task) {
  tasks.value = [task, ...tasks.value.filter((item) => item.id !== task.id)].sort((left, right) => String(right.created_at).localeCompare(String(left.created_at)))
}
function syncTask(task) {
  const previous = tasks.value.find(({ id }) => id === task.id)
  updateTask(task)
  if (!previous || task.accepted !== previous.accepted || task.merged !== previous.merged || task.downloaded !== previous.downloaded || task.status !== previous.status) {
    if (!refreshTimer) refreshTimer = setTimeout(() => { refreshTimer = null; refresh() }, 950)
  }
}
watch(() => activeTask.value?.id, (id) => {
  eventStream?.close()
  if (id == null) return
  eventStream = new EventSource(appUrl(`/api/tasks/${encodeURIComponent(id)}/events`))
  eventStream.addEventListener('snapshot', (event) => syncTask(JSON.parse(event.data)))
})
function openTasks(showProgress = false) {
  if (showProgress) taskId.value = activeTask.value?.id ?? tasks.value[0]?.id
  taskProgress.value = showProgress
  popup.value = 'tasks'
}
async function taskAction(id, action) {
  if (taskBusy.value) return
  taskBusy.value = true
  try {
    updateTask(await request(`/api/tasks/${encodeURIComponent(id)}/${action}`, { method: 'POST' }))
  } catch (problem) { failure(problem) } finally { taskBusy.value = false }
}
async function startTask(body) {
  if (taskBusy.value) return
  taskBusy.value = true
  try {
    const task = await request('/api/tasks', { method: 'POST', body })
    updateTask(task)
    taskId.value = task.id
    taskProgress.value = true
    flash('采集任务已创建')
  } catch (problem) { failure(problem) } finally { taskBusy.value = false }
}
async function switchSource(id, enabled) {
  taskBusy.value = true
  try {
    await request(`/api/sources/${encodeURIComponent(id)}`, { method: 'PATCH', body: { enabled } })
    sources.value = await request('/api/sources')
  } catch (problem) { failure(problem); sources.value = [...sources.value] } finally { taskBusy.value = false }
}
async function importFiles(files, metadata) {
  if (!files.length || importing.value) return
  importing.value = true
  const report = { imported: 0, merged: 0, errors: [] }
  try {
    for (let offset = 0; offset < files.length; offset += 10) {
      const form = new FormData()
      for (const file of files.slice(offset, offset + 10)) form.append('files', file)
      form.append('metadata', JSON.stringify(metadata))
      const result = await request('/api/import', { method: 'POST', body: form })
      report.imported += result.imported
      report.merged += result.merged
      report.errors.push(...result.errors)
    }
    if (report.errors.length) {
      importReport.value = report
      popup.value = 'import'
    } else {
      popup.value = ''
      flash(`已上传 ${number(report.imported)} 张，合并 ${number(report.merged)} 张`)
    }
  } catch (problem) { failure(problem) } finally {
    await refresh()
    importing.value = false
  }
}
async function exportZip() {
  busy.value = true
  try {
    const response = await request('/api/export', { method: 'POST', body: { licenses: licenses.value } })
    const href = URL.createObjectURL(await response.blob())
    const download = document.createElement('a')
    download.href = href
    download.download = response.headers.get('content-disposition')?.match(/filename="?([^";]+)/i)?.[1] || 'selected-cats.zip'
    download.click()
    setTimeout(() => URL.revokeObjectURL(href), 60000)
    popup.value = ''
    flash('素材包已导出')
  } catch (problem) { failure(problem) } finally { busy.value = false }
}

onMounted(async () => {
  const loaders = [loadOverview(), reloadAssets(true), request('/api/config').then((value) => { config.value = value }),
    request('/api/sources').then((value) => { sources.value = value }), request('/api/tasks').then((value) => { tasks.value = value })]
  for (const result of await Promise.allSettled(loaders)) if (result.status === 'rejected') failure(result.reason)
})
onBeforeUnmount(() => {
  eventStream?.close()
  for (const timer of [toastTimer, refreshTimer, searchTimer]) clearTimeout(timer)
})
</script>

<template>
  <div class="workspace">
    <header class="topbar">
      <button class="icon-btn menu-trigger" aria-label="显示素材分类" @click="sidebarOpen = !sidebarOpen"><Menu :size="21" /></button>
      <div class="brand"><span class="brand-icon"><PawPrint :size="22" aria-hidden="true" /></span><div><strong>猫咪透明素材采集工坊</strong><span>Cat PNG Collector</span></div></div>
      <div class="top-actions">
        <button v-if="activeTask" class="btn task-indicator" :aria-label="`${activeTask.status === 'paused' ? '采集已暂停' : '采集进度'} ${activeTask.downloaded}/${activeTask.limit}`" @click="openTasks(true)"><Activity :size="16" /><span>{{ activeTask.status === 'paused' ? '采集已暂停' : '采集进度' }}</span><span>{{ number(activeTask.downloaded) }}/{{ number(activeTask.limit) }}</span></button>
        <button v-if="activeTask?.status === 'running' || activeTask?.status === 'queued'" class="btn" :disabled="taskBusy" title="暂停采集" @click="taskAction(activeTask.id, 'pause')"><Pause :size="16" /><span>暂停采集</span></button>
        <button v-else-if="activeTask?.status === 'paused'" class="btn" :disabled="taskBusy" title="继续采集" @click="taskAction(activeTask.id, 'resume')"><Play :size="16" /><span>继续采集</span></button>
        <button class="btn" :disabled="importing" title="上传素材" @click="popup = 'upload'"><ArrowUpFromLine :size="16" /><span>{{ importing ? '正在上传…' : '上传素材' }}</span></button>
        <button class="btn" :disabled="!overview.selected" title="导出已选" @click="licenses = []; popup = 'export'"><ArrowDownToLine :size="16" /><span>导出已选</span></button>
        <button class="btn primary" :disabled="!loaded && !sources.length" title="开始采集" @click="openTasks(false)"><Play :size="16" /><span>开始采集</span></button>
      </div>
    </header>

    <section class="stats-strip" aria-label="素材统计">
      <div v-for="([label, key], index) in stats" :key="key" class="stat"><component :is="[Images, Download, Clock3, CircleCheck, Archive, Layers, HardDrive][index]" :size="16" aria-hidden="true" /><div><span>{{ label }}</span><strong :class="key">{{ key === 'disk_bytes' ? bytes(overview[key]) : number(overview[key]) }}</strong></div></div>
    </section>

    <div class="studio" :class="{'no-inspector': !openInspector}">
      <button v-if="sidebarOpen" class="sidebar-scrim" aria-label="关闭素材分类" @click="sidebarOpen = false" />
      <aside class="sidebar" :class="{'drawer-open': sidebarOpen}" aria-label="素材分类">
        <div class="sidebar-scroll">
          <div class="sidebar-title"><FolderOpen :size="15" /> 素材库</div>
          <nav class="library-nav" aria-label="按审核状态筛选">
            <button v-for="[id, label, icon, key] in views" :key="id" :class="{active: view === id}" :aria-current="view === id ? 'page' : undefined" @click="selectView(id)">
              <component :is="icon" :size="17" aria-hidden="true" /><span>{{ label }}</span><strong>{{ number(overview[key]) }}</strong>
            </button>
          </nav>
          <div class="sidebar-filters">
            <div v-for="[group, key, label, icon] in sidebarFilters" :key="group" class="facet">
              <button class="facet-toggle" :aria-expanded="navExpanded[group]" @click="navExpanded[group] = !navExpanded[group]"><component :is="icon" :size="16" /><span>{{ label }}</span><ChevronDown :size="14" :class="{folded: !navExpanded[group]}" /></button>
              <div v-if="navExpanded[group]" class="facet-list">
                <button v-for="{ value, count } in overview.filters?.[group] || []" :key="value" :class="{active: filters[key] === value}" :aria-pressed="filters[key] === value" @click="selectFilter(key, value)"><span>{{ key === 'source' ? sourceLabel(value) : value }}</span><strong>{{ number(count) }}</strong></button>
                <span v-if="!overview.filters?.[group]?.length" class="facet-empty">暂无分类</span>
              </div>
            </div>
          </div>
        </div>
        <button class="sidebar-bottom" @click="openTasks(true)"><Activity :size="17" /><span>采集任务</span><span v-if="activeTask" class="dot-active" /></button>
      </aside>

      <main class="gallery">
        <header class="gallery-heading">
          <div class="gallery-title"><h1>{{ viewLabel }}</h1><p>{{ number(total) }} 张素材 <span v-if="view === 'all' && sourceCount"> · 来自 {{ number(sourceCount) }} 个来源</span></p></div>
          <div class="gallery-actions">
            <label class="search-box"><Search :size="16" aria-hidden="true" /><input v-model="search" aria-label="搜索素材" placeholder="搜索猫咪素材…" /><button v-if="search" class="icon-btn quiet" aria-label="清空搜索" @click="search = ''"><X :size="14" /></button></label>
            <button class="btn" :disabled="!data.length" @click="openReview()"><Maximize :size="15" /><span>全屏审核</span></button>
            <button class="icon-btn inspector-trigger" aria-label="切换素材详情" title="切换素材详情" @click="setInspector"><PanelRightOpen :size="18" /></button>
          </div>
        </header>
        <div class="gallery-tools">
          <div class="backgrounds" aria-label="预览背景"><span>预览背景</span>
            <button v-for="option in backgrounds.slice(0, 5)" :key="option.id" class="swatch preview-surface" :class="[`bg-${option.id}`, {chosen: background === option.id}]" :aria-label="option.label" :title="option.label" :aria-pressed="background === option.id" @click="background = option.id" />
            <input v-model="custom" type="color" class="custom-swatch" :class="{chosen: background === 'custom'}" aria-label="自定义背景颜色" title="自定义背景颜色" @input="background = 'custom'" @click="background = 'custom'" />
          </div>
          <div class="gallery-filter-controls">
            <label class="inline-select"><select v-model="filters.stars" aria-label="抽卡星级"><option value="">所有星级</option><option value="5">5 星 (UR)</option><option value="4">4 星 (SSR)</option><option value="3">3 星 (SR)</option><option value="2">2 星 (R)</option><option value="1">1 星 (R)</option><option value="0">未评星</option></select><ChevronDown :size="13" /></label>
            <label class="inline-select"><select v-model="filters.artStyle" aria-label="画面类型"><option value="">全部画面</option><option value="cutout">透明抠图</option><option value="full_art">满版写真</option></select><ChevronDown :size="13" /></label>
            <label class="inline-select icon-select"><ListFilter :size="15" /><select v-model="filters.grade" aria-label="尺寸等级"><option value="">所有尺寸</option><option v-for="grade in ['S','A','B','C']" :key="grade" :value="grade">尺寸 {{ grade }}</option></select><ChevronDown :size="13" /></label>
            <label class="inline-select"><select v-model="filters.sort" aria-label="排序方式"><option value="newest">最新入库</option><option value="oldest">最早入库</option><option value="quality">尺寸优先</option><option value="rating">星级优先</option></select><ChevronDown :size="13" /></label>
          </div>
        </div>
        <div v-if="applied.length || filters.group" class="active-filters"><button v-for="[key, label, value] in applied" :key="key" class="tag-option chosen" @click="filters[key] = ''">{{ label }} · {{ value }} <X :size="13" /></button><button v-if="filters.group" class="tag-option chosen" @click="filters.group = ''">当前重复分组 <X :size="13" /></button></div>
        <div v-if="selected.size" class="batch-bar">
          <strong>已框选 {{ number(selected.size) }} 张</strong>
          <button class="btn" :disabled="busy" @click="batch({ favorite: true })"><Heart :size="14" /> 批量收藏</button>
          <button class="btn" :disabled="busy" @click="batch({ status: 'selected', auto_rate: true })"><Check :size="14" /> 批量选中</button>
          <button class="btn" :disabled="busy" @click="batch({ status: 'rejected' })"><Archive :size="14" /> 批量淘汰</button>
          <button class="icon-btn" aria-label="清除批量选择" @click="selected = new Set()"><X :size="16" /></button>
        </div>
        <div v-if="error" class="load-error"><CircleAlert :size="25" /><h2>无法读取素材</h2><p>{{ error }}</p><button class="btn" @click="refresh()"><RotateCcw :size="15" /> 重试</button></div>
        <AssetGrid v-else ref="grid" :items="data" :total="total" :size="size" :background="background" :custom="custom"
          :active-id="active?.id" :selected="selected" :box-mode="boxMode" :loading="loading" :view="emptyView"
          @open="openAsset" @toggle="toggle" @favorite="favorite" @size="setSize" @box="box" @more="more" @review="openReview" @collect="openTasks(false)" @import="popup = 'upload'" />
        <footer class="gallery-footer"><span class="gallery-count"><Grid2x2 :size="15" /> {{ number(total) }} 张素材 <span v-if="moreLoading"> · 正在加载…</span></span><div class="view-controls">
          <button class="icon-btn quiet box-toggle" :class="{chosen: boxMode}" :aria-pressed="boxMode" aria-label="框选模式" title="框选模式（从图片墙拖动）" @click="boxMode = !boxMode"><SquareDashed :size="18" /></button>
          <span class="footer-divider" />
          <button class="icon-btn quiet" aria-label="缩小缩略图" @click="setSize(size - 20)"><Minus :size="15" /></button>
          <input :value="size" type="range" aria-label="缩略图大小" title="缩略图大小 · Ctrl + 滚轮" min="120" max="340" @input="setSize($event.target.value)" />
          <button class="icon-btn quiet" aria-label="增大缩略图" @click="setSize(size + 20)"><Plus :size="15" /></button>
        </div></footer>
      </main>

      <div v-if="openInspector" class="inspector-pane" :class="{'drawer-open': mobileInspector}"><AssetInspector :asset="active" :background="background" :custom="custom" @close="closeInspector" @patch="patch" @review="openReview" @card="composed = $event" @group="groupView" /></div>
    </div>

    <TaskDialog v-if="popup === 'tasks'" :sources="sources" :config="config" :tasks="tasks" :active-id="taskId" :started="taskProgress" :busy="taskBusy"
      @close="popup = ''" @start="startTask" @action="taskAction" @source="switchSource" @select="taskId = $event" />
    <ReviewDialog v-if="review && reviewAsset" :asset="reviewAsset" :background="background" :custom="custom" :index="review.index" :total="review.total" :single="review.single" :initial-alpha="review.initialAlpha" :busy="patchBusy || review.fetching" :can-undo="!!undo"
      @close="closeReview" @step="!patchBusy && stepReview($event)" @patch="reviewPatch" @background="cycleBackground" @undo="undoPatch" />
    <CardDialog v-if="composed" :asset="composed" @close="composed = null" />

    <DialogShell v-if="popup === 'export'" title="导出已选素材" kind="compact-dialog" @close="popup = ''"><form class="dialog-form" @submit.prevent="exportZip">
      <p>从 {{ number(overview.selected) }} 张已选素材中导出 PNG、WebP、缩略图、授权记录和总览图。</p>
      <fieldset><legend>按授权过滤</legend><p class="muted">留空可导出全部已选素材。请按用途选择授权。</p><label v-for="{ value, count } in overview.filters?.licenses || []" :key="value" class="checkbox-label"><input v-model="licenses" type="checkbox" :value="value" /> {{ value || '授权未核实' }} <small>{{ number(count) }}</small></label></fieldset>
      <footer class="dialog-actions"><button type="button" class="btn" @click="popup = ''">取消</button><button class="btn primary" :disabled="busy"><Download :size="16" /> {{ busy ? '正在打包…' : '导出 ZIP' }}</button></footer>
    </form></DialogShell>
    <UploadDialog v-if="popup === 'upload'" :busy="importing" @close="popup = ''" @upload="importFiles" />
    <DialogShell v-if="popup === 'import' && importReport" title="上传结果" kind="compact-dialog" @close="popup = ''"><div class="dialog-form">
      <p>上传 {{ number(importReport.imported) }} 张，合并 {{ number(importReport.merged) }} 张，失败 {{ number(importReport.errors.length) }} 张。</p>
      <ul class="import-errors"><li v-for="(item, index) in importReport.errors" :key="`${item.name}-${index}`"><strong>{{ item.name }}</strong><span>{{ item.error }}</span></li></ul>
      <footer class="dialog-actions"><button class="btn primary" @click="popup = ''">完成</button></footer>
    </div></DialogShell>
    <div v-if="toast" ref="toastElement" popover="manual" class="toast" :class="toast.type" :role="toast.type === 'error' ? 'alert' : 'status'">
      <CircleAlert v-if="toast.type === 'error'" :size="20" /><CircleCheck v-else :size="20" /><span>{{ toast.message }}</span><button class="icon-btn quiet" aria-label="隐藏提示" @click="toast = null"><X :size="16" /></button>
    </div>
  </div>
</template>

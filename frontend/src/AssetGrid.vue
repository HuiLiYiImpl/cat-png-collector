<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Check, Heart, Images, Layers, ScanLine, Star } from 'lucide-vue-next'
import { media, number, sourceLabel, statusLabels, title } from './api'

const props = defineProps({
  items: Array, total: Number, size: Number, background: String, custom: String,
  activeId: String, selected: Set, boxMode: Boolean, loading: Boolean, view: String,
})
const emit = defineEmits(['open', 'toggle', 'favorite', 'size', 'box', 'more', 'review', 'collect', 'import'])
const viewport = ref(null)
const canvas = ref(null)
const width = ref(0)
const height = ref(0)
const scroll = ref(0)
const drag = ref(null)
const padding = 20
const gap = 14
let observer
let lastWheel = 0
let ignoreClick = false

const innerWidth = computed(() => Math.max(1, width.value - 2 * padding))
const preferredWidth = computed(() => props.size * (width.value < 460 ? 0.75 : 1))
const columns = computed(() => Math.max(1, Math.floor((innerWidth.value + gap) / (preferredWidth.value + gap))))
const cardWidth = computed(() => (innerWidth.value - (columns.value - 1) * gap) / columns.value)
const cardHeight = computed(() => Math.min(cardWidth.value * 0.94, 334) + 49)
const rowHeight = computed(() => cardHeight.value + gap)
const rowCount = computed(() => Math.ceil(props.items.length / columns.value))
const bounds = computed(() => {
  const first = Math.max(0, Math.floor(scroll.value / rowHeight.value) - 2) * columns.value
  const last = (Math.ceil((scroll.value + height.value) / rowHeight.value) + 3) * columns.value
  return [first, Math.min(last, props.items.length)]
})
const visible = computed(() => props.items.slice(...bounds.value).map((item, offset) => ({
  item, ...position(bounds.value[0] + offset),
})))

function position(index) {
  return {
    x: padding + (index % columns.value) * (cardWidth.value + gap),
    y: padding + Math.floor(index / columns.value) * rowHeight.value,
  }
}

function onScroll() {
  if (!viewport.value) return
  scroll.value = viewport.value.scrollTop
  if (props.items.length < props.total && scroll.value + height.value + 850 >= viewport.value.scrollHeight) emit('more')
}

function onWheel(event) {
  if (!event.ctrlKey && !event.metaKey) return
  event.preventDefault()
  if (performance.now() - lastWheel < 48) return
  lastWheel = performance.now()
  emit('size', props.size + (event.deltaY > 0 ? -18 : 18))
}

function point(event) {
  const rect = canvas.value.getBoundingClientRect()
  return { x: Math.max(0, Math.min(width.value, event.clientX - rect.left)), y: Math.max(0, event.clientY - rect.top) }
}

const rectangle = computed(() => drag.value && {
  left: Math.min(drag.value.start.x, drag.value.end.x),
  top: Math.min(drag.value.start.y, drag.value.end.y),
  width: Math.abs(drag.value.start.x - drag.value.end.x),
  height: Math.abs(drag.value.start.y - drag.value.end.y),
})

function beginDrag(event) {
  if (!props.boxMode || event.button !== 0 || event.pointerType === 'touch') return
  if (event.target.closest('.floating-control')) return
  drag.value = { start: point(event), end: point(event), additive: event.ctrlKey || event.metaKey || event.shiftKey }
  canvas.value.setPointerCapture(event.pointerId)
}

function updateDrag(event) {
  if (drag.value) drag.value.end = point(event)
}

function finishDrag(event) {
  if (!drag.value) return
  updateDrag(event)
  const { left, top, width: w, height: h } = rectangle.value
  const additive = drag.value.additive
  drag.value = null
  if (w < 5 && h < 5) {
    const target = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-asset]')
    if (target) emit('toggle', target.dataset.asset)
    else if (!additive) emit('box', [], false)
    return
  }
  ignoreClick = true
  setTimeout(() => { ignoreClick = false }, 0)
  const ids = props.items.filter((_, index) => {
    const { x, y } = position(index)
    return x < left + w && x + cardWidth.value > left && y < top + h && y + cardHeight.value > top
  }).map(({ id }) => id)
  emit('box', ids, additive)
}

function open(event, item) {
  if (ignoreClick) return
  if (props.boxMode) {
    if (event.detail === 0 || event.pointerType === 'touch') emit('toggle', item.id)
    return
  }
  emit('open', item, event)
}

function resetScroll() {
  if (viewport.value) viewport.value.scrollTop = 0
  scroll.value = 0
}

function showAsset(id) {
  const index = props.items.findIndex((item) => item.id === id)
  if (index < 0 || !viewport.value) return
  const { y } = position(index)
  if (y < scroll.value || y + cardHeight.value > scroll.value + height.value) viewport.value.scrollTop = Math.max(0, y - padding)
}

defineExpose({ resetScroll, showAsset })
watch(() => props.items.length, () => requestAnimationFrame(onScroll))

onMounted(() => {
  observer = new ResizeObserver(([entry]) => {
    width.value = entry.contentRect.width
    height.value = entry.contentRect.height
    onScroll()
  })
  observer.observe(viewport.value)
  viewport.value.addEventListener('wheel', onWheel, { passive: false })
})
onBeforeUnmount(() => {
  observer?.disconnect()
  viewport.value?.removeEventListener('wheel', onWheel)
})
</script>

<template>
  <div ref="viewport" class="gallery-viewport" :class="{'box-mode': boxMode}" @scroll.passive="onScroll" :aria-busy="loading">
    <div v-if="!items.length" class="empty-gallery">
      <template v-if="loading"><span class="spinner" /> 正在读取素材…</template>
      <template v-else>
        <div class="empty-icon"><Images :size="32" :stroke-width="1.5" aria-hidden="true" /></div>
        <h2>{{ view === 'library-empty' ? '素材库还没有图片' : '没有符合条件的素材' }}</h2>
        <p>{{ view === 'library-empty' ? '从公开素材源采集，或导入本地的透明猫咪图片。' : '试试其他分类，或调整搜索和筛选条件。' }}</p>
        <div v-if="view === 'library-empty'" class="empty-actions">
          <button class="btn primary" @click="emit('collect')">开始采集</button>
          <button class="btn" @click="emit('import')">导入本地</button>
        </div>
      </template>
    </div>
    <div v-else ref="canvas" class="gallery-canvas" :style="{height: `${rowCount * rowHeight + padding * 2 - gap}px`}"
      @pointerdown="beginDrag" @pointermove="updateDrag" @pointerup="finishDrag" @pointercancel="drag = null">
      <article v-for="{ item, x, y } in visible" :key="item.id" :data-asset="item.id" class="asset-card"
        :class="{active: activeId === item.id, marked: selected.has(item.id)}"
        :style="{width: `${cardWidth}px`, height: `${cardHeight}px`, transform: `translate(${x}px,${y}px)`}">
        <button class="asset-open" :aria-label="`查看 ${title(item)}，${item.rating ? `${item.rating} 星` : '未评星'}`" @click="open($event, item)" @dblclick="!boxMode && emit('review', item)">
          <div class="asset-photo preview-surface" :class="[`bg-${background}`, {'is-full-art': item.artStyle === 'full_art'}]" :style="{'--preview-custom': custom}">
            <img :src="media(item.thumbnail_path)" :alt="title(item)" decoding="async" draggable="false" />
            <span class="asset-rating" :class="{rated: item.rating > 0}" title="人工抽卡星级"><Star :size="13" aria-hidden="true" /> {{ item.rating > 0 ? `${item.rating} 星` : '未评星' }}</span>
            <div class="photo-badges">
              <span v-if="item.artStyle === 'full_art'" class="photo-flag is-full-art" title="满版写真素材">满版</span>
              <span v-if="item.transparency_anomaly || item.checkerboard_suspect" class="photo-flag" title="透明异常"><ScanLine :size="13" /></span>
              <span v-if="item.duplicate_group" class="photo-flag" :title="item.recommended ? '疑似重复中的推荐版本' : '疑似重复'"><Layers :size="13" /></span>
            </div>
          </div>
          <span class="asset-caption">
            <span class="asset-title-line"><strong>{{ title(item) }}</strong><span v-if="item.grade" class="asset-dimensions" :title="`尺寸等级 ${item.grade}`">尺寸 {{ item.grade }}</span></span>
            <span class="asset-meta"><span v-if="item.card_title" class="asset-card-title" :title="`卡面称号：${item.card_title}`">♥ {{ item.card_title }}</span><template v-else><span>{{ number(item.width) }} × {{ number(item.height) }}</span><span class="meta-divider" aria-hidden="true"></span><span class="asset-source">{{ sourceLabel(item.sources?.[0]?.website) }}</span></template><span class="status-tiny" :class="item.status" :title="statusLabels[item.status]">{{ statusLabels[item.status] }}</span></span>
          </span>
        </button>
        <button class="floating-control asset-favorite" :class="{'is-favorite': item.favorite}" :title="item.favorite ? '取消收藏' : '收藏'"
          :aria-label="item.favorite ? '取消收藏' : '收藏'" :aria-pressed="item.favorite" @click="emit('favorite', item)"><Heart :size="15" /></button>
        <button class="floating-control asset-check" :class="{checked: selected.has(item.id)}" :aria-pressed="selected.has(item.id)"
          :aria-label="`批量选择 ${title(item)}`" @click="emit('toggle', item.id)"><Check v-if="selected.has(item.id)" :size="13" /></button>
      </article>
      <div v-if="rectangle" class="selection-rectangle" :style="Object.fromEntries(Object.entries(rectangle).map(([key, value]) => [key, `${value}px`]))" />
    </div>
  </div>
</template>

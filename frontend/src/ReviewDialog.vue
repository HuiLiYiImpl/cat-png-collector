<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight, Check, ChevronLeft, ChevronRight, Heart, Image, Maximize, Minus, Plus, RotateCcw, ScanLine, Star, X } from 'lucide-vue-next'
import DialogShell from './DialogShell.vue'
import { media, number, percent, sourceLabel, statusLabels, title } from './api'

const props = defineProps({ asset: Object, background: String, custom: String, index: Number, total: Number, single: Boolean, initialAlpha: Boolean, busy: Boolean, canUndo: Boolean })
const emit = defineEmits(['close', 'step', 'patch', 'background', 'undo'])
const zoom = ref(1)
const alpha = ref(props.initialAlpha)
const position = reactive({ x: 0, y: 0 })
let drag = null

function setZoom(level) {
  zoom.value = Math.min(6, Math.max(1, level))
  if (zoom.value === 1) Object.assign(position, { x: 0, y: 0 })
}

function toggleZoom() { setZoom(zoom.value > 1 ? 1 : 2.5) }
function beginPan(event) {
  if (zoom.value === 1 || event.button !== 0) return
  drag = { x: event.clientX - position.x, y: event.clientY - position.y }
  event.currentTarget.setPointerCapture(event.pointerId)
}
function pan(event) {
  if (!drag) return
  const rect = event.currentTarget.getBoundingClientRect()
  const limitX = rect.width * (zoom.value - 1) / 2
  const limitY = rect.height * (zoom.value - 1) / 2
  position.x = Math.min(limitX, Math.max(-limitX, event.clientX - drag.x))
  position.y = Math.min(limitY, Math.max(-limitY, event.clientY - drag.y))
}
const imagePath = computed(() => alpha.value ? props.asset.alpha_path : props.asset.original_path)
watch(() => props.asset?.id, () => { setZoom(1); alpha.value = false })

function onKey(event) {
  if (event.altKey || event.metaKey || event.ctrlKey || event.repeat) return
  const key = event.key.toLowerCase()
  const action = {
    escape: () => emit('close'),
    ' ': toggleZoom,
    b: () => emit('background'),
    z: () => emit('undo'),
    f: () => emit('patch', { favorite: !props.asset.favorite }),
  }[key]
  if (action) {
    event.preventDefault()
    action()
  } else if (!props.single && ['arrowleft', 'arrowright', 'a', 'd', 's'].includes(key)) {
    event.preventDefault()
    if (key === 'a' || key === 'd') emit('patch', { status: key === 'a' ? 'selected' : 'rejected' }, true)
    else emit('step', key === 'arrowleft' ? -1 : 1)
  } else if (/^[1-5]$/.test(event.key)) {
    event.preventDefault()
    emit('patch', { rating: Number(event.key) })
  }
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <DialogShell :title="single ? '高清查看' : '全屏审核'" kind="review-dialog" @close="emit('close')">
    <template #heading>
      <div class="review-heading-copy"><span><Image :size="16" /> {{ single ? '高清查看' : '全屏审核' }}</span><h2 :title="title(asset)">{{ title(asset) }}</h2></div>
      <span v-if="!single" class="review-index">{{ number(index + 1) }} / {{ number(total) }}</span>
    </template>
    <div class="review-photo preview-surface" :class="[alpha ? 'bg-black' : `bg-${background}`, { 'is-zoomed': zoom > 1 }]" :style="{'--preview-custom': custom}"
      @wheel.prevent="setZoom(zoom + ($event.deltaY < 0 ? 0.3 : -0.3))" @pointerdown="beginPan" @pointermove="pan" @pointerup="drag = null" @pointercancel="drag = null" @dblclick="toggleZoom">
      <img :key="imagePath" :src="media(imagePath)" :alt="alpha ? 'Alpha 通道' : title(asset)" draggable="false" :style="{transform: `translate(${position.x}px, ${position.y}px) scale(${zoom})`}" />
      <template v-if="!single">
        <button class="review-nav prev" :disabled="index === 0 || busy" aria-label="上一张" @pointerdown.stop @click="emit('step', -1)"><ChevronLeft :size="24" /></button>
        <button class="review-nav next" :disabled="index + 1 >= total || busy" aria-label="下一张" @pointerdown.stop @click="emit('step', 1)"><ChevronRight :size="24" /></button>
      </template>
      <div class="review-photo-controls" @pointerdown.stop>
        <button :disabled="!asset.hasAlpha || !asset.alpha_path" :aria-pressed="alpha" :class="{chosen: alpha}" @click="alpha = !alpha"><ScanLine :size="15" /> Alpha</button>
        <button aria-label="缩小" @click="setZoom(zoom - 0.5)"><Minus :size="16" /></button>
        <button aria-label="切换适应窗口和放大" @click="toggleZoom"><Maximize :size="14" /> {{ Math.round(zoom * 100) }}%</button>
        <button aria-label="放大" @click="setZoom(zoom + 0.5)"><Plus :size="16" /></button>
      </div>
    </div>
    <div class="review-info"><span>{{ number(asset.width) }} × {{ number(asset.height) }} px</span><span>{{ sourceLabel(asset.sources?.[0]?.website) }}</span><span>透明 {{ percent(asset.transparent_ratio) }}</span><span class="badge" :class="asset.status"><i aria-hidden="true" />{{ statusLabels[asset.status] }}</span></div>
    <div class="review-actions">
      <template v-if="!single">
        <button class="btn good" :disabled="busy" @click="emit('patch', { status: 'selected' }, true)"><Check :size="17" /> 选中 <kbd>A</kbd></button>
        <button class="btn subtle-danger" :disabled="busy" @click="emit('patch', { status: 'rejected' }, true)"><X :size="17" /> 淘汰 <kbd>D</kbd></button>
        <button class="btn" :disabled="busy || index + 1 >= total" @click="emit('step', 1)"><ArrowRight :size="17" /> 跳过 <kbd>S</kbd></button>
      </template>
      <button class="btn" :class="{'is-favorite': asset.favorite}" :disabled="busy" :aria-pressed="asset.favorite" @click="emit('patch', { favorite: !asset.favorite })"><Heart :size="17" /> 收藏 <kbd>F</kbd></button>
      <button class="btn" @click="emit('background')">背景 <kbd>B</kbd></button>
      <button class="btn" :disabled="busy || !canUndo" @click="emit('undo')"><RotateCcw :size="15" /> 撤销 <kbd>Z</kbd></button>
      <div class="stars" role="group" aria-label="人工抽卡星级">
        <strong class="star-label">抽卡星级</strong>
        <button v-for="rating in 5" :key="rating" class="star" :class="{rated: rating <= asset.rating}" :disabled="busy" :aria-label="`${rating} 星`" :aria-pressed="rating <= asset.rating" @click="emit('patch', { rating })"><Star :size="17" /></button>
      </div>
    </div>
    <div class="review-hint"><template v-if="!single"><ArrowLeft :size="13" /><ArrowRight :size="13" /> 切换图片 <span class="meta-divider" /></template><kbd>Space</kbd> 缩放 <span class="meta-divider" /><kbd>1–5</kbd> 评分 <span class="meta-divider" /><kbd>Esc</kbd> 退出</div>
  </DialogShell>
</template>

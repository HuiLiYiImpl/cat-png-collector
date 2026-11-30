<script setup>
import { computed, reactive, ref } from 'vue'
import { RotateCcw } from 'lucide-vue-next'
import DialogShell from './DialogShell.vue'
import { media, suitabilityTags, title } from './api'

const props = defineProps({ asset: Object })
const emit = defineEmits(['close', 'tags'])
const defaults = { ratio: '3/4', scale: 108, x: 0, y: 3, color: '#24354e', safe: true, breakout: true, parallax: true }
const settings = reactive({ ...defaults })
const pointer = reactive({ x: 0, y: 0 })
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
const tags = ref(new Set(props.asset.tags || []))
const stage = computed(() => ({
  '--card-ratio': settings.ratio,
  '--card-color': settings.color,
  '--card-scale': settings.scale / 100,
  '--card-x': `${settings.x + pointer.x * 2.7}%`,
  '--card-y': `${settings.y + pointer.y * 2.7}%`,
  '--card-rotate-x': `${pointer.y * -5}deg`,
  '--card-rotate-y': `${pointer.x * 5}deg`,
}))

function move(event) {
  if (!settings.parallax || reducedMotion.matches || event.pointerType === 'touch') return
  const rect = event.currentTarget.getBoundingClientRect()
  pointer.x = ((event.clientX - rect.x) / rect.width - 0.5) * 2
  pointer.y = ((event.clientY - rect.y) / rect.height - 0.5) * 2
}
function resetPointer() { Object.assign(pointer, { x: 0, y: 0 }) }
function toggle(tag) {
  if (tags.value.has(tag)) tags.value.delete(tag)
  else tags.value.add(tag)
}
</script>

<template>
  <DialogShell title="卡面构图预览" kind="composition-dialog" @close="emit('close')">
    <div class="composition-layout">
      <div class="composition-stage" :style="stage" @pointermove="move" @pointerleave="resetPointer">
        <div class="composition-card" :class="{'with-breakout': settings.breakout}">
          <div class="card-fill" />
          <div v-if="settings.safe" class="safe-area" aria-label="卡牌安全区域" />
          <img :src="media(asset.cropped_path)" :alt="title(asset)" draggable="false" />
        </div>
      </div>
      <div class="composition-settings">
        <h3>{{ title(asset) }}</h3>
        <div class="control-row"><label for="card-ratio">卡面比例</label><select id="card-ratio" v-model="settings.ratio"><option value="3/4">3:4</option><option value="5/7">5:7</option></select></div>
        <div class="control-row"><label for="card-color">背景颜色</label><input id="card-color" v-model="settings.color" type="color" /></div>
        <label>主体大小 <output>{{ settings.scale }}%</output><input v-model.number="settings.scale" type="range" min="30" max="180" /></label>
        <label>水平位置 <output>{{ settings.x }}%</output><input v-model.number="settings.x" type="range" min="-60" max="60" /></label>
        <label>垂直位置 <output>{{ settings.y }}%</output><input v-model.number="settings.y" type="range" min="-60" max="60" /></label>
        <label class="checkbox-label"><input v-model="settings.safe" type="checkbox" /> 显示安全区域</label>
        <label class="checkbox-label"><input v-model="settings.breakout" type="checkbox" /> 破框预览</label>
        <label class="checkbox-label"><input v-model="settings.parallax" type="checkbox" @change="resetPointer" /> 鼠标视差</label>
        <button class="btn" @click="Object.assign(settings, defaults); resetPointer()"><RotateCcw :size="15" /> 重置构图</button>
        <h4>适用性标注</h4>
        <div class="tag-options">
          <button v-for="tag in suitabilityTags" :key="tag" type="button" class="tag-option" :class="{chosen: tags.has(tag)}" :aria-pressed="tags.has(tag)" @click="toggle(tag)">{{ tag }}</button>
        </div>
        <button class="btn primary" @click="emit('tags', asset, [...tags])">保存标注</button>
      </div>
    </div>
  </DialogShell>
</template>

<script setup>
import { reactive, shallowRef } from 'vue'
import { ArrowUpFromLine, Dices } from 'lucide-vue-next'
import DialogShell from './DialogShell.vue'
import { cardPresetForRating, cardStatFields, parseStatInput, splitTags } from './api'

defineProps({ busy: Boolean })
const emit = defineEmits(['close', 'upload'])
const files = shallowRef([])
const draft = reactive({
  name: '', artStyle: 'cutout', rating: 0, status: 'pending',
  breed: '', color: '', pose: '',
  card_title: '', card_desc: '',
  stats: { cuteness: '', clinginess: '', appetite: '', chaos: '' },
  tags: '', notes: '',
})

function prefillCardProfile() {
  const preset = cardPresetForRating(draft.rating || 0)
  draft.card_title = preset.card_title
  draft.card_desc = preset.card_desc
  Object.assign(draft.stats, preset.card_stats)
}

function submit() {
  const { name, tags, stats, ...metadata } = draft
  if (files.value.length === 1 && name.trim()) metadata.name = name.trim()
  const cardStats = {}
  for (const { key } of cardStatFields) {
    const parsed = parseStatInput(stats[key])
    if (parsed !== null) cardStats[key] = parsed
  }
  if (Object.keys(cardStats).length) metadata.card_stats = cardStats
  emit('upload', files.value, { ...metadata, tags: splitTags(tags) })
}
</script>

<template>
  <DialogShell title="上传素材" kind="upload-dialog" @close="!busy && emit('close')">
    <form class="dialog-form upload-form" @submit.prevent="!busy && submit()">
      <label class="upload-picker">
        <span>选择 PNG、JPEG 或 WebP 图片</span>
        <input type="file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" multiple required :disabled="busy"
               @change="files = Array.from($event.target.files)" />
      </label>
      <p v-if="files.length > 1">已选择 {{ files.length }} 张，星级和标注会应用到本次新上传的素材。</p>
      <div class="form-two-col upload-fields">
        <label>画面类型
          <select v-model="draft.artStyle" :disabled="busy">
            <option value="cutout">透明抠图</option>
            <option value="full_art">保留原背景（满版）</option>
          </select>
        </label>
        <label>抽卡星级
          <select v-model.number="draft.rating" :disabled="busy">
            <option :value="0">未评星</option>
            <option v-for="rating in 5" :key="rating" :value="rating">{{ rating }} 星</option>
          </select>
        </label>
        <label>审核状态
          <select v-model="draft.status" :disabled="busy">
            <option value="pending">待审核</option>
            <option value="selected">直接通过</option>
          </select>
        </label>
      </div>
      <p v-if="draft.status === 'selected' && draft.rating === 0">直接通过后，补评星级即可进入抽卡池。</p>
      <div class="form-two-col upload-fields">
        <label v-if="files.length <= 1">素材名称
          <input v-model="draft.name" maxlength="200" placeholder="默认使用文件名" :disabled="busy" />
        </label>
        <label>猫咪品种<input v-model="draft.breed" maxlength="120" :disabled="busy" /></label>
        <label>毛色<input v-model="draft.color" maxlength="120" :disabled="busy" /></label>
        <label>姿态<input v-model="draft.pose" maxlength="120" :disabled="busy" /></label>
      </div>
      <div class="card-profile-box">
        <div class="card-profile-head">
          <span>卡面设定（可选，留空自动生成）</span>
          <button type="button" class="mini-link-btn" :disabled="busy" @click="prefillCardProfile"><Dices :size="12" /> 按星级预填</button>
        </div>
        <label>卡面称号<input v-model="draft.card_title" maxlength="60" placeholder="留空按星级自动生成" :disabled="busy" /></label>
        <label>卡面简介<textarea v-model="draft.card_desc" rows="2" maxlength="300" placeholder="留空按星级自动生成" :disabled="busy" /></label>
        <div class="stats-grid-2x2">
          <label v-for="field in cardStatFields" :key="field.key">
            {{ field.label }}
            <input v-model="draft.stats[field.key]" type="number" min="0" max="100" step="1" placeholder="自动" :disabled="busy" />
          </label>
        </div>
      </div>
      <label>自定义标签<input v-model="draft.tags" placeholder="用逗号分隔" :disabled="busy" /></label>
      <label>内部备注<textarea v-model="draft.notes" rows="2" maxlength="5000" placeholder="仅后台管理可见" :disabled="busy" /></label>
      <p v-if="files.length">重复图片会合并到已有素材，并保留已有星级和标注。</p>
      <footer class="dialog-actions">
        <button type="button" class="btn" :disabled="busy" @click="emit('close')">取消</button>
        <button class="btn primary" :disabled="!files.length || busy">
          <ArrowUpFromLine :size="16" /> {{ busy ? '正在上传…' : '开始上传' }}
        </button>
      </footer>
    </form>
  </DialogShell>
</template>

<style scoped>
.upload-form { gap: 12px; }
.upload-fields label { display: grid; gap: 5px; min-width: 0; color: var(--muted); font-size: 12px; font-weight: 600; }
.upload-picker { padding: 10px 11px; border: 1px dashed #685347; border-radius: 7px; background: var(--deep); }
.upload-picker input { width: 100%; min-height: 34px; font: inherit; }
.upload-picker input::file-selector-button { margin-right: 9px; padding: 4px 8px; border: 0; border-radius: 4px; background: var(--accent-bg); color: var(--accent); cursor: pointer; }
</style>

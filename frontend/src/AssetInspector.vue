<script setup>
import { computed, reactive, watch } from 'vue'
import { Check, CircleHelp, ExternalLink, Focus, Heart, Image, Layers, Maximize, PanelRightClose, PictureInPicture2, ScanLine, Star, X } from 'lucide-vue-next'
import { bytes, date, media, number, percent, sourceLabel, splitTags, statusLabels, suitabilityTags, title } from './api'

const props = defineProps({ asset: Object, background: String, custom: String })
const emit = defineEmits(['close', 'patch', 'review', 'card', 'group'])
const alpha = reactive({ enabled: false })
const draft = reactive({ name: '', breed: '', color: '', pose: '', rarity: '', tags: '', notes: '' })

watch(() => props.asset?.id, () => { alpha.enabled = false })
watch(() => props.asset, (asset, old) => {
  for (const key of Object.keys(draft)) {
    const previous = key === 'tags' ? (old?.tags || []).join(', ') : (old?.[key] || '')
    if (asset?.id !== old?.id || draft[key] === previous) {
      draft[key] = key === 'tags' ? (asset?.tags || []).join(', ') : (asset?.[key] || '')
    }
  }
}, { immediate: true })

const previewPath = computed(() => alpha.enabled ? props.asset?.alpha_path : props.asset?.thumbnail_path)
const draftTags = computed(() => splitTags(draft.tags))
function toggleTag(tag) {
  draft.tags = (draftTags.value.includes(tag) ? draftTags.value.filter((value) => value !== tag) : [...draftTags.value, tag]).join(', ')
}

function save() {
  const patch = { ...draft, tags: draftTags.value, rarity: draft.rarity.trim() || null }
  for (const key of ['name', 'breed', 'color', 'pose', 'notes']) patch[key] = patch[key].trim()
  for (const key of Object.keys(patch)) {
    if (JSON.stringify(patch[key]) === JSON.stringify(props.asset[key])) delete patch[key]
  }
  if (Object.keys(patch).length) emit('patch', props.asset, patch, true)
}
</script>

<template>
  <aside class="inspector" aria-label="素材详情">
    <header class="inspector-heading">
      <h2><Focus :size="16" aria-hidden="true" /> 素材详情</h2>
      <button class="icon-btn quiet" aria-label="收起素材详情" title="收起素材详情" @click="emit('close')"><PanelRightClose :size="17" /></button>
    </header>
    <div v-if="!asset" class="inspector-empty"><Image :size="30" :stroke-width="1.4" aria-hidden="true" /><p>选择一张图片查看详情</p></div>
    <div v-else class="inspector-scroll">
      <div class="inspector-preview preview-surface" :class="alpha.enabled ? 'bg-black' : `bg-${background}`" :style="{'--preview-custom': custom}">
        <button class="inspector-image" :aria-label="`放大 ${title(asset)}`" @click="emit('review', asset, true, alpha.enabled)">
          <img :key="`${asset.id}:${previewPath}`" :src="media(previewPath)" :alt="alpha.enabled ? `${title(asset)}的 Alpha 通道` : title(asset)" decoding="async" />
        </button>
        <div class="inspector-image-controls">
          <button :class="{chosen: alpha.enabled}" :aria-pressed="alpha.enabled" :disabled="!asset.alpha_path" title="查看 Alpha 通道" @click="alpha.enabled = !alpha.enabled"><ScanLine :size="14" /> Alpha</button>
          <button aria-label="放大查看" title="放大查看" @click="emit('review', asset, true, alpha.enabled)"><Maximize :size="14" /></button>
        </div>
      </div>
      <section class="inspector-summary">
        <div class="detail-caption">
          <h3 :title="title(asset)">{{ title(asset) }}</h3>
          <button class="icon-btn quiet" :class="{'is-favorite': asset.favorite}" :aria-label="asset.favorite ? '取消收藏' : '收藏'" :aria-pressed="asset.favorite" @click="emit('patch', asset, {favorite: !asset.favorite})"><Heart :size="18" /></button>
        </div>
        <div class="detail-badges">
          <span class="badge" :class="asset.status"><i aria-hidden="true" />{{ statusLabels[asset.status] }}</span>
          <span class="muted detail-id">{{ asset.id }}</span>
        </div>
        <div class="detail-actions">
          <button class="btn good" :disabled="asset.status === 'selected'" @click="emit('patch', asset, {status: 'selected'})"><Check :size="16" /> 选中</button>
          <button class="btn subtle-danger" :disabled="asset.status === 'rejected'" @click="emit('patch', asset, {status: 'rejected'})"><X :size="16" /> 淘汰</button>
          <button v-if="asset.status !== 'pending'" class="btn" title="移回待审核" @click="emit('patch', asset, {status: 'pending'})">待审核</button>
        </div>
        <div class="stars" role="group" aria-label="人工抽卡星级">
          <strong class="star-label">抽卡星级</strong>
          <button v-for="rating in 5" :key="rating" class="star" :class="{rated: rating <= asset.rating}"
            :aria-label="`${rating} 星`" :aria-pressed="rating <= asset.rating" @click="emit('patch', asset, {rating: asset.rating === rating ? 0 : rating})"><Star :size="17" /></button>
        </div>
        <button class="btn card-preview-trigger" @click="emit('card', asset)"><PictureInPicture2 :size="16" /> 卡面构图预览</button>
      </section>
      <section class="inspector-section">
        <h3>图片信息</h3>
        <dl class="detail-facts">
          <div><dt>原始尺寸</dt><dd>{{ number(asset.width) }} × {{ number(asset.height) }} px</dd></div>
          <div><dt>尺寸等级</dt><dd>{{ asset.grade || '—' }}</dd></div>
          <div><dt>主体尺寸</dt><dd>{{ number(asset.subject_width) }} × {{ number(asset.subject_height) }} px</dd></div>
          <div><dt>文件大小</dt><dd>{{ bytes(asset.size_bytes) }}</dd></div>
          <div><dt>透明像素</dt><dd>{{ percent(asset.transparent_ratio) }}</dd></div>
          <div><dt>半透明像素</dt><dd>{{ percent(asset.semi_transparent_ratio) }}</dd></div>
          <div><dt>不透明像素</dt><dd>{{ percent(asset.opaque_ratio) }}</dd></div>
          <div><dt>主体占用</dt><dd>{{ percent(asset.subject_area_ratio) }}</dd></div>
          <div><dt>边缘透明</dt><dd>{{ percent(asset.edge_transparent_ratio) }}</dd></div>
          <div><dt>Alpha 包围盒</dt><dd>{{ asset.alpha_bbox?.join(', ') || '—' }}</dd></div>
          <div><dt>入库时间</dt><dd>{{ date(asset.created_at) }}</dd></div>
        </dl>
        <div v-if="asset.original_format === 'JPEG'" class="detail-alert"><CircleHelp :size="15" /> JPG 保留了原背景。抽卡池使用透明 PNG。</div>
        <div v-else-if="asset.transparency_anomaly || asset.checkerboard_suspect" class="detail-alert"><CircleHelp :size="15" /> {{ asset.checkerboard_suspect ? '疑似嵌入棋盘格，请切换背景或查看 Alpha 通道确认。' : '透明比例异常，请查看 Alpha 通道确认。' }}</div>
        <button v-if="asset.duplicate_group" class="btn full-width" @click="emit('group', asset.duplicate_group)"><Layers :size="15" />{{ asset.recommended ? '推荐版本 · 查看同组' : '查看疑似重复分组' }}</button>
      </section>
      <section class="inspector-section">
        <h3>来源与授权</h3>
        <div v-for="(source, index) in asset.sources" :key="`${source.image_url}-${index}`" class="source-record">
          <h4>{{ sourceLabel(source.website) }}</h4>
          <dl class="detail-facts">
            <div><dt>作者</dt><dd>{{ source.author || '未注明' }}</dd></div>
            <div><dt>授权</dt><dd><a v-if="source.license_url" :href="source.license_url" target="_blank" rel="noreferrer">{{ source.license }} <ExternalLink :size="12" /></a><span v-else>{{ source.license || '授权未核实' }}</span></dd></div>
            <div v-if="source.page_url"><dt>来源页</dt><dd><a :href="source.page_url" target="_blank" rel="noreferrer">查看来源页 <ExternalLink :size="12" /></a></dd></div>
            <div v-if="source.image_url"><dt>原图地址</dt><dd><a :href="source.image_url" target="_blank" rel="noreferrer">打开原图 <ExternalLink :size="12" /></a></dd></div>
          </dl>
        </div>
      </section>
      <form class="inspector-section metadata-form" @submit.prevent="save">
        <h3>人工标注</h3>
        <label>素材名称<input v-model="draft.name" maxlength="200" /></label>
        <div class="form-two-col"><label>品种<input v-model="draft.breed" maxlength="120" /></label><label>毛色<input v-model="draft.color" maxlength="120" /></label></div>
        <div class="form-two-col"><label>姿态<input v-model="draft.pose" maxlength="120" /></label><label>稀有度备注<input v-model="draft.rarity" maxlength="60" placeholder="仅供标注" /></label></div>
        <label>自定义标签<textarea v-model="draft.tags" rows="2" placeholder="用逗号或换行分隔" /></label>
        <div class="tag-options">
          <button v-for="tag in suitabilityTags" :key="tag" type="button" class="tag-option" :class="{chosen: draftTags.includes(tag)}" :aria-pressed="draftTags.includes(tag)" @click="toggleTag(tag)">{{ tag }}</button>
        </div>
        <label>备注<textarea v-model="draft.notes" rows="3" maxlength="5000" /></label>
        <button class="btn primary" type="submit">保存标注</button>
      </form>
    </div>
  </aside>
</template>

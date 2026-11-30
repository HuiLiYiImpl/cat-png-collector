<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Activity, ChevronDown, ExternalLink, Globe, ListChecks, Pause, Play, RotateCw } from 'lucide-vue-next'
import DialogShell from './DialogShell.vue'
import { date, number, sourceLabel, splitTags } from './api'

const props = defineProps({ sources: Array, config: Object, tasks: Array, activeId: [String, Number], started: Boolean, busy: Boolean })
const emit = defineEmits(['close', 'start', 'action', 'source', 'select'])
const taskLabels = { queued: '等待启动', running: '采集中', pausing: '正在暂停', paused: '已暂停', completed: '已完成', failed: '失败' }
const tab = ref(props.started ? 'progress' : 'new')
const selected = ref(props.sources.filter((source) => source.enabled).map((source) => source.id))
const keywords = ref(props.config.keywords.join('\n'))
const limit = ref(props.config.limit)
const logPane = ref(null)
const task = computed(() => props.tasks.find((item) => item.id === props.activeId) || props.tasks[0])
const progress = computed(() => Math.min(100, Number(((task.value?.downloaded || 0) * 100 / (task.value?.limit || 1)).toFixed(1))))
const taskInfo = computed(() => [
  ['已发现', task.value?.discovered], ['已下载', task.value?.downloaded], ['已入库', task.value?.accepted],
  ['已合并', task.value?.merged], ['已跳过', task.value?.skipped], ['失败 / 拒绝', task.value?.failed],
])

watch(() => props.started, (started) => { if (started) tab.value = 'progress' })
watch(() => props.config, (next, previous) => {
  if (keywords.value === previous.keywords.join('\n')) keywords.value = next.keywords.join('\n')
  if (limit.value === previous.limit) limit.value = next.limit
})
watch(() => props.sources, (next, previous) => {
  const newlyEnabled = next.filter((source) => source.enabled && !previous.find((item) => item.id === source.id)?.enabled)
  selected.value = [...new Set([...selected.value, ...newlyEnabled.map(({ id }) => id)])]
})
watch(() => task.value?.logs, async () => {
  const pane = logPane.value
  const follow = !!pane && pane.scrollHeight - pane.scrollTop - pane.clientHeight < 60
  await nextTick()
  if (follow && logPane.value) logPane.value.scrollTop = logPane.value.scrollHeight
})

function toggleSource(source) {
  if (selected.value.includes(source.id)) selected.value = selected.value.filter((id) => id !== source.id)
  else selected.value = [...selected.value, source.id]
}

function start() {
  const sources = selected.value.filter((id) => props.sources.find((source) => source.id === id)?.enabled)
  if (sources.length) emit('start', { sources, keywords: splitTags(keywords.value), limit: Number(limit.value) })
}
</script>

<template>
  <DialogShell title="采集任务" kind="tasks-dialog" @close="emit('close')">
    <div class="dialog-tabs" aria-label="采集任务视图">
      <button :class="{active: tab === 'new'}" :aria-pressed="tab === 'new'" @click="tab = 'new'"><Globe :size="17" /> 新建采集</button>
      <button :class="{active: tab === 'progress'}" :aria-pressed="tab === 'progress'" @click="tab = 'progress'"><Activity :size="17" /> 采集进度</button>
      <button :class="{active: tab === 'sources'}" :aria-pressed="tab === 'sources'" @click="tab = 'sources'"><ListChecks :size="17" /> 来源设置</button>
    </div>
    <form v-if="tab === 'new'" class="task-body" @submit.prevent="start">
      <section>
        <h3>选择素材来源</h3>
        <div class="task-sources">
          <label v-for="source in sources" :key="source.id" class="task-source" :class="{selected: selected.includes(source.id) && source.enabled, unavailable: !source.enabled}">
            <input type="checkbox" :checked="selected.includes(source.id) && source.enabled" :disabled="!source.enabled" @change="toggleSource(source)" />
            <span><strong>{{ source.name }}</strong><small>{{ source.status_note || `并发 ${source.concurrency}` }}</small></span>
          </label>
        </div>
      </section>
      <div class="task-fields">
        <label>搜索关键词<textarea v-model="keywords" rows="7" placeholder="每行一个关键词，也可用逗号分隔" /></label>
        <label>下载上限<input v-model.number="limit" type="number" min="1" max="1500" required /><small>到达上限或用尽候选后结束。</small></label>
      </div>
      <footer class="dialog-actions"><button type="button" class="btn" @click="emit('close')">关闭</button><button class="btn primary" type="submit" :disabled="busy || !selected.some(id => sources.find(source => source.id === id)?.enabled)"><Play :size="16" /> 开始采集</button></footer>
    </form>
    <div v-else-if="tab === 'progress'" class="task-body">
      <div v-if="!task" class="dialog-empty">暂无采集任务。</div>
      <template v-else>
        <div class="task-picker"><label for="task-history">任务记录</label><select id="task-history" :value="task.id" @change="emit('select', tasks.find(item => String(item.id) === $event.target.value).id)">
          <option v-for="item in tasks" :key="item.id" :value="item.id">{{ date(item.created_at) }} · {{ taskLabels[item.status] || item.status }} · {{ item.sources?.map(sourceLabel).join('、') }}</option>
        </select><ChevronDown :size="15" aria-hidden="true" /></div>
        <section class="progress-section">
          <div><strong>{{ taskLabels[task.status] || task.status }}</strong><span>{{ number(task.downloaded) }} / {{ number(task.limit) }} 张</span></div>
          <progress :value="progress" max="100" aria-label="下载进度" />
          <div class="task-counters"><div v-for="[label, value] in taskInfo" :key="label"><span>{{ label }}</span><strong>{{ number(value) }}</strong></div></div>
        </section>
        <section>
          <h3>任务日志</h3>
          <div ref="logPane" class="task-log" tabindex="0">
            <div v-for="(log, index) in task.logs" :key="`${log.time}-${index}`" :class="`log-${log.level}`"><time>{{ log.time ? date(log.time).split(' ').at(-1) : '—' }}</time><span>{{ log.message }}</span></div>
            <p v-if="!task.logs?.length">等待采集日志…</p>
          </div>
        </section>
        <footer class="dialog-actions">
          <button v-if="['running', 'queued'].includes(task.status)" class="btn" :disabled="busy" @click="emit('action', task.id, 'pause')"><Pause :size="16" /> 暂停</button>
          <button v-if="task.status === 'paused'" class="btn primary" :disabled="busy" @click="emit('action', task.id, 'resume')"><Play :size="16" /> 继续采集</button>
          <button v-if="task.status === 'failed' || (task.status === 'completed' && task.retryable > 0)" class="btn" :disabled="busy" @click="emit('action', task.id, 'retry')"><RotateCw :size="15" /> 重试失败项</button>
          <button class="btn" @click="emit('close')">关闭</button>
        </footer>
      </template>
    </div>
    <div v-else class="task-body source-settings">
      <section v-for="source in sources" :key="source.id">
        <div><h3>{{ source.name }}</h3><p>{{ source.status_note }}</p><span v-if="source.concurrency">下载并发 {{ source.concurrency }}</span></div>
        <label class="checkbox-label"><input type="checkbox" :checked="source.enabled" :disabled="busy" @change="emit('source', source.id, $event.target.checked)" /> 启用</label>
        <div class="source-links"><a v-if="source.site_url" :href="source.site_url" target="_blank" rel="noreferrer">访问网站 <ExternalLink :size="12" /></a><a v-if="source.terms_url" :href="source.terms_url" target="_blank" rel="noreferrer">查看条款 <ExternalLink :size="12" /></a></div>
      </section>
    </div>
  </DialogShell>
</template>

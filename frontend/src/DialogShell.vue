<script setup>
import { onMounted, ref } from 'vue'
import { X } from 'lucide-vue-next'

defineProps({ title: String, kind: String })
const emit = defineEmits(['close'])
const dialog = ref(null)

onMounted(() => dialog.value.showModal())
</script>

<template>
  <dialog ref="dialog" class="dialog" :class="kind" :aria-label="title" @cancel.prevent="emit('close')" @click.self="emit('close')">
    <div class="dialog-body">
      <header class="dialog-heading">
        <slot name="heading"><h2>{{ title }}</h2></slot>
        <button class="icon-btn" type="button" aria-label="关闭" title="关闭（Esc）" @click="emit('close')"><X :size="20" /></button>
      </header>
      <slot />
    </div>
  </dialog>
</template>

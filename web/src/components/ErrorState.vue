<script setup lang="ts">
defineProps<{ message?: string }>()
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="err-state">
    <div class="err-icon">⚠️</div>
    <p class="err-msg">{{ message || '加载失败，请确认服务是否在运行' }}</p>
    <button class="err-retry" @click="emit('retry')">重试</button>
  </div>
</template>

<style scoped>
.err-state {
  display: flex; flex-direction: column; align-items: center; gap: 12px;
  padding: 56px 16px; color: var(--text-dim);
}
.err-icon { font-size: 34px; opacity: .8; }
.err-msg { font-size: 13px; margin: 0; color: var(--text-muted); }
.err-retry {
  background: rgba(96, 165, 250, .14); border: 1px solid rgba(96, 165, 250, .4);
  color: #93c5fd; padding: 8px 22px; border-radius: 8px; font-size: 13px;
  font-weight: 600; cursor: pointer; transition: all .2s;
}
.err-retry:hover { background: rgba(96, 165, 250, .24); border-color: #60a5fa; }
</style>

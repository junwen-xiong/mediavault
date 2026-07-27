<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import type { TagInfo } from '@/api/tag'
import TagChip from './TagChip.vue'

const props = defineProps<{
  modelValue: string[]    // v-model: 已选标签
  allTags: TagInfo[]       // 全部可用标签
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string[]]
}>()

const show = ref(false)
const search = ref('')
const root = ref<HTMLElement>()
const btnRef = ref<HTMLElement>()

const popStyle = computed(() => {
  if (!btnRef.value) return {}
  const r = btnRef.value.getBoundingClientRect()
  return {
    position: 'fixed' as const,
    top: r.bottom + 8 + 'px',
    left: r.left + 'px',
    zIndex: 200,
  }
})

const filtered = computed(() => {
  const q = search.value.toLowerCase()
  return props.allTags.filter(t => t.count > 0 && (!q || t.name.toLowerCase().includes(q)))
})

function toggle(name: string) {
  const tags = [...props.modelValue]
  const idx = tags.indexOf(name)
  if (idx >= 0) tags.splice(idx, 1)
  else tags.push(name)
  emit('update:modelValue', tags)
}

function clear() { emit('update:modelValue', []) }

function onClick(e: MouseEvent) {
  const t = e.target as HTMLElement
  if (show.value && !t.closest('.tag-popup') && !t.closest('.tag-btn')) {
    show.value = false
  }
}

onMounted(() => document.addEventListener('click', onClick))
onUnmounted(() => document.removeEventListener('click', onClick))
</script>

<template>
  <span ref="root" style="position:relative;z-index:200;flex-shrink:0;">
    <button type="button" class="tag-btn" ref="btnRef" @click="show = !show">
      🏷 标签<span v-if="modelValue.length" class="badge">{{ modelValue.length }}</span>
    </button>
    <Teleport to="body">
      <div v-if="show" class="tag-popup" :style="popStyle">
        <input v-model="search" type="text" placeholder="搜索标签..." class="tag-popup-search" />
        <div class="tag-popup-row">
          <TagChip
            v-for="t in filtered.slice(0, 60)" :key="t.name"
            :name="`${t.name} (${t.count})`"
            :color="t.color"
            :active="modelValue.includes(t.name)"
            @click="toggle(t.name)"
          />
        </div>
        <div class="tag-popup-actions">
          <TagChip name="✕ 清除" color="#e94560" @click="clear()" />
        </div>
      </div>
    </Teleport>
  </span>
</template>

<style scoped>
.tag-btn {
  background: color-mix(in srgb, #1a1028 70%, transparent);
  border: 1px solid rgba(168,85,247,0.25); color: #c0a8e0;
  padding: 10px 16px; border-radius: 8px; font-size: 13px;
  cursor: pointer; transition: all .25s;
  white-space: nowrap; display: inline-flex; align-items: center; gap: 6px;
}
.tag-btn:hover { border-color: #a855f7; color: #d8b8ff; box-shadow: 0 0 20px rgba(168,85,247,0.12); }
.tag-btn:has(.badge) {
  border-color: #a855f7; color: #d8c8f8;
  background: color-mix(in srgb, #281838 70%, transparent);
}
.tag-btn .badge {
  background: rgba(168,85,247,0.35); color: #d8b8ff;
  font-size: 11px; min-width: 18px; height: 18px; line-height: 18px;
  padding: 0 6px; border-radius: 9px; font-weight: 600; text-align: center;
}

.tag-popup {
  min-width: 320px; max-width: 480px;
  background: rgba(10,15,26,.97); border: 1px solid rgba(168,85,247,0.2);
  border-radius: 12px; padding: 14px;
  box-shadow: 0 8px 32px rgba(0,0,0,.5);
  backdrop-filter: blur(24px); -webkit-backdrop-filter: blur(24px);
}
.tag-popup-search {
  width: 100%; margin-bottom: 10px;
  background: color-mix(in srgb, #1a1028 60%, transparent);
  border: 1px solid rgba(168,85,247,0.2); color: var(--text);
  padding: 8px 12px; border-radius: 8px; font-size: 13px;
  outline: none; transition: all .25s;
}
.tag-popup-search:focus { border-color: #a855f7; box-shadow: 0 0 12px rgba(168,85,247,0.1); }
.tag-popup-row { display: flex; gap: 4px; flex-wrap: wrap; }
.tag-popup-actions { margin-top: 10px; }
</style>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { fetchTags, updateTagColor, type TagInfo } from '@/api/tag'
import { useTagsStore } from '@/stores/tags'

const tagsStore = useTagsStore()
const tags = ref<TagInfo[]>([])
const saving = ref(false)
const changes = ref<Record<string, string>>({})

onMounted(async () => {
  try {
    tags.value = await fetchTags()
    tagsStore.hydrate(tags.value)
  } catch { /* ignore */ }
})

function setColor(name: string, color: string) {
  changes.value = { ...changes.value, [name]: color }
}

async function apply() {
  saving.value = true
  try {
    for (const [name, color] of Object.entries(changes.value)) {
      await updateTagColor(name, color)
    }
    tags.value.forEach(t => {
      if (changes.value[t.name]) t.color = changes.value[t.name]
    })
    tagsStore.hydrate(tags.value)
    changes.value = {}
  } catch { /* ignore */ }
  finally { saving.value = false }
}

function currentColor(name: string): string {
  return changes.value[name] || tags.value.find(t => t.name === name)?.color || '#596880'
}
</script>

<template>
  <div class="setting-section">
    <div class="sg-label">标签颜色</div>
    <div class="sg-desc">选色即暂存，点应用批量保存</div>

    <div class="tag-list">
      <div v-for="t in tags" :key="t.name" class="tag-row" :class="{ changed: changes[t.name] }">
        <span class="tag-name" :style="{ color: currentColor(t.name) }">{{ t.name }}</span>
        <span class="tag-count">{{ t.count }}</span>
        <label class="tag-picker" :style="{ background: currentColor(t.name) }">
          <input type="color" :value="currentColor(t.name)" @input="setColor(t.name, ($event.target as HTMLInputElement).value)" />
        </label>
      </div>
    </div>

    <button
      v-if="Object.keys(changes).length"
      class="apply-btn" :style="{ background: 'var(--accent-color, var(--accent))', color: '#000' }"
      @click="apply" :disabled="saving"
    >{{ saving ? '保存中...' : `应用 (${Object.keys(changes).length})` }}</button>
  </div>
</template>

<style scoped>
.setting-section { padding: 0 0 20px; }
.sg-label { font-size: 13px; font-weight: 600; padding: 16px 0 0; }
.sg-desc { font-size: 11px; color: var(--text-muted); margin-bottom: 10px; }

.tag-list { display: flex; flex-direction: column; }
.tag-row {
  display: flex; align-items: center; gap: 6px;
  padding: 5px 0; border-bottom: 1px solid rgba(255,255,255,0.03);
}
.tag-row.changed { background: rgba(168,85,247,0.06); border-radius: 4px; padding: 5px 4px; }
.tag-name { font-size: 12px; width: 90px; flex-shrink: 0; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tag-count { font-size: 10px; color: var(--text-muted); width: 28px; text-align: right; flex-shrink: 0; }

.tag-picker {
  width: 26px; height: 26px; border-radius: 6px; border: 2px solid rgba(255,255,255,0.12);
  cursor: pointer; flex-shrink: 0; position: relative; overflow: hidden;
  transition: all .15s;
}
.tag-picker:hover { border-color: #fff; transform: scale(1.15); }
.tag-picker input {
  position: absolute; inset: 0; opacity: 0; cursor: pointer;
}

.apply-btn { margin-top: 12px; padding: 10px; border: none; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer; width: 100%; }
.apply-btn:hover { filter: brightness(1.15); }
.apply-btn:disabled { opacity: .5; cursor: default; }
</style>

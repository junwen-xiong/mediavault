<script setup lang="ts">
import { ref, computed } from 'vue'
import TagChip from './TagChip.vue'
import { searchTags, fetchTags, type TagInfo } from '@/api/tag'

const props = defineProps<{
  modelValue: string[]
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string[]]
}>()

const searchQuery = ref('')
const searchResults = ref<TagInfo[]>([])
const newTagInput = ref('')
const allTagInfo = ref<Map<string, TagInfo>>(new Map())

// 加载所有标签信息（含颜色）
fetchTags().then(tags => {
  for (const t of tags) allTagInfo.value.set(t.name, t)
})

const selectedSet = computed(() => new Set(props.modelValue))

function tagColor(name: string): string | undefined {
  return allTagInfo.value.get(name)?.color
}

async function onSearch() {
  if (!searchQuery.value.trim()) {
    searchResults.value = []
    return
  }
  try {
    searchResults.value = await searchTags(searchQuery.value)
  } catch { /* ignore */ }
}

function toggleTag(name: string) {
  const set = new Set(props.modelValue)
  if (set.has(name)) {
    set.delete(name)
  } else {
    set.add(name)
  }
  emit('update:modelValue', [...set])
}

function addNewTag() {
  const name = newTagInput.value.trim()
  if (!name || selectedSet.value.has(name)) {
    newTagInput.value = ''
    return
  }
  emit('update:modelValue', [...props.modelValue, name])
  newTagInput.value = ''
}

function removeTag(name: string) {
  emit('update:modelValue', props.modelValue.filter(t => t !== name))
}
</script>

<template>
  <div class="tag-editor">
    <div class="te-label">🏷 标签</div>
    <div class="te-chips">
      <TagChip
        v-for="tag in modelValue" :key="tag"
        :name="tag"
        :color="tagColor(tag)"
        :active="true"
        removable
        @remove="removeTag(tag)"
      />
    </div>
    <div class="te-search">
      <input
        v-model="searchQuery" type="text"
        placeholder="搜索标签..." @input="onSearch"
      />
      <div v-if="searchResults.length > 0" class="te-dropdown">
        <TagChip
          v-for="t in searchResults" :key="t.name"
          :name="`${t.name} (${t.count})`"
          :color="t.color"
          :active="selectedSet.has(t.name)"
          @click="toggleTag(t.name)"
        />
      </div>
    </div>
    <div class="te-add">
      <input
        v-model="newTagInput" type="text"
        placeholder="新标签..." @keyup.enter="addNewTag"
      />
      <button @click="addNewTag">+</button>
    </div>
  </div>
</template>

<style scoped>
.tag-editor {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  padding: 14px 16px; background: var(--card);
  border: 1px solid var(--border); border-radius: 10px;
}
.te-label { font-size: 12px; color: #a78bfa; font-weight: 600; white-space: nowrap; }
.te-chips { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.te-search { position: relative; }
.te-search input, .te-add input {
  background: #0a1222; border: 1px solid rgba(168,85,247,0.25);
  color: #d8c8f0; padding: 5px 10px; border-radius: 6px;
  font-size: 12px; width: 120px; outline: none; transition: border .2s;
}
.te-search input:focus, .te-add input:focus {
  border-color: #a855f7;
  box-shadow: 0 0 0 2px rgba(168,85,247,0.12);
}
.te-search input::placeholder, .te-add input::placeholder { color: #6a5a7a; }
.te-dropdown {
  position: absolute; top: 100%; left: 0; z-index: 10;
  background: var(--card); border: 1px solid var(--border);
  border-radius: 8px; padding: 8px;
  max-height: 200px; overflow-y: auto;
  display: flex; flex-wrap: wrap; gap: 6px;
  min-width: 200px; margin-top: 4px;
}
.te-dropdown .selected { opacity: 0.5; }
.te-add { display: flex; gap: 4px; }
.te-add button {
  background: linear-gradient(135deg, #a855f7, #7c3aed);
  border: none; color: #fff; padding: 5px 12px;
  border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 600;
}
.te-add button:hover { box-shadow: 0 0 12px rgba(168,85,247,0.3); }
</style>

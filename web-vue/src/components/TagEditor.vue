<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import TagChip from './TagChip.vue'
import { fetchTags, type TagInfo } from '@/api/tag'
import { useTagsStore } from '@/stores/tags'

const props = defineProps<{
  modelValue: string[]
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string[]]
}>()

const tagsStore = useTagsStore()
const allTags = ref<TagInfo[]>([])

onMounted(async () => {
  try {
    allTags.value = await fetchTags()
    tagsStore.hydrate(allTags.value)
  } catch { /* ignore */ }
})

const selectedSet = computed(() => new Set(props.modelValue))

// 有使用量的标签，已选中排前面
const sorted = computed(() =>
  [...allTags.value]
    .filter(t => t.count > 0)
    .sort((a, b) => {
      const aSel = selectedSet.value.has(a.name) ? 0 : 1
      const bSel = selectedSet.value.has(b.name) ? 0 : 1
      return aSel - bSel
    })
)

function toggle(name: string) {
  const set = new Set(props.modelValue)
  if (set.has(name)) set.delete(name)
  else set.add(name)
  emit('update:modelValue', [...set])
}
</script>

<template>
  <div class="tag-editor">
    <div class="te-chips">
      <TagChip
        v-for="t in sorted" :key="t.name"
        :name="t.name"
        :color="t.color"
        :active="selectedSet.has(t.name)"
        @click="toggle(t.name)"
      />
    </div>
  </div>
</template>

<style scoped>
.tag-editor {
  padding: 14px 16px; background: var(--card);
  border: 1px solid var(--border); border-radius: 10px;
}
.te-chips { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
</style>

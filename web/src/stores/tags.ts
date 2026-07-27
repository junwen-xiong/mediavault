import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchTags, searchTags } from '@/api/tag'

export interface Tag {
  name: string
  count: number
  color?: string
  icon?: string
}

export const useTagsStore = defineStore('tags', () => {
  const allTags = ref<Tag[]>([])
  const loaded = ref(false)
  // 快速查找表: name → {color, icon}
  const tagMap = ref<Record<string, { color?: string; icon?: string }>>({})

  async function load() {
    if (loaded.value) return
    try {
      const tags = await fetchTags()
      allTags.value = tags
      const map: Record<string, { color?: string; icon?: string }> = {}
      tags.forEach(t => { map[t.name] = { color: t.color, icon: t.icon } })
      tagMap.value = map
      loaded.value = true
    } catch { /* ignore */ }
  }

  // 从已拉取的标签数据同步颜色表（避免重复请求）
  function hydrate(tags: { name: string; color?: string; icon?: string }[]) {
    const map = { ...tagMap.value }
    tags.forEach(t => { map[t.name] = { color: t.color, icon: t.icon } })
    tagMap.value = map  // 整体替换强制响应
    if (!loaded.value && tags.length > 0) {
      allTags.value = tags as Tag[]
    }
    loaded.value = true
  }

  function getColor(name: string): string {
    return tagMap.value[name]?.color || '#596880'
  }

  async function search(q: string): Promise<Tag[]> {
    if (!q) return allTags.value.slice(0, 50)
    try {
      return await searchTags(q)
    } catch {
      return allTags.value.filter(t => t.name.includes(q))
    }
  }

  return { allTags, loaded, tagMap, load, hydrate, search, getColor }
})

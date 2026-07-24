import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchTags, searchTags } from '@/api/tag'

export interface Tag {
  name: string
  count: number
}

export const useTagsStore = defineStore('tags', () => {
  const allTags = ref<Tag[]>([])
  const loaded = ref(false)

  async function load() {
    if (loaded.value) return
    try {
      const tags = await fetchTags()
      allTags.value = tags
      loaded.value = true
    } catch { /* ignore */ }
  }

  async function search(q: string): Promise<Tag[]> {
    if (!q) return allTags.value.slice(0, 50)
    try {
      return await searchTags(q)
    } catch {
      return allTags.value.filter(t => t.name.includes(q))
    }
  }

  return { allTags, loaded, load, search }
})

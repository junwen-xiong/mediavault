import { defineStore } from 'pinia'
import { ref } from 'vue'
import { toggleFavorite } from '@/api/tag'

export const useFavStore = defineStore('fav', () => {
  const favHashes = ref<Set<string>>(new Set())

  function loadFromItems(items: { hash?: string; fingerprint?: string; is_fav?: boolean }[]) {
    for (const item of items) {
      const h = item.hash || item.fingerprint
      if (h && item.is_fav) favHashes.value.add(h)
    }
  }

  function isFav(hash: string): boolean {
    return favHashes.value.has(hash)
  }

  async function toggle(hash: string): Promise<boolean> {
    const prev = favHashes.value.has(hash)
    try {
      const res = await toggleFavorite(hash)
      if (res.favorite) {
        favHashes.value.add(hash)
      } else {
        favHashes.value.delete(hash)
      }
      return res.favorite
    } catch {
      // revert on error
      if (prev) favHashes.value.add(hash)
      else favHashes.value.delete(hash)
      return prev
    }
  }

  return { favHashes, loadFromItems, isFav, toggle }
})

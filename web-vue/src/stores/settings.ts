import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useSettingsStore = defineStore('settings', () => {
  const autoPlayNext = ref(true)

  function load() {
    try {
      const d = JSON.parse(localStorage.getItem('mv-playback') || '{}')
      if (d.autoPlayNext !== undefined) autoPlayNext.value = d.autoPlayNext
    } catch { /* ignore */ }
  }

  function save() {
    localStorage.setItem('mv-playback', JSON.stringify({
      autoPlayNext: autoPlayNext.value,
    }))
  }

  function toggleAutoPlayNext() {
    autoPlayNext.value = !autoPlayNext.value
    save()
  }

  load()

  return { autoPlayNext, toggleAutoPlayNext, load, save }
})

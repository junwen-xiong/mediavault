<script setup lang="ts">
import { useSettingsStore } from '@/stores/settings'
const settings = useSettingsStore()
</script>

<template>
  <div class="setting-section">
    <div class="setting-group">
      <div class="sg-label">自动播放下一集</div>
      <div class="sg-desc">视频结束后自动跳转并播放下一集</div>
      <button :class="['toggle', { on: settings.autoPlayNext }]" @click="settings.toggleAutoPlayNext()">
        <span class="toggle-knob"></span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.setting-section { padding: 0 0 20px; }
.setting-group { padding: 12px 0; border-bottom: 1px solid rgba(255,255,255,0.04); display: flex; flex-direction: column; gap: 6px; }
.sg-label { font-size: 13px; font-weight: 600; }
.sg-desc { font-size: 11px; color: var(--text-muted); }
.toggle { width: 40px; height: 24px; border-radius: 12px; border: none; cursor: pointer; transition: all .2s; background: var(--border); position: relative; flex-shrink: 0; align-self: flex-start; }
.toggle.on { background: var(--accent); }
.toggle-knob { position: absolute; top: 3px; left: 3px; width: 18px; height: 18px; border-radius: 50%; background: #fff; transition: all .2s; box-shadow: 0 1px 3px rgba(0,0,0,.2); }
.toggle.on .toggle-knob { left: 19px; }
</style>

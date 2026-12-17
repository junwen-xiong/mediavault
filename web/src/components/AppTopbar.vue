<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { RouterLink } from 'vue-router'
import SettingsModal from './SettingsModal.vue'
import { MV_BASE } from '@/api/client'

const showSettings = ref(false)

onMounted(() => { document.body.style.paddingTop = '64px' })
onUnmounted(() => { document.body.style.paddingTop = '' })

function handleLogout() {
  localStorage.removeItem('mv_authed')
  // mv_token 是 httponly cookie，JS 删不掉；必须先打服务端 /logout 让 session 失效
  window.location.href = `${MV_BASE}/logout`
}
</script>

<template>
  <div class="topbar">
    <div class="topbar-inner">
      <RouterLink to="/" class="logo">
        <span class="dot"></span>MediaVault
      </RouterLink>
      <div class="topbar-actions">
        <button class="theme-btn" @click="showSettings = true" title="设置">⚙</button>
        <button class="theme-btn" @click="handleLogout" title="登出">⏻</button>
      </div>
    </div>
  </div>

  <SettingsModal v-if="showSettings" @close="showSettings = false" />
</template>

<style scoped>
.topbar {
  position: fixed; top: 0; left: 0; right: 0; z-index: 100;
  background: rgba(11, 17, 32, 0.92);
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  padding: 0 24px;
}
.topbar-inner { max-width: 1400px; margin: 0 auto; display: flex; align-items: center; justify-content: space-between; height: 64px; }
.logo {
  font-family: 'Cinzel Decorative', serif; font-weight: 900;
  font-size: 52px; letter-spacing: 3px; display: flex; align-items: center; gap: 12px;
  text-decoration: none; color: transparent;
  background: linear-gradient(135deg,
    #ffffff 0%, #e0c0ff 10%, #b0c8ff 22%, #a0ffe0 34%,
    #fff0b0 46%, #ffb0cc 58%, #d0b8ff 70%, #a8d8ff 82%, #ffffff 100%);
  background-size: 250% 250%;
  -webkit-background-clip: text; background-clip: text;
  animation: logoShimmer 5s ease-in-out infinite;
  filter: drop-shadow(0 2px 4px rgba(0,0,0,0.5)) drop-shadow(0 0 32px rgba(255,255,255,0.25));
}
.dot { width: 12px; height: 12px; border-radius: 50%; background: #fff; box-shadow: 0 0 16px rgba(255,255,255,0.7), 0 0 32px rgba(200,180,255,0.4); }
.topbar-actions { display: flex; gap: 4px; align-items: center; }
.theme-btn { font-size: 16px; background: none; border: none; cursor: pointer; padding: 4px 6px; border-radius: var(--radius-sm); color: var(--text-dim); transition: all .2s; }
.theme-btn:hover { color: var(--text); background: var(--card); }

@keyframes logoShimmer {
  0%   { background-position: 0% 50%; }
  50%  { background-position: 100% 50%; }
  100% { background-position: 0% 50%; }
}
</style>

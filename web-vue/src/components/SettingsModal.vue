<script setup lang="ts">
import { ref, markRaw, type Component } from 'vue'
import ThemeSettings from './settings/ThemeSettings.vue'
import PlaybackSettings from './settings/PlaybackSettings.vue'
import FontSettings from './settings/FontSettings.vue'
import TagColorSettings from './settings/TagColorSettings.vue'

const emit = defineEmits<{ close: [] }>()

// ── 设置注册表 ──
// 新增设置：1) 建组件文件  2) 在这里加一行
interface RegistryEntry {
  key: string
  label: string
  icon: string
  comp: Component
}
const registry: RegistryEntry[] = [
  { key: 'theme',    label: '皮肤', icon: '🎨', comp: markRaw(ThemeSettings) },
  { key: 'playback', label: '播放', icon: '▶', comp: markRaw(PlaybackSettings) },
  { key: 'font',     label: '字体', icon: '🔤', comp: markRaw(FontSettings) },
  { key: 'tags',     label: '标签', icon: '🏷', comp: markRaw(TagColorSettings) },
]

const active = ref('theme')

// 先显示分类菜单，点分类后展开设置面板
const showPanel = ref(false)
const currentComp = ref<Component | null>(null)

function select(key: string) {
  active.value = key
  const entry = registry.find(x => x.key === key)
  currentComp.value = entry?.comp || null
  showPanel.value = true
}

function showMenu() {
  showPanel.value = false
  currentComp.value = null
}
</script>

<template>
  <!-- 无遮罩 — 原页面可操作 -->

  <!-- 右侧面板容器 -->
  <div class="panel-wrap">
    <!-- 面板容器 — 单页切换，不挤压 -->
    <div class="panel-inner">
      <!-- 分类菜单 -->
      <Transition name="slide-left">
        <div v-if="!showPanel" class="panel-menu">
          <div class="menu-header">
            <span>设置</span>
            <button class="menu-close-btn" @click="emit('close')">关闭</button>
          </div>
          <button v-for="item in registry" :key="item.key" :class="['menu-item', { active: active === item.key && showPanel }]" @click="select(item.key)">
            <span class="menu-icon">{{ item.icon }}</span>
            <span class="menu-label">{{ item.label }}</span>
          </button>
          <div class="menu-footer"></div>
        </div>
      </Transition>

      <!-- 设置详情 -->
      <Transition name="slide-right">
        <div v-if="showPanel" class="panel-content">
          <div class="panel-content-header">
            <button class="back-btn" @click="showMenu">← 返回</button>
            <span>{{ registry.find(x => x.key === active)?.label }} 设置</span>
          </div>
          <component :is="currentComp" />
        </div>
      </Transition>
    </div>
  </div>
</template>

<style scoped>
.panel-wrap {
  position: fixed; top: 0; right: 0; bottom: 0; z-index: 1000;
  display: flex;
}

.panel-inner {
  position: relative; width: 400px; height: 100%;
  overflow: hidden;
  border-left: 1px solid rgba(255,255,255,0.06);
  box-shadow: -8px 0 40px rgba(0,0,0,.5);
}

/* ── 分类菜单 ── */
.panel-menu {
  position: absolute; inset: 0;
  width: 100%;
  background: color-mix(in srgb, var(--surface) 92%, transparent);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
  display: flex; flex-direction: column; padding: 24px 14px; gap: 2px;
}
.menu-header {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 11px; color: var(--text-muted);
  text-transform: uppercase; letter-spacing: 1.5px;
  padding: 0 10px 20px; font-weight: 600;
}
.menu-close-btn {
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
  color: var(--text-dim); font-size: 11px; cursor: pointer;
  padding: 4px 10px; border-radius: 6px; transition: all .15s;
}
.menu-close-btn:hover { color: #f08090; border-color: rgba(233,69,96,0.3); background: rgba(233,69,96,0.08); }
.menu-item {
  display: flex; align-items: center; gap: 12px;
  padding: 12px 14px; border-radius: 10px;
  background: rgba(255,255,255,0.03);
  border: 1px solid rgba(255,255,255,0.05);
  color: var(--text-dim); font-size: 13px; cursor: pointer;
  text-align: left; transition: all .2s;
}
.menu-item:hover {
  background: rgba(255,255,255,0.06);
  border-color: rgba(255,255,255,0.1);
  color: var(--text);
  transform: translateX(2px);
}
.menu-item.active {
  background: rgba(255,255,255,0.06);
  border-color: rgba(255,255,255,0.12);
  color: #e8e0f0; font-weight: 600;
  box-shadow: inset 3px 0 0 var(--accent-color, var(--accent));
}
.menu-icon { font-size: 16px; width: 24px; text-align: center; flex-shrink: 0; }
.menu-label { white-space: nowrap; }
.menu-footer { margin-top: auto; }

/* ── 设置内容 ── */
.panel-content {
  position: absolute; inset: 0;
  width: 100%;
  background: color-mix(in srgb, var(--surface) 95%, transparent);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
  overflow-y: auto; display: flex; flex-direction: column;
}
.panel-content-header {
  display: flex; align-items: center; gap: 12px;
  padding: 18px 24px; font-size: 15px; font-weight: 600;
  border-bottom: 1px solid rgba(255,255,255,0.06); flex-shrink: 0;
  position: sticky; top: 0; z-index: 1;
  background: color-mix(in srgb, var(--surface) 96%, transparent);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
}
.back-btn {
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);
  color: var(--text-dim); font-size: 12px; cursor: pointer;
  padding: 5px 10px; border-radius: 6px; transition: all .15s;
}
.back-btn:hover { color: var(--text); border-color: rgba(255,255,255,0.15); background: rgba(255,255,255,0.06); }
.panel-content :deep(.setting-section) { padding: 0 24px 24px; }
.panel-content :deep(.setting-group) { padding: 16px 0; border-bottom: 1px solid rgba(255,255,255,0.04); display: flex; flex-direction: column; gap: 8px; }
.panel-content :deep(.setting-group:last-child) { border-bottom: none; }
.panel-content :deep(.sg-label) { font-size: 13px; font-weight: 600; }
.panel-content :deep(.sg-desc) { font-size: 11px; color: var(--text-muted); line-height: 1.4; }

/* ── 过渡动画 ── */
.slide-left-enter-active,
.slide-left-leave-active { transition: all .25s cubic-bezier(.16,1,.3,1); }
.slide-left-enter-from { opacity: 0; transform: translateX(-30px); }
.slide-left-leave-to { opacity: 0; transform: translateX(60px); }

.slide-right-enter-active { transition: all .25s cubic-bezier(.16,1,.3,1); }
.slide-right-leave-active { transition: all .2s ease; }
.slide-right-enter-from { opacity: 0; transform: translateX(-60px); }
.slide-right-leave-to { opacity: 0; transform: translateX(-30px); }
</style>

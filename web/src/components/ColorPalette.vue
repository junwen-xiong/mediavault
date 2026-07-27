<script setup lang="ts">
import { PALETTE } from '@/stores/theme'

const props = withDefaults(defineProps<{
  modelValue: string
  colors?: string[]
}>(), {
  colors: () => PALETTE,
})

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

function select(c: string) { emit('update:modelValue', c) }
</script>

<template>
  <div class="palette">
    <button
      v-for="c in colors" :key="c"
      :class="['swatch', { active: modelValue === c }]"
      :style="{ background: c === 'auto' ? 'transparent' : c, border: c === 'auto' ? '2px dashed rgba(255,255,255,0.3)' : undefined }"
      :title="c === 'auto' ? '跟随强调色' : ''"
      @click="select(c)"
    />
    <label class="swatch picker" :style="{ background: modelValue === 'auto' ? '#333' : modelValue }">
      <span>+</span>
      <input type="color" :value="modelValue === 'auto' ? '#333333' : modelValue" @input="select(($event.target as HTMLInputElement).value)" />
    </label>
  </div>
</template>

<style scoped>
.palette { display: flex; gap: 6px; flex-wrap: wrap; }
.swatch {
  width: 26px; height: 26px; border-radius: 6px; border: 2px solid transparent;
  cursor: pointer; transition: all .15s; padding: 0; flex-shrink: 0;
}
.swatch:hover { transform: scale(1.15); }
.swatch.active { border-color: #fff; box-shadow: 0 0 0 2px var(--accent-color, var(--accent)); }
.picker { display: flex; align-items: center; justify-content: center; border-style: dashed; border-color: var(--border-hover); position: relative; }
.picker span { color: #fff; font-size: 14px; font-weight: 700; pointer-events: none; }
.picker input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
</style>

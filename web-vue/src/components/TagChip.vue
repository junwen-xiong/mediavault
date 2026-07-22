<script setup lang="ts">
defineProps<{
  name: string
  color?: string
  active?: boolean
  removable?: boolean
}>()

const emit = defineEmits<{
  click: []
  remove: []
}>()
</script>

<template>
  <span
    :class="['tag-chip', { active }]"
    :style="color ? { borderColor: color, color } : {}"
    @click="emit('click')"
  >
    {{ name }}
    <span v-if="removable" class="tag-x" @click.stop="emit('remove')">×</span>
  </span>
</template>

<style scoped>
.tag-chip {
  display: inline-block; padding: 3px 9px; border-radius: 4px;
  font-size: 11px; cursor: pointer;
  background: transparent;
  border: 1px solid var(--text-muted);
  color: var(--text-dim);
  user-select: none; transition: all .15s;
  white-space: nowrap; line-height: 1.5;
}
.tag-chip:hover { opacity: .8; }
.tag-chip.active { font-weight: 600; }
.tag-x { cursor: pointer; opacity: .5; margin-left: 2px; font-weight: 700; }
.tag-x:hover { opacity: 1; color: #f87171; }
</style>

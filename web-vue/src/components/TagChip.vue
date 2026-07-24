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
    :style="active && color ? { borderColor: color, color, background: color + '22' } : {}"
    @click="emit('click')"
  >
    {{ name }}
    <span v-if="removable" class="tag-x" @click.stop="emit('remove')">×</span>
  </span>
</template>

<style scoped>
.tag-x { cursor: pointer; opacity: .5; margin-left: 2px; font-weight: 700; }
.tag-x:hover { opacity: 1; color: #f87171; }
</style>

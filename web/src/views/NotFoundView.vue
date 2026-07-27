<script setup lang="ts">
</script>

<template>
  <div class="nf-wrap">
    <h1>404</h1>
    <p>页面不存在</p>
    <router-link to="/">← 返回首页</router-link>
  </div>
</template>

<style scoped>
.nf-wrap { text-align: center; padding: 100px 20px; position: relative; z-index: 1; }
.nf-wrap h1 { font-size: 72px; color: var(--accent); margin: 0; }
.nf-wrap p { color: var(--text-muted); margin: 12px 0 24px; }
.nf-wrap a { color: var(--accent); text-decoration: none; font-size: 16px; }
</style>

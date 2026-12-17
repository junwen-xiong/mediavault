<script setup lang="ts">
import { ref } from 'vue'
import { loginApi } from '@/api/auth'
import { MV_BASE } from '@/api/client'

const password = ref('')
const error = ref('')
const loading = ref(false)

async function handleLogin() {
  if (!password.value) return
  loading.value = true
  error.value = ''
  try {
    const res = await loginApi(password.value)
    if (res.ok) {
      localStorage.setItem('mv_authed', '1')
      window.location.href = `${MV_BASE}/`
    } else {
      error.value = res.error || '密码错误'
    }
  } catch {
    error.value = '登录失败，请检查服务器'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <div class="logo-area">
        <div class="logo-text" style="font-size: 42px;">MediaVault</div>
        <p class="logo-sub">媒体库管理 V3</p>
      </div>
      <form @submit.prevent="handleLogin">
        <input
          v-model="password" type="password"
          placeholder="输入密码" autocomplete="current-password"
          class="pw-input" :class="{ shake: error }"
          @keyup.enter="handleLogin"
        />
        <p v-if="error" class="error-msg">{{ error }}</p>
        <button type="submit" class="login-btn" :disabled="loading">
          {{ loading ? '登录中...' : '登录' }}
        </button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  display: flex; align-items: center; justify-content: center;
  min-height: 100vh;
}
.login-card {
  position: relative; z-index: 1;
  width: 420px; max-width: 92vw;
  padding: 48px 40px 40px;
  border-radius: 20px;
  background: color-mix(in srgb, var(--surface) 75%, transparent);
  backdrop-filter: blur(24px); -webkit-backdrop-filter: blur(24px);
  border: 1px solid color-mix(in srgb, var(--accent) 20%, var(--border));
  box-shadow: 0 8px 32px rgba(0,0,0,.5), 0 0 80px color-mix(in srgb, var(--accent) 6%, transparent), inset 0 1px 0 rgba(255,255,255,0.05);
  animation: cardIn .6s cubic-bezier(.22,.61,.36,1);
}
@keyframes cardIn {
  from { opacity: 0; transform: translateY(24px) scale(.96); }
  to   { opacity: 1; transform: translateY(0) scale(1); }
}
.logo-area { text-align: center; margin-bottom: 32px; }
.logo-sub { color: var(--text-dim); font-size: 13px; margin-top: 8px; letter-spacing: 2px; }
.pw-input {
  width: 100%; padding: 14px 18px;
  background: color-mix(in srgb, var(--card) 80%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent) 25%, var(--border));
  border-radius: 10px; color: var(--text);
  font-size: 16px; text-align: center;
  outline: none; transition: all .25s;
}
.pw-input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(0,184,148,0.12), 0 0 30px rgba(0,184,148,0.06);
}
.pw-input::placeholder { color: var(--text-muted); }
.pw-input.shake { animation: shake .4s ease; border-color: var(--red); }
@keyframes shake {
  0%,100% { transform: translateX(0); }
  25%     { transform: translateX(-8px); }
  75%     { transform: translateX(8px); }
}
.error-msg { color: var(--red); font-size: 13px; text-align: center; margin-top: 10px; }
.login-btn {
  width: 100%; padding: 14px; margin-top: 20px;
  background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent) 70%, #000));
  border: none; border-radius: 10px;
  color: #fff; font-size: 15px; font-weight: 600;
  cursor: pointer; transition: all .25s;
  letter-spacing: 1px;
}
.login-btn:hover:not(:disabled) {
  box-shadow: 0 8px 24px rgba(0,184,148,0.3);
  transform: translateY(-1px);
}
.login-btn:disabled { opacity: .6; cursor: default; }
</style>

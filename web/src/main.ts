import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
// Element Plus：暗色 CSS 变量（组件本身按需引入）
import 'element-plus/theme-chalk/dark/css-vars.css'
import './style.css'
// 跨工程公用的 UI 基座：把 Element Plus 的语义变量映射到设计 token
// 位置 D:\code\_shared\ui-foundation\element-theme.css（由 vite alias @ui 指向）
import '@ui/element-theme.css'

// Element Plus 的 dark 变量挂在 html.dark 上，首屏前就加上，避免闪白
document.documentElement.classList.add('dark')

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')

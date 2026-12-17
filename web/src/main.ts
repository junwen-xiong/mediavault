import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
// Element Plus：暗色 CSS 变量（组件本身按需引入）
import 'element-plus/theme-chalk/dark/css-vars.css'
// 跨工程公用基座（web-server/components/ui-foundation）：默认 token + base + Element 映射
import '@ui/index.css'
// 本工程覆盖：调色板、字体、局部样式
import './style.css'
// 跨工程公共 UI 皮肤（web-server/components/platform/web/glass）
import '@platform/glass/glass.css'
// 公共壁纸组件样式（web-server\components\platform\web\wallpaper_engine）
import '@platform/wallpaper_engine/wallpaper.css'

// Element Plus 的 dark 变量挂在 html.dark 上，首屏前就加上，避免闪白
document.documentElement.classList.add('dark')

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')

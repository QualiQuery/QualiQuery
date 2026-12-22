import { createApp } from 'vue'

import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { resolveInitialDark } from './stores/theme'
import { applyThemeVars } from './styles/theme'
import './styles/index.css'

// 首帧前先把 --qq-* 变量落到 <html>：暗色是默认，避免白闪一帧
applyThemeVars(resolveInitialDark() ? 'dark' : 'light')

const app = createApp(App)

app.use(createPinia())
app.use(router)
app.mount('#app')

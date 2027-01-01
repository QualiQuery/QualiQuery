import { createApp } from 'vue'
import DemoPage from './pages/DemoPage.vue'
import { applyThemeVars } from './styles/theme'
import './styles/index.css'

document.documentElement.lang = new URLSearchParams(location.search).get('lang') === 'en' ? 'en' : 'zh-CN'
applyThemeVars('light')
createApp(DemoPage, { standalone: true }).mount('#app')

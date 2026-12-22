/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, unknown>, Record<string, unknown>, unknown>
  export default component
}

declare module '*.css' {
  const css: string
  export default css
}

interface ImportMetaEnv {
  /** 后端 API 基地址；留空表示同源（单端口部署 / 开发代理） */
  readonly VITE_API_BASE?: string
  /** 设为 "1" 时所有接口走 src/mock 假数据 */
  readonly VITE_USE_MOCK?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

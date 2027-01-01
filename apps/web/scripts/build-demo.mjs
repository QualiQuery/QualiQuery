// Build the same demo component for file:// and static hosting. No API server required.
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const { output } = await build({
  root,
  build: {
    write: false,
    copyPublicDir: false,
    cssCodeSplit: false,
    rollupOptions: {
      input: root + 'src/demo.ts',
      output: { format: 'iife', inlineDynamicImports: true },
    },
  },
})
const chunks = output.filter(item => item.type === 'chunk')
const css = output.filter(item => item.type === 'asset' && item.fileName.endsWith('.css'))
if (chunks.length !== 1 || css.length !== 1 || output.length !== 2) {
  throw new Error('A standalone demo requires a single script and stylesheet.')
}
const icon = await readFile(root + 'public/brand/icon.svg')
const script = chunks[0].code
  .replaceAll('/brand/icon.svg', 'data:image/svg+xml;base64,' + icon.toString('base64'))
  .replace(/<\/script/gi, '<\\/script')
const html = `<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">
<title>QualiQuery · 离线示例 / Offline demo</title>
<style>${css[0].source}</style>
</head><body><div id="app"></div>
<noscript>请启用 JavaScript 查看离线报告。Enable JavaScript to view this offline report.</noscript>
<script>${script}</script></body></html>`
await mkdir(root + 'dist-demo', { recursive: true })
await writeFile(root + 'dist-demo/index.html', html)
console.log('Built dist-demo/index.html (' + Buffer.byteLength(html) + ' bytes)')

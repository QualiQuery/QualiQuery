import { createApp } from 'vue'
import type { EntityLookupResponse } from '@/api/types'
import { downloadText } from '@/utils/export'
import OfflineReport from './OfflineReport.vue'
import styles from './offlineReport.css?inline'
import { entityTitle, markdownFilename } from './text'

/** Serialize only the rendered text and markup. No app state or executable code travels with the file. */
export function downloadHtmlReport(report: EntityLookupResponse) {
  const doc = document.implementation.createHTMLDocument('')
  doc.documentElement.lang = 'zh-CN'
  doc.title = 'QualiQuery · ' + entityTitle(report)
  const charset = doc.createElement('meta')
  charset.setAttribute('charset', 'utf-8')
  const policy = doc.createElement('meta')
  policy.httpEquiv = 'Content-Security-Policy'
  policy.content = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
  doc.head.prepend(charset, policy)
  const viewport = doc.createElement('meta')
  viewport.name = 'viewport'
  viewport.content = 'width=device-width, initial-scale=1'
  const style = doc.createElement('style')
  style.textContent = styles
  doc.head.append(viewport, style)
  const app = createApp(OfflineReport, { report })
  app.mount(doc.body)
  try {
    const html = '<!doctype html>\n' + doc.documentElement.outerHTML
    downloadText(markdownFilename(report).replace(/\.md$/, '.html'), html, 'text/html;charset=utf-8')
  } finally {
    app.unmount()
  }
}

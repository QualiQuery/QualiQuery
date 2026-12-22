const apiBase = 'http://127.0.0.1:17823'
const target = `${apiBase}/`

async function openWhenReady(): Promise<void> {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    try {
      const response = await fetch(`${apiBase}/api/health`, { cache: 'no-store' })
      if (response.ok) {
        window.location.replace(target)
        return
      }
    } catch {
      // Sidecar startup can lag behind the WebView by a couple of seconds.
    }
    await new Promise((resolve) => window.setTimeout(resolve, 500))
  }
  document.body.innerHTML = `
    <main style="font: 15px system-ui; max-width: 42rem; margin: 8vh auto; padding: 1.5rem; color: #d5e0e6; background: #10212b; border-radius: 12px">
      <h1>QualiQuery 启动超时</h1>
      <p>本地服务未能在 20 秒内启动。请关闭程序后重试；如果仍失败，请重新安装或联系项目维护者。</p>
    </main>`
}

void openWhenReady()
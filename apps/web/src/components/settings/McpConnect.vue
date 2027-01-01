<script setup lang="ts">
import { computed, ref } from 'vue'
import { NButton, NSelect, useMessage } from 'naive-ui'
import type { McpHttpStatus } from '@/api/types'
import { copyText } from '@/utils/format'

const props = defineProps<{ status?: McpHttpStatus }>()
const message = useMessage()
const client = ref('codex')
const clients = [
  { label: 'Codex', value: 'codex' },
  { label: 'Claude Code', value: 'claude-code' },
  { label: 'Cursor', value: 'cursor' },
  { label: 'VS Code', value: 'vscode' },
]
const url = computed(() => props.status?.running ? props.status.url : null)
const prompt = '请用 QualiQuery 的 quali_demo 查看虚构报告，解释为什么只有一条已核验有效。接着用 quali_plan 预览 example.com 的算法备案查询范围，到此停止，不要发起真实查询。'
const snippet = computed(() => {
  if (!url.value) return ''
  const address = url.value
  switch (client.value) {
    case 'codex': return 'codex mcp add qualiquery --url ' + address
    case 'claude-code': return 'claude mcp add --transport http qualiquery ' + address
    case 'vscode': return JSON.stringify({ servers: { qualiquery: { type: 'http', url: address } } }, null, 2)
    default: return JSON.stringify({ mcpServers: { qualiquery: { url: address } } }, null, 2)
  }
})
const configPath = computed(() => ({ cursor: '.cursor/mcp.json', vscode: '.vscode/mcp.json' })[client.value])
async function copy(value: string) {
  if (await copyText(value)) message.success('已复制')
  else message.warning('无法自动复制，请选中文字手动复制')
}
</script>

<template>
  <section class="connect" aria-labelledby="connect-title">
    <div class="line">
      <h3 id="connect-title">接入 AI 助手</h3>
      <n-select v-if="url" v-model:value="client" size="small" :options="clients" aria-label="选择 AI 客户端" />
    </div>
    <template v-if="url">
      <p v-if="configPath">合并到项目的 <code>{{ configPath }}</code>，保留其他服务器配置。</p>
      <p v-else>在本机项目目录运行下方命令。请保持 QualiQuery 运行。</p>
      <div class="sample">
        <pre>{{ snippet }}</pre>
        <n-button size="small" secondary type="primary" @click="copy(snippet)">{{ configPath ? '复制配置' : '复制命令' }}</n-button>
      </div>
      <p>地址仅供服务所在机器使用。修改端口后需更新客户端。重新加载会话，再发送下面的提示词。</p>
    </template>
    <p v-else>使用 HTTP 时请先启用下方开关并保存。已通过 stdio 接入的助手可直接试用。</p>
    <div class="sample">
      <span>{{ prompt }}</span>
      <n-button size="small" secondary @click="copy(prompt)">复制提示词</n-button>
    </div>
    <p>演示和预览都可离线完成。真实查询可能向相关公开来源发送查询词。</p>
  </section>
</template>

<style scoped>
.connect { display: grid; gap: 10px; margin: 18px 0 24px; color: var(--qq-text); }
.line, .sample { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
h3, p, pre { margin: 0; }
h3 { font-size: 16px; }
p { color: var(--qq-text-dim); font-size: 13px; }
.n-select { width: 154px; }
.sample { border: 1px solid var(--qq-border); border-radius: var(--qq-radius-sm); padding: 12px; font-size: 13px; }
pre, .sample span { white-space: pre-wrap; overflow-wrap: anywhere; min-width: 0; line-height: 1.65; }
@media (max-width: 600px) {
  .sample { flex-direction: column; align-items: flex-start; }
  .line { flex-wrap: wrap; }
}
</style>

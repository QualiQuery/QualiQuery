<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useRoute, useRouter } from 'vue-router'

import { NAlert, NButton, NCard, NForm, NFormItem, NInput, NTag, useMessage } from 'naive-ui'

import { ApiError, USE_MOCK } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'

import { ArrowForwardOutline } from '@vicons/ionicons5'

/**
 * 登录页。
 *
 * 后端未启用认证时（`/api/auth/me` → enabled:false）不设门禁：
 * 页面顶部给出说明并允许直接进入；启用认证时由路由守卫负责兜底跳转。
 *
 * 品牌位用设计侧定稿的横版锁定稿（logo-dark / logo-light 两套），
 * 不在页面里自绘任何 logo。
 */
const auth = useAuthStore()
const themeStore = useThemeStore()
const route = useRoute()
const router = useRouter()
const message = useMessage()

const username = ref('admin')
const password = ref('')
const submitting = ref(false)
const localError = ref<string | null>(null)

const logoSrc = computed(() => (themeStore.isDark ? '/brand/logo-dark.svg' : '/brand/logo-light.svg'))

function redirectTarget(): string {
  const redirect = route.query.redirect
  if (typeof redirect === 'string' && redirect.startsWith('/')) return redirect
  return '/quick'
}

async function submit(): Promise<void> {
  if (!username.value.trim()) {
    localError.value = '请输入用户名'
    return
  }
  if (!password.value) {
    localError.value = '请输入密码'
    return
  }
  submitting.value = true
  localError.value = null
  try {
    await auth.login(username.value, password.value)
    message.success('登录成功')
    await router.replace(redirectTarget())
  } catch (cause) {
    localError.value = cause instanceof ApiError ? cause.message : '登录失败，请检查账号密码'
  } finally {
    submitting.value = false
  }
}

function enterAnyway(): void {
  void router.replace('/quick')
}

onMounted(() => {
  void auth.ensureLoaded()
})
</script>

<template>
  <div class="qq-login">
    <n-card class="qq-login-card" size="small">
      <div class="qq-login-brand">
        <img class="qq-login-lockup" :src="logoSrc" alt="QualiQuery" width="300" height="82" />
      </div>

      <n-alert v-if="!auth.enabled" type="info" :show-icon="false" class="qq-login-note">
        <div class="qq-login-note-row">
          <span>后端未启用认证（GET /api/auth/me 返回 enabled=false），无需登录即可使用全部功能。</span>
          <n-button size="tiny" secondary @click="enterAnyway">直接进入</n-button>
        </div>
      </n-alert>

      <n-form class="qq-login-form">
        <n-form-item label="用户名">
          <n-input
            v-model:value="username"
            size="large"
            placeholder="admin"
            :disabled="submitting"
            @keyup.enter="submit"
          />
        </n-form-item>
        <n-form-item label="密码">
          <n-input
            v-model:value="password"
            type="password"
            size="large"
            show-password-on="click"
            placeholder="请输入密码"
            :disabled="submitting"
            @keyup.enter="submit"
          />
        </n-form-item>
      </n-form>

      <n-alert v-if="localError" type="error" :show-icon="false" class="qq-login-note">
        {{ localError }}
      </n-alert>

      <n-button type="primary" size="large" block :loading="submitting" @click="submit">
        登录
        <template #icon>
          <app-icon :icon="ArrowForwardOutline" :size="16" />
        </template>
      </n-button>

      <div class="qq-login-foot">
        <span v-if="USE_MOCK" class="qq-login-hint">Mock 模式：任意用户名 / 密码均可登录</span>
        <span v-else class="qq-login-hint">凭证由后端 config 的 auth 分组管理</span>
        <n-tag v-if="USE_MOCK" size="tiny" :bordered="false" class="qq-login-mock">MOCK</n-tag>
      </div>
    </n-card>

    <p class="qq-login-copy">
      企业资质 · 多源聚合查询 · 每个结论都带证据来源
    </p>
  </div>
</template>

<style scoped>
.qq-login {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  padding: 24px;
  background:
    radial-gradient(1100px 460px at 12% -8%, var(--qq-primary-soft), transparent 62%),
    radial-gradient(900px 420px at 92% 112%, var(--qq-accent-soft), transparent 60%),
    var(--qq-bg);
}

.qq-login-card {
  width: 100%;
  max-width: 404px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 22px 20px 20px;
  border-radius: var(--qq-radius-lg);
  box-shadow: var(--qq-shadow-lift);
}

.qq-login-brand {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2px 0 6px;
}

.qq-login-lockup {
  width: 300px;
  max-width: 100%;
  height: auto;
  display: block;
  user-select: none;
  -webkit-user-drag: none;
}

.qq-login-note {
  font-size: 12.5px;
  line-height: 1.65;
}

.qq-login-note-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.qq-login-form {
  margin-top: 0;
}

.qq-login-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.qq-login-hint {
  font-size: 11.5px;
  color: var(--qq-text-soft);
}

.qq-login-mock {
  color: var(--qq-accent);
  background: var(--qq-accent-soft);
}

.qq-login-copy {
  margin: 0;
  font-size: 11.5px;
  color: var(--qq-text-soft);
  letter-spacing: 0.2px;
}
</style>

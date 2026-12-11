<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import { isModuleReal, login, toApiError } from '@/api'
import { useAuthStore } from '@/stores/auth'

interface LoginError {
  code: string
  message: string
  next: string
}

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const account = ref('')
const password = ref('')
const submitting = ref(false)
const error = ref<LoginError | null>(null)

function describeError(code: string, message: string): LoginError {
  switch (code) {
    case 'AUTH_ACCOUNT_DISABLED':
      return {
        code,
        message: '账号已停用，请联系系统管理员',
        next: '请联系系统管理员重新启用该账号。',
      }
    case 'AUTH_INVALID_ACCOUNT':
      return { code, message: '账号或密码不正确', next: '检查账号与密码后重试。' }
    case 'EMPTY_ACCOUNT':
      return { code, message: '请输入账号', next: '填写账号后重试。' }
    case 'EMPTY_PASSWORD':
      return { code, message: '请输入密码', next: '填写密码后重试。' }
    case 'CSRF_INVALID':
      return { code, message: '安全校验已过期', next: '请重新点击登录。' }
    default:
      return { code, message, next: '重试一次；若仍失败，请刷新页面。' }
  }
}

async function submit(): Promise<void> {
  if (submitting.value) return
  error.value = null
  const value = account.value.trim()
  if (!value) {
    error.value = describeError('EMPTY_ACCOUNT', '请输入账号')
    return
  }
  if (isModuleReal('auth') && !password.value) {
    error.value = describeError('EMPTY_PASSWORD', '请输入密码')
    return
  }
  submitting.value = true
  try {
    const user = await login(value, password.value)
    auth.setSession(user)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : ''
    const target = redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : auth.defaultRoute
    await router.replace(target)
  } catch (caught) {
    const apiError = toApiError(caught)
    error.value = describeError(apiError.code, apiError.message)
  } finally {
    submitting.value = false
  }
}

/**
 * DemoTools contract: external demo tooling hands the login screen an account
 * through this window event instead of the screen drawing its own demo picker.
 * Accepts a bare account string or { accountId | account | username, password? }.
 */
function onDemoLoginAccount(event: Event): void {
  const detail = (event as CustomEvent<unknown>).detail
  const source =
    detail && typeof detail === 'object' ? (detail as Record<string, unknown>) : null
  const raw =
    typeof detail === 'string'
      ? detail
      : (source?.accountId ?? source?.account ?? source?.username ?? '')
  const value = String(raw).trim()
  if (!value) return
  const nextPassword = source?.password
  account.value = value
  password.value = typeof nextPassword === 'string' ? nextPassword : ''
  error.value = null
}

onMounted(() => {
  window.addEventListener('gf:demo-login-account', onDemoLoginAccount)
})

onBeforeUnmount(() => {
  window.removeEventListener('gf:demo-login-account', onDemoLoginAccount)
})
</script>

<template>
  <!-- data-screen is the invisible screenshot contract; the UI stays clean. -->
  <div class="login" data-ready="true" data-screen="P0">
    <div class="login__inner">
      <section class="login__card" aria-labelledby="login-title">
        <header class="login__brand">
          <div class="login__brand-row">
            <span class="login__mark" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <circle cx="12" cy="12" r="8.2" />
                <circle cx="12" cy="12" r="3.4" />
                <path d="M12 3.8v4.8M20.2 12h-4.8M12 20.2v-4.8M3.8 12h4.8" />
              </svg>
            </span>
            <div class="login__brand-text">
              <p class="login__name">GearFlow</p>
              <p class="login__tagline">媒体团队设备借用与项目调度</p>
            </div>
          </div>
        </header>

        <form class="login__form" data-testid="login-form" @submit.prevent="submit">
          <h1 id="login-title" class="login__title">登录</h1>

          <p v-if="error" class="login__error" role="alert">
            <AppIcon name="alert" :size="16" />
            <span class="login__error-body">
              <strong>{{ error.message }}</strong>
              <span class="login__error-next">{{ error.next }}</span>
            </span>
          </p>

          <div class="gf-field">
            <label class="gf-label" for="login-account">账号</label>
            <input
              id="login-account"
              v-model="account"
              class="gf-input"
              type="text"
              name="username"
              autocomplete="username"
              placeholder="请输入账号"
              spellcheck="false"
            />
          </div>

          <div class="gf-field">
            <label class="gf-label" for="login-password">密码</label>
            <input
              id="login-password"
              v-model="password"
              class="gf-input"
              type="password"
              name="password"
              autocomplete="current-password"
              placeholder="请输入密码"
            />
          </div>

          <button
            type="submit"
            class="gf-btn gf-btn--primary gf-btn--block login__submit"
            data-testid="login-submit"
            :disabled="submitting"
          >
            <AppIcon v-if="!submitting" name="arrow-right" :size="16" />
            {{ submitting ? '登录中…' : '登录' }}
          </button>
        </form>
      </section>
    </div>
  </div>
</template>

<style scoped>
.login {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  padding: var(--gf-space-3xl) var(--gf-space-lg);
  background-color: var(--gf-color-canvas);
}

.login__inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--gf-space-lg);
  width: 100%;
  max-width: 440px;
}

.login__card {
  width: 100%;
  overflow: hidden;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
}

.login__brand {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg) var(--gf-space-xl);
  background-color: var(--gf-color-surface-dark);
  color: var(--gf-color-ink-inverse);
}

.login__brand-row {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
}

.login__mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-primary);
  color: var(--gf-color-ink-inverse);
}

.login__brand-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.login__name {
  font-size: var(--gf-text-display);
  line-height: 1.15;
  font-weight: var(--gf-weight-semibold);
  letter-spacing: -0.01em;
}

.login__tagline {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-inverse-muted);
}

.login__form {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  padding: var(--gf-space-xl);
}

.login__title {
  font-size: var(--gf-text-display);
  line-height: var(--gf-leading-display);
  letter-spacing: var(--gf-tracking-display);
}

.login__error {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.login__error-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.login__error-next {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.login__submit {
  margin-top: var(--gf-space-xs);
}

@media (max-width: 768px) {
  .login {
    align-items: flex-start;
    padding: var(--gf-space-lg) var(--gf-space-md) var(--gf-space-3xl);
  }

  .login__brand,
  .login__form {
    padding: var(--gf-space-lg);
  }
}
</style>

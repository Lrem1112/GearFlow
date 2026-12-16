<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'

import { isDemoToolsEnabled } from './api/config'
import AppShell from './components/AppShell.vue'
import StatePanel from './components/StatePanel.vue'
import DemoTools from './components/demo/DemoTools.vue'
import { useAuthStore } from './stores/auth'
import { useUiStore } from './stores/ui'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()

const retryingBootstrap = ref(false)
const showBootstrapError = computed(() => Boolean(auth.bootstrapError) && route.name !== 'login')
const bootstrapReason = computed(() => {
  const error = auth.bootstrapError
  if (!error) return ''
  // 网络层失败没有 HTTP 状态码，message 是底层英文错误（如 Failed to fetch），统一改为中文提示。
  return error.status ? error.message : '网络连接异常或后端服务未启动，请检查后重试。'
})
const showShell = computed(
  () => auth.isAuthenticated && !auth.bootstrapError && route.name !== 'login',
)
const showDemoTools = computed(() => isDemoToolsEnabled() && !ui.cleanMode)

watch(
  () => route.query.clean,
  (value) => {
    ui.setCleanMode(value === '1')
  },
  { immediate: true },
)

function focusMain(): void {
  document.getElementById('main')?.focus()
}

async function retryBootstrap(): Promise<void> {
  if (retryingBootstrap.value) return
  retryingBootstrap.value = true
  try {
    await auth.bootstrapSession(true)
    if (auth.bootstrapError) return
    if (!auth.isAuthenticated) {
      const target =
        route.name === 'root' || route.name === 'not-found'
          ? { name: 'login' }
          : { name: 'login', query: { redirect: route.fullPath } }
      await router.replace(target)
      return
    }
    const roles = route.meta.roles
    const roleAllowed = !roles || !auth.role || roles.includes(auth.role)
    if (route.name === 'root' || route.name === 'not-found' || !roleAllowed) {
      await router.replace(auth.defaultRoute)
    }
  } finally {
    retryingBootstrap.value = false
  }
}
</script>

<template>
  <a class="gf-skip-link" href="#main" @click.prevent="focusMain">跳到主内容</a>

  <div class="app-shell">
    <AppShell v-if="showShell" />
    <main id="main" class="app-main" tabindex="-1">
      <div v-if="showBootstrapError" class="gf-page">
        <StatePanel
          variant="error"
          title="无法连接服务"
          :reason="bootstrapReason"
          next="确认后端服务恢复后点击「重试」，当前页面路径会保留。"
          :retry-label="retryingBootstrap ? '正在重试…' : '重试'"
          @retry="retryBootstrap"
        />
      </div>
      <RouterView v-else />
    </main>
  </div>

  <!-- Demo tools sit outside the shell so the login screen gets them too.
       ?clean=1 outranks everything: no tab, no restore control, no trace. -->
  <DemoTools v-if="showDemoTools" />
</template>

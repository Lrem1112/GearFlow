<script setup lang="ts">
import { computed, watch } from 'vue'
import { RouterView, useRoute } from 'vue-router'

import { isDemoToolsEnabled } from './api/config'
import AppShell from './components/AppShell.vue'
import DemoTools from './components/demo/DemoTools.vue'
import { useAuthStore } from './stores/auth'
import { useUiStore } from './stores/ui'

const route = useRoute()
const auth = useAuthStore()
const ui = useUiStore()

const showShell = computed(() => auth.isAuthenticated && route.name !== 'login')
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
</script>

<template>
  <a class="gf-skip-link" href="#main" @click.prevent="focusMain">跳到主内容</a>

  <div class="app-shell">
    <AppShell v-if="showShell" />
    <main id="main" class="app-main" tabindex="-1">
      <RouterView />
    </main>
  </div>

  <!-- Demo tools sit outside the shell so the login screen gets them too.
       ?clean=1 outranks everything: no tab, no restore control, no trace. -->
  <DemoTools v-if="showDemoTools" />
</template>

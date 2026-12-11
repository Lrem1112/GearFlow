<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import AppIcon from './AppIcon.vue'
import Drawer from './Drawer.vue'
import InboxDrawer from './InboxDrawer.vue'
import { isModuleReal, listInbox } from '@/api'
import { useDemoSession } from '@/composables/useDemoSession'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useDataStore } from '@/stores/data'
import { useUiStore } from '@/stores/ui'
import { SYSTEM_ROLE_LABELS } from '@/types/labels'

interface NavLink {
  kind: 'link'
  label: string
  to: string
  /** Group the page belongs to, shown as the header breadcrumb prefix. */
  section?: string
}

interface NavGroup {
  kind: 'group'
  label: string
}

interface NavRule {
  kind: 'rule'
}

type NavNode = NavLink | NavGroup | NavRule

const auth = useAuthStore()
const business = useDataStore()
const ui = useUiStore()
const route = useRoute()
const { signOut } = useDemoSession()

/**
 * Project-scoped manager tools open the reference project, so the operator never
 * has to type ?project=PRJ-0001 by hand to reach approval / inspection / handover.
 */
const scopeProject = computed(() => business.projects[0]?.project_id ?? 'PRJ-0001')

const navNodes = computed<NavNode[]>(() => {
  switch (auth.role) {
    case 'system_admin':
      return [{ kind: 'link', label: '账号与角色', to: '/admin/users' }]
    case 'member':
      return [
        { kind: 'link', label: '项目', to: '/projects' },
        { kind: 'link', label: '立项填报', to: '/projects/new' },
      ]
    case 'equipment_manager':
      return [
        { kind: 'link', label: '总览', to: '/admin/dashboard' },
        { kind: 'link', label: '项目', to: '/projects' },
        { kind: 'link', label: '立项填报', to: '/projects/new' },
        { kind: 'rule' },
        { kind: 'group', label: '设备库' },
        { kind: 'link', label: '资产台账', to: '/admin/assets', section: '设备库' },
        { kind: 'rule' },
        {
          kind: 'link',
          label: '项目审批',
          to: '/admin/review?project=' + scopeProject.value,
          section: '项目',
        },
        {
          kind: 'link',
          label: '归还验收',
          to: '/admin/inspect?project=' + scopeProject.value,
          section: '项目',
        },
        {
          kind: 'link',
          label: '交接台',
          to: '/admin/handover?project=' + scopeProject.value,
          section: '项目',
        },
      ]
    default:
      return []
  }
})

const navLinks = computed(() =>
  navNodes.value.filter((node): node is NavLink => node.kind === 'link'),
)

const activeLink = computed<NavLink | null>(() => {
  const path = route.path
  const matches = navLinks.value
    .map((link) => ({ link, base: link.to.split('?')[0] }))
    .filter(({ base }) => path === base || path.startsWith(base + '/'))
    .sort((a, b) => b.base.length - a.base.length)
  return matches[0]?.link ?? null
})

/** Header context: the nav section plus the page currently open. */
const context = computed(() => {
  const link = activeLink.value
  if (!link) return { section: '', page: String(route.meta.title ?? '') }
  const base = link.to.split('?')[0]
  return {
    section: link.section ?? '',
    page: route.path === base ? link.label : String(route.meta.title ?? link.label),
  }
})

const roleLabel = computed(() => (auth.role ? SYSTEM_ROLE_LABELS[auth.role] : ''))
const userName = computed(() => auth.currentUser?.display_name ?? '')

const { data: inboxData, load: loadInbox } = useResource(listInbox)
const pendingCount = computed(
  () => (inboxData.value ?? []).filter((item) => item.status === 'pending').length,
)
const inboxLabel = computed(() => '收件箱，' + pendingCount.value + ' 条待确认')

/**
 * The header clock is the only place a date is shown (05 A.1). It follows the
 * demo clock when 「跟随真实日期」 is off, and refreshes itself across midnight.
 */
const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const clockTick = ref(0)
let clockTimer: number | undefined
onMounted(() => {
  clockTimer = window.setInterval(() => {
    clockTick.value += 1
  }, 60_000)
})
onBeforeUnmount(() => {
  if (clockTimer) window.clearInterval(clockTimer)
})
const todayIso = computed(() => {
  clockTick.value
  if (!ui.followRealToday) return ui.today
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
})
const todayLabel = computed(() => {
  const [year, month, day] = todayIso.value.split('-').map(Number)
  const weekday = new Date(year ?? 2026, (month ?? 1) - 1, day ?? 1).getDay()
  return todayIso.value + ' ' + (WEEKDAYS[weekday] ?? '')
})

const inboxSignature = computed(() =>
  business.inboxItems.map((item) => item.inbox_id + ':' + item.status).join('|'),
)

watch(inboxSignature, () => {
  if (!isModuleReal('inbox')) void loadInbox()
})

watch(
  () => route.fullPath,
  () => {
    if (isModuleReal('inbox')) void loadInbox()
  },
)

watch(
  () => ui.inboxOpen,
  (open, previous) => {
    if (previous && !open && isModuleReal('inbox')) void loadInbox()
  },
)

const inboxOpen = computed({
  get: () => ui.inboxOpen,
  set: (value: boolean) => {
    if (value) ui.openInbox()
    else ui.closeInbox()
  },
})

const navOpen = ref(false)
watch(
  () => route.fullPath,
  () => {
    navOpen.value = false
  },
)

const signingOut = ref(false)
const signOutLabel = computed(() => '退出登录（' + userName.value + '）')

async function onSignOut(): Promise<void> {
  if (signingOut.value) return
  signingOut.value = true
  try {
    await signOut()
  } finally {
    signingOut.value = false
  }
}

/**
 * The shell paints fixed chrome; #main stays the only scroll container and
 * reserves that chrome through the global rule in the second style block.
 * App.vue keeps AppShell and #main as siblings of .app-shell.
 */
const SHELL_CLASS = 'gf-has-shell'
document.documentElement.classList.add(SHELL_CLASS)
onBeforeUnmount(() => {
  document.documentElement.classList.remove(SHELL_CLASS)
})
</script>

<template>
  <aside class="side" aria-label="全局导航">
    <RouterLink to="/" class="side__brand" aria-label="GearFlow 首页">
      <span class="side__wordmark">GearFlow</span>
    </RouterLink>

    <nav class="side__nav" aria-label="主导航">
      <template v-for="(node, index) in navNodes" :key="index">
        <hr v-if="node.kind === 'rule'" class="side__rule" />
        <p v-else-if="node.kind === 'group'" class="side__group">{{ node.label }}</p>
        <RouterLink
          v-else
          :to="node.to"
          class="side__link"
          :class="{ 'is-active': activeLink === node }"
          :aria-current="activeLink === node ? 'page' : undefined"
        >
          {{ node.label }}
        </RouterLink>
      </template>
    </nav>

    <div class="side__identity">
      <span class="side__avatar" aria-hidden="true">{{ auth.initials }}</span>
      <span class="side__who">
        <span class="side__name">{{ userName }}</span>
        <span class="side__role">{{ roleLabel }}</span>
      </span>
      <button
        type="button"
        class="side__signout"
        data-testid="logout"
        :disabled="signingOut"
        :aria-label="signOutLabel"
        @click="onSignOut"
      >
        退出
      </button>
    </div>
  </aside>

  <header class="top">
    <button
      type="button"
      class="top__menu"
      aria-label="打开导航"
      :aria-expanded="navOpen"
      aria-controls="shell-nav-drawer"
      @click="navOpen = true"
    >
      <AppIcon name="menu" :size="20" />
    </button>

    <p class="top__crumb">
      <span class="gf-visually-hidden">当前位置：</span>
      <template v-if="context.section">
        <span class="top__section">{{ context.section }}</span>
        <span class="top__sep" aria-hidden="true">/</span>
      </template>
      <span class="top__page">{{ context.page }}</span>
    </p>

    <div class="top__tools">
      <time class="top__today" :datetime="todayIso">{{ todayLabel }}</time>
      <button
        type="button"
        class="top__bell"
        data-testid="inbox-bell"
        :aria-label="inboxLabel"
        @click="ui.openInbox()"
      >
        <AppIcon name="bell" :size="18" />
        <span v-if="pendingCount > 0" class="top__badge gf-num">
          {{ pendingCount > 99 ? '99+' : pendingCount }}
        </span>
      </button>
    </div>
  </header>

  <InboxDrawer v-model="inboxOpen" />

  <Drawer id="shell-nav-drawer" v-model="navOpen" side="left" title="导航" width="280px">
    <nav class="drawer-nav" aria-label="主导航">
      <template v-for="(node, index) in navNodes" :key="index">
        <hr v-if="node.kind === 'rule'" class="side__rule" />
        <p v-else-if="node.kind === 'group'" class="side__group">{{ node.label }}</p>
        <RouterLink
          v-else
          :to="node.to"
          class="side__link"
          :class="{ 'is-active': activeLink === node }"
          :aria-current="activeLink === node ? 'page' : undefined"
        >
          {{ node.label }}
        </RouterLink>
      </template>
    </nav>

    <template #footer>
      <span class="drawer-who">
        <span class="side__avatar" aria-hidden="true">{{ auth.initials }}</span>
        <span class="side__who">
          <span class="side__name">{{ userName }}</span>
          <span class="side__role">{{ roleLabel }}</span>
        </span>
      </span>
      <button
        type="button"
        class="gf-btn"
        :disabled="signingOut"
        :aria-label="signOutLabel"
        @click="onSignOut"
      >
        退出
      </button>
    </template>
  </Drawer>
</template>

<style scoped>
.side {
  position: fixed;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: var(--gf-z-nav);
  display: flex;
  flex-direction: column;
  width: var(--gf-shell-sidebar, 240px);
  background-color: var(--gf-color-surface);
  border-right: var(--gf-border-width) solid var(--gf-color-hairline);
}

.side__brand {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
  height: var(--gf-shell-topbar, 64px);
  padding: 0 var(--gf-space-lg);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  color: var(--gf-color-ink);
  text-decoration: none;
}

.side__wordmark {
  font-size: var(--gf-text-display);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: -0.02em;
  transition: color var(--gf-duration-fast) var(--gf-ease-out);
}

.side__brand:hover .side__wordmark {
  color: var(--gf-color-primary-ink);
}

.side__nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: var(--gf-space-md) var(--gf-space-sm);
}

.side__rule {
  flex: none;
  height: 0;
  margin: var(--gf-space-md) var(--gf-space-sm);
  border: 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.side__group {
  padding: var(--gf-space-sm) var(--gf-space-md) var(--gf-space-xs);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
}

.side__link {
  position: relative;
  display: flex;
  align-items: center;
  min-height: 40px;
  padding: 0 var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-medium);
  text-decoration: none;
  transition: background-color var(--gf-duration-fast) var(--gf-ease-out),
    color var(--gf-duration-fast) var(--gf-ease-out);
}

.side__link:hover {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.side__link.is-active {
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-semibold);
}

.side__link.is-active::before {
  content: '';
  position: absolute;
  top: 50%;
  left: 0;
  width: 2px;
  height: 22px;
  transform: translateY(-50%);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-primary);
}

.side__identity {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex: none;
  padding: var(--gf-space-md) var(--gf-space-lg);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.side__avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 32px;
  height: 32px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
}

.side__who {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-width: 0;
}

.side__name {
  overflow: hidden;
  color: var(--gf-color-ink);
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.side__role {
  overflow: hidden;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.side__signout {
  flex: none;
  min-height: var(--gf-control-height-sm);
  padding: 0 var(--gf-space-sm);
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
  transition: background-color var(--gf-duration-fast) var(--gf-ease-out),
    color var(--gf-duration-fast) var(--gf-ease-out);
}

.side__signout:hover:not(:disabled) {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.side__signout:disabled {
  opacity: 0.5;
}

.top {
  position: fixed;
  top: 0;
  right: 0;
  left: var(--gf-shell-sidebar, 240px);
  z-index: var(--gf-z-nav);
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  height: var(--gf-shell-topbar, 64px);
  padding: 0 var(--gf-space-xl);
  background-color: var(--gf-color-surface);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.top__menu {
  display: none;
  align-items: center;
  justify-content: center;
  flex: none;
  width: var(--gf-control-height-touch);
  height: var(--gf-control-height-touch);
  margin-left: calc(-1 * var(--gf-space-md));
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
}

.top__menu:hover {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.top__crumb {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-sm);
  min-width: 0;
  font-size: var(--gf-text-body);
}

.top__section {
  flex: none;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  white-space: nowrap;
}

.top__sep {
  flex: none;
  color: var(--gf-color-ink-muted);
}

.top__page {
  overflow: hidden;
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-semibold);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.top__tools {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  margin-left: auto;
}

.top__today {
  flex: none;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.top__bell {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height);
  height: var(--gf-control-height);
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  transition: background-color var(--gf-duration-fast) var(--gf-ease-out),
    color var(--gf-duration-fast) var(--gf-ease-out);
}

.top__bell:hover {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.top__badge {
  position: absolute;
  top: -3px;
  right: -3px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-danger);
  color: var(--gf-color-ink-inverse);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  line-height: 1;
}

.drawer-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.drawer-nav .side__link {
  min-height: var(--gf-control-height-touch);
}

.drawer-nav .side__rule {
  margin: var(--gf-space-md) 0;
}

.drawer-nav .side__group {
  padding-left: var(--gf-space-md);
}

.drawer-who {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  min-width: 0;
}

@media (max-width: 768px) {
  .side {
    display: none;
  }

  .top {
    left: 0;
    padding: 0 var(--gf-space-md);
  }

  .top__menu {
    display: inline-flex;
  }

  .top__today {
    display: none;
  }

  .top__bell {
    width: var(--gf-control-height-touch);
    height: var(--gf-control-height-touch);
  }
}
</style>

<style>
/* Shell layout contract: AppShell paints fixed chrome, so #main — still the
   single scroll container — reserves the chrome's space. This only matches while
   App.vue keeps AppShell and #main as siblings of .app-shell. */
.gf-has-shell {
  --gf-shell-sidebar: 240px;
  --gf-shell-topbar: 64px;
}

.gf-has-shell .app-shell > #main {
  margin-top: var(--gf-shell-topbar);
  margin-left: var(--gf-shell-sidebar);
}

@media (max-width: 768px) {
  .gf-has-shell .app-shell > #main {
    margin-left: 0;
  }
}
</style>

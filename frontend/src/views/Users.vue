<script setup lang="ts">
import { computed, ref } from 'vue'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import TableRegion from '@/components/static/TableRegion.vue'
import { createAccount, listSystemAccounts, toApiError, updateAccount } from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type { SystemRole, User } from '@/types/entities'
import { SYSTEM_ROLE_LABELS } from '@/types/labels'
import { formatDateTime } from '@/utils/format'

const ROLE_ORDER: SystemRole[] = ['system_admin', 'equipment_manager', 'member']

const auth = useAuthStore()
const ui = useUiStore()
const resource = useResource(listSystemAccounts)

const view = computed(() => resource.data.value ?? [])
const forcedEmpty = computed(() => ui.mode === 'empty')
const isForbidden = computed(() => {
  const code = resource.error.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN'
})
const isEmpty = computed(
  () => forcedEmpty.value || (resource.data.value !== null && view.value.length === 0),
)

const awaiting = computed(() => resource.pending.value && resource.data.value === null)

const enabledCount = computed(() => view.value.filter((user) => user.enabled).length)
const disabledCount = computed(() => view.value.length - enabledCount.value)

function lastLoginLabel(value: string | null): string {
  if (!value) return '从未登录'
  return formatDateTime(value)
}

function isSelf(user: User): boolean {
  return auth.currentUser?.user_id === user.user_id
}

const drawerMode = ref<'create' | 'edit' | null>(null)
const activeUser = ref<User | null>(null)

const formAccount = ref('')
const formName = ref('')
const formRole = ref<SystemRole>('member')
const formPassword = ref('')
const formEnabled = ref(true)

const submitting = ref(false)
const submitError = ref('')

const drawerOpen = computed({
  get: () => drawerMode.value !== null,
  set: (value: boolean) => {
    if (!value) {
      drawerMode.value = null
      activeUser.value = null
      submitError.value = ''
    }
  },
})

const drawerTitle = computed(() =>
  drawerMode.value === 'create' ? '创建账号' : '编辑账号',
)
const drawerDesc = computed(() => {
  const user = activeUser.value
  if (drawerMode.value !== 'edit' || !user) return ''
  if (!user.last_login_at) return `${user.user_id} · 从未登录`
  return `${user.user_id} · 最近登录 ${lastLoginLabel(user.last_login_at)}`
})
const selfEditing = computed(() => (activeUser.value ? isSelf(activeUser.value) : false))

function openCreate(): void {
  drawerMode.value = 'create'
  activeUser.value = null
  formAccount.value = ''
  formName.value = ''
  formRole.value = 'member'
  formPassword.value = ''
  formEnabled.value = true
  submitError.value = ''
}

function openEdit(user: User): void {
  drawerMode.value = 'edit'
  activeUser.value = user
  formAccount.value = user.account
  formName.value = user.display_name
  formRole.value = user.system_role
  formPassword.value = ''
  formEnabled.value = user.enabled
  submitError.value = ''
}

async function submit(): Promise<void> {
  const mode = drawerMode.value
  if (submitting.value || !mode) return
  submitting.value = true
  submitError.value = ''
  try {
    if (mode === 'create') {
      await createAccount({
        account: formAccount.value,
        display_name: formName.value,
        system_role: formRole.value,
        password: formPassword.value,
      })
    } else if (activeUser.value) {
      await updateAccount(activeUser.value.user_id, {
        account: formAccount.value,
        display_name: formName.value,
        system_role: formRole.value,
        enabled: formEnabled.value,
        ...(formPassword.value ? { password: formPassword.value } : {}),
      })
    }
    drawerOpen.value = false
    await resource.load()
  } catch (caught) {
    submitError.value = toApiError(caught).message
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="gf-page users" :data-ready="resource.ready.value ? 'true' : 'false'" data-screen="P10">
    <header class="users__head">
      <div class="users__titles">
        <h1 class="gf-display">账号与角色管理</h1>
        <p class="users__sub">
          <span class="gf-num">{{ resource.data.value ? view.length : '—' }}</span> 个账号 ·
          <span class="gf-num">{{ enabledCount }}</span> 启用 /
          <span class="gf-num">{{ disabledCount }}</span> 停用
        </p>
      </div>
      <div class="users__actions">
        <button type="button" class="gf-btn gf-btn--primary users__create" @click="openCreate">
          <AppIcon name="plus" :size="14" />
          创建账号
        </button>
      </div>
    </header>

    <StatePanel v-if="resource.skeleton.value" variant="loading" :rows="6" />

    <div v-else-if="awaiting" class="page-pending" aria-hidden="true" />

    <StatePanel
      v-else-if="isForbidden"
      variant="forbidden"
      reason="账号与角色管理只对系统管理员开放；设备库管理员与普通成员看不到入口。"
      next="请使用具备该权限的账号登录，或联系系统管理员开通。"
      :show-retry="false"
    />

    <StatePanel
      v-else-if="resource.error.value"
      variant="error"
      :reason="resource.error.value.message"
      next="重试一次；若仍失败，请稍后再试或联系系统管理员。"
      @retry="resource.retry()"
    />

    <StatePanel
      v-else-if="isEmpty"
      variant="empty"
      title="还没有账号"
      reason="账号表为空：系统还没有任何可登录的账号。"
      next="点击右上角「创建账号」添加第一个账号。"
      :show-retry="false"
    />

    <template v-else>
      <section class="users__card" aria-labelledby="users-table-title">
        <header class="users__card-head">
          <h2 id="users-table-title" class="gf-section-title">账号列表</h2>
        </header>

        <TableRegion label="账号列表" flat>
          <table class="gf-table users__table">
            <colgroup>
              <col style="width: 120px" />
              <col style="width: 140px" />
              <col style="width: 160px" />
              <col style="width: 96px" />
              <col style="width: 160px" />
              <col style="width: 96px" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">账号</th>
                <th scope="col">姓名</th>
                <th scope="col">全局角色</th>
                <th scope="col">状态</th>
                <th scope="col">最近登录</th>
                <th scope="col" class="users__th-ops">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="user in view"
                :key="user.user_id"
                :class="{ 'is-disabled': !user.enabled }"
              >
                <td>
                  <button type="button" class="users__account" @click="openEdit(user)">
                    {{ user.account }}
                  </button>
                </td>
                <td>
                  <span class="users__name">{{ user.display_name }}</span>
                  <span v-if="isSelf(user)" class="users__self">当前登录</span>
                </td>
                <td>
                  <span class="users__role">{{ SYSTEM_ROLE_LABELS[user.system_role] }}</span>
                </td>
                <td>
                  <StatusBadge
                    :tone="user.enabled ? 'success' : 'neutral'"
                    :label="user.enabled ? '启用' : '停用'"
                    dot
                    size="sm"
                  />
                </td>
                <td class="gf-mono users__login">{{ lastLoginLabel(user.last_login_at) }}</td>
                <td class="users__ops">
                  <button type="button" class="gf-btn gf-btn--sm" @click="openEdit(user)">
                    编辑
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </TableRegion>
      </section>

      <details class="users__card users__roles-details">
        <summary class="users__roles-summary">
          <h2 class="gf-section-title">全局角色说明</h2>
          <span class="users__roles-hint users__roles-hint--closed">点击展开各角色模块范围与权限边界</span>
          <span class="users__roles-hint users__roles-hint--open">点击收起角色权限说明</span>
          <AppIcon name="chevron-down" :size="16" class="users__roles-chevron" />
        </summary>

        <TableRegion label="全局角色说明表" flat>
          <table class="gf-table users__table users__roles-table">
            <thead>
              <tr>
                <th scope="col">全局角色</th>
                <th scope="col">可访问模块</th>
                <th scope="col">与借还闭环的关系</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">系统管理员</th>
                <td>账号与角色管理</td>
                <td>不介入借还业务流，不自动获得审批、出库、验收权限</td>
              </tr>
              <tr>
                <th scope="row">设备库管理员</th>
                <td>总览、资产台账、项目审批、归还验收、交接</td>
                <td>台账全生命周期、整单审批与实例调配、定损留证、维修完成与报废登记</td>
              </tr>
              <tr>
                <th scope="row">普通成员</th>
                <td>项目工作台与立项填报</td>
                <td>创建项目、申请设备；可被指定为项目设备负责人，确认调配与申请归还</td>
              </tr>
            </tbody>
          </table>
        </TableRegion>
      </details>
    </template>

    <Drawer v-model="drawerOpen" :title="drawerTitle" :description="drawerDesc" width="520px">
      <form id="account-form" class="account" :aria-busy="submitting" @submit.prevent="submit">
        <div class="gf-field">
          <label class="gf-label" for="account-login">账号</label>
          <input
            id="account-login"
            v-model="formAccount"
            class="gf-input gf-mono"
            type="text"
            autocomplete="off"
            spellcheck="false"
            placeholder="例如 chen"
          />
        </div>

        <div class="gf-field">
          <label class="gf-label" for="account-name">姓名</label>
          <input
            id="account-name"
            v-model="formName"
            class="gf-input"
            type="text"
            autocomplete="off"
            placeholder="例如 陈负责"
          />
        </div>

        <div class="gf-field">
          <label class="gf-label" for="account-role">全局角色</label>
          <select id="account-role" v-model="formRole" class="gf-select">
            <option v-for="role in ROLE_ORDER" :key="role" :value="role">
              {{ SYSTEM_ROLE_LABELS[role] }}
            </option>
          </select>
        </div>

        <div class="gf-field">
          <label class="gf-label" for="account-password">
            {{ drawerMode === 'create' ? '初始密码' : '重置密码（留空则不修改）' }}
          </label>
          <input
            id="account-password"
            v-model="formPassword"
            class="gf-input"
            type="password"
            autocomplete="new-password"
            :placeholder="drawerMode === 'create' ? '至少 8 位' : '留空保持原密码，填写则至少 8 位'"
          />
        </div>

        <div v-if="drawerMode === 'edit'" class="gf-field">
          <label class="gf-label" for="account-status">状态</label>
          <select id="account-status" v-model="formEnabled" class="gf-select" :disabled="selfEditing">
            <option :value="true">启用</option>
            <option :value="false">停用</option>
          </select>
          <p v-if="selfEditing" class="account__warn">
            不能停用当前登录账号：请先用另一个系统管理员账号登录后再操作。
          </p>
        </div>

        <p v-if="submitError" class="account__error" role="alert">{{ submitError }}</p>
      </form>

      <template #footer>
        <button type="button" class="gf-btn gf-btn--sm" @click="drawerOpen = false">关闭</button>
        <button type="submit" form="account-form" class="gf-btn gf-btn--primary" :disabled="submitting">
          {{ submitting ? '保存中…' : drawerMode === 'create' ? '创建账号' : '保存变更' }}
        </button>
      </template>
    </Drawer>
  </div>
</template>

<style scoped>
.users {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.page-pending {
  min-height: 240px;
}

.users__head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  flex-wrap: wrap;
}

.users__titles {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.users__sub {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.users__sub .gf-num {
  color: var(--gf-color-ink);
}

.users__card {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
}

.users__card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.users__table tr.is-disabled td {
  color: var(--gf-color-ink-secondary);
}

.users__th-ops {
  text-align: center;
  white-space: nowrap;
}

.users__ops {
  text-align: right;
  white-space: nowrap;
}

.users__account {
  padding: 0;
  border: 0;
  background: none;
  color: var(--gf-color-ink);
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-code);
  font-variant-numeric: tabular-nums;
  text-decoration: underline;
  text-decoration-color: var(--gf-color-hairline-strong);
  text-underline-offset: 0.24em;
}

.users__account:hover {
  color: var(--gf-color-primary-ink);
  text-decoration-color: currentColor;
}

.users__name {
  color: var(--gf-color-ink);
}

.users__self {
  margin-left: var(--gf-space-sm);
  padding: 2px 6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
  font-size: var(--gf-text-badge);
}

.users__role {
  color: var(--gf-color-ink);
}

.users__table tbody th {
  background-color: transparent;
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-medium);
  white-space: nowrap;
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.users__table tbody tr:last-child th {
  border-bottom: 0;
}

.users__login {
  color: var(--gf-color-ink-secondary);
  white-space: nowrap;
}

/* The module list is one enumerable phrase ("总览、资产台账、…、交接"). Letting it
   wrap leaves the final character alone on a second line, so the column takes its
   content width and the region scrolls on narrow screens instead. */
.users__roles-table td:nth-child(2) {
  white-space: nowrap;
}

.users__roles-table td:nth-child(3) {
  min-width: 280px;
}

.users__roles-details {
  gap: var(--gf-space-md);
}

.users__roles-summary {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  cursor: pointer;
  list-style: none;
}

.users__roles-summary::-webkit-details-marker {
  display: none;
}

.users__roles-hint {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.users__roles-hint--open {
  display: none;
}

.users__roles-details[open] .users__roles-hint--closed {
  display: none;
}

.users__roles-details[open] .users__roles-hint--open {
  display: inline;
}

.users__roles-chevron {
  margin-left: auto;
  color: var(--gf-color-ink-secondary);
  transition: transform var(--gf-duration-fast) var(--gf-ease-out);
}

.users__roles-details[open] .users__roles-chevron {
  transform: rotate(180deg);
}

/* ---------- Drawer ---------- */

.account {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.account select:disabled {
  background-color: var(--gf-color-surface-soft);
  border-color: var(--gf-color-hairline);
  color: var(--gf-color-ink-muted);
  cursor: not-allowed;
}

.account__warn {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-badge);
  line-height: 1.5;
}

.account__error {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-danger);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
  line-height: 1.45;
}

@media (max-width: 768px) {
  .users__create {
    display: none;
  }

  /* The account code opens the edit drawer; it becomes a 44px finger target. */
  .users__account {
    display: inline-flex;
    align-items: center;
    min-height: var(--gf-control-height-touch);
  }

  /* Six fixed columns cannot share a 358px phone width without breaking Chinese
     names one character per line, so the region scrolls instead. */
  .users__table {
    min-width: 772px;
  }

  .users__roles-table {
    min-width: 760px;
  }

  .users__name,
  .users__role,
  .users__self {
    white-space: nowrap;
  }
}
</style>

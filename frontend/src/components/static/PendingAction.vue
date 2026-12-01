<script setup lang="ts">
import { useId } from 'vue'

import AppIcon from '@/components/AppIcon.vue'
import type { IconName } from '@/components/icons'

/**
 * A command that is not open yet. 05 附录 B: a disabled action must always say
 * what is unavailable and what the user can do next — never leave the reason
 * to the operator's imagination.
 */
withDefaults(
  defineProps<{
    label: string
    reason: string
    next: string
    icon?: IconName
  }>(),
  { icon: 'lock' },
)

const noteId = useId()
</script>

<template>
  <div class="pending" role="group" :aria-label="label" :aria-describedby="noteId">
    <button type="button" class="gf-btn gf-btn--sm pending__button" disabled>
      <AppIcon :name="icon" :size="14" />
      {{ label }}
    </button>
    <p :id="noteId" class="pending__note">
      <span class="pending__reason">{{ reason }}</span>
      <span class="pending__next">{{ next }}</span>
    </p>
  </div>
</template>

<style scoped>
.pending {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  align-items: flex-start;
}

.pending__button {
  min-height: var(--gf-control-height-sm);
}

.pending__note {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-width: 46ch;
  font-size: var(--gf-text-badge);
  line-height: 1.45;
}

.pending__reason {
  color: var(--gf-color-ink);
}

.pending__next {
  color: var(--gf-color-ink-secondary);
}
</style>

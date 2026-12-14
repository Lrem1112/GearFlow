<script setup lang="ts">
/**
 * Shared page header for the two operations screens (P4 inspection, P9 handover).
 *
 * One heading only: the project name carries the page, the code chip sits beside
 * it in tabular mono, and the badges/meta rows hold status and scope facts.
 * No eyebrow, no kicker — the heading speaks for itself.
 */
withDefaults(
  defineProps<{
    title: string
    code: string
    /** Short scope line rendered after the code chip, e.g. the route role hint. */
    scope?: string
    /** One-line project summary; keeps the header band from reading as dead space. */
    description?: string
  }>(),
  { scope: '', description: '' },
)
</script>

<template>
  <header class="op-head">
    <div class="op-head__top">
      <div class="op-head__identity">
        <h1 class="op-head__title">{{ title }}</h1>
        <span class="gf-code-chip op-head__code">{{ code }}</span>
        <span v-if="scope" class="op-head__scope">{{ scope }}</span>
      </div>
      <div v-if="$slots.actions" class="op-head__actions">
        <slot name="actions" />
      </div>
    </div>
    <div v-if="$slots.badges || $slots.meta" class="op-head__sub">
      <div v-if="$slots.badges" class="op-head__badges">
        <slot name="badges" />
      </div>
      <div v-if="$slots.meta" class="op-head__meta">
        <slot name="meta" />
      </div>
    </div>
    <p v-if="description" class="op-head__desc">{{ description }}</p>
  </header>
</template>

<style scoped>
.op-head {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.op-head__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  flex-wrap: wrap;
}

.op-head__identity {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
  min-width: 0;
}

.op-head__title {
  font-size: var(--gf-text-display);
  line-height: var(--gf-leading-display);
  letter-spacing: var(--gf-tracking-display);
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.op-head__code {
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-code);
  font-variant-numeric: tabular-nums;
}

.op-head__scope {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-muted);
}

.op-head__actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.op-head__sub {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.op-head__badges {
  display: flex;
  align-items: center;
  gap: var(--gf-space-xs);
  flex-wrap: wrap;
}

.op-head__meta {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.op-head__meta :deep(strong) {
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-medium);
}

.op-head__meta :deep(.gf-mono) {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
}

.op-head__desc {
  max-width: 68ch;
  font-size: var(--gf-text-micro);
  line-height: 1.5;
  color: var(--gf-color-ink-secondary);
}

@media (max-width: 767px) {
  .op-head {
    gap: 6px;
  }

  .op-head__title {
    font-size: var(--gf-text-heading);
    line-height: 1.25;
  }

  .op-head__top {
    gap: var(--gf-space-sm);
  }

  .op-head__desc {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
}
</style>

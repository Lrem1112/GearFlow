<script setup lang="ts">
/**
 * Focusable scroll region around a semantic table (05 A.1: table + caption + region).
 * Screen readers announce the region name before the table, and keyboard users can
 * scroll the table horizontally without leaving the tab order.
 */
withDefaults(
  defineProps<{
    label: string
    /** Flat mode drops the border/radius so a table can live inside an existing card. */
    flat?: boolean
  }>(),
  { flat: false },
)
</script>

<template>
  <div
    class="static-region"
    :class="flat ? 'static-region--flat' : 'gf-table-wrap'"
    role="region"
    :aria-label="label"
    tabindex="0"
  >
    <slot />
  </div>
</template>

<style scoped>
.static-region--flat {
  width: 100%;
  overflow: auto;
  overscroll-behavior: contain;
}

.static-region:focus-visible {
  outline-offset: -2px;
}
</style>

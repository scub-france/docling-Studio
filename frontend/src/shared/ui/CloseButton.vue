<template>
  <!-- The cross that closes a drawer or a floating panel. The call site's
       data-e2e, title and click listener fall through to the button. -->
  <button
    type="button"
    :class="
      variant === 'glass'
        ? 'ui-glass__btn ui-glass__btn--icon'
        : 'ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm'
    "
    :aria-label="label"
  >
    <CloseIcon
      class="ui-icon--regular"
      :class="variant === 'glass' ? 'ui-icon--14' : 'ui-icon--15'"
    />
  </button>
</template>

<script setup lang="ts">
import { CloseIcon } from './icons'

withDefaults(
  defineProps<{
    /** What the button closes, read out by a screen reader: it has no text. */
    label: string
    /** `ghost` on a page surface (a drawer), `glass` on a floating glass bar. */
    variant?: 'ghost' | 'glass'
  }>(),
  { variant: 'ghost' },
)
</script>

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
      :class="`ui-icon--${size ?? (variant === 'glass' ? 14 : 15)}`"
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
    /** The cross, in px: 15 by default, 14 on glass (a panel header). A glass
     * bar sets 15, the size of the other icons of the bar. */
    size?: 14 | 15
  }>(),
  { variant: 'ghost' },
)
</script>

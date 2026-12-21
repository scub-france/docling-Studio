<template>
  <span class="doc-status" :data-e2e="hook" :data-status="status.status">
    <AnalysisStatusChip :analysis="status.analysis" :status="status.status" :hook="chipHook" />
    <!-- A re-run does not change the status: the chip of its own state
         shows beside it, its dot alone. -->
    <AnalysisStatusChip
      v-if="status.laterRun"
      :analysis="status.laterRun"
      :hook="laterHook"
      :label-key="`library.laterRun.${status.laterRun.status}`"
      dot-only
    />
  </span>
</template>

<script setup lang="ts">
/** Where a document stands (from getDocumentStatus): the chip of its active
 * analysis and, when a later run is still to come or failed, its coloured dot
 * alone beside it, so a re-run shows without the row leaving "Analysed". */
import type { DocumentStatus } from '../target'
import AnalysisStatusChip from './AnalysisStatusChip.vue'

withDefaults(
  defineProps<{
    status: DocumentStatus
    hook?: string
    chipHook?: string
    laterHook?: string
  }>(),
  { hook: undefined, chipHook: 'analysis-status', laterHook: 'analysis-later-run' },
)
</script>

<style scoped>
.doc-status {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}
</style>

<template>
  <div
    class="summary"
    :data-solid="cited?.solid ?? 0"
    :data-uncertain="cited?.uncertain ?? 0"
    :data-unsourced="unsourced"
    data-e2e="chat-summary"
  >
    <p v-if="summary" class="summary-text">
      <b>{{ sectionsRead }}</b> {{ t('chat.summary.outOf', { total: summary.sectionsTotal }) }} ·
      {{ count(summary.documentsRead) }}
      <template v-if="cited && cited.total">
        · <b>{{ citations }}</b
        >, {{ plural('chat.summary.solid', cited.solid) }}
      </template>
    </p>
    <!-- The citations to check, counted where the eye lands, in their own shape. -->
    <button
      v-if="cited?.uncertain"
      type="button"
      class="summary-check"
      :title="t('chat.summary.goCheck')"
      data-e2e="chat-summary-check"
      @click="emit('check')"
    >
      <b aria-hidden="true">?</b>
      {{ t('chat.summary.toCheck', { n: cited.uncertain }) }}
    </button>
    <p v-if="unsourced" class="summary-text">· {{ plural('chat.summary.unsourced', unsourced) }}</p>

    <!-- The one control of the clippings: none, those to check, or all. -->
    <div v-if="hasCitations" class="summary-clips">
      <span :id="switchId" class="ui-section-title">{{ t('chat.margin.switch') }}</span>
      <div
        class="ui-segmented"
        role="group"
        :aria-labelledby="switchId"
        :data-mode="margin"
        data-e2e="chat-margin-toggle"
      >
        <button
          v-for="choice in choices"
          :key="choice.mode"
          type="button"
          :aria-pressed="margin === choice.mode"
          :disabled="choice.disabled"
          :data-mode="choice.mode"
          data-e2e="chat-margin-mode"
          @click="emit('margin', choice.mode)"
        >
          {{ choice.label }}
        </button>
      </div>
    </div>

    <!-- What each mark and each line of the answer means. -->
    <ul v-if="hasCitations || unsourced" class="summary-key" :aria-label="t('chat.key.label')">
      <li v-if="hasCitations"><b class="key-cite">1</b>{{ t('chat.key.answerSolid') }}</li>
      <li v-if="hasUncertain">
        <b class="key-cite key-cite--uncertain">2?</b>{{ t('chat.key.answerUncertain') }}
        <span class="key-wavy">{{ t('chat.key.answerUncertainMark') }}</span>
      </li>
      <li v-if="unsourced">
        {{ t('chat.key.answerUnsourced') }}
        <span class="key-dotted">{{ t('chat.key.answerUnsourcedMark') }}</span>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
/**
 * The line under a turn: how much was read, how many citations, how many of
 * them are to check, how many sentences have no source; then the key of the
 * marks the answer uses.
 */
import { computed, useId } from 'vue'
import { useI18n } from '@/shared/i18n'
import { useChatWords } from '../words'
import type { ChatTurn, MarginMode } from '../types'

const props = defineProps<{
  turn: ChatTurn
  /** Which clippings the margin of the turn shows. */
  margin: MarginMode
}>()
const emit = defineEmits<{ check: []; margin: [mode: MarginMode] }>()
const switchId = useId()
const { t } = useI18n()
const { count, plural } = useChatWords()

const summary = computed(() => props.turn.summary)
const cited = computed(() => summary.value?.citations ?? null)
/** The server's count once the turn is complete; the sentences it marked until then. */
const unsourced = computed(
  () =>
    summary.value?.claims?.unsourced ??
    props.turn.claims.filter((claim) => !claim.cites.length).length,
)
const hasCitations = computed(() => props.turn.citations.length > 0)
const hasUncertain = computed(() =>
  props.turn.citations.some((citation) => citation.certainty.level === 'uncertain'),
)
/** The three choices of the switch; "to check" only when there is something to check. */
const choices = computed(() => {
  const all = props.turn.citations.length
  const uncertain = props.turn.citations.filter(
    (citation) => citation.certainty.level === 'uncertain',
  ).length
  return [
    { mode: 'none' as const, label: t('chat.margin.none'), disabled: false },
    {
      mode: 'uncertain' as const,
      label: t('chat.margin.uncertain', { n: uncertain || '' }).trim(),
      disabled: uncertain === 0,
    },
    { mode: 'all' as const, label: t('chat.margin.all', { n: all }), disabled: false },
  ]
})
const sectionsRead = computed(() =>
  plural('chat.summary.sectionsRead', summary.value?.sectionsRead ?? 0),
)
const citations = computed(() => plural('chat.citations', cited.value?.total ?? 0))
</script>

<style scoped>
.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}
.summary-text {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
}
.summary-text b {
  color: var(--text);
  font-weight: 600;
}
.summary-check {
  display: inline-flex;
  height: 24px;
  align-items: center;
  gap: 6px;
  padding: 0 9px 0 8px;
  border: 1px dashed var(--warning);
  border-radius: var(--radius-pill);
  background: var(--warning-muted);
  color: color-mix(in srgb, var(--warning) 82%, var(--text));
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.summary-check:hover {
  border-style: solid;
}
.summary-check:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.summary-clips {
  display: flex;
  flex-basis: 100%;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}
.summary-clips .ui-segmented > button {
  height: 26px;
  padding: 0 10px;
  font-size: 12px;
}
.summary-clips .ui-segmented > button:disabled {
  color: var(--text-faint);
  cursor: default;
}
.summary-key {
  display: flex;
  min-width: 0;
  flex-basis: 100%;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: 0;
  padding: 0;
  color: var(--text-muted);
  font-size: 11px;
  list-style: none;
}
.summary-key li {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.key-cite {
  display: inline-flex;
  min-width: 14px;
  height: 14px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: var(--text-muted);
  color: var(--bg-surface);
  font:
    700 9px/1 var(--font-mono),
    monospace;
}
.key-cite--uncertain {
  padding: 0 3px;
  border: 1px dashed var(--warning);
  background: transparent;
  color: var(--warning);
}
.key-wavy {
  color: var(--text);
  text-decoration: underline wavy var(--warning);
  text-decoration-thickness: 1.5px;
  text-underline-offset: 3px;
}
.key-dotted {
  color: var(--text-secondary);
  text-decoration: underline dotted var(--text-faint);
  text-decoration-thickness: 1.5px;
  text-underline-offset: 3px;
}
</style>

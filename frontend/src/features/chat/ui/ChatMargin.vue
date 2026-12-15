<template>
  <aside class="margin" :aria-label="t('chat.margin.title')" data-e2e="chat-margin">
    <div class="margin-head">
      <span class="ui-section-title">{{ t('chat.margin.title') }}</span>
      <!-- Whose colour is whose. -->
      <ul class="margin-docs">
        <li v-for="label in labels" :key="label" :style="documentPenStyle(label)">
          <i />{{ label }}
        </li>
      </ul>
      <!-- What the pen passes over in a sentence, when one of them has such words. -->
      <p v-if="pointed" class="margin-pointed" data-e2e="chat-key-pointed">
        <mark :style="documentPenStyle(pointed.label)">{{ t('chat.key.pointedMark') }}</mark>
        {{ t('chat.key.pointed') }}
      </p>
    </div>

    <ChatClipping
      v-for="citation in citations"
      :key="citation.n"
      :citation="citation"
      :lit="citation.n === focus"
      :rechecking="rechecking"
      @open="emit('open', citation.n)"
      @point="(on) => emit('point', on ? citation.n : null)"
      @recheck="emit('recheck')"
    />

    <!-- Every reason a clipping above carries, said in full. -->
    <dl v-if="reasons.length" class="margin-key" data-e2e="chat-margin-key">
      <dt class="ui-section-title">{{ t('chat.margin.reasons') }}</dt>
      <dd v-for="reason in reasons" :key="reason" :data-reason="reason" data-e2e="chat-key-reason">
        <b>{{ t(reasonLabel(reason)) }}</b> — {{ t(reasonMeaning(reason)) }}
      </dd>
    </dl>
  </aside>
</template>

<script setup lang="ts">
/**
 * The margin of a turn: the clippings of the citations asked for, beside the
 * answer that cites them, then the key of the reasons they carry. It never
 * lies over the answer: it has its own column, or its own rows under it.
 */
import { computed } from 'vue'
import { useI18n } from '@/shared/i18n'
import type { ChatCitation } from '../citationTypes'
import { documentPenStyle } from '../colours'
import { reasonLabel, reasonMeaning, reasonsShown } from '../proofLabels'
import ChatClipping from './ChatClipping.vue'

const props = defineProps<{
  /** The citations whose clipping shows, in the order of the answer. */
  citations: readonly ChatCitation[]
  /** The citation pointed at, when it is one of this turn. */
  focus: number | null
  /** The passages of the turn are being looked for again. */
  rechecking: boolean
}>()
const emit = defineEmits<{ open: [n: number]; point: [n: number | null]; recheck: [] }>()
const { t } = useI18n()

const labels = computed(() => [...new Set(props.citations.map((citation) => citation.label))])
const reasons = computed(() => reasonsShown(props.citations))
/** The first clipping in which words are marked: the key takes its pen. */
const pointed = computed(() =>
  props.citations.find((citation) => citation.proof.passage.pointed !== null),
)
</script>

<style scoped>
.margin {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 10px;
}
.margin-head {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.margin-docs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  margin: 0;
  padding: 0;
  color: var(--text-secondary);
  font-size: 11px;
  list-style: none;
}
.margin-docs li {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.margin-docs i {
  width: 10px;
  height: 10px;
  border-radius: 3px;
  background: var(--pen);
}
.margin-pointed {
  margin: 0;
  color: var(--text-secondary);
  font-size: 11px;
}
.margin-pointed mark {
  padding: 0 3px;
  border-radius: 2px;
  background: color-mix(in srgb, var(--pen) 55%, transparent);
  color: inherit;
}
.margin-key {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 2px 0 0;
  color: var(--text-muted);
  font-size: 11.5px;
  line-height: 1.4;
}
.margin-key dd {
  margin: 0;
}
.margin-key b {
  color: color-mix(in srgb, var(--warning) 82%, var(--text));
  font-weight: 600;
}
</style>

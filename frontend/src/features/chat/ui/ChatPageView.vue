<template>
  <aside ref="root" class="page" :aria-label="t('chat.page.label')" data-e2e="chat-page-unfolded">
    <div class="page-head" :style="documentPenStyle(citation.label)">
      <span
        class="ui-mono page-n"
        :class="{ 'page-n--uncertain': uncertain }"
        :data-n="citation.n"
        :data-certainty="citation.certainty.level"
        data-e2e="chat-page-cite"
        >{{ citation.n }}<span v-if="uncertain" aria-hidden="true">?</span></span
      >
      <span class="page-title" :title="citation.documentTitle">
        {{ t('chat.page.where', { doc: citation.label, page: pageSaid }) }}
      </span>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        :aria-label="t('chat.page.previous')"
        :title="t('chat.page.previous')"
        :disabled="citations.length < 2"
        data-e2e="chat-page-previous"
        @click="step(-1)"
      >
        <svg class="ui-icon ui-icon--15" viewBox="0 0 24 24" aria-hidden="true">
          <path d="m15 6-6 6 6 6" />
        </svg>
      </button>
      <span class="ui-mono page-count" data-e2e="chat-page-count"
        >{{ at + 1 }} / {{ citations.length }}</span
      >
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        :aria-label="t('chat.page.next')"
        :title="t('chat.page.next')"
        :disabled="citations.length < 2"
        data-e2e="chat-page-next"
        @click="step(1)"
      >
        <svg class="ui-icon ui-icon--15" viewBox="0 0 24 24" aria-hidden="true">
          <path d="m9 6 6 6-6 6" />
        </svg>
      </button>
      <CloseButton
        ref="closer"
        :label="t('chat.page.close')"
        data-e2e="chat-page-close"
        @click="emit('close')"
      />
    </div>
    <div class="page-sub">
      <span class="page-section" :title="`${citation.documentTitle} › ${citation.sectionTitle}`">
        {{ citation.documentTitle }} › {{ citation.sectionTitle }}
      </span>
      <!-- Where the reader corrects what was read: the analysis itself. -->
      <RouterLink
        v-if="!source.failed.value"
        class="page-studio"
        :to="{
          name: ROUTES.ANALYSIS_DETAIL,
          params: { id: studio.analysisId },
          query: { ref: studio.ref, ...(studio.page === null ? {} : { page: studio.page }) },
        }"
        data-e2e="chat-page-studio"
      >
        {{ t('chat.page.openStudio') }}
      </RouterLink>
    </div>

    <p v-if="source.failed.value" class="page-note" role="alert" data-e2e="chat-page-failed">
      {{ t('chat.page.failed') }}
    </p>
    <p v-else-if="!source.analysis.value" class="page-note" role="status">
      {{ t('chat.page.loading') }}
    </p>
    <div v-else class="page-scene">
      <AnalysisScene
        ref="scene"
        view="page"
        readonly
        :initial-zoom="zoom"
        :document-id="citation.documentId"
        :pages="source.pages.value"
        :elements="source.elements.value"
        :quotes="quotes"
        :quote-focus="quoteFocus"
        :highlight-ids="pointed"
        :reviews="source.reviews.value"
        :confidence="source.confidence.value"
      />
    </div>
  </aside>
</template>

<script setup lang="ts">
/**
 * The page of a citation, unfolded where the margin was: the analysis the
 * turn read, read-only, with the words of every citation of that document
 * passed over with its pen, the pages a human verified and Docling's
 * scores. It has its own column: nothing of it lies over the answer.
 */
import { computed, nextTick, onMounted, ref, toRef, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { AnalysisScene } from '@/features/analysis-editor'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { CloseButton } from '@/shared/ui'
import { studioTarget } from '../anchorModel'
import type { ChatCitation } from '../citationTypes'
import { documentPenStyle } from '../colours'
import { clipPage, fitZoom, quotesOf } from '../pageBinding'
import { useCitedPage } from '../pageSource'

const props = defineProps<{
  /** The citations of the turn, in the order of the answer. */
  citations: readonly ChatCitation[]
  /** The one whose page is unfolded. */
  citation: ChatCitation
}>()
const emit = defineEmits<{ close: []; go: [n: number] }>()
const { t } = useI18n()

const source = useCitedPage(toRef(() => props.citation.analysisId))
const root = ref<HTMLElement | null>(null)
const scene = ref<{ reveal(id: string): Promise<void> } | null>(null)
const closer = ref<{ $el: HTMLElement } | null>(null)
/** Moves each time a citation is unfolded, so the scene draws its strokes again. */
const tick = ref(0)

const uncertain = computed(() => props.citation.certainty.level === 'uncertain')
/** Where the passage is read in Studio: where a re-check found it, when it moved. */
const studio = computed(() => studioTarget(props.citation))
const at = computed(() => props.citations.findIndex((item) => item.n === props.citation.n))
const pageSaid = computed(() => {
  const page = clipPage(props.citation)
  return page === null ? '' : t('chat.page', { n: page })
})
/** The page opens at the largest zoom at which it fits the column, whole. */
const zoom = computed(() => {
  const first = source.pages.value[0]
  return first ? fitZoom(root.value?.clientWidth ?? 0, first) : undefined
})
const quotes = computed(() => quotesOf(props.citations, props.citation.analysisId))
const quoteFocus = computed(() => ({ n: props.citation.n, tick: tick.value }))
/** The block the citation points at, pointed out on the page. */
const pointed = computed(() => new Set([props.citation.ref]))

function step(by: number): void {
  const count = props.citations.length
  emit('go', props.citations[(at.value + by + count) % count].n)
}

// The mark comes into view: once the page is there, and each time another citation is unfolded.
watch(
  () => [props.citation.n, source.analysis.value] as const,
  async () => {
    if (!source.analysis.value) return
    tick.value += 1
    await nextTick()
    await scene.value?.reveal(props.citation.ref)
  },
  { immediate: true },
)
// Unfolding moves the focus here, so the page can be folded back from the keyboard at once.
onMounted(() => closer.value?.$el?.focus?.())
</script>

<style scoped>
.page {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex-direction: column;
  border-left: 1px solid var(--border);
  background: var(--bg-surface);
  animation: page-in 320ms var(--ease-out);
}
.page-head {
  display: flex;
  height: 46px;
  flex: none;
  align-items: center;
  gap: 6px;
  padding: 0 8px 0 16px;
  border-bottom: 1px solid var(--border);
}
.page-n {
  display: inline-flex;
  min-width: 18px;
  height: 18px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  background: var(--pen);
  color: var(--pen-ink);
  font-size: 11px;
  font-weight: 700;
}
.page-n--uncertain {
  padding: 0 4px;
  border: 1px dashed var(--warning);
  background: var(--bg-surface);
  color: var(--warning);
}
.page-title {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.page-count {
  flex: none;
  color: var(--text-muted);
  font-size: 12px;
  white-space: nowrap;
}
.page-sub {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 12px;
}
.page-section {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.page-studio {
  flex: none;
  color: var(--accent-text);
  font-weight: 500;
}
.page-studio:focus-visible {
  border-radius: var(--radius-sm);
  outline: none;
  box-shadow: var(--focus-ring);
}
.page-note {
  margin: 0;
  padding: 16px;
  color: var(--text-secondary);
  font-size: 13px;
}
.page-scene {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}
@keyframes page-in {
  from {
    opacity: 0;
    transform: translateX(24px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .page {
    animation: none;
  }
}
</style>

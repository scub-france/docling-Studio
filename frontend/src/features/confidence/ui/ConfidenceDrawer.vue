<template>
  <section
    class="conf-drawer conf-vars"
    :aria-label="t('confidence.title')"
    data-e2e="confidence-panel"
    :data-level="level"
  >
    <header class="conf-head">
      <div class="conf-head-text">
        <span class="conf-eyebrow">{{ t('confidence.title') }}</span>
        <h2 class="conf-title" data-e2e="confidence-panel-title">{{ title }}</h2>
        <span class="conf-sub">{{ subtitle }}</span>
      </div>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        :aria-label="t('confidence.close')"
        data-e2e="confidence-panel-close"
        @click="emit('close')"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>

    <div class="conf-body">
      <!-- A page Docling did not rate: nothing to draw but the other pages. -->
      <div v-if="!scores" class="conf-sec">
        <p class="conf-note conf-note--plain" data-e2e="confidence-page-unrated">
          {{ t('confidence.pageUnrated') }}
        </p>
      </div>

      <template v-else>
        <div class="conf-sec">
          <div class="conf-score">
            <span :key="`${level}-${pageNumber}`" class="conf-big" data-e2e="confidence-score">{{
              format(scores.mean)
            }}</span>
            <span class="conf-score-side">
              <span class="conf-tag" :class="`conf-tag--${tone}`" data-e2e="confidence-grade">
                <i class="conf-swatch" :class="`conf-swatch--${tone}`" aria-hidden="true" />
                {{ t(`confidence.grade.${scores.grade}`) }}
              </span>
              <span class="conf-caption">{{ caption }}</span>
            </span>
          </div>
          <ConfidenceStrip
            v-if="level === 'document'"
            class="conf-sky"
            :pages="confidence.pages"
            thresholds
            @pick="(n) => emit('open-page', n)"
          />
          <ConfidencePlot v-else :key="`plot-${pageNumber}`" class="conf-plot" :scores="scores" />
        </div>

        <div v-if="level === 'document' && toReview.length" class="conf-sec">
          <h3 class="conf-eyebrow conf-sec-title">{{ t('confidence.reviewFirst') }}</h3>
          <div class="conf-rows">
            <button
              v-for="entry in toReview"
              :key="entry.pageNumber"
              type="button"
              class="conf-row"
              :data-e2e="`confidence-review-${entry.pageNumber}`"
              @click="emit('open-page', entry.pageNumber)"
            >
              <i
                class="conf-swatch"
                :class="`conf-swatch--${toneOf(entry.grade)}`"
                aria-hidden="true"
              />
              <span class="conf-row-text">
                <b>{{ t('confidence.page', { n: entry.pageNumber }) }}</b>
                <small>{{ reason(entry) }}</small>
              </span>
              <span class="conf-row-score">{{ format(entry.mean) }}</span>
              <svg class="conf-chevron" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M9 6l6 6-6 6" />
              </svg>
            </button>
          </div>
        </div>

        <div v-if="level === 'document'" class="conf-sec">
          <h3 class="conf-eyebrow conf-sec-title conf-sec-title--plot">
            {{ t('confidence.byCriterion') }}
          </h3>
          <ConfidencePlot :scores="scores" />
        </div>

        <div v-if="level === 'page'" class="conf-sec">
          <template v-if="hasBlocks">
            <h3 class="conf-eyebrow conf-sec-title">
              {{ t('confidence.uncertainBlocks') }}
              <span class="conf-count" data-e2e="confidence-uncertain-count">{{
                t('confidence.uncertainCount', { n: uncertain.length, total: blockTotal })
              }}</span>
            </h3>
            <div v-if="uncertain.length" class="conf-rows">
              <button
                v-for="block in uncertain"
                :key="block.id"
                type="button"
                class="conf-row"
                :class="{ 'conf-row--selected': selectedIds.includes(block.id) }"
                :aria-pressed="selectedIds.includes(block.id)"
                data-e2e="confidence-uncertain-block"
                @click="emit('pick-block', block.id)"
              >
                <i class="conf-dot" :style="{ background: block.tint }" aria-hidden="true" />
                <span class="conf-row-text">
                  <b>{{ block.title }}</b>
                  <small v-if="block.detail">{{ block.detail }}</small>
                </span>
                <span class="conf-row-score" :class="`conf-row-score--${block.tone}`">{{
                  format(block.score)
                }}</span>
              </button>
            </div>
            <!-- No block tied to a score is not "nothing under the threshold". -->
            <p
              v-if="!blockTotal"
              class="conf-note conf-note--plain"
              data-e2e="confidence-unmatched"
            >
              {{ t('confidence.unmatched') }}
            </p>
            <p v-else class="conf-note" :class="{ 'conf-note--plain': !uncertain.length }">
              {{
                uncertain.length
                  ? t('confidence.uncertainHint', { threshold, low })
                  : t('confidence.uncertainNone', { threshold })
              }}
            </p>
          </template>
          <template v-else>
            <h3 class="conf-eyebrow conf-sec-title">{{ t('confidence.byBlock') }}</h3>
            <p class="conf-note conf-note--plain" data-e2e="confidence-no-blocks">
              {{ t('confidence.noBlocks') }}
            </p>
          </template>
        </div>
      </template>

      <div v-if="level === 'page' || !scores" class="conf-sec">
        <h3 class="conf-eyebrow conf-sec-title conf-sec-title--plot">
          {{ t('confidence.allPages') }}
        </h3>
        <ConfidenceStrip
          :pages="confidence.pages"
          :current="pageNumber"
          @pick="(n) => emit('open-page', n)"
        />
      </div>

      <div class="conf-sec conf-sec--last">
        <p class="conf-note">{{ t('confidence.caveat') }}</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * The confidence panel, on the right of the analysis: the whole document
 * when every page is in view (Overview), the page in view otherwise. It only
 * shows what Docling measured and says what it could not: a criterion without
 * score, a page without scores, an engine that gives no detail by block.
 */
import { computed } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import {
  LOW_BELOW,
  UNCERTAIN_BELOW,
  formatScore,
  lowestCriterion,
  pagesToReview,
  toneOf,
  type BlockTone,
  type ConfidenceScores,
  type DocumentConfidence,
  type PageConfidence,
} from '../confidence'
import ConfidencePlot from './ConfidencePlot.vue'
import ConfidenceStrip from './ConfidenceStrip.vue'
import '../confidence.css'

/** A block of the page in view whose layout score is low. */
export interface UncertainBlock {
  id: string
  title: string
  detail: string
  tint: string
  score: number
  tone: BlockTone
}

const props = withDefaults(
  defineProps<{
    confidence: DocumentConfidence
    level: 'document' | 'page'
    /** The page in view (page level). */
    pageNumber: number | null
    /** The engine gave the score of each block. */
    hasBlocks: boolean
    /** The uncertain blocks of the page in view, lowest first, and how many blocks it has. */
    uncertain?: readonly UncertainBlock[]
    blockTotal?: number
    selectedIds?: readonly string[]
    /** Pages already verified: said beside a page to look at. */
    verifiedPages?: ReadonlySet<number>
  }>(),
  { uncertain: () => [], blockTotal: 0, selectedIds: () => [], verifiedPages: () => new Set() },
)
const emit = defineEmits<{
  close: []
  'open-page': [pageNumber: number]
  'pick-block': [id: string]
}>()
const { t } = useI18n()

const format = (value: number): string => formatScore(value, appLocale.value)
const threshold = computed(() => format(UNCERTAIN_BELOW))
const low = computed(() => format(LOW_BELOW))
const page = computed<PageConfidence | null>(
  () =>
    props.confidence.pages.find((candidate) => candidate.pageNumber === props.pageNumber) ?? null,
)
const scores = computed<ConfidenceScores | null>(() =>
  props.level === 'document' ? props.confidence : page.value,
)
const tone = computed(() => (scores.value ? toneOf(scores.value.grade) : 'ok'))
const title = computed(() =>
  props.level === 'document'
    ? t('confidence.document')
    : t('confidence.page', { n: props.pageNumber ?? '' }),
)
const subtitle = computed(() =>
  props.level === 'document'
    ? t('confidence.documentSub', { n: props.confidence.pages.length })
    : t('confidence.pageSub'),
)
const caption = computed(() =>
  props.level === 'document'
    ? t('confidence.meanOfPages', { n: props.confidence.pages.length })
    : t('confidence.meanOfCriteria'),
)
const toReview = computed(() => pagesToReview(props.confidence))

/** "Layout 0.58 · verified": why a page is in the list, and whether someone has looked. */
function reason(candidate: PageConfidence): string {
  const lowest = lowestCriterion(candidate)
  return [
    lowest ? `${t(`confidence.criterion.${lowest.name}`)} ${format(lowest.score)}` : null,
    props.verifiedPages.has(candidate.pageNumber) ? t('confidence.verified') : null,
  ]
    .filter(Boolean)
    .join(' · ')
}
</script>

<style scoped>
.conf-drawer {
  position: relative;
  z-index: 8;
  display: flex;
  width: 340px;
  max-width: 100%;
  flex: none;
  box-sizing: border-box;
  flex-direction: column;
  border-left: 1px solid var(--border);
  background: var(--bg-surface);
  font-size: 13px;
}
/* Narrow screens: the drawer covers the page instead of squeezing it. */
@media (max-width: 960px) {
  .conf-drawer {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    box-shadow: var(--shadow-lg);
  }
}
.conf-head {
  display: flex;
  flex: none;
  align-items: flex-start;
  gap: 10px;
  padding: 16px 10px 14px 20px;
  border-bottom: 1px solid var(--border);
}
.conf-head-text {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
}
.conf-eyebrow {
  margin: 0;
  color: var(--text-muted);
  font:
    600 11px/1 var(--font-mono),
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.conf-title {
  margin: 8px 0 0;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.01em;
  line-height: 1.3;
}
.conf-sub {
  color: var(--text-muted);
  font-size: 12px;
}
.conf-body {
  min-height: 0;
  flex: 1;
  overflow: auto;
}
.conf-sec {
  padding: 18px 20px;
  border-bottom: 1px solid var(--border);
}
.conf-sec--last {
  border-bottom: 0;
}
.conf-sec-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}
.conf-sec-title--plot {
  margin-bottom: 14px;
}
.conf-count {
  font-weight: 400;
  letter-spacing: 0;
  text-transform: none;
}
.conf-score {
  display: flex;
  align-items: flex-end;
  gap: 14px;
}
.conf-big {
  font-size: 56px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.04em;
  line-height: 0.9;
  animation: conf-rise 420ms var(--ease-out) both;
}
.conf-score-side {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  padding-bottom: 2px;
}
.conf-tag {
  display: inline-flex;
  height: 22px;
  align-items: center;
  gap: 6px;
  padding: 0 9px;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  font-size: 12px;
  font-weight: 600;
}
.conf-tag--poor {
  background: var(--error-muted);
  color: var(--error);
}
.conf-caption {
  color: var(--text-muted);
  font-size: 12px;
}
.conf-swatch {
  display: inline-block;
  width: 10px;
  height: 10px;
  flex: none;
  border-radius: 2px;
  background: var(--conf-ok);
}
.conf-swatch--fair {
  background: var(--conf-hatch);
}
.conf-swatch--poor {
  background: var(--conf-poor);
}
.conf-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
.conf-sky,
.conf-plot {
  margin-top: 22px;
}
.conf-rows {
  margin: 0 -10px;
}
/* The whole row is the button. */
.conf-row {
  display: flex;
  width: 100%;
  min-height: 44px;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius);
  background: transparent;
  color: var(--text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.conf-row:hover {
  background: var(--bg-elevated);
}
.conf-row:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.conf-row--selected {
  border-color: var(--accent);
  background: var(--accent-muted);
}
.conf-row-text {
  min-width: 0;
  flex: 1;
}
.conf-row-text b {
  display: block;
  font-weight: 600;
}
.conf-row-text small {
  display: block;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conf-row-score {
  flex: none;
  font:
    500 12px/1 var(--font-mono),
    monospace;
}
/* The colour code of the blocks, as on the page: amber when less sure, red when low. */
.conf-row-score--unsure,
.conf-row-score--low {
  padding: 3px 6px;
  border: 1.5px dashed var(--warning);
  border-radius: 6px;
  font-weight: 600;
}
.conf-row-score--low {
  border-color: var(--error);
  background: var(--error-muted);
  color: var(--error);
}
.conf-chevron {
  width: 14px;
  height: 14px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.conf-note {
  margin: 8px 0 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.45;
}
.conf-sec--last .conf-note {
  margin: 0;
}
.conf-note--plain {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}
@keyframes conf-rise {
  from {
    transform: translateY(6px);
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .conf-big {
    animation: none;
  }
}
</style>

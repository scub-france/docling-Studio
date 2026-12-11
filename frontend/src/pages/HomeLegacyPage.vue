<template>
  <div class="home-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <div class="ui-eyebrow">{{ t('nav.home') }}</div>
        <h1 class="ui-title">{{ t('home.title') }}</h1>
      </div>
      <!-- The counts lead to their lists: real numbers only, no stat tiles. -->
      <nav v-if="docCount > 0 || analysisCount > 0" class="home-links">
        <RouterLink to="/documents" class="ui-btn ui-btn--ghost">
          {{ t('home.documents') }}
          <span class="ui-mono home-count">{{ docCount }}</span>
        </RouterLink>
        <RouterLink to="/history" class="ui-btn ui-btn--ghost">
          {{ t('home.analyses') }}
          <span class="ui-mono home-count">{{ analysisCount }}</span>
        </RouterLink>
      </nav>
    </header>

    <div class="home-body">
      <div class="home-center">
        <section class="home-hero">
          <img src="/logo.png" alt="" class="home-logo" />
          <p class="home-lead">{{ t('home.subtitle') }}</p>
          <DocumentUpload class="home-upload" @uploaded="onUploaded" />
        </section>

        <!-- Nothing to open yet: the sample document (#458) is one click away. -->
        <SampleDocumentCard
          v-if="sampleOffer.offered.value"
          class="home-sample"
          @opened="onSampleOpened"
          @dismiss="sampleOffer.dismiss"
        />

        <section v-if="documentStore.documents.length > 0" class="home-recent">
          <h2 class="ui-section-title">{{ t('home.recentDocs') }}</h2>
          <ul class="recent-list ui-card">
            <li v-for="doc in recentDocs" :key="doc.id" class="recent-entry">
              <button
                type="button"
                class="recent-item ui-row ui-row--link"
                @click="openInStudio(doc)"
              >
                <svg class="recent-icon" viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
                  <path d="M14 3v5h5" />
                </svg>
                <span class="recent-name">{{ doc.filename }}</span>
                <span class="ui-mono recent-detail">{{
                  doc.pageCount ? doc.pageCount + ' pages' : ''
                }}</span>
                <span class="ui-mono recent-detail recent-date">{{ formatAdded(doc) }}</span>
                <svg class="recent-arrow" viewBox="0 0 24 24" aria-hidden="true">
                  <path d="m9 6 6 6-6 6" />
                </svg>
              </button>
            </li>
          </ul>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useDocumentStore } from '../features/document/store'
import { useHistoryStore } from '../features/history/index'
import { DocumentUpload, SampleDocumentCard, useSampleOffer } from '../features/document/index'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { Document, OpenedSample } from '../shared/types'
import { formatRelativeTime } from '../shared/format'
import { appLocale } from '../shared/appConfig'

const router = useRouter()
const documentStore = useDocumentStore()
const historyStore = useHistoryStore()
const sampleOffer = useSampleOffer()
const { t } = useI18n()

const docCount = computed(() => documentStore.documents.length)
const analysisCount = computed(() => historyStore.analyses.length)
const recentDocs = computed(() => documentStore.documents.slice(0, 5))

function formatAdded(doc: Document): string {
  return formatRelativeTime(doc.createdAt, appLocale.value)
}

function onUploaded() {
  router.push('/studio')
}

function onSampleOpened(sample: OpenedSample) {
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: sample.analysisId } })
}

function openInStudio(doc: Document) {
  documentStore.select(doc.id)
  router.push('/studio')
}

onMounted(() => {
  documentStore.load()
  historyStore.load()
})
</script>

<style scoped>
.home-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.home-links {
  display: flex;
  align-items: center;
  gap: 4px;
}

.home-count {
  color: var(--text-muted);
}

.home-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.home-center {
  display: flex;
  width: 100%;
  max-width: 600px;
  flex-direction: column;
  gap: 40px;
  margin: 0 auto;
  padding: clamp(32px, 8vh, 88px) 24px 56px;
}

/* One sentence, then the well: the thing to do here is to bring a PDF. */
.home-hero {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 18px;
  text-align: center;
  animation: home-rise 280ms var(--ease-out);
}

.home-logo {
  width: 48px;
  height: 48px;
  border-radius: var(--radius-lg);
  object-fit: contain;
}

.home-lead {
  max-width: 440px;
  margin: 0 0 6px;
  color: var(--text-secondary);
  font-size: 15px;
  line-height: 1.6;
}

.home-upload {
  width: 100%;
}

.home-sample {
  animation: home-rise 280ms var(--ease-out);
}

.home-recent {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.home-recent .ui-section-title {
  padding: 0 4px;
}

.recent-list {
  overflow: hidden;
  list-style: none;
}

.recent-entry {
  border-bottom: 1px solid var(--border);
}

.recent-entry:last-child {
  border-bottom: 0;
}

/* The hairline is on the list item, so the button row carries none. */
.recent-item {
  width: 100%;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
}

.recent-item:focus-visible {
  outline: none;
  box-shadow: inset var(--focus-ring);
}

.recent-icon {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.recent-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recent-detail {
  flex: none;
  color: var(--text-muted);
}

.recent-date {
  min-width: 72px;
  text-align: right;
}

.recent-arrow {
  width: 14px;
  height: 14px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  opacity: 0;
  transform: translateX(-3px);
  transition:
    opacity var(--transition),
    transform 180ms var(--ease-out);
}

.recent-item:hover .recent-arrow,
.recent-item:focus-visible .recent-arrow {
  opacity: 1;
  transform: none;
}

@keyframes home-rise {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .home-hero,
  .home-sample {
    animation: none;
  }
  .recent-arrow {
    transition: none;
    transform: none;
  }
}
</style>

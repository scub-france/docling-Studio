<template>
  <div class="home-page">
    <div class="home-center">
      <div class="hero">
        <img src="/logo.png" alt="Docling Studio" class="hero-logo" />
        <h1 class="hero-title">{{ t('home.title') }}</h1>
        <p class="hero-subtitle">{{ t('home.subtitle') }}</p>
      </div>

      <!-- Quick upload -->
      <div class="home-upload">
        <DocumentUpload @uploaded="onUploaded" />
      </div>

      <!-- Stats -->
      <div class="home-stats" v-if="docCount > 0 || analysisCount > 0">
        <div class="stat-card" @click="$router.push('/documents')">
          <DocumentIcon class="stat-icon" />
          <div class="stat-value">{{ docCount }}</div>
          <div class="stat-label">{{ t('home.documents') }}</div>
        </div>
        <div class="stat-card" @click="$router.push('/history')">
          <svg class="stat-icon" viewBox="0 0 20 20" fill="currentColor">
            <path
              fill-rule="evenodd"
              d="M10 18a8 8 0 100-16 8 8 0 000 16zm1-12a1 1 0 10-2 0v4a1 1 0 00.293.707l2.828 2.829a1 1 0 101.415-1.415L11 9.586V6z"
              clip-rule="evenodd"
            />
          </svg>
          <div class="stat-value">{{ analysisCount }}</div>
          <div class="stat-label">{{ t('home.analyses') }}</div>
        </div>
      </div>

      <!-- Recent documents -->
      <div class="home-recent" v-if="documentStore.documents.length > 0">
        <label class="section-label">{{ t('home.recentDocs') }}</label>
        <div class="recent-list">
          <button
            v-for="doc in recentDocs"
            :key="doc.id"
            class="recent-item"
            @click="openInStudio(doc)"
          >
            <DocumentIcon class="recent-icon" />
            <div class="recent-meta">
              <span class="recent-name">{{ doc.filename }}</span>
              <span class="recent-detail">{{ doc.pageCount ? doc.pageCount + ' pages' : '' }}</span>
            </div>
            <ChevronRightIcon class="recent-arrow" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useDocumentStore } from '../features/document/store'
import { useHistoryStore } from '../features/history/index'
import { DocumentUpload } from '../features/document/index'
import { useI18n } from '../shared/i18n'
import type { Document } from '../shared/types'
import { ChevronRightIcon, DocumentIcon } from '@/shared/ui/icons'

const router = useRouter()
const documentStore = useDocumentStore()
const historyStore = useHistoryStore()
const { t } = useI18n()

const docCount = computed(() => documentStore.documents.length)
const analysisCount = computed(() => historyStore.analyses.length)
const recentDocs = computed(() => documentStore.documents.slice(0, 5))

function onUploaded() {
  router.push('/studio')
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
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 40px;
  overflow-y: auto;
}

.home-center {
  max-width: 520px;
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 32px;
}

/* Hero */
.hero {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  text-align: center;
}

.hero-logo {
  width: 72px;
  height: 72px;
  object-fit: contain;
  margin-bottom: 4px;
  border-radius: var(--radius-lg);
}

.hero-title {
  font-size: 28px;
  font-weight: 700;
  color: var(--text);
}

.hero-subtitle {
  font-size: 15px;
  color: var(--text-secondary);
  max-width: 400px;
  line-height: 1.6;
}

/* Upload */
.home-upload {
  width: 100%;
}

/* Stats */
.home-stats {
  display: flex;
  gap: 16px;
  width: 100%;
}

.stat-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  cursor: pointer;
  transition: all var(--transition);
}

.stat-card:hover {
  border-color: var(--accent);
  background: var(--bg-elevated);
}

.stat-icon {
  width: 20px;
  height: 20px;
  color: var(--text-muted);
  margin-bottom: 4px;
}

.stat-card:hover .stat-icon {
  color: var(--accent);
}

.stat-value {
  font-size: 28px;
  font-weight: 700;
  color: var(--accent);
  font-family: 'IBM Plex Mono', monospace;
}

.stat-label {
  font-size: 12px;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  font-weight: 500;
}

/* Recent docs */
.home-recent {
  width: 100%;
}

.section-label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-muted);
  margin-bottom: 8px;
}

.recent-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.recent-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  background: none;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition);
  text-align: left;
  width: 100%;
  color: inherit;
}

.recent-item:hover {
  background: var(--bg-surface);
  border-color: var(--border);
}

.recent-icon {
  width: 16px;
  height: 16px;
  color: var(--accent);
  flex-shrink: 0;
}

.recent-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.recent-name {
  font-size: 14px;
  font-weight: 500;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.recent-detail {
  font-size: 12px;
  color: var(--text-muted);
  font-family: 'IBM Plex Mono', monospace;
}

.recent-arrow {
  width: 14px;
  height: 14px;
  color: var(--text-muted);
  flex-shrink: 0;
  opacity: 0;
  transition: opacity var(--transition);
}

.recent-item:hover .recent-arrow {
  opacity: 1;
}
</style>

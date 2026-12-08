<template>
  <div class="search-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <p class="ui-eyebrow">
          <span>{{ t('nav.search') }}</span>
          <template v-if="searchStore.results.length">
            <span aria-hidden="true">·</span>
            <span>{{ searchStore.results.length }}</span>
          </template>
        </p>
        <h1 class="ui-title">{{ t('nav.search') }}</h1>
      </div>
    </header>

    <div class="page-content">
      <div v-if="!ingestionEnabled || !ingestionStore.available" class="ui-empty">
        {{ t('ingestion.unavailable') }}
      </div>

      <template v-else>
        <label class="search-field">
          <span class="sr-only">{{ t('ingestion.searchChunks') }}</span>
          <svg class="search-icon" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6.5" />
            <path d="m20 20-4.2-4.2" />
          </svg>
          <input
            v-model="searchInput"
            type="text"
            class="ui-input search-input"
            :placeholder="t('ingestion.searchChunks')"
            :aria-busy="searchStore.searching"
            @keyup.enter="runSearch"
          />
          <span v-if="searchStore.searching" class="spinner" aria-hidden="true" />
        </label>

        <ul v-if="searchStore.results.length > 0" class="ui-card search-results">
          <li v-for="(result, idx) in searchStore.results" :key="idx" class="result">
            <div class="result-header">
              <span class="result-filename">{{ result.filename }}</span>
              <span class="ui-mono result-meta"
                >p.{{ result.pageNumber }} · chunk #{{ result.chunkIndex }}</span
              >
              <span class="ui-chip ui-chip--accent ui-mono result-score">{{
                result.score.toFixed(1)
              }}</span>
            </div>
            <p class="result-content">
              {{ result.content.slice(0, 200) }}{{ result.content.length > 200 ? '…' : '' }}
            </p>
          </li>
        </ul>

        <div
          v-if="searchStore.query && !searchStore.searching && searchStore.results.length === 0"
          class="ui-empty"
        >
          {{ t('ingestion.noResults', { q: searchStore.query }) }}
        </div>

        <div v-if="!searchStore.query" class="ui-empty">
          {{ t('search.hint') }}
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useSearchStore } from '../features/search/store'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useIngestionStore } from '../features/ingestion/store'
import { useI18n } from '../shared/i18n'

const searchStore = useSearchStore()
const featureStore = useFeatureFlagStore()
const ingestionStore = useIngestionStore()
const ingestionEnabled = computed(() => featureStore.isEnabled('ingestion'))
const { t } = useI18n()

const searchInput = ref('')

function runSearch() {
  if (searchInput.value.trim()) {
    searchStore.search(searchInput.value)
  } else {
    searchStore.clear()
  }
}

onMounted(() => {
  if (ingestionEnabled.value) {
    ingestionStore.checkAvailability()
  }
})
</script>

<style scoped>
.search-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.page-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px clamp(16px, 4vw, 40px) 40px;
}

/* The field is what the page is for: wider and taller than a form field. */
.search-field {
  position: relative;
  display: block;
  max-width: 880px;
  margin: 0 auto 20px;
}
.search-icon {
  position: absolute;
  top: 50%;
  left: 14px;
  width: 17px;
  height: 17px;
  transform: translateY(-50%);
  color: var(--text-muted);
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  pointer-events: none;
}
.search-input {
  height: 44px;
  padding: 0 44px 0 40px;
  box-shadow: var(--shadow-sm);
  font-size: 14px;
}
.search-input:focus {
  box-shadow: var(--focus-ring), var(--shadow-sm);
}
.spinner {
  position: absolute;
  top: 50%;
  right: 14px;
  width: 15px;
  height: 15px;
  margin-top: -7.5px;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

.search-results {
  max-width: 880px;
  margin: 0 auto;
  list-style: none;
  overflow: hidden;
}
.result {
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
}
.result:last-child {
  border-bottom: 0;
}
.result-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}
.result-filename {
  min-width: 0;
  overflow: hidden;
  color: var(--text);
  font-size: 13.5px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.result-meta {
  flex: none;
  color: var(--text-muted);
}
.result-score {
  margin-left: auto;
  font-weight: 600;
}
.result-content {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13.5px;
  line-height: 1.6;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* The spinner is the only sign of work in progress: slowed, not stopped. */
@media (prefers-reduced-motion: reduce) {
  .spinner {
    animation-duration: 2s;
  }
}
</style>

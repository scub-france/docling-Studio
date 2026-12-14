<template>
  <div class="history-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <p class="ui-eyebrow">
          <span>{{ t('nav.history') }}</span>
          <template v-if="historyStore.analyses.length">
            <span aria-hidden="true">·</span>
            <span>{{ historyStore.analyses.length }}</span>
          </template>
        </p>
        <h1 class="ui-title">{{ t('history.title') }}</h1>
      </div>
    </header>
    <div class="page-content">
      <HistoryList />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { HistoryList, useHistoryStore } from '../features/history/index'
import { useI18n } from '../shared/i18n'

const historyStore = useHistoryStore()
const { t } = useI18n()

onMounted(() => {
  historyStore.load()
})
</script>

<style scoped>
.history-page {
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
</style>

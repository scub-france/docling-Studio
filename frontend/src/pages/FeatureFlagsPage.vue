<template>
  <div class="feature-flags-page">
    <div class="page-header">
      <div class="page-header-copy">
        <h1 class="page-title">{{ t('flagAdmin.title') }}</h1>
        <p class="page-subtitle">{{ t('flagAdmin.subtitle') }}</p>
      </div>
    </div>
    <div class="page-content">
      <FeatureFlagsDashboard />
    </div>
  </div>
</template>

<script setup lang="ts">
import { watch } from 'vue'
import { useAuthStore } from '@/features/auth'
import { FeatureFlagsDashboard, useFeatureFlagsAdminStore } from '@/features/feature-flags-admin'
import { useI18n } from '../shared/i18n'

const authStore = useAuthStore()
const adminStore = useFeatureFlagsAdminStore()
const { t } = useI18n()

watch(
  () =>
    authStore.principal
      ? `${authStore.principal.orgId}::${authStore.principal.userId}::${authStore.principal.roles.join(',')}`
      : null,
  (next, prev) => {
    if (prev && next && next !== prev && authStore.isAdmin) {
      void adminStore.load()
    }
  },
)
</script>

<style scoped>
.feature-flags-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.page-header {
  padding: 16px 24px;
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.page-header-copy {
  max-width: 1040px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.page-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--text);
}

.page-subtitle {
  font-size: 13px;
  color: var(--text-secondary);
  max-width: 72ch;
}

.page-content {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px 32px;
}
</style>

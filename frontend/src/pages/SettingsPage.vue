<template>
  <div class="settings-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <p class="ui-eyebrow">
          <span>Docling Studio</span>
          <template v-if="version">
            <span aria-hidden="true">·</span>
            <span>v{{ version }}</span>
          </template>
        </p>
        <h1 class="ui-title">{{ t('settings.title') }}</h1>
      </div>
    </header>
    <div class="page-content">
      <SettingsPanel />
      <div v-if="canManageApiKeys" class="settings-extra">
        <ApiKeysSection />
      </div>
      <div v-if="canManageGroups" class="settings-extra">
        <GroupsSection />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ApiKeysSection } from '@/features/api-keys'
import { useAuthStore } from '@/features/auth'
import { GroupsSection } from '@/features/collaboration'
import { SettingsPanel } from '../features/settings/index'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useI18n } from '../shared/i18n'

const authStore = useAuthStore()
const featureStore = useFeatureFlagStore()
const version = computed(() => featureStore.appVersion)
const canManageApiKeys = computed(() => authStore.can('org:manage'))
// Single-user: one principal, no members to put in a group.
const canManageGroups = computed(() => !authStore.isSingleUser && authStore.can('org:manage'))
const { t } = useI18n()
</script>

<style scoped>
.settings-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.page-content {
  flex: 1;
  overflow-y: auto;
  padding: 24px 20px 48px;
}

.settings-extra {
  max-width: 760px;
  margin: 12px auto 0;
}
</style>

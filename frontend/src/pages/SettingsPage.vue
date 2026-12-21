<template>
  <div class="settings-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <h1 class="ui-title">{{ t('settings.title') }}</h1>
      </div>
    </header>
    <div class="page-content">
      <SettingsPanel />
    </div>
  </div>
</template>

<script setup lang="ts">
import { SettingsPanel } from '../features/settings/index'
import { useI18n } from '../shared/i18n'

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
</style>

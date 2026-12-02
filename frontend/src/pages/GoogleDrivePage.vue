<template>
  <div class="drive-page">
    <div class="page-header">
      <div class="page-header-copy">
        <h1 class="page-title">{{ t('drive.title') }}</h1>
        <p class="page-subtitle">{{ t('drive.subtitle') }}</p>
      </div>
    </div>
    <div class="page-content">
      <GoogleDriveBrowser />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/features/auth'
import { GoogleDriveBrowser, useGoogleDriveStore } from '@/features/google-drive'
import { useI18n } from '../shared/i18n'

const authStore = useAuthStore()
const driveStore = useGoogleDriveStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

async function initDrive(): Promise<void> {
  const code = typeof route.query.code === 'string' ? route.query.code : undefined
  const state = typeof route.query.state === 'string' ? route.query.state : undefined
  if (code) {
    await driveStore.init({ code, state })
    await router.replace({ path: route.path })
  } else {
    await driveStore.init()
  }
}

watch(
  () =>
    authStore.principal ? `${authStore.principal.orgId}::${authStore.principal.userId}` : null,
  (next, prev) => {
    if (prev && next && next !== prev) {
      driveStore.resetState()
      void driveStore.init()
    }
  },
)

onMounted(() => {
  void initDrive()
})
</script>

<style scoped>
.drive-page {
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
  max-width: 1320px;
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
  padding: 16px 24px 28px;
}
</style>

<template>
  <div class="not-found-card" role="alert" data-e2e="resource-not-found">
    <div class="not-found-icon" aria-hidden="true">
      <svg class="ui-icon ui-icon--20 ui-icon--thin" viewBox="0 0 24 24">
        <rect x="5" y="11" width="14" height="10" rx="2" />
        <path d="M8 11V7a4 4 0 0 1 8 0v4" />
      </svg>
    </div>
    <h2 class="not-found-title" data-e2e="resource-not-found-title">{{ title }}</h2>
    <p class="not-found-description">{{ description }}</p>
    <slot />
    <RouterLink
      :to="{ name: ROUTES.DOCS_LIBRARY }"
      class="ui-btn ui-btn--primary"
      data-e2e="back-to-documents-btn"
    >
      <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M19 12H5m0 0 6-6m-6 6 6 6" />
      </svg>
      {{ t('accessDenied.backToDocuments') }}
    </RouterLink>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from '../i18n'
import { ROUTES } from '../routing/names'

const props = withDefaults(
  defineProps<{
    kind?: 'document' | 'analysis'
    /** In-org document the caller cannot read (vs not found / another org). */
    noAccess?: boolean
  }>(),
  { kind: 'document', noAccess: false },
)

const { t } = useI18n()

const title = computed(() => {
  if (props.noAccess) return t('accessRequest.noAccessTitle')
  return props.kind === 'analysis'
    ? t('accessDenied.analysisTitle')
    : t('accessDenied.documentTitle')
})

const description = computed(() =>
  props.noAccess ? t('accessRequest.noAccessDescription') : t('accessDenied.description'),
)
</script>

<style scoped>
.not-found-card {
  display: flex;
  max-width: 440px;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 28px 24px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  text-align: center;
}

.not-found-icon {
  display: inline-flex;
  width: 42px;
  height: 42px;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  color: var(--text-muted);
}

.not-found-title {
  margin: 0;
  color: var(--text);
  font-size: 16px;
  font-weight: 600;
  line-height: 1.35;
}

.not-found-description {
  margin: 0 0 6px;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}
</style>

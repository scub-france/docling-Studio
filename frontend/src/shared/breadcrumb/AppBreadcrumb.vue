<template>
  <nav v-if="crumbs.length > 0" class="breadcrumb" :aria-label="t('breadcrumb.aria')">
    <ol class="breadcrumb__list">
      <li
        v-for="(crumb, index) in crumbs"
        :key="`${index}-${crumb.label}`"
        class="breadcrumb__item"
      >
        <RouterLink
          v-if="crumb.kind === 'link'"
          :to="crumb.to"
          class="breadcrumb__link"
          :title="crumb.label"
        >
          {{ crumb.label }}
        </RouterLink>
        <span v-else class="breadcrumb__leaf" aria-current="page" :title="crumb.label">
          {{ crumb.label }}
        </span>
        <span v-if="index < crumbs.length - 1" class="breadcrumb__sep" aria-hidden="true">/</span>
      </li>
    </ol>
  </nav>
</template>

<script setup lang="ts">
import { useI18n } from '../i18n'

import type { Crumb } from './types'

defineProps<{ crumbs: Crumb[] }>()

const { t } = useI18n()
</script>

<style scoped>
/* A quiet line of where you are: mono, muted, the current place in full ink. */
.breadcrumb {
  display: flex;
  flex: none;
  align-items: center;
  min-height: 34px;
  padding: 0 20px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11.5px;
}

.breadcrumb__list {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  margin: 0;
  padding: 0;
  overflow: hidden;
  list-style: none;
}

.breadcrumb__item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.breadcrumb__link,
.breadcrumb__leaf {
  max-width: 16rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.breadcrumb__link {
  border-radius: 4px;
  color: var(--text-muted);
  text-decoration: none;
  transition: color var(--transition);
}

.breadcrumb__link:hover {
  color: var(--text);
}

.breadcrumb__link:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.breadcrumb__leaf {
  color: var(--text);
  font-weight: 500;
}

.breadcrumb__sep {
  color: var(--text-faint);
  user-select: none;
}
</style>

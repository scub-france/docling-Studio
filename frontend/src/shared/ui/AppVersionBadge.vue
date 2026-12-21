<template>
  <div class="app-version" data-e2e="app-version">
    <span class="version ui-mono">v{{ version }}</span>
    <a
      class="github-badge"
      href="https://github.com/scub-france/Docling-Studio"
      target="_blank"
      rel="noopener"
    >
      <img
        src="https://img.shields.io/github/stars/scub-france/Docling-Studio?style=social"
        alt="GitHub Stars"
        height="20"
      />
    </a>
  </div>
</template>

<script setup lang="ts">
/** The running version and the project's GitHub stars. */
import { computed } from 'vue'
import { useFeatureFlagStore } from '../../features/feature-flags/store'

const featureStore = useFeatureFlagStore()
const version = computed(() => featureStore.appVersion)
</script>

<style scoped>
.app-version {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.version {
  color: var(--text-muted);
}

.github-badge {
  display: flex;
  border-radius: var(--radius-sm);
  opacity: 0.75;
  transition: opacity var(--transition);
}

.github-badge:hover {
  opacity: 1;
}

.github-badge:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
  opacity: 1;
}

@media (prefers-reduced-motion: reduce) {
  .github-badge {
    transition: none;
  }
}
</style>

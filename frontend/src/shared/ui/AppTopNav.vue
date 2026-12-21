<template>
  <!-- On a wide screen the two doors sit in the top bar, then the search
       index status, then the version and GitHub, always last. -->
  <div class="top-nav" data-e2e="topnav">
    <nav class="top-nav-links">
      <RouterLink
        v-for="item in NAV_ITEMS"
        :key="item.key"
        :to="item.to"
        class="top-nav-item"
        :class="{ active: isActive(item), 'top-nav-item--icon': iconOnly(item) }"
        :aria-current="isActive(item) ? 'page' : undefined"
        :title="iconOnly(item) ? t(item.labelKey) : undefined"
        :aria-label="iconOnly(item) ? t(item.labelKey) : undefined"
        :data-e2e="`nav-${item.key}`"
      >
        <component :is="item.icon" class="top-nav-icon" />
        <span v-if="!iconOnly(item)">{{ t(item.labelKey) }}</span>
      </RouterLink>
    </nav>
    <OpenSearchStatus />
    <AppVersionBadge />
  </div>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { useI18n } from '../i18n'
import AppVersionBadge from './AppVersionBadge.vue'
import OpenSearchStatus from './OpenSearchStatus.vue'
import { NAV_ITEMS, useNavActive, type NavItem } from './navItems'

const { t } = useI18n()
const isActive = useNavActive()
/** Settings is a gear alone in the top bar, named by its title. */
const iconOnly = (item: NavItem) => item.key === 'settings'
</script>

<style scoped>
.top-nav {
  display: flex;
  align-items: center;
  gap: 16px;
}

.top-nav-links {
  display: flex;
  align-items: center;
  gap: 2px;
}

.top-nav-item {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 11px;
  border-radius: var(--radius);
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  transition:
    background-color var(--transition),
    color var(--transition);
}

.top-nav-item--icon {
  justify-content: center;
  width: 34px;
  padding: 0;
}

.top-nav-item:hover {
  background: var(--bg-hover);
  color: var(--text);
}

.top-nav-item:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

/* As in the sidebar: a soft pill, the icon carries the accent. */
.top-nav-item.active {
  background: var(--bg-elevated);
  color: var(--text);
}

.top-nav-item.active .top-nav-icon {
  color: var(--accent);
}

.top-nav-icon {
  width: 17px;
  height: 17px;
}

@media (prefers-reduced-motion: reduce) {
  .top-nav-item {
    transition: none;
  }
}
</style>

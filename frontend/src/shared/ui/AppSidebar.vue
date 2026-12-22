<template>
  <aside class="sidebar" data-e2e="sidebar" :class="{ open }">
    <nav class="sidebar-nav">
      <RouterLink
        v-for="item in NAV_ITEMS"
        :key="item.key"
        :to="item.to"
        class="nav-item"
        :class="{ active: isActive(item) }"
        :title="open ? undefined : t(item.labelKey)"
        :data-e2e="`nav-${item.key}`"
      >
        <component :is="item.icon" class="nav-icon" />
        <span class="nav-label">{{ t(item.labelKey) }}</span>
      </RouterLink>
    </nav>

    <!-- On a narrow screen only: the top bar has no room for these. -->
    <div class="sidebar-footer">
      <OpenSearchStatus class="sidebar-status" />
      <AppVersionBadge class="footer-row" />
    </div>
  </aside>
</template>

<script setup lang="ts">
/** The navigation on a narrow screen, opened and folded by the burger. */
import { RouterLink } from 'vue-router'
import { useI18n } from '../i18n'
import AppVersionBadge from './AppVersionBadge.vue'
import OpenSearchStatus from './OpenSearchStatus.vue'
import { NAV_ITEMS, useNavActive } from './navItems'

const { t } = useI18n()
const isActive = useNavActive()

defineProps({
  open: { type: Boolean, default: false },
})
</script>

<style scoped>
/* Open: icons and labels. Folded: a rail of icons, each named by its title. */
.sidebar {
  --rail-width: 56px;

  display: flex;
  flex: none;
  flex-direction: column;
  width: var(--rail-width);
  height: 100%;
  overflow: hidden;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
  transition: width 200ms var(--ease-out);
}

.sidebar.open {
  width: var(--sidebar-width);
}

.sidebar-nav {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  padding: 12px 10px;
  overflow: hidden;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 11px;
  height: 36px;
  padding: 0 10px;
  overflow: hidden;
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

.nav-item:hover {
  background: var(--bg-hover);
  color: var(--text);
}

.nav-item:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

/* A soft pill: the icon carries the accent, the label stays plain text. */
.nav-item.active {
  background: var(--bg-elevated);
  color: var(--text);
}

.nav-item.active .nav-icon {
  color: var(--accent);
}

/* Labels fade rather than vanish, so they stay in the accessible name. */
.nav-label {
  transition: opacity 160ms var(--ease-out);
}

.sidebar:not(.open) .nav-label {
  opacity: 0;
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 20px 14px;
  overflow: hidden;
  border-top: 1px solid var(--border);
  white-space: nowrap;
}

.footer-row {
  justify-content: space-between;
  transition: opacity 160ms var(--ease-out);
}

/* Folded, the footer keeps only the status dot, centred under the icons. */
.sidebar:not(.open) .sidebar-footer {
  padding-inline: 0;
  align-items: center;
}

.sidebar:not(.open) .sidebar-status :deep(.status-label) {
  display: none;
}

.sidebar:not(.open) .footer-row {
  visibility: hidden;
  height: 0;
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .sidebar,
  .nav-item,
  .nav-label,
  .footer-row {
    transition: none;
  }
}
</style>

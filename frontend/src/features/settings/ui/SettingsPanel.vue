<template>
  <div class="settings-panel" data-e2e="settings-panel">
    <div class="settings-toolbar">
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--sm"
        data-e2e="settings-toggle-all"
        @click="accordion.toggleAll()"
      >
        <svg
          aria-hidden="true"
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="m7 15 5 5 5-5" />
          <path d="m7 9 5-5 5 5" />
        </svg>
        {{ accordion.allClosed.value ? t('settings.expandAll') : t('settings.collapseAll') }}
      </button>
    </div>

    <AccordionSection id="general" :title="t('settings.general')" :summary="generalSummary">
      <AccordionRow :label="t('settings.theme')">
        <!-- Light first: it is the default look. -->
        <div class="segmented" role="group" :aria-label="t('settings.theme')">
          <button
            type="button"
            :class="{ active: store.theme === 'light' }"
            :aria-pressed="store.theme === 'light'"
            @click="store.setTheme('light')"
          >
            {{ t('settings.themeLight') }}
          </button>
          <button
            type="button"
            :class="{ active: store.theme === 'dark' }"
            :aria-pressed="store.theme === 'dark'"
            @click="store.setTheme('dark')"
          >
            {{ t('settings.themeDark') }}
          </button>
        </div>
      </AccordionRow>
      <AccordionRow :label="t('settings.language')">
        <div class="segmented" role="group" :aria-label="t('settings.language')">
          <button
            type="button"
            :class="{ active: store.locale === 'fr' }"
            :aria-pressed="store.locale === 'fr'"
            data-e2e="lang-fr"
            @click="store.setLocale('fr')"
          >
            Français
          </button>
          <button
            type="button"
            :class="{ active: store.locale === 'en' }"
            :aria-pressed="store.locale === 'en'"
            data-e2e="lang-en"
            @click="store.setLocale('en')"
          >
            English
          </button>
        </div>
      </AccordionRow>
      <AccordionRow :label="t('settings.version')">
        <span class="version ui-mono">{{ version }}</span>
      </AccordionRow>
      <AccordionRow :label="t('settings.about')">
        <a
          href="https://dzone.com/articles/designing-docling-studio"
          target="_blank"
          rel="noopener noreferrer"
          class="about-link"
        >
          {{ t('settings.designArticle') }} ↗
        </a>
      </AccordionRow>
    </AccordionSection>

    <AccordionSection id="ask" :title="t('settings.ask.title')">
      <template #status>
        <span class="ui-chip">{{
          askShown ? t('settings.ask.shown') : t('settings.ask.hidden')
        }}</span>
      </template>
      <!-- #317 — server-backed runtime config; the section loads itself.
           Hidden with Ask (ASK_MODE), so it is not where Ask gets turned on. -->
      <ReasoningConfigSection v-if="askShown" />
      <AccordionRow
        v-else
        :label="t('settings.ask.rowLabel')"
        :hint="t('settings.ask.hiddenHint')"
        data-e2e="settings-ask-hidden"
      />
    </AccordionSection>

    <!-- #364 — MCP server: its switch, connecting a client, live budgets,
         restart-only facts. Contributes its own sections. -->
    <McpConfigSection />
  </div>
</template>

<script setup lang="ts">
import { computed, provide } from 'vue'
import { useSettingsStore } from '../store'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { ReasoningConfigSection } from '@/features/admin-config'
import { McpConfigSection } from '@/features/mcp-config'
import { ACCORDION_KEY, AccordionRow, AccordionSection, createAccordion } from '@/shared/ui'
import { STORAGE_KEYS } from '@/shared/storage/keys'
import { useI18n } from '../../../shared/i18n'

const store = useSettingsStore()
const featureStore = useFeatureFlagStore()
const version = computed(() => featureStore.appVersion)
const askShown = computed(() => featureStore.isEnabled('ask'))
const { t } = useI18n()

// Every section starts open but the environment table; what the viewer folds
// is remembered in this browser.
const accordion = createAccordion({
  storageKey: STORAGE_KEYS.settingsCollapsed,
  defaultClosed: ['mcp-advanced'],
})
provide(ACCORDION_KEY, accordion)

const generalSummary = computed(() =>
  [
    store.theme === 'dark' ? t('settings.themeDark') : t('settings.themeLight'),
    store.locale === 'fr' ? 'Français' : 'English',
    version.value,
  ].join(' · '),
)
</script>

<style scoped>
.settings-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-width: 760px;
  margin: 0 auto;
}

.settings-toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: -4px;
}

/* Two or three exclusive choices in a well; the chosen one is lifted onto
   the surface. No shared class draws this yet. */
.segmented {
  display: inline-flex;
  gap: 2px;
  height: 34px;
  box-sizing: border-box;
  padding: 3px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.segmented button {
  min-width: 84px;
  height: 26px;
  padding: 0 12px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--transition),
    color var(--transition),
    box-shadow var(--transition);
}

.segmented button:hover:not(.active) {
  color: var(--text);
}

.segmented button.active {
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.segmented button:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.version {
  color: var(--text-secondary);
  font-size: 12px;
}

.about-link {
  border-radius: 4px;
  color: var(--accent-text);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
}

.about-link:hover {
  text-decoration: underline;
}

.about-link:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

@media (prefers-reduced-motion: reduce) {
  .segmented button {
    transition: none;
  }
}
</style>

<template>
  <div class="flags-dashboard" data-e2e="feature-flags-dashboard">
    <!-- Loading skeleton -->
    <div v-if="store.loading && !store.view" class="skeleton-stack" aria-busy="true">
      <div class="skeleton-bar skeleton-bar--wide" />
      <div class="skeleton-bar" />
      <div class="skeleton-bar" />
      <div class="skeleton-bar" />
    </div>

    <!-- Load error -->
    <div v-else-if="store.loadError && !store.view" class="error-box" role="alert">
      <p>{{ store.loadError }}</p>
      <button type="button" class="secondary-btn" @click="store.load()">
        {{ t('flagAdmin.retry') }}
      </button>
    </div>

    <template v-else-if="store.view">
      <div v-if="store.view.readOnly" class="readonly-banner" role="status">
        {{ t('flagAdmin.readOnlyBanner') }}
      </div>

      <!-- Scope selector bar -->
      <section class="scope-panel" aria-label="Target scope">
        <div class="scope-top-row">
          <div class="scope-control-group">
            <span class="control-label">{{ t('flagAdmin.scopeLabel') }}</span>
            <div class="segmented" role="tablist" :aria-label="t('flagAdmin.scopeLabel')">
              <button
                v-if="store.view.canEditGlobal"
                type="button"
                role="tab"
                :aria-selected="selectedScope === 'global'"
                :class="{ active: selectedScope === 'global' }"
                data-e2e="scope-tab-global"
                @click="switchScope('global')"
              >
                {{ t('flagAdmin.scopeGlobal') }}
              </button>
              <button
                type="button"
                role="tab"
                :aria-selected="selectedScope === 'org'"
                :class="{ active: selectedScope === 'org' }"
                data-e2e="scope-tab-org"
                @click="switchScope('org')"
              >
                {{ t('flagAdmin.scopeOrg') }}
              </button>
              <button
                type="button"
                role="tab"
                :aria-selected="selectedScope === 'user'"
                :class="{ active: selectedScope === 'user' }"
                data-e2e="scope-tab-user"
                @click="switchScope('user')"
              >
                {{ t('flagAdmin.scopeUser') }}
              </button>
            </div>
          </div>

          <!-- Runtime capabilities bar -->
          <div
            v-if="capabilityEntries.length > 0"
            class="capabilities-strip"
            data-e2e="capabilities-strip"
          >
            <span class="control-label">{{ t('flagAdmin.capabilitiesLabel') }}</span>
            <div class="capability-pills">
              <span
                v-for="[cap, ready] in capabilityEntries"
                :key="cap"
                class="cap-pill"
                :title="ready ? t('flagAdmin.capAvailable') : t('flagAdmin.capUnavailable')"
              >
                <span class="cap-dot" :class="ready ? 'cap-dot--on' : 'cap-dot--off'" />
                {{ cap }}
              </span>
            </div>
          </div>
        </div>

        <!-- Organization / User target picker -->
        <div v-if="selectedScope !== 'global'" class="target-inputs-row">
          <div class="target-field">
            <label class="field-label" for="flag-admin-org-id">{{
              t('flagAdmin.orgIdLabel')
            }}</label>
            <div v-if="store.view.allowedOrgId" class="locked-org" data-e2e="locked-org-badge">
              <svg viewBox="0 0 20 20" fill="currentColor" class="lock-icon" aria-hidden="true">
                <path
                  fill-rule="evenodd"
                  d="M5 9V7a5 5 0 0110 0v2a2 2 0 012 2v5a2 2 0 01-2 2H5a2 2 0 01-2-2v-5a2 2 0 012-2zm8-2v2H7V7a3 3 0 016 0z"
                  clip-rule="evenodd"
                />
              </svg>
              <code>{{ store.view.allowedOrgId }}</code>
              <span class="locked-hint">{{ t('flagAdmin.orgLockedHint') }}</span>
            </div>
            <form v-else class="inline-target-form" @submit.prevent="applyTargetInputs">
              <input
                id="flag-admin-org-id"
                v-model="draftOrgId"
                type="text"
                class="text-input"
                :placeholder="t('flagAdmin.orgIdPlaceholder')"
                data-e2e="target-org-input"
              />
              <button type="submit" class="secondary-btn" data-e2e="target-apply-btn">
                {{ t('flagAdmin.applyTarget') }}
              </button>
            </form>
            <div
              v-if="!store.view.allowedOrgId && store.view.knownOrgs.length > 0"
              class="quick-chips"
            >
              <button
                v-for="org in store.view.knownOrgs"
                :key="org"
                type="button"
                class="chip-btn"
                :class="{ active: store.view.target.orgId === org }"
                @click="pickOrg(org)"
              >
                {{ org }}
              </button>
            </div>
          </div>

          <div v-if="selectedScope === 'user'" class="target-field">
            <label class="field-label" for="flag-admin-user-id">
              {{ t('flagAdmin.userIdLabel') }}
            </label>
            <form class="inline-target-form" @submit.prevent="applyTargetInputs">
              <input
                id="flag-admin-user-id"
                v-model="draftUserId"
                type="text"
                class="text-input"
                :placeholder="t('flagAdmin.userIdPlaceholder')"
                data-e2e="target-user-input"
              />
              <button type="submit" class="secondary-btn" data-e2e="target-user-apply-btn">
                {{ t('flagAdmin.applyTarget') }}
              </button>
            </form>
            <div v-if="store.view.knownUsers.length > 0" class="quick-chips">
              <button
                v-for="user in store.view.knownUsers"
                :key="user"
                type="button"
                class="chip-btn"
                :class="{ active: store.view.target.userId === user }"
                @click="pickUser(user)"
              >
                {{ user }}
              </button>
            </div>
          </div>
        </div>

        <p v-if="userTargetMissing" class="target-prompt" role="status">
          {{ t('flagAdmin.userScopePrompt', { org: store.view.target.orgId || 'org' }) }}
        </p>
      </section>

      <!-- Save / load inline error banner -->
      <div v-if="store.saveError || store.loadError" class="error-box" role="alert">
        {{ store.saveError || store.loadError }}
      </div>

      <!-- Search, filter pills & inline scope reset -->
      <div class="toolbar-row">
        <div class="search-box">
          <svg viewBox="0 0 20 20" fill="currentColor" class="search-icon" aria-hidden="true">
            <path
              fill-rule="evenodd"
              d="M8 4a4 4 0 100 8 4 4 0 000-8zM2 8a6 6 0 1110.89 3.476l4.817 4.817a1 1 0 01-1.414 1.414l-4.816-4.816A6 6 0 012 8z"
              clip-rule="evenodd"
            />
          </svg>
          <input
            v-model="searchQuery"
            type="search"
            class="search-input"
            :placeholder="t('flagAdmin.searchPlaceholder')"
            data-e2e="flag-search-input"
          />
        </div>

        <div class="filter-pills" role="group">
          <button
            v-for="pill in filterPills"
            :key="pill.id"
            type="button"
            class="filter-pill"
            :class="{ active: activeFilter === pill.id }"
            :data-e2e="`filter-pill-${pill.id}`"
            @click="activeFilter = pill.id"
          >
            {{ pill.label }}
          </button>
        </div>

        <button
          v-if="groupedFlags.length > 0"
          type="button"
          class="secondary-btn toggle-all-btn"
          data-e2e="flag-groups-toggle-all"
          @click="accordion.toggleAll()"
        >
          <svg
            aria-hidden="true"
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="m7 15 5 5 5-5" />
            <path d="m7 9 5-5 5 5" />
          </svg>
          {{ accordion.allClosed.value ? t('flagAdmin.expandAll') : t('flagAdmin.collapseAll') }}
        </button>

        <div
          v-if="!store.view.readOnly && store.activeScopeOverrideCount > 0"
          class="reset-controls"
        >
          <template v-if="confirmingReset">
            <button
              type="button"
              class="danger-btn"
              :disabled="store.resettingScope"
              data-e2e="reset-scope-confirm"
              @click="confirmResetScope"
            >
              {{ t('flagAdmin.resetConfirm') }}
            </button>
            <button
              type="button"
              class="secondary-btn"
              :disabled="store.resettingScope"
              @click="confirmingReset = false"
            >
              {{ t('flagAdmin.cancel') }}
            </button>
          </template>
          <button
            v-else
            type="button"
            class="secondary-btn"
            data-e2e="reset-scope-btn"
            @click="confirmingReset = true"
          >
            {{ t('flagAdmin.resetScope', { n: store.activeScopeOverrideCount }) }}
          </button>
        </div>
      </div>

      <!-- Empty search state -->
      <div v-if="groupedFlags.length === 0" class="empty-box">
        <p>{{ t('flagAdmin.emptySearch') }}</p>
        <button type="button" class="secondary-btn" @click="clearFilters">
          {{ t('flagAdmin.clearFilters') }}
        </button>
      </div>

      <!-- Grouped flag sections -->
      <div v-else class="sections-stack">
        <section
          v-for="group in groupedFlags"
          :key="group.id"
          class="flag-group"
          :class="{ 'flag-group--collapsed': !isGroupOpen(group.id) }"
          :data-e2e="`flag-group-${group.id}`"
        >
          <h2 class="group-heading">
            <button
              type="button"
              class="group-header"
              :aria-expanded="isGroupOpen(group.id)"
              :aria-controls="`flag-group-body-${group.id}`"
              :data-e2e="`flag-group-toggle-${group.id}`"
              @click="accordion.toggle(group.id)"
            >
              <span class="group-title">{{ t(group.titleKey) }}</span>
              <span v-if="!isGroupOpen(group.id) && groupSummary(group)" class="group-summary">
                {{ groupSummary(group) }}
              </span>
              <span class="group-count">{{ group.flags.length }}</span>
              <svg
                class="group-chevron"
                :class="{ open: isGroupOpen(group.id) }"
                aria-hidden="true"
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="m9 18 6-6-6-6" />
              </svg>
            </button>
          </h2>
          <div
            v-show="isGroupOpen(group.id)"
            :id="`flag-group-body-${group.id}`"
            class="group-body"
            :data-e2e="`flag-group-body-${group.id}`"
          >
            <FeatureFlagRow
              v-for="entry in group.flags"
              :key="entry.key"
              :entry="entry"
              :capabilities="store.view.capabilities"
              :read-only="store.view.readOnly"
              :saving="store.isSaving(entry.key)"
              :target-incomplete="userTargetMissing"
              @save="handleSave"
              @clear="handleClear"
            />
          </div>
        </section>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from '@/shared/i18n'
import { STORAGE_KEYS } from '@/shared/storage/keys'
import { createAccordion } from '@/shared/ui'
import { groupFlagsByCategory, isFlagBlocked, type FlagCategoryGroup } from '../categories'
import { useFeatureFlagsAdminStore } from '../store'
import type { FlagAdminEntry, FlagCategoryId, FlagOverrideScope, FlagValueScalar } from '../types'
import FeatureFlagRow from './FeatureFlagRow.vue'

type FilterId = 'all' | 'overridden' | 'blocked' | 'deprecated' | 'boolean' | 'quotas'

const store = useFeatureFlagsAdminStore()
const { t } = useI18n()

const searchQuery = ref('')
const activeFilter = ref<FilterId>('all')
const draftOrgId = ref('')
const draftUserId = ref('')
const confirmingReset = ref(false)

watch(
  () => store.view?.target,
  (target) => {
    if (!target) return
    draftOrgId.value = target.orgId
    draftUserId.value = target.userId
    confirmingReset.value = false
  },
  { immediate: true },
)

const selectedScope = computed<FlagOverrideScope>(() => store.view?.target.scopeType ?? 'org')

const userTargetMissing = computed(
  () => selectedScope.value === 'user' && !(store.view?.target.userId ?? '').trim(),
)

const capabilityEntries = computed(() => Object.entries(store.view?.capabilities ?? {}))

const allFlags = computed(() => store.view?.flags ?? [])

function isFlagDeprecatedOrMigration(entry: FlagAdminEntry): boolean {
  return entry.lifecycle === 'deprecated' || entry.lifecycle === 'migration'
}

const filterPills = computed<Array<{ id: FilterId; label: string }>>(() => {
  const flags = allFlags.value
  const overridden = flags.filter((f) => f.scopeOverrideValue !== null).length
  const blocked = flags.filter(isFlagBlocked).length
  const deprecated = flags.filter(isFlagDeprecatedOrMigration).length
  const booleans = flags.filter((f) => f.valueType === 'boolean').length
  const quotas = flags.filter((f) => f.valueType !== 'boolean').length
  return [
    { id: 'all', label: t('flagAdmin.filterAll', { n: flags.length }) },
    { id: 'overridden', label: t('flagAdmin.filterOverridden', { n: overridden }) },
    { id: 'blocked', label: t('flagAdmin.filterBlocked', { n: blocked }) },
    { id: 'deprecated', label: t('flagAdmin.filterDeprecated', { n: deprecated }) },
    { id: 'boolean', label: t('flagAdmin.filterBoolean', { n: booleans }) },
    { id: 'quotas', label: t('flagAdmin.filterQuotas', { n: quotas }) },
  ]
})

const filteredFlags = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return allFlags.value.filter((entry) => {
    if (activeFilter.value === 'overridden' && entry.scopeOverrideValue === null) return false
    if (activeFilter.value === 'blocked' && !isFlagBlocked(entry)) return false
    if (activeFilter.value === 'deprecated' && !isFlagDeprecatedOrMigration(entry)) return false
    if (activeFilter.value === 'boolean' && entry.valueType !== 'boolean') return false
    if (activeFilter.value === 'quotas' && entry.valueType === 'boolean') return false
    if (!q) return true
    return (
      entry.key.toLowerCase().includes(q) ||
      entry.description.toLowerCase().includes(q) ||
      (entry.legacyEnvVar?.toLowerCase().includes(q) ?? false) ||
      (entry.lifecycleNote?.toLowerCase().includes(q) ?? false)
    )
  })
})

const groupedFlags = computed(() => groupFlagsByCategory(filteredFlags.value))

const accordion = createAccordion({
  storageKey: STORAGE_KEYS.featureFlagsCollapsed,
})

watch(
  groupedFlags,
  (nextGroups, prevGroups = []) => {
    const nextIds = new Set(nextGroups.map((g) => g.id))
    for (const prev of prevGroups) {
      if (!nextIds.has(prev.id)) accordion.unregister(prev.id)
    }
    for (const group of nextGroups) {
      accordion.register(group.id)
    }
  },
  { immediate: true },
)

function isGroupOpen(id: FlagCategoryId): boolean {
  return accordion.isOpen(id)
}

function groupSummary(group: FlagCategoryGroup): string {
  const overridden = group.flags.filter((f) => f.scopeOverrideValue !== null).length
  const blocked = group.flags.filter(isFlagBlocked).length
  const parts: string[] = []
  if (overridden === 1) parts.push(t('flagAdmin.groupOverriddenOne'))
  else if (overridden > 1) parts.push(t('flagAdmin.groupOverriddenMany', { n: overridden }))
  if (blocked === 1) parts.push(t('flagAdmin.groupBlockedOne'))
  else if (blocked > 1) parts.push(t('flagAdmin.groupBlockedMany', { n: blocked }))
  return parts.join(' \u00b7 ')
}

async function switchScope(scope: FlagOverrideScope): Promise<void> {
  if (scope === selectedScope.value) return
  confirmingReset.value = false
  const org = store.view?.allowedOrgId || draftOrgId.value || store.view?.knownOrgs[0] || ''
  const user = scope === 'user' ? draftUserId.value || store.view?.knownUsers[0] || '' : ''
  await store.selectScope(scope, org, user)
}

async function applyTargetInputs(): Promise<void> {
  const org = store.view?.allowedOrgId || draftOrgId.value.trim()
  const user = selectedScope.value === 'user' ? draftUserId.value.trim() : ''
  await store.selectScope(selectedScope.value, org, user)
}

async function pickOrg(org: string): Promise<void> {
  draftOrgId.value = org
  const user = selectedScope.value === 'user' ? draftUserId.value.trim() : ''
  await store.selectScope(selectedScope.value, org, user)
}

async function pickUser(user: string): Promise<void> {
  draftUserId.value = user
  const org = store.view?.allowedOrgId || draftOrgId.value.trim()
  await store.selectScope('user', org, user)
}

async function handleSave(flagKey: string, value: FlagValueScalar): Promise<void> {
  await store.saveOverride(flagKey, value)
}

async function handleClear(flagKey: string): Promise<void> {
  await store.clearOverride(flagKey)
}

async function confirmResetScope(): Promise<void> {
  const ok = await store.resetCurrentScope()
  if (ok) {
    confirmingReset.value = false
  }
}

function clearFilters(): void {
  searchQuery.value = ''
  activeFilter.value = 'all'
}

onMounted(() => {
  void store.load()
})
</script>

<style scoped>
.flags-dashboard {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 1040px;
  margin: 0 auto;
}

.skeleton-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.skeleton-bar {
  height: 56px;
  border-radius: var(--radius);
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  opacity: 0.7;
}

.skeleton-bar--wide {
  height: 84px;
}

.readonly-banner {
  padding: 10px 14px;
  border-radius: var(--radius);
  border: 1px solid var(--warning);
  background: var(--warning-muted);
  color: var(--text);
  font-size: 13px;
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: var(--radius);
  border: 1px solid var(--error);
  background: color-mix(in srgb, var(--error) 10%, var(--bg-surface));
  color: var(--text);
  font-size: 13px;
}

.scope-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.scope-top-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
}

.scope-control-group,
.capabilities-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.control-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.segmented {
  height: 36px;
  display: inline-flex;
  gap: 2px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 3px;
}

.segmented button {
  min-width: 90px;
  height: 28px;
  padding: 0 12px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
  background: transparent;
  border: none;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition);
}

.segmented button:hover {
  background: var(--bg-hover);
  color: var(--text);
}

.segmented button.active {
  background: var(--accent-muted);
  color: var(--accent);
  font-weight: 600;
}

.capability-pills {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
}

.cap-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 24px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text-secondary);
}

.cap-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.cap-dot--on {
  background: var(--success);
}

.cap-dot--off {
  background: var(--text-muted);
}

.target-inputs-row {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}

.target-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 240px;
}

.field-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.locked-org {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  font-size: 13px;
  color: var(--text);
}

.locked-org code {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 12px;
}

.lock-icon {
  width: 14px;
  height: 14px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.locked-hint {
  font-size: 11px;
  color: var(--text-muted);
}

.inline-target-form {
  display: flex;
  align-items: center;
  gap: 6px;
}

.text-input {
  height: 34px;
  min-width: 180px;
  padding: 0 10px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 13px;
  color: var(--text);
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
}

.quick-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip-btn {
  height: 24px;
  padding: 0 8px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text-secondary);
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 4px;
  cursor: pointer;
  transition: all var(--transition);
}

.chip-btn:hover {
  color: var(--text);
  border-color: var(--border-light);
}

.chip-btn.active {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--accent-muted);
}

.target-prompt {
  font-size: 12px;
  color: var(--warning);
}

.toolbar-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.search-box {
  position: relative;
  flex: 1;
  min-width: 220px;
}

.search-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  width: 15px;
  height: 15px;
  color: var(--text-muted);
  pointer-events: none;
}

.search-input {
  width: 100%;
  height: 36px;
  padding: 0 12px 0 32px;
  font-size: 13px;
  color: var(--text);
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.filter-pills {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}

.filter-pill {
  height: 32px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 999px;
  cursor: pointer;
  transition: all var(--transition);
}

.filter-pill:hover {
  color: var(--text);
  border-color: var(--border-light);
}

.filter-pill.active {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--accent-muted);
}

.toggle-all-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.reset-controls {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.secondary-btn {
  height: 34px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text);
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition);
}

.secondary-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
}

.danger-btn {
  height: 34px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 600;
  color: var(--on-accent);
  background: var(--error);
  border: 1px solid var(--error);
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.secondary-btn:disabled,
.danger-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.segmented button:focus-visible,
.text-input:focus-visible,
.search-input:focus-visible,
.filter-pill:focus-visible,
.chip-btn:focus-visible,
.secondary-btn:focus-visible,
.danger-btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.empty-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 36px 20px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  color: var(--text-secondary);
  font-size: 13px;
}

.sections-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.flag-group {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.group-heading {
  margin: 0;
}

.group-header {
  width: 100%;
  min-height: 44px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 16px;
  background: var(--bg-elevated);
  border: none;
  border-radius: calc(var(--radius) - 1px) calc(var(--radius) - 1px) 0 0;
  color: var(--text);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background var(--transition);
}

.flag-group--collapsed .group-header {
  border-radius: calc(var(--radius) - 1px);
}

.group-header:hover {
  background: var(--bg-hover);
}

.group-header:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}

.group-title {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}

.group-summary {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.group-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 22px;
  padding: 0 7px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 999px;
}

.group-chevron {
  flex-shrink: 0;
  color: var(--text-secondary);
  transition: transform var(--transition);
}

.group-chevron.open {
  transform: rotate(90deg);
}

.group-body {
  display: flex;
  flex-direction: column;
  border-top: 1px solid var(--border);
}
</style>

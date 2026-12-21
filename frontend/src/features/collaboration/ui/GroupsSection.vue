<template>
  <section
    class="groups-section ui-card"
    aria-labelledby="groups-heading"
    data-e2e="groups-section"
  >
    <header class="section-header">
      <div class="section-title-group">
        <h2 id="groups-heading" class="section-title">{{ t('groups.title') }}</h2>
        <span class="ui-chip" data-e2e="groups-count">
          {{ t('groups.count', { n: store.groups.length }) }}
        </span>
      </div>
      <form class="create-row" data-e2e="groups-create-form" @submit.prevent="onCreate">
        <input
          v-model="newName"
          type="text"
          class="ui-input"
          maxlength="120"
          :placeholder="t('groups.namePlaceholder')"
          :aria-label="t('groups.namePlaceholder')"
          :disabled="busy"
          data-e2e="groups-create-input"
        />
        <button
          type="submit"
          class="ui-btn ui-btn--sm"
          :disabled="busy || !newName.trim()"
          data-e2e="groups-create-btn"
        >
          {{ t('groups.create') }}
        </button>
      </form>
    </header>

    <div class="section-body">
      <p class="section-intro">{{ t('groups.subtitle') }}</p>

      <div v-if="errorMessage" class="notice error" role="alert" data-e2e="groups-error">
        {{ errorMessage }}
      </div>

      <p v-if="store.loading && !store.groups.length" class="state-note" role="status">
        {{ t('collab.loading') }}
      </p>
      <div v-else-if="!store.groups.length" class="empty-state" data-e2e="groups-empty">
        <p class="empty-title">{{ t('groups.emptyTitle') }}</p>
        <p class="empty-hint">{{ t('groups.emptyHint') }}</p>
      </div>

      <ul v-else class="groups-list" data-e2e="groups-list">
        <li
          v-for="group in store.groups"
          :key="group.id"
          class="group-row"
          data-e2e="group-row"
          :data-group-id="group.id"
        >
          <div class="group-head">
            <template v-if="renamingId === group.id">
              <input
                v-model="renameValue"
                type="text"
                class="ui-input rename-input"
                maxlength="120"
                :aria-label="t('groups.rename')"
                data-e2e="group-rename-input"
                @keydown.enter.prevent="onRename(group.id)"
                @keydown.esc.prevent="renamingId = null"
              />
              <button
                type="button"
                class="ui-btn ui-btn--sm"
                :disabled="busy || !renameValue.trim()"
                data-e2e="group-rename-save"
                @click="onRename(group.id)"
              >
                {{ t('collab.save') }}
              </button>
              <button
                type="button"
                class="ui-btn ui-btn--ghost ui-btn--sm"
                @click="renamingId = null"
              >
                {{ t('collab.cancel') }}
              </button>
            </template>
            <template v-else>
              <button
                type="button"
                class="group-toggle"
                :aria-expanded="expandedId === group.id"
                data-e2e="group-toggle"
                @click="toggle(group.id)"
              >
                <span class="group-name" data-e2e="group-name">{{ group.name }}</span>
                <span class="ui-chip ui-chip--label" data-e2e="group-member-count">
                  {{ t('groups.memberCount', { n: group.memberCount }) }}
                </span>
              </button>
              <div class="group-actions">
                <button
                  type="button"
                  class="ui-btn ui-btn--ghost ui-btn--sm"
                  :disabled="busy"
                  data-e2e="group-rename-btn"
                  @click="startRename(group.id, group.name)"
                >
                  {{ t('groups.rename') }}
                </button>
                <button
                  v-if="confirmingDeleteId !== group.id"
                  type="button"
                  class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--sm"
                  :disabled="busy"
                  data-e2e="group-delete-btn"
                  @click="confirmingDeleteId = group.id"
                >
                  {{ t('groups.delete') }}
                </button>
                <template v-else>
                  <span class="confirm-text">{{ t('groups.deleteConfirm') }}</span>
                  <button
                    type="button"
                    class="ui-btn ui-btn--danger ui-btn--sm"
                    :disabled="busy"
                    data-e2e="group-delete-confirm"
                    @click="onDelete(group.id)"
                  >
                    {{ t('groups.delete') }}
                  </button>
                  <button
                    type="button"
                    class="ui-btn ui-btn--ghost ui-btn--sm"
                    @click="confirmingDeleteId = null"
                  >
                    {{ t('collab.cancel') }}
                  </button>
                </template>
              </div>
            </template>
          </div>

          <div v-if="expandedId === group.id" class="group-members" data-e2e="group-members">
            <div class="member-add-row">
              <div class="member-search-wrap">
                <input
                  v-model="memberQuery"
                  type="text"
                  class="ui-input"
                  :placeholder="t('groups.addMemberPlaceholder')"
                  :disabled="busy"
                  autocomplete="off"
                  data-e2e="group-member-input"
                  @focus="onMemberSearch"
                  @input="onMemberSearch"
                />
                <ul
                  v-if="showSuggestions && memberSuggestions.length"
                  class="suggestions-list ui-menu"
                  role="listbox"
                  data-e2e="group-member-suggestions"
                >
                  <li v-for="m in memberSuggestions" :key="m.userId">
                    <button
                      type="button"
                      class="ui-menu__item"
                      data-e2e="group-member-option"
                      @click="onAddMember(group.id, m.userId)"
                    >
                      {{ m.displayName || m.email || m.userId }}
                    </button>
                  </li>
                </ul>
              </div>
            </div>
            <p v-if="!currentMembers.length" class="muted-note" data-e2e="group-members-empty">
              {{ t('groups.membersEmpty') }}
            </p>
            <ul v-else class="member-list">
              <li
                v-for="m in currentMembers"
                :key="m.userId"
                class="member-row"
                data-e2e="group-member-row"
                :data-user-id="m.userId"
              >
                <span class="member-name">{{ m.displayName || m.email || m.userId }}</span>
                <span v-if="m.email && m.displayName" class="member-email">{{ m.email }}</span>
                <button
                  type="button"
                  class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--sm"
                  :disabled="busy"
                  data-e2e="group-member-remove"
                  @click="onRemoveMember(group.id, m.userId)"
                >
                  {{ t('collab.remove') }}
                </button>
              </li>
            </ul>
          </div>
        </li>
      </ul>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from '@/shared/i18n'
import { useGroupsStore } from '../groupsStore'
import { useCollaborationStore } from '../store'

const { t } = useI18n()
const store = useGroupsStore()
const collabStore = useCollaborationStore()

const newName = ref('')
const busy = ref(false)
const errorMessage = ref<string | null>(null)
const expandedId = ref<string | null>(null)
const renamingId = ref<string | null>(null)
const renameValue = ref('')
const confirmingDeleteId = ref<string | null>(null)
const memberQuery = ref('')
const showSuggestions = ref(false)

const currentMembers = computed(() =>
  expandedId.value ? (store.members[expandedId.value] ?? []) : [],
)

const memberSuggestions = computed(() => {
  const existing = new Set(currentMembers.value.map((m) => m.userId))
  return collabStore.orgMembers.filter((m) => !existing.has(m.userId))
})

async function run(action: () => Promise<unknown>): Promise<boolean> {
  busy.value = true
  errorMessage.value = null
  try {
    await action()
    return true
  } catch (e) {
    errorMessage.value = (e as Error).message || t('groups.error')
    return false
  } finally {
    busy.value = false
  }
}

async function onCreate(): Promise<void> {
  const name = newName.value.trim()
  if (!name) return
  if (await run(() => store.create(name))) newName.value = ''
}

function startRename(groupId: string, name: string): void {
  renamingId.value = groupId
  renameValue.value = name
}

async function onRename(groupId: string): Promise<void> {
  const name = renameValue.value.trim()
  if (!name) return
  if (await run(() => store.rename(groupId, name))) renamingId.value = null
}

async function onDelete(groupId: string): Promise<void> {
  await run(() => store.remove(groupId))
  confirmingDeleteId.value = null
  if (expandedId.value === groupId) expandedId.value = null
}

async function toggle(groupId: string): Promise<void> {
  if (expandedId.value === groupId) {
    expandedId.value = null
    return
  }
  expandedId.value = groupId
  memberQuery.value = ''
  showSuggestions.value = false
  await run(() => store.loadMembers(groupId))
}

async function onMemberSearch(): Promise<void> {
  showSuggestions.value = true
  await collabStore.searchOrgMembers(memberQuery.value)
}

async function onAddMember(groupId: string, userId: string): Promise<void> {
  showSuggestions.value = false
  memberQuery.value = ''
  await run(() => store.addMember(groupId, userId))
}

async function onRemoveMember(groupId: string, userId: string): Promise<void> {
  await run(() => store.removeMember(groupId, userId))
}

onMounted(() => {
  void store.load()
})
</script>

<style scoped>
.groups-section {
  overflow: visible;
}

.section-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  min-height: 52px;
  padding: 10px 16px 10px 20px;
  border-bottom: 1px solid var(--border);
}

.section-title-group {
  display: flex;
  align-items: center;
  gap: 10px;
}

.section-title {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.create-row {
  display: flex;
  gap: 8px;
}

.section-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 20px 20px;
}

.section-intro {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}

.notice.error {
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 13px;
}

.state-note,
.muted-note {
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.empty-state {
  padding: 20px 16px;
  border: 1px dashed var(--border-light);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  text-align: center;
}

.empty-title {
  margin: 0;
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
}

.empty-hint {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.groups-list,
.member-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.group-row {
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
}

.group-toggle {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  padding: 0;
  border: none;
  background: none;
  color: var(--text);
  cursor: pointer;
}

.group-name {
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.confirm-text {
  color: var(--text-secondary);
  font-size: 12px;
}

.rename-input {
  flex: 1;
}

.group-members {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 10px 10px;
  border-top: 1px solid var(--border);
}

.member-search-wrap {
  position: relative;
}

.suggestions-list {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  left: 0;
  z-index: 20;
  max-height: 180px;
  overflow-y: auto;
  margin: 0;
  list-style: none;
}

.member-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.member-name {
  color: var(--text);
  font-size: 13px;
}

.member-email {
  flex: 1;
  color: var(--text-muted);
  font-size: 12px;
}

.member-row .ui-btn {
  margin-left: auto;
}
</style>

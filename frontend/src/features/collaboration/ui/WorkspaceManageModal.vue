<template>
  <Teleport to="body">
    <div
      class="collab-modal-backdrop"
      data-e2e="workspace-manage-modal"
      @click.self="emit('close')"
    >
      <div class="collab-modal ui-pop" role="dialog" aria-modal="true" :aria-label="modalTitle">
        <header class="collab-modal-header">
          <h3 class="collab-modal-title">{{ modalTitle }}</h3>
          <CloseButton
            class="collab-modal-close"
            :label="t('collab.close')"
            data-e2e="workspace-modal-close"
            @click="emit('close')"
          />
        </header>

        <div class="collab-modal-body">
          <p v-if="errorMessage" class="modal-error" role="alert" data-e2e="workspace-modal-error">
            {{ errorMessage }}
          </p>

          <form class="modal-section" @submit.prevent="onSubmit">
            <div class="field-group">
              <label class="ui-label" for="ws-name-input">{{ t('workspaces.name') }}</label>
              <input
                id="ws-name-input"
                v-model="name"
                type="text"
                class="ui-input"
                required
                :placeholder="t('workspaces.namePlaceholder')"
                :disabled="saving"
                data-e2e="workspace-name-input"
              />
            </div>

            <div class="field-group">
              <label class="ui-label" for="ws-desc-input">{{ t('workspaces.description') }}</label>
              <textarea
                id="ws-desc-input"
                v-model="description"
                rows="2"
                class="ui-textarea"
                :placeholder="t('workspaces.descriptionPlaceholder')"
                :disabled="saving"
                data-e2e="workspace-description-input"
              />
            </div>

            <div v-if="!authStore.isSingleUser" class="field-group">
              <span class="ui-label">{{ t('workspaces.visibility') }}</span>
              <div
                class="ui-segmented visibility-segmented"
                role="group"
                :aria-label="t('workspaces.visibility')"
                data-e2e="workspace-visibility-toggle"
              >
                <button
                  type="button"
                  :aria-pressed="visibility === 'org'"
                  :disabled="saving"
                  data-e2e="workspace-visibility-org"
                  @click="visibility = 'org'"
                >
                  {{ t('workspaces.visibility.org') }}
                </button>
                <button
                  type="button"
                  :aria-pressed="visibility === 'restricted'"
                  :disabled="saving"
                  data-e2e="workspace-visibility-restricted"
                  @click="visibility = 'restricted'"
                >
                  <svg
                    class="ui-icon ui-icon--12 ui-icon--regular"
                    viewBox="0 0 24 24"
                    aria-hidden="true"
                  >
                    <rect x="5" y="11" width="14" height="10" rx="2" />
                    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                  </svg>
                  {{ t('workspaces.visibility.restricted') }}
                </button>
              </div>
              <p class="field-hint">
                {{
                  visibility === 'restricted'
                    ? t('workspaces.visibility.restrictedHint')
                    : t('workspaces.visibility.orgHint')
                }}
              </p>
            </div>

            <div class="form-actions">
              <button
                type="button"
                class="ui-btn"
                :disabled="saving"
                data-e2e="workspace-cancel-btn"
                @click="emit('close')"
              >
                {{ t('collab.cancel') }}
              </button>
              <button
                type="submit"
                class="ui-btn ui-btn--primary"
                :disabled="saving || !name.trim()"
                data-e2e="workspace-save-btn"
              >
                {{
                  saving
                    ? t('collab.saving')
                    : isEdit
                      ? t('collab.save')
                      : t('workspaces.createSubmit')
                }}
              </button>
            </div>
          </form>

          <section
            v-if="showMembers"
            class="modal-section modal-section--divider"
            data-e2e="workspace-members-section"
          >
            <h4 class="ui-section-title">{{ t('workspaces.members') }}</h4>

            <div class="member-add-row">
              <div class="member-search-wrap">
                <input
                  v-model="memberQuery"
                  type="text"
                  class="ui-input"
                  :placeholder="t('workspaces.memberInputPlaceholder')"
                  :disabled="memberBusy"
                  autocomplete="off"
                  data-e2e="workspace-member-input"
                  @focus="onMemberInputFocus"
                  @input="onMemberInput"
                />
                <ul
                  v-if="showSuggestions && (filteredSuggestions.length || groupSuggestions.length)"
                  class="suggestions-list ui-menu"
                  role="listbox"
                  data-e2e="workspace-org-suggestions"
                >
                  <li v-for="group in groupSuggestions" :key="`group-${group.id}`">
                    <button
                      type="button"
                      class="ui-menu__item suggestion-item"
                      data-e2e="workspace-group-option"
                      @click="pickGroup(group)"
                    >
                      <span class="suggestion-name">{{ group.name }}</span>
                      <span class="suggestion-email">
                        {{ t('share.groupOption', { n: group.memberCount }) }}
                      </span>
                    </button>
                  </li>
                  <li v-for="orgMember in filteredSuggestions" :key="orgMember.userId">
                    <button
                      type="button"
                      class="ui-menu__item suggestion-item"
                      data-e2e="workspace-org-member-option"
                      @click="pickOrgMember(orgMember)"
                    >
                      <span class="suggestion-name">{{
                        orgMember.displayName || orgMember.email || orgMember.userId
                      }}</span>
                      <span
                        v-if="orgMember.email && orgMember.displayName"
                        class="suggestion-email"
                      >
                        {{ orgMember.email }}
                      </span>
                    </button>
                  </li>
                </ul>
              </div>

              <select
                v-model="newMemberRole"
                class="ui-select role-select"
                :aria-label="t('workspaces.memberRole')"
                :disabled="memberBusy"
                data-e2e="workspace-member-role-select"
              >
                <option value="viewer">{{ t('collab.role.viewer') }}</option>
                <option value="editor">{{ t('collab.role.editor') }}</option>
                <option value="admin">{{ t('collab.role.admin') }}</option>
              </select>

              <button
                type="button"
                class="ui-btn"
                :disabled="memberBusy || !canAddMember"
                data-e2e="workspace-member-add-btn"
                @click="onAddMember"
              >
                {{ t('workspaces.addMember') }}
              </button>
            </div>

            <p v-if="loadingMembers" class="muted-note">{{ t('collab.loading') }}</p>
            <p v-else-if="!members.length" class="muted-note" data-e2e="workspace-members-empty">
              {{ t('workspaces.membersEmpty') }}
            </p>
            <ul v-else class="member-list" data-e2e="workspace-members-list">
              <li
                v-for="member in members"
                :key="member.id"
                class="member-row"
                data-e2e="workspace-member-row"
                :data-member-id="member.id"
              >
                <div class="member-identity">
                  <span class="member-name">{{
                    member.displayName || member.email || member.userId
                  }}</span>
                  <span v-if="member.email && member.displayName" class="member-email">
                    {{ member.email }}
                  </span>
                  <span
                    v-if="member.groupId"
                    class="ui-chip ui-chip--info"
                    data-e2e="workspace-member-group-chip"
                  >
                    {{ t('share.groupChip') }}
                  </span>
                  <span v-else-if="!member.userId" class="ui-chip ui-chip--label">
                    {{ t('collab.pendingInvite') }}
                  </span>
                </div>
                <div class="member-controls">
                  <select
                    class="ui-select role-select role-select--sm"
                    :value="member.role"
                    :aria-label="t('workspaces.memberRole')"
                    :disabled="memberBusy"
                    data-e2e="workspace-member-row-role"
                    @change="
                      onChangeMemberRole(
                        member,
                        ($event.target as HTMLSelectElement).value as WorkspaceRole,
                      )
                    "
                  >
                    <option value="viewer">{{ t('collab.role.viewer') }}</option>
                    <option value="editor">{{ t('collab.role.editor') }}</option>
                    <option value="admin">{{ t('collab.role.admin') }}</option>
                  </select>
                  <button
                    type="button"
                    class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--sm"
                    :disabled="memberBusy"
                    :aria-label="t('workspaces.removeMember')"
                    data-e2e="workspace-member-remove-btn"
                    @click="onRemoveMember(member.id)"
                  >
                    {{ t('collab.remove') }}
                  </button>
                </div>
              </li>
            </ul>
          </section>

          <section
            v-if="canTransferOwnership"
            class="modal-section modal-section--divider"
            data-e2e="workspace-ownership-section"
          >
            <h4 class="ui-section-title">{{ t('ownership.title') }}</h4>
            <p v-if="currentOwnerLabel" class="muted-note" data-e2e="workspace-current-owner">
              {{ t('ownership.currentOwner', { owner: currentOwnerLabel }) }}
            </p>
            <div class="member-add-row">
              <div class="member-search-wrap">
                <input
                  v-model="ownerQuery"
                  type="text"
                  class="ui-input"
                  :placeholder="t('ownership.inputPlaceholder')"
                  :disabled="transferringOwner"
                  autocomplete="off"
                  data-e2e="workspace-owner-input"
                  @focus="onOwnerInputFocus"
                  @input="onOwnerInput"
                />
                <ul
                  v-if="showOwnerSuggestions && ownerSuggestions.length"
                  class="suggestions-list ui-menu"
                  role="listbox"
                  data-e2e="workspace-owner-suggestions"
                >
                  <li v-for="orgMember in ownerSuggestions" :key="orgMember.userId">
                    <button
                      type="button"
                      class="ui-menu__item suggestion-item"
                      data-e2e="workspace-owner-option"
                      @click="pickNewOwner(orgMember)"
                    >
                      <span class="suggestion-name">{{
                        orgMember.displayName || orgMember.email || orgMember.userId
                      }}</span>
                      <span
                        v-if="orgMember.email && orgMember.displayName"
                        class="suggestion-email"
                      >
                        {{ orgMember.email }}
                      </span>
                    </button>
                  </li>
                </ul>
              </div>
              <button
                type="button"
                class="ui-btn"
                :disabled="transferringOwner || !selectedNewOwner"
                data-e2e="workspace-owner-transfer-btn"
                @click="onTransferOwner"
              >
                {{ transferringOwner ? t('ownership.transferring') : t('ownership.transfer') }}
              </button>
            </div>
            <p class="field-hint">{{ t('ownership.workspaceHint') }}</p>
          </section>

          <section
            v-if="isEdit && workspace"
            class="modal-section modal-section--divider danger-section"
          >
            <button
              type="button"
              class="ui-btn ui-btn--danger"
              :disabled="deleting"
              data-e2e="workspace-delete-btn"
              @click="onDelete"
            >
              {{ t('workspaces.delete') }}
            </button>
          </section>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useI18n } from '@/shared/i18n'
import { CloseButton } from '@/shared/ui'
import { useGroupsStore } from '../groupsStore'
import { useCollaborationStore } from '../store'
import type {
  AddWorkspaceMemberInput,
  Group,
  OrgMember,
  Workspace,
  WorkspaceMember,
  WorkspaceRole,
  WorkspaceVisibility,
} from '../types'

const props = withDefaults(
  defineProps<{
    workspace?: Workspace | null
  }>(),
  { workspace: null },
)

const emit = defineEmits<{
  close: []
  created: [workspace: Workspace]
  updated: [workspace: Workspace]
  deleted: [workspaceId: string]
}>()

const { t } = useI18n()
const authStore = useAuthStore()
const collabStore = useCollaborationStore()
const groupsStore = useGroupsStore()

const isEdit = computed(() => Boolean(props.workspace))
// Single-user: one principal, so members, groups and ownership have no one to act on;
// the workspace stays useful as a folder (name, description, delete).
const showMembers = computed(() => isEdit.value && !authStore.isSingleUser)
const modalTitle = computed(() =>
  isEdit.value ? t('workspaces.manageTitle') : t('workspaces.createTitle'),
)

const name = ref(props.workspace?.name ?? '')
const description = ref(props.workspace?.description ?? '')
const visibility = ref<WorkspaceVisibility>(props.workspace?.visibility ?? 'org')
const localOwnerId = ref<string>(props.workspace?.createdByUserId ?? '')
const saving = ref(false)
const deleting = ref(false)
const transferringOwner = ref(false)
const errorMessage = ref<string | null>(null)

const loadingMembers = ref(false)
const memberBusy = ref(false)
const memberQuery = ref('')
const selectedOrgMember = ref<OrgMember | null>(null)
const selectedGroup = ref<Group | null>(null)
const showSuggestions = ref(false)
const newMemberRole = ref<WorkspaceRole>('editor')

const ownerQuery = ref('')
const selectedNewOwner = ref<OrgMember | null>(null)
const showOwnerSuggestions = ref(false)

const canTransferOwnership = computed(() => {
  if (!isEdit.value || !props.workspace) return false
  if (authStore.isSingleUser) return false
  const uid = authStore.principal?.userId
  if (!uid) return false
  return (
    localOwnerId.value === uid ||
    authStore.can('org:manage') ||
    authStore.can('platform:manage') ||
    authStore.isAdmin
  )
})

const currentOwnerLabel = computed(() => {
  const ownerId = localOwnerId.value
  if (!ownerId) return ''
  if (authStore.principal?.userId === ownerId) {
    return authStore.principal.displayName || authStore.principal.email || ownerId
  }
  const match = collabStore.orgMembers.find((m) => m.userId === ownerId)
  return match?.displayName || match?.email || ownerId
})

const ownerSuggestions = computed(() =>
  collabStore.orgMembers.filter((m) => m.userId !== localOwnerId.value),
)

const members = computed<WorkspaceMember[]>(() =>
  props.workspace ? (collabStore.workspaceMembers[props.workspace.id] ?? []) : [],
)

const filteredSuggestions = computed(() => {
  const existingUserIds = new Set(members.value.map((m) => m.userId).filter(Boolean))
  const existingEmails = new Set(members.value.map((m) => m.email?.toLowerCase()).filter(Boolean))
  return collabStore.orgMembers.filter((m) => {
    if (existingUserIds.has(m.userId)) return false
    if (m.email && existingEmails.has(m.email.toLowerCase())) return false
    return true
  })
})

const groupSuggestions = computed(() => {
  const existing = new Set(members.value.map((m) => m.groupId).filter(Boolean))
  const needle = selectedGroup.value ? '' : memberQuery.value.trim().toLowerCase()
  return groupsStore.groups.filter(
    (g) => !existing.has(g.id) && (!needle || g.name.toLowerCase().includes(needle)),
  )
})

const canAddMember = computed(() => {
  if (selectedOrgMember.value || selectedGroup.value) return true
  const raw = memberQuery.value.trim()
  return raw.includes('@') && raw.length >= 3
})

watch(
  () => props.workspace,
  (ws) => {
    name.value = ws?.name ?? ''
    description.value = ws?.description ?? ''
    visibility.value = ws?.visibility ?? 'org'
    localOwnerId.value = ws?.createdByUserId ?? ''
    ownerQuery.value = ''
    selectedNewOwner.value = null
    showOwnerSuggestions.value = false
    errorMessage.value = null
    if (ws && !authStore.isSingleUser) void fetchMembers(ws.id)
  },
)

async function fetchMembers(workspaceId: string): Promise<void> {
  loadingMembers.value = true
  try {
    await collabStore.loadWorkspaceMembers(workspaceId)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('workspaces.memberError')
  } finally {
    loadingMembers.value = false
  }
}

async function onMemberInputFocus(): Promise<void> {
  showSuggestions.value = true
  if (!groupsStore.loaded && !groupsStore.loading) void groupsStore.load()
  await collabStore.searchOrgMembers(memberQuery.value)
}

async function onMemberInput(): Promise<void> {
  selectedOrgMember.value = null
  selectedGroup.value = null
  showSuggestions.value = true
  await collabStore.searchOrgMembers(memberQuery.value)
}

function pickGroup(group: Group): void {
  selectedGroup.value = group
  selectedOrgMember.value = null
  memberQuery.value = group.name
  showSuggestions.value = false
}

function pickOrgMember(member: OrgMember): void {
  selectedGroup.value = null
  selectedOrgMember.value = member
  memberQuery.value = member.displayName || member.email || member.userId
  showSuggestions.value = false
}

async function onSubmit(): Promise<void> {
  const trimmedName = name.value.trim()
  if (!trimmedName || saving.value) return
  saving.value = true
  errorMessage.value = null
  const trimmedDesc = description.value.trim()
  try {
    if (props.workspace) {
      const updated = await collabStore.updateWorkspace(props.workspace.id, {
        name: trimmedName,
        description: trimmedDesc || null,
        visibility: visibility.value,
      })
      emit('updated', updated)
    } else {
      const created = await collabStore.createWorkspace({
        name: trimmedName,
        description: trimmedDesc || null,
        visibility: visibility.value,
      })
      emit('created', created)
      emit('close')
    }
  } catch (e) {
    errorMessage.value = (e as Error).message || t('workspaces.saveError')
  } finally {
    saving.value = false
  }
}

async function onAddMember(): Promise<void> {
  if (!props.workspace || !canAddMember.value || memberBusy.value) return
  memberBusy.value = true
  errorMessage.value = null
  try {
    const payload: AddWorkspaceMemberInput = selectedGroup.value
      ? { groupId: selectedGroup.value.id, role: newMemberRole.value }
      : selectedOrgMember.value
        ? { userId: selectedOrgMember.value.userId, role: newMemberRole.value }
        : { email: memberQuery.value.trim(), role: newMemberRole.value }
    await collabStore.addWorkspaceMember(props.workspace.id, payload)
    memberQuery.value = ''
    selectedOrgMember.value = null
    selectedGroup.value = null
    showSuggestions.value = false
  } catch (e) {
    errorMessage.value = (e as Error).message || t('workspaces.memberError')
  } finally {
    memberBusy.value = false
  }
}

async function onChangeMemberRole(member: WorkspaceMember, role: WorkspaceRole): Promise<void> {
  if (!props.workspace || memberBusy.value || member.role === role) return
  memberBusy.value = true
  errorMessage.value = null
  try {
    const payload: AddWorkspaceMemberInput = member.groupId
      ? { groupId: member.groupId, role }
      : member.userId
        ? { userId: member.userId, role }
        : { email: member.email ?? undefined, role }
    await collabStore.addWorkspaceMember(props.workspace.id, payload)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('workspaces.memberError')
  } finally {
    memberBusy.value = false
  }
}

async function onRemoveMember(memberId: string): Promise<void> {
  if (!props.workspace || memberBusy.value) return
  memberBusy.value = true
  errorMessage.value = null
  try {
    await collabStore.removeWorkspaceMember(props.workspace.id, memberId)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('workspaces.memberError')
  } finally {
    memberBusy.value = false
  }
}

async function onOwnerInputFocus(): Promise<void> {
  showOwnerSuggestions.value = true
  await collabStore.searchOrgMembers(ownerQuery.value)
}

async function onOwnerInput(): Promise<void> {
  selectedNewOwner.value = null
  showOwnerSuggestions.value = true
  await collabStore.searchOrgMembers(ownerQuery.value)
}

function pickNewOwner(member: OrgMember): void {
  selectedNewOwner.value = member
  ownerQuery.value = member.displayName || member.email || member.userId
  showOwnerSuggestions.value = false
}

async function onTransferOwner(): Promise<void> {
  if (
    !props.workspace ||
    !canTransferOwnership.value ||
    !selectedNewOwner.value ||
    transferringOwner.value
  ) {
    return
  }
  transferringOwner.value = true
  errorMessage.value = null
  try {
    const target = selectedNewOwner.value
    const updated = await collabStore.transferWorkspaceOwner(props.workspace.id, target.userId)
    localOwnerId.value = updated.createdByUserId ?? target.userId
    ownerQuery.value = ''
    selectedNewOwner.value = null
    showOwnerSuggestions.value = false
    emit('updated', updated)
    if (!updated.canManage) {
      emit('close')
    }
  } catch (e) {
    errorMessage.value = (e as Error).message || t('ownership.transferError')
  } finally {
    transferringOwner.value = false
  }
}

async function onDelete(): Promise<void> {
  if (!props.workspace || deleting.value) return
  if (!window.confirm(t('workspaces.deleteConfirm', { name: props.workspace.name }))) return
  deleting.value = true
  errorMessage.value = null
  try {
    const id = props.workspace.id
    await collabStore.deleteWorkspace(id)
    emit('deleted', id)
    emit('close')
  } catch (e) {
    errorMessage.value = (e as Error).message || t('workspaces.deleteError')
  } finally {
    deleting.value = false
  }
}

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') emit('close')
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
  if (props.workspace && !authStore.isSingleUser) void fetchMembers(props.workspace.id)
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
})
</script>

<style scoped>
.collab-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--veil);
}

.collab-modal {
  display: flex;
  width: min(540px, 94vw);
  max-height: 88vh;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
}

.collab-modal-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  min-height: 52px;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
}

.collab-modal-title {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.collab-modal-close {
  margin-left: auto;
}

.collab-modal-body {
  display: flex;
  flex-direction: column;
  gap: 18px;
  overflow-y: auto;
  padding: 18px;
}

.modal-error {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 12px;
}

.modal-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.modal-section--divider {
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

.field-group {
  display: flex;
  flex-direction: column;
}

.field-hint {
  margin: 6px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.visibility-segmented {
  align-self: flex-start;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}

.member-add-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.member-search-wrap {
  position: relative;
  flex: 1;
  min-width: 0;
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

.suggestion-item {
  justify-content: space-between;
}

.suggestion-name {
  overflow: hidden;
  text-overflow: ellipsis;
}

.suggestion-email {
  color: var(--text-muted);
  font-size: 12px;
}

.role-select {
  width: 112px;
  flex: none;
}

.role-select--sm {
  height: 28px;
  width: 100px;
  font-size: 12px;
}

.muted-note {
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.member-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.member-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.member-identity {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.member-name {
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}

.member-email {
  color: var(--text-muted);
  font-size: 12px;
}

.member-controls {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

.danger-section {
  flex-direction: row;
  justify-content: flex-start;
}
</style>

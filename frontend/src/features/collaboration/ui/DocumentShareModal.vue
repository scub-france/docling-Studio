<template>
  <Teleport to="body">
    <div class="collab-modal-backdrop" data-e2e="document-share-modal" @click.self="emit('close')">
      <div
        class="collab-modal ui-pop"
        role="dialog"
        aria-modal="true"
        :aria-label="t('share.title')"
      >
        <header class="collab-modal-header">
          <div class="collab-modal-heading">
            <h3 class="collab-modal-title">{{ t('share.title') }}</h3>
            <p class="collab-modal-subtitle" :title="doc.filename">{{ doc.filename }}</p>
          </div>
          <CloseButton
            class="collab-modal-close"
            :label="t('collab.close')"
            data-e2e="share-modal-close"
            @click="emit('close')"
          />
        </header>

        <div class="collab-modal-body">
          <p v-if="doc.isSample" class="sample-notice" data-e2e="share-sample-notice">
            {{ t('share.sampleNotice') }}
          </p>

          <p v-if="errorMessage" class="modal-error" role="alert" data-e2e="share-modal-error">
            {{ errorMessage }}
          </p>

          <template v-if="!doc.isSample">
            <section class="modal-section">
              <div class="field-group">
                <span class="ui-label">{{ t('share.visibility') }}</span>
                <div
                  class="ui-segmented visibility-segmented"
                  role="group"
                  :aria-label="t('share.visibility')"
                  data-e2e="doc-visibility-toggle"
                >
                  <button
                    type="button"
                    :aria-pressed="localVisibility === 'org'"
                    :disabled="savingAccess"
                    data-e2e="doc-visibility-org"
                    @click="onChangeVisibility('org')"
                  >
                    {{ t('collab.visibility.org') }}
                  </button>
                  <button
                    type="button"
                    :aria-pressed="localVisibility === 'private'"
                    :disabled="savingAccess"
                    data-e2e="doc-visibility-private"
                    @click="onChangeVisibility('private')"
                  >
                    <svg
                      class="ui-icon ui-icon--12 ui-icon--regular"
                      viewBox="0 0 24 24"
                      aria-hidden="true"
                    >
                      <rect x="5" y="11" width="14" height="10" rx="2" />
                      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                    </svg>
                    {{ t('collab.visibility.private') }}
                  </button>
                </div>
                <p class="field-hint">
                  {{
                    localVisibility === 'private'
                      ? t('share.visibility.privateHint')
                      : t('share.visibility.orgHint')
                  }}
                </p>
              </div>

              <div class="field-group">
                <label class="ui-label" for="doc-workspace-select">{{
                  t('share.workspace')
                }}</label>
                <select
                  id="doc-workspace-select"
                  class="ui-select"
                  :value="localWorkspaceId ?? ''"
                  :disabled="savingAccess"
                  data-e2e="doc-workspace-select"
                  @change="onChangeWorkspace(($event.target as HTMLSelectElement).value)"
                >
                  <option value="">{{ t('share.workspaceNone') }}</option>
                  <option v-for="ws in assignableWorkspaces" :key="ws.id" :value="ws.id">
                    {{ ws.name }}
                  </option>
                </select>
              </div>
            </section>

            <section class="modal-section modal-section--divider" data-e2e="doc-shares-section">
              <h4 class="ui-section-title">{{ t('share.people') }}</h4>

              <div class="share-add-row">
                <div class="share-search-wrap">
                  <input
                    v-model="memberQuery"
                    type="text"
                    class="ui-input"
                    :placeholder="t('share.inputPlaceholder')"
                    :disabled="shareBusy"
                    autocomplete="off"
                    data-e2e="share-member-input"
                    @focus="onMemberInputFocus"
                    @input="onMemberInput"
                  />
                  <ul
                    v-if="
                      showSuggestions && (filteredSuggestions.length || groupSuggestions.length)
                    "
                    class="suggestions-list ui-menu"
                    role="listbox"
                    data-e2e="share-org-suggestions"
                  >
                    <li v-for="group in groupSuggestions" :key="`group-${group.id}`">
                      <button
                        type="button"
                        class="ui-menu__item suggestion-item"
                        data-e2e="share-group-option"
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
                        data-e2e="share-org-member-option"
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

                <div
                  class="ui-segmented role-segmented"
                  role="group"
                  :aria-label="t('share.role')"
                  data-e2e="share-role-toggle"
                >
                  <button
                    type="button"
                    :aria-pressed="newShareRole === 'viewer'"
                    :disabled="shareBusy"
                    data-e2e="share-role-viewer"
                    @click="newShareRole = 'viewer'"
                  >
                    {{ t('collab.role.viewer') }}
                  </button>
                  <button
                    type="button"
                    :aria-pressed="newShareRole === 'editor'"
                    :disabled="shareBusy"
                    data-e2e="share-role-editor"
                    @click="newShareRole = 'editor'"
                  >
                    {{ t('collab.role.editor') }}
                  </button>
                </div>

                <input
                  v-model="newShareExpiry"
                  type="date"
                  class="ui-input share-expiry-input"
                  :min="minExpiryDate"
                  :disabled="shareBusy"
                  :aria-label="t('share.expires')"
                  :title="t('share.expires')"
                  data-e2e="share-expiry-input"
                />

                <button
                  type="button"
                  class="ui-btn ui-btn--primary"
                  :disabled="shareBusy || !canAddShare"
                  data-e2e="share-add-btn"
                  @click="onAddShare"
                >
                  {{ t('share.add') }}
                </button>
              </div>
              <p class="field-hint share-expiry-hint">{{ t('share.expiresHint') }}</p>

              <p v-if="loadingShares" class="muted-note">{{ t('collab.loading') }}</p>
              <p v-else-if="!shares.length" class="muted-note" data-e2e="doc-shares-empty">
                {{ t('share.peopleEmpty') }}
              </p>
              <ul v-else class="share-list" data-e2e="doc-shares-list">
                <li
                  v-for="share in shares"
                  :key="share.id"
                  class="share-row"
                  :class="{ 'share-row--expired': share.expired }"
                  data-e2e="doc-share-row"
                  :data-share-id="share.id"
                >
                  <div class="share-identity">
                    <span class="share-name">{{
                      share.groupName || share.displayName || share.email || share.userId
                    }}</span>
                    <span
                      v-if="isGroupShare(share)"
                      class="ui-chip ui-chip--info"
                      data-e2e="doc-share-group-chip"
                    >
                      {{ t('share.groupChip') }}
                    </span>
                    <template v-else>
                      <span v-if="share.email && share.displayName" class="share-email">
                        {{ share.email }}
                      </span>
                      <span v-if="!share.userId" class="ui-chip ui-chip--label">
                        {{ t('collab.pendingInvite') }}
                      </span>
                    </template>
                    <span
                      v-if="share.expired"
                      class="ui-chip ui-chip--label share-expired-chip"
                      data-e2e="doc-share-expired"
                    >
                      {{ t('share.expired') }}
                    </span>
                    <time
                      v-else-if="share.expiresAt"
                      class="share-expiry"
                      :datetime="share.expiresAt"
                      data-e2e="doc-share-expires"
                    >
                      {{ t('share.expiresAt', { date: formatExpiry(share.expiresAt) }) }}
                    </time>
                  </div>
                  <div class="share-controls">
                    <select
                      class="ui-select role-select--sm"
                      :value="share.role"
                      :aria-label="t('share.role')"
                      :disabled="shareBusy"
                      data-e2e="doc-share-role-select"
                      @change="
                        onChangeShareRole(
                          share,
                          ($event.target as HTMLSelectElement).value as DocumentShareRole,
                        )
                      "
                    >
                      <option value="viewer">{{ t('collab.role.viewer') }}</option>
                      <option value="editor">{{ t('collab.role.editor') }}</option>
                    </select>
                    <button
                      type="button"
                      class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--sm"
                      :disabled="shareBusy"
                      :aria-label="t('share.revoke')"
                      data-e2e="doc-share-revoke-btn"
                      @click="onRevokeShare(share.id)"
                    >
                      {{ t('share.revoke') }}
                    </button>
                  </div>
                </li>
              </ul>
            </section>

            <ShareLinkSection v-if="!authStore.isSingleUser" :doc-id="doc.id" />

            <section
              v-if="canTransferOwnership"
              class="modal-section modal-section--divider"
              data-e2e="doc-ownership-section"
            >
              <h4 class="ui-section-title">{{ t('ownership.title') }}</h4>
              <p v-if="currentOwnerLabel" class="muted-note" data-e2e="doc-current-owner">
                {{ t('ownership.currentOwner', { owner: currentOwnerLabel }) }}
              </p>
              <div class="share-add-row">
                <div class="share-search-wrap">
                  <input
                    v-model="ownerQuery"
                    type="text"
                    class="ui-input"
                    :placeholder="t('ownership.inputPlaceholder')"
                    :disabled="transferringOwner"
                    autocomplete="off"
                    data-e2e="doc-owner-input"
                    @focus="onOwnerInputFocus"
                    @input="onOwnerInput"
                  />
                  <ul
                    v-if="showOwnerSuggestions && ownerSuggestions.length"
                    class="suggestions-list ui-menu"
                    role="listbox"
                    data-e2e="doc-owner-suggestions"
                  >
                    <li v-for="orgMember in ownerSuggestions" :key="orgMember.userId">
                      <button
                        type="button"
                        class="ui-menu__item suggestion-item"
                        data-e2e="doc-owner-option"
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
                  data-e2e="doc-owner-transfer-btn"
                  @click="onTransferOwner"
                >
                  {{ transferringOwner ? t('ownership.transferring') : t('ownership.transfer') }}
                </button>
              </div>
              <p class="field-hint">{{ t('ownership.documentHint') }}</p>
            </section>
          </template>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '@/features/auth'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import type { Document } from '@/shared/types'
import { CloseButton } from '@/shared/ui'
import { useGroupsStore } from '../groupsStore'
import { useCollaborationStore } from '../store'
import ShareLinkSection from './ShareLinkSection.vue'
import type {
  CreateDocumentShareInput,
  DocumentShare,
  DocumentShareRole,
  DocumentVisibility,
  Group,
  OrgMember,
} from '../types'

const props = defineProps<{
  doc: Document
}>()

const emit = defineEmits<{
  close: []
  updated: [doc: Document]
}>()

const { t } = useI18n()
const authStore = useAuthStore()
const collabStore = useCollaborationStore()
const groupsStore = useGroupsStore()

const localVisibility = ref<DocumentVisibility>(props.doc.visibility ?? 'org')
const localWorkspaceId = ref<string | null>(props.doc.workspaceId ?? null)
const localOwnerId = ref<string>(props.doc.createdByUserId ?? '')
const savingAccess = ref(false)
const loadingShares = ref(false)
const shareBusy = ref(false)
const transferringOwner = ref(false)
const errorMessage = ref<string | null>(null)

const memberQuery = ref('')
const selectedOrgMember = ref<OrgMember | null>(null)
const selectedGroup = ref<Group | null>(null)
const showSuggestions = ref(false)
const newShareRole = ref<DocumentShareRole>('viewer')
/** `YYYY-MM-DD` from the date picker; empty = the share never expires. */
const newShareExpiry = ref('')

const ownerQuery = ref('')
const selectedNewOwner = ref<OrgMember | null>(null)
const showOwnerSuggestions = ref(false)

const canTransferOwnership = computed(() => {
  if (props.doc.isSample) return false
  // Single-user: there is no other member to hand the document to (the API answers 400).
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

const shares = computed<DocumentShare[]>(() => collabStore.documentShares[props.doc.id] ?? [])

const assignableWorkspaces = computed(() =>
  collabStore.workspaces.filter((ws) => ws.canWrite || ws.id === localWorkspaceId.value),
)

const filteredSuggestions = computed(() => {
  const existingUserIds = new Set(shares.value.map((s) => s.userId).filter(Boolean))
  const existingEmails = new Set(shares.value.map((s) => s.email?.toLowerCase()).filter(Boolean))
  return collabStore.orgMembers.filter((m) => {
    if (existingUserIds.has(m.userId)) return false
    if (m.email && existingEmails.has(m.email.toLowerCase())) return false
    return true
  })
})

function localDateString(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

const minExpiryDate = computed(() => localDateString(new Date()))

/** End of the picked day in local time, as a UTC ISO instant; `null` when no date is picked. */
function expiryToIso(value: string): string | null {
  if (!value) return null
  const endOfDay = new Date(`${value}T23:59:59.999`)
  return Number.isNaN(endOfDay.getTime()) ? null : endOfDay.toISOString()
}

function formatExpiry(iso: string): string {
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return iso
  try {
    return new Intl.DateTimeFormat(appLocale.value, { dateStyle: 'medium' }).format(parsed)
  } catch {
    return parsed.toISOString().slice(0, 10)
  }
}

function isGroupShare(share: DocumentShare): boolean {
  return share.granteeType === 'group' || Boolean(share.groupId)
}

const groupSuggestions = computed(() => {
  const shared = new Set(shares.value.map((s) => s.groupId).filter(Boolean))
  const needle = selectedGroup.value ? '' : memberQuery.value.trim().toLowerCase()
  return groupsStore.groups.filter(
    (g) => !shared.has(g.id) && (!needle || g.name.toLowerCase().includes(needle)),
  )
})

const canAddShare = computed(() => {
  if (selectedOrgMember.value || selectedGroup.value) return true
  const raw = memberQuery.value.trim()
  return raw.includes('@') && raw.length >= 3
})

watch(
  () => props.doc,
  (next) => {
    localVisibility.value = next.visibility ?? 'org'
    localWorkspaceId.value = next.workspaceId ?? null
    localOwnerId.value = next.createdByUserId ?? ''
    ownerQuery.value = ''
    selectedNewOwner.value = null
    showOwnerSuggestions.value = false
    errorMessage.value = null
  },
)

async function fetchShares(): Promise<void> {
  if (props.doc.isSample) return
  loadingShares.value = true
  try {
    await collabStore.loadDocumentShares(props.doc.id)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('share.shareError')
  } finally {
    loadingShares.value = false
  }
}

async function onChangeVisibility(next: DocumentVisibility): Promise<void> {
  if (props.doc.isSample || savingAccess.value || localVisibility.value === next) return
  const previous = localVisibility.value
  localVisibility.value = next
  savingAccess.value = true
  errorMessage.value = null
  try {
    const updated = await collabStore.updateDocumentAccess(props.doc.id, { visibility: next })
    localVisibility.value = updated.visibility ?? next
    emit('updated', updated)
  } catch (e) {
    localVisibility.value = previous
    errorMessage.value = (e as Error).message || t('share.updateError')
  } finally {
    savingAccess.value = false
  }
}

async function onChangeWorkspace(rawValue: string): Promise<void> {
  if (props.doc.isSample || savingAccess.value) return
  const nextId = rawValue || null
  if (nextId === localWorkspaceId.value) return
  const previous = localWorkspaceId.value
  localWorkspaceId.value = nextId
  savingAccess.value = true
  errorMessage.value = null
  try {
    const updated = await collabStore.updateDocumentAccess(props.doc.id, { workspaceId: nextId })
    localWorkspaceId.value = updated.workspaceId ?? null
    emit('updated', updated)
  } catch (e) {
    localWorkspaceId.value = previous
    errorMessage.value = (e as Error).message || t('share.updateError')
  } finally {
    savingAccess.value = false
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

async function onAddShare(): Promise<void> {
  if (props.doc.isSample || !canAddShare.value || shareBusy.value) return
  shareBusy.value = true
  errorMessage.value = null
  try {
    const expiresAt = expiryToIso(newShareExpiry.value)
    const payload: CreateDocumentShareInput = selectedGroup.value
      ? { groupId: selectedGroup.value.id, role: newShareRole.value }
      : selectedOrgMember.value
        ? { userId: selectedOrgMember.value.userId, role: newShareRole.value }
        : { email: memberQuery.value.trim(), role: newShareRole.value }
    if (expiresAt) payload.expiresAt = expiresAt
    await collabStore.upsertDocumentShare(props.doc.id, payload)
    memberQuery.value = ''
    newShareExpiry.value = ''
    selectedOrgMember.value = null
    selectedGroup.value = null
    showSuggestions.value = false
  } catch (e) {
    errorMessage.value = (e as Error).message || t('share.shareError')
  } finally {
    shareBusy.value = false
  }
}

async function onChangeShareRole(share: DocumentShare, role: DocumentShareRole): Promise<void> {
  if (props.doc.isSample || shareBusy.value || share.role === role) return
  shareBusy.value = true
  errorMessage.value = null
  try {
    const payload: CreateDocumentShareInput = share.groupId
      ? { groupId: share.groupId, role }
      : share.userId
        ? { userId: share.userId, role }
        : { email: share.email ?? undefined, role }
    await collabStore.upsertDocumentShare(props.doc.id, payload)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('share.shareError')
  } finally {
    shareBusy.value = false
  }
}

async function onRevokeShare(shareId: string): Promise<void> {
  if (props.doc.isSample || shareBusy.value) return
  shareBusy.value = true
  errorMessage.value = null
  try {
    await collabStore.revokeDocumentShare(props.doc.id, shareId)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('share.shareError')
  } finally {
    shareBusy.value = false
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
  if (!canTransferOwnership.value || !selectedNewOwner.value || transferringOwner.value) return
  transferringOwner.value = true
  errorMessage.value = null
  try {
    const target = selectedNewOwner.value
    const updated = await collabStore.transferDocumentOwner(props.doc.id, target.userId)
    localOwnerId.value = updated.createdByUserId ?? target.userId
    ownerQuery.value = ''
    selectedNewOwner.value = null
    showOwnerSuggestions.value = false
    emit('updated', updated)
    if (updated.canManageAccess === false) {
      emit('close')
    }
  } catch (e) {
    errorMessage.value = (e as Error).message || t('ownership.transferError')
  } finally {
    transferringOwner.value = false
  }
}

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') emit('close')
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
  if (!collabStore.workspacesLoaded) void collabStore.loadWorkspaces()
  void fetchShares()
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
  width: min(560px, 94vw);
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
  min-height: 54px;
  padding: 8px 10px 8px 18px;
  border-bottom: 1px solid var(--border);
}

.collab-modal-heading {
  min-width: 0;
  flex: 1;
}

.collab-modal-title {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.collab-modal-subtitle {
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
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

.sample-notice {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 13px;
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

.share-add-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px;
}

.share-search-wrap {
  position: relative;
  flex: 1 1 200px;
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

.role-segmented > button {
  padding: 0 10px;
  font-size: 12px;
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

.share-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.share-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.share-identity {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.share-name {
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}

.share-email {
  color: var(--text-muted);
  font-size: 12px;
}

.share-expiry-input {
  width: auto;
  flex: 0 0 auto;
}

.share-expiry-hint {
  margin-top: -6px;
}

.share-expiry {
  color: var(--text-muted);
  font-size: 12px;
}

.share-expired-chip {
  color: var(--error);
}

.share-row--expired .share-name {
  color: var(--text-muted);
  text-decoration: line-through;
}

.share-controls {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}
</style>

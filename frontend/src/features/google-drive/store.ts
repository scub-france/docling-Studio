import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import {
  connectFakeDrive,
  createDriveAuthorizeUrl,
  disconnectDrive,
  exchangeDriveOAuthCode,
  fetchDriveConnection,
  fetchDriveNodes,
  openDriveAnalysis,
} from './api'
import type {
  DriveBreadcrumbItem,
  DriveConnectionStatus,
  DriveFolderItem,
  DrivePdfItem,
  OpenDriveAnalysisResponse,
} from './types'

const DRIVE_OAUTH_VERIFIER_KEY = 'docling-drive-pkce-verifier'
const DRIVE_OAUTH_REDIRECT_KEY = 'docling-drive-oauth-redirect'

function randomVerifier(): string {
  const bytes = new Uint8Array(32)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

async function computeS256Challenge(verifier: string): Promise<string | undefined> {
  if (typeof crypto === 'undefined' || !crypto.subtle) return undefined
  const data = new TextEncoder().encode(verifier)
  const digest = await crypto.subtle.digest('SHA-256', data)
  const base64 = btoa(String.fromCharCode(...new Uint8Array(digest)))
  return base64.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function readSession(key: string): string | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage?.getItem(key) : null
  } catch {
    return null
  }
}

function writeSession(key: string, value: string): void {
  try {
    if (typeof window !== 'undefined') window.sessionStorage?.setItem(key, value)
  } catch {
    // ignore storage errors
  }
}

function removeSession(key: string): void {
  try {
    if (typeof window !== 'undefined') window.sessionStorage?.removeItem(key)
  } catch {
    // ignore storage errors
  }
}

export const useGoogleDriveStore = defineStore('google-drive', () => {
  const connection = ref<DriveConnectionStatus | null>(null)
  const loadingConnection = ref(false)
  const connecting = ref(false)
  const disconnecting = ref(false)
  const loadingFolder = ref(false)
  const loadingMore = ref(false)
  const openingFileId = ref<string | null>(null)
  const error = ref<string | null>(null)

  const breadcrumbs = ref<DriveBreadcrumbItem[]>([{ id: 'root', name: 'My Drive' }])
  const folders = ref<DriveFolderItem[]>([])
  const pdfs = ref<DrivePdfItem[]>([])
  const nextPageToken = ref<string | null>(null)
  const selectedPdfId = ref<string | null>(null)

  const currentFolderId = computed(
    () => breadcrumbs.value[breadcrumbs.value.length - 1]?.id ?? 'root',
  )

  const selectedPdf = computed<DrivePdfItem | null>(
    () => pdfs.value.find((pdf) => pdf.id === selectedPdfId.value) ?? null,
  )

  function clearFolderContents(): void {
    breadcrumbs.value = [{ id: 'root', name: 'My Drive' }]
    folders.value = []
    pdfs.value = []
    nextPageToken.value = null
    selectedPdfId.value = null
  }

  function resetState(): void {
    connection.value = null
    error.value = null
    openingFileId.value = null
    clearFolderContents()
  }

  async function loadFolder(folderId: string): Promise<void> {
    loadingFolder.value = true
    error.value = null
    try {
      const listing = await fetchDriveNodes(folderId)
      folders.value = listing.folders
      pdfs.value = listing.pdfs
      nextPageToken.value = listing.nextPageToken
      if (!pdfs.value.some((p) => p.id === selectedPdfId.value)) {
        const preferred = pdfs.value.find((p) => p.hasDoclingSister) ?? pdfs.value[0] ?? null
        selectedPdfId.value = preferred?.id ?? null
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to load Drive folder'
    } finally {
      loadingFolder.value = false
    }
  }

  async function init(oauthCallback?: { code?: string; state?: string }): Promise<void> {
    loadingConnection.value = true
    error.value = null
    try {
      if (oauthCallback?.code) {
        const savedVerifier = readSession(DRIVE_OAUTH_VERIFIER_KEY) ?? undefined
        const savedRedirect =
          readSession(DRIVE_OAUTH_REDIRECT_KEY) ??
          (typeof window !== 'undefined' ? `${window.location.origin}/drive` : undefined)
        removeSession(DRIVE_OAUTH_VERIFIER_KEY)
        removeSession(DRIVE_OAUTH_REDIRECT_KEY)
        connection.value = await exchangeDriveOAuthCode({
          code: oauthCallback.code,
          state: oauthCallback.state,
          redirectUri: savedRedirect,
          codeVerifier: savedVerifier,
        })
      } else {
        connection.value = await fetchDriveConnection()
      }

      if (connection.value.connected) {
        breadcrumbs.value = [{ id: 'root', name: 'My Drive' }]
        await loadFolder('root')
      } else {
        clearFolderContents()
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to initialize Google Drive'
    } finally {
      loadingConnection.value = false
    }
  }

  async function connect(): Promise<void> {
    connecting.value = true
    error.value = null
    try {
      const currentMode = connection.value?.mode ?? 'fake'
      if (currentMode === 'fake') {
        connection.value = await connectFakeDrive()
        breadcrumbs.value = [{ id: 'root', name: 'My Drive' }]
        await loadFolder('root')
        return
      }

      const redirectUri =
        typeof window !== 'undefined' ? `${window.location.origin}/drive` : 'http://localhost/drive'
      const verifier = randomVerifier()
      const challenge = await computeS256Challenge(verifier)
      writeSession(DRIVE_OAUTH_VERIFIER_KEY, verifier)
      writeSession(DRIVE_OAUTH_REDIRECT_KEY, redirectUri)

      const authRes = await createDriveAuthorizeUrl(redirectUri, challenge)
      if (typeof window !== 'undefined') {
        window.location.assign(authRes.authorizationUrl)
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to connect Google Drive'
    } finally {
      connecting.value = false
    }
  }

  async function disconnect(): Promise<void> {
    disconnecting.value = true
    error.value = null
    try {
      await disconnectDrive()
      connection.value = connection.value
        ? {
            ...connection.value,
            connected: false,
            accountEmail: null,
            accountName: null,
            scopes: [],
            updatedAt: null,
          }
        : null
      clearFolderContents()
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to disconnect Google Drive'
    } finally {
      disconnecting.value = false
    }
  }

  async function refresh(): Promise<void> {
    if (!connection.value?.connected) {
      await init()
      return
    }
    await loadFolder(currentFolderId.value)
  }

  async function openFolder(folder: DriveFolderItem): Promise<void> {
    breadcrumbs.value = [...breadcrumbs.value, { id: folder.id, name: folder.name }]
    selectedPdfId.value = null
    await loadFolder(folder.id)
  }

  async function navigateToCrumb(index: number): Promise<void> {
    if (index < 0 || index >= breadcrumbs.value.length) return
    const target = breadcrumbs.value[index]
    breadcrumbs.value = breadcrumbs.value.slice(0, index + 1)
    selectedPdfId.value = null
    await loadFolder(target.id)
  }

  async function loadMore(): Promise<void> {
    if (!nextPageToken.value || loadingMore.value) return
    loadingMore.value = true
    error.value = null
    try {
      const listing = await fetchDriveNodes(currentFolderId.value, nextPageToken.value)
      folders.value = [...folders.value, ...listing.folders]
      pdfs.value = [...pdfs.value, ...listing.pdfs]
      nextPageToken.value = listing.nextPageToken
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to load next Drive page'
    } finally {
      loadingMore.value = false
    }
  }

  function selectPdf(fileId: string): void {
    selectedPdfId.value = fileId
  }

  async function openSisterAnalysis(pdf: DrivePdfItem): Promise<OpenDriveAnalysisResponse | null> {
    openingFileId.value = pdf.id
    error.value = null
    try {
      const res = await openDriveAnalysis(pdf.id, pdf.sisterFile?.id)
      pdfs.value = pdfs.value.map((item) =>
        item.id === pdf.id
          ? {
              ...item,
              openedDocumentId: res.documentId,
              openedAnalysisId: res.analysisId,
            }
          : item,
      )
      return res
    } catch (e) {
      error.value = e instanceof Error ? e.message : `Failed to open analysis for ${pdf.name}`
      return null
    } finally {
      openingFileId.value = null
    }
  }

  return {
    connection,
    loadingConnection,
    connecting,
    disconnecting,
    loadingFolder,
    loadingMore,
    openingFileId,
    error,
    breadcrumbs,
    folders,
    pdfs,
    nextPageToken,
    selectedPdfId,
    currentFolderId,
    selectedPdf,
    resetState,
    init,
    connect,
    disconnect,
    refresh,
    openFolder,
    navigateToCrumb,
    loadMore,
    selectPdf,
    openSisterAnalysis,
  }
})

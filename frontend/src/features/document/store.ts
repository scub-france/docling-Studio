import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Document } from '../../shared/types'
import { appMaxFileSizeMb } from '../../shared/appConfig'
import * as api from './api'

export const useDocumentStore = defineStore('document', () => {
  const documents = ref<Document[]>([])
  const trash = ref<Document[]>([])
  const selectedId = ref<string | null>(null)
  const loading = ref(false)
  // The list has been fetched at least once: an empty `documents` then means
  // an empty library, not one still unknown.
  const loaded = ref(false)
  const trashLoading = ref(false)
  const trashLoaded = ref(false)
  const uploading = ref(false)
  const error = ref<string | null>(null)

  function clearError(): void {
    error.value = null
  }

  async function load(): Promise<void> {
    loading.value = true
    try {
      error.value = null
      documents.value = await api.fetchDocuments()
      loaded.value = true
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load documents'
      console.error('Failed to load documents', e)
    } finally {
      loading.value = false
    }
  }

  async function loadTrash(): Promise<void> {
    trashLoading.value = true
    try {
      error.value = null
      trash.value = await api.listTrash()
      trashLoaded.value = true
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load trash'
      console.error('Failed to load trash', e)
    } finally {
      trashLoading.value = false
    }
  }

  async function upload(file: File, options?: api.UploadDocumentOptions): Promise<Document> {
    const maxMb = appMaxFileSizeMb.value
    if (maxMb > 0 && file.size > maxMb * 1024 * 1024) {
      error.value = `File too large (max ${maxMb} MB)`
      throw new Error(error.value)
    }
    uploading.value = true
    error.value = null
    try {
      const doc = options ? await api.uploadDocument(file, options) : await api.uploadDocument(file)
      documents.value.unshift(doc)
      selectedId.value = doc.id
      return doc
    } catch (e) {
      error.value = (e as Error).message || 'Failed to upload document'
      console.error('Failed to upload document', e)
      throw e
    } finally {
      uploading.value = false
    }
  }

  function replaceDocument(updated: Document): void {
    const index = documents.value.findIndex((d) => d.id === updated.id)
    if (index >= 0) documents.value[index] = updated
  }

  async function remove(id: string, options?: api.DeleteDocumentOptions): Promise<void> {
    try {
      if (options) {
        await api.deleteDocument(id, options)
      } else {
        await api.deleteDocument(id)
      }
      documents.value = documents.value.filter((d) => d.id !== id)
      if (options?.permanent) {
        trash.value = trash.value.filter((d) => d.id !== id)
      }
      if (selectedId.value === id) selectedId.value = null
    } catch (e) {
      error.value = (e as Error).message || 'Failed to delete document'
      console.error('Failed to delete document', e)
    }
  }

  async function removePermanently(id: string): Promise<boolean> {
    try {
      error.value = null
      await api.deleteDocument(id, { permanent: true })
      trash.value = trash.value.filter((d) => d.id !== id)
      documents.value = documents.value.filter((d) => d.id !== id)
      if (selectedId.value === id) selectedId.value = null
      return true
    } catch (e) {
      error.value = (e as Error).message || 'Failed to permanently delete document'
      console.error('Failed to permanently delete document', e)
      return false
    }
  }

  async function restore(id: string): Promise<Document | null> {
    try {
      error.value = null
      const restored = await api.restoreDocument(id)
      trash.value = trash.value.filter((d) => d.id !== id)
      documents.value = [restored, ...documents.value.filter((d) => d.id !== restored.id)]
      return restored
    } catch (e) {
      error.value = (e as Error).message || 'Failed to restore document'
      console.error('Failed to restore document', e)
      return null
    }
  }

  function select(id: string): void {
    selectedId.value = id
  }

  function reset(): void {
    documents.value = []
    trash.value = []
    selectedId.value = null
    loading.value = false
    loaded.value = false
    trashLoading.value = false
    trashLoaded.value = false
    uploading.value = false
    error.value = null
  }

  return {
    documents,
    trash,
    selectedId,
    loading,
    loaded,
    trashLoading,
    trashLoaded,
    uploading,
    error,
    clearError,
    load,
    loadTrash,
    upload,
    replaceDocument,
    remove,
    removePermanently,
    restore,
    select,
    reset,
  }
})

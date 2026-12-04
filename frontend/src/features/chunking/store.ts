import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Chunk, ChunkingOptions } from '../../shared/types'
import * as api from './api'

export const useChunkingStore = defineStore('chunking', () => {
  const rechunking = ref(false)
  const saving = ref(false)
  const deleting = ref(false)
  const error = ref<string | null>(null)

  async function rechunk(analysisId: string, chunkingOptions: ChunkingOptions): Promise<Chunk[]> {
    rechunking.value = true
    error.value = null
    try {
      return await api.rechunkAnalysis(analysisId, chunkingOptions)
    } catch (e) {
      error.value = (e as Error).message || 'Failed to rechunk'
      console.error('Failed to rechunk', e)
      throw e
    } finally {
      rechunking.value = false
    }
  }

  async function updateChunkText(
    analysisId: string,
    chunkIndex: number,
    text: string,
  ): Promise<Chunk[]> {
    saving.value = true
    error.value = null
    try {
      return await api.updateChunkText(analysisId, chunkIndex, text)
    } catch (e) {
      error.value = (e as Error).message || 'Failed to update chunk'
      console.error('Failed to update chunk', e)
      throw e
    } finally {
      saving.value = false
    }
  }

  async function deleteChunk(analysisId: string, chunkIndex: number): Promise<Chunk[]> {
    deleting.value = true
    error.value = null
    try {
      return await api.deleteChunk(analysisId, chunkIndex)
    } catch (e) {
      error.value = (e as Error).message || 'Failed to delete chunk'
      console.error('Failed to delete chunk', e)
      throw e
    } finally {
      deleting.value = false
    }
  }

  return { rechunking, saving, deleting, error, rechunk, updateChunkText, deleteChunk }
})

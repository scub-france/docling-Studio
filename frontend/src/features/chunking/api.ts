import type { Chunk, ChunkingOptions } from '../../shared/types'
import { apiFetch } from '@/shared/api/http'

export function rechunkAnalysis(
  analysisId: string,
  chunkingOptions: ChunkingOptions,
): Promise<Chunk[]> {
  return apiFetch<Chunk[]>(`/api/analyses/${analysisId}/rechunk`, {
    method: 'POST',
    body: JSON.stringify({ chunkingOptions }),
  })
}

export function updateChunkText(
  analysisId: string,
  chunkIndex: number,
  text: string,
): Promise<Chunk[]> {
  return apiFetch<Chunk[]>(`/api/analyses/${analysisId}/chunks/${chunkIndex}`, {
    method: 'PATCH',
    body: JSON.stringify({ text }),
  })
}

export function deleteChunk(analysisId: string, chunkIndex: number): Promise<Chunk[]> {
  return apiFetch<Chunk[]>(`/api/analyses/${analysisId}/chunks/${chunkIndex}`, {
    method: 'DELETE',
  })
}

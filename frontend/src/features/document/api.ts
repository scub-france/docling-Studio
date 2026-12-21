import type { DocTreeNode, Document, OpenedSample, Page, SampleDocument } from '../../shared/types'
import { apiFetch, apiFetchResponse } from '@/shared/api/http'
import { analysisIdQuery } from '@/shared/api/query'

export function fetchDocuments(): Promise<Document[]> {
  return apiFetch<Document[]>('/api/documents')
}

export function fetchDocument(id: string): Promise<Document> {
  return apiFetch<Document>(`/api/documents/${id}`)
}

export interface UploadDocumentOptions {
  visibility?: 'org' | 'private'
  workspaceId?: string | null
}

export async function uploadDocument(
  file: File,
  options?: UploadDocumentOptions,
): Promise<Document> {
  const formData = new FormData()
  formData.append('file', file)
  const params = new URLSearchParams()
  if (options?.visibility && options.visibility !== 'org') {
    params.set('visibility', options.visibility)
  }
  if (options?.workspaceId) {
    params.set('workspaceId', options.workspaceId)
  }
  const query = params.toString()
  const url = query ? `/api/documents/upload?${query}` : '/api/documents/upload'
  return apiFetch<Document>(url, {
    method: 'POST',
    body: formData,
    skipContentType: true,
  })
}

export interface DeleteDocumentOptions {
  permanent?: boolean
}

export function deleteDocument(id: string, options?: DeleteDocumentOptions): Promise<unknown> {
  const url = options?.permanent ? `/api/documents/${id}?permanent=true` : `/api/documents/${id}`
  return apiFetch(url, { method: 'DELETE' })
}

export function listTrash(): Promise<Document[]> {
  return apiFetch<Document[]>('/api/documents/trash')
}

export function restoreDocument(id: string): Promise<Document> {
  return apiFetch<Document>(`/api/documents/${id}/restore`, { method: 'POST' })
}

/** A small image of the sample document's first page (#458). */
export const SAMPLE_THUMBNAIL_URL = '/api/sample-document/thumbnail'

export function fetchSampleDocument(): Promise<SampleDocument> {
  return apiFetch<SampleDocument>('/api/sample-document')
}

/** Create the sample document and its analysis, or get the ones that exist.
 * Runs no conversion. */
export function openSampleDocument(): Promise<OpenedSample> {
  return apiFetch<OpenedSample>('/api/sample-document', { method: 'POST' })
}

/** Rasterisation density of `/preview`. Also the basis the stacked preview
 * uses to reserve a page's box before its image decodes (#336). */
export const PREVIEW_DPI = 150

export function getPreviewUrl(id: string, page = 1, dpi = PREVIEW_DPI): string {
  return `/api/documents/${id}/preview?page=${page}&dpi=${dpi}&format=webp`
}

/** The PDF's pages, sized but without elements, for the preview of a
 * document that may have no analysis yet (#352). */
export async function fetchDocumentPages(id: string): Promise<Page[]> {
  const sizes = await apiFetch<{ pageNumber: number; width: number; height: number }[]>(
    `/api/documents/${id}/pages`,
  )
  return sizes.map((size) => ({
    page_number: size.pageNumber,
    width: size.width,
    height: size.height,
    elements: [],
  }))
}

export type ExportFormat = 'pdf' | 'md' | 'json' | 'doclang'

/** Markdown / JSON / DocLang use the saved editor result when `edited` is true. */
export function getExportUrl(
  id: string,
  format: ExportFormat,
  analysisId?: string,
  edited = false,
): string {
  const analysis = analysisId ? `&analysisId=${encodeURIComponent(analysisId)}` : ''
  const editor = edited ? '&edited=true' : ''
  return `/api/documents/${id}/export?format=${format}${analysis}${editor}`
}

/**
 * A failed export is a result, not an exception: the caller picks its message
 * from the status (a 404 on JSON asks the user to parse the document again).
 */
export type ExportDownload =
  | { ok: true; blob: Blob; contentDisposition: string | null }
  | { ok: false; status: number }

/** Not `apiFetch`: the body is a file, not JSON, and its name comes from the
 * `Content-Disposition` header. A network error still rejects. */
export async function downloadExport(
  id: string,
  format: ExportFormat,
  analysisId?: string,
  edited = false,
): Promise<ExportDownload> {
  // Bearer-authenticated fetch: a plain `<a href>` or raw `fetch` cannot
  // carry the token once the API requires authentication.
  const response = await apiFetchResponse(getExportUrl(id, format, analysisId, edited))
  if (!response.ok) return { ok: false, status: response.status }
  return {
    ok: true,
    blob: await response.blob(),
    contentDisposition: response.headers.get('content-disposition'),
  }
}

/** The document's outline: its elements nested under their headings, in reading order. */
export function fetchDocumentTree(id: string, analysisId?: string): Promise<DocTreeNode[]> {
  const query = analysisIdQuery(analysisId)
  return apiFetch<DocTreeNode[]>(`/api/documents/${id}/tree${query}`)
}

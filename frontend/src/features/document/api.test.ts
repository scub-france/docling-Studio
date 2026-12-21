import { describe, it, expect, vi, beforeEach } from 'vitest'
import {
  fetchDocuments,
  fetchDocument,
  uploadDocument,
  deleteDocument,
  listTrash,
  restoreDocument,
  getPreviewUrl,
  getExportUrl,
  downloadExport,
  fetchDocumentPages,
} from './api'

vi.mock('../../shared/api/http', () => ({
  apiFetch: vi.fn(),
  apiFetchResponse: vi.fn(),
}))

import { apiFetch, apiFetchResponse } from '../../shared/api/http'

describe('document API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('fetchDocuments calls GET /api/documents', async () => {
    const docs = [{ id: '1', filename: 'a.pdf' }]
    apiFetch.mockResolvedValue(docs)

    const result = await fetchDocuments()

    expect(apiFetch).toHaveBeenCalledWith('/api/documents')
    expect(result).toEqual(docs)
  })

  it('fetchDocument calls GET /api/documents/:id', async () => {
    const doc = { id: '42', filename: 'test.pdf' }
    apiFetch.mockResolvedValue(doc)

    const result = await fetchDocument('42')

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/42')
    expect(result).toEqual(doc)
  })

  it('fetchDocumentPages maps the page sizes to pages without elements (#352)', async () => {
    apiFetch.mockResolvedValue([
      { pageNumber: 1, width: 612, height: 792 },
      { pageNumber: 2, width: 842, height: 595 },
    ])

    const result = await fetchDocumentPages('42')

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/42/pages')
    expect(result).toEqual([
      { page_number: 1, width: 612, height: 792, elements: [] },
      { page_number: 2, width: 842, height: 595, elements: [] },
    ])
  })

  it('uploadDocument sends file via FormData with skipContentType', async () => {
    const file = new File(['content'], 'test.pdf', { type: 'application/pdf' })
    const response = { id: '1', filename: 'test.pdf' }
    apiFetch.mockResolvedValue(response)

    const result = await uploadDocument(file)

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/upload', {
      method: 'POST',
      body: expect.any(FormData),
      skipContentType: true,
    })
    expect(result).toEqual(response)
  })

  it('uploadDocument omits query string for default org visibility and appends non-default options', async () => {
    const file = new File(['content'], 'test.pdf', { type: 'application/pdf' })
    apiFetch.mockResolvedValue({ id: '1', filename: 'test.pdf' })

    await uploadDocument(file, { visibility: 'org', workspaceId: null })
    expect(apiFetch).toHaveBeenLastCalledWith('/api/documents/upload', {
      method: 'POST',
      body: expect.any(FormData),
      skipContentType: true,
    })

    await uploadDocument(file, { visibility: 'private' })
    expect(apiFetch).toHaveBeenLastCalledWith('/api/documents/upload?visibility=private', {
      method: 'POST',
      body: expect.any(FormData),
      skipContentType: true,
    })

    await uploadDocument(file, { visibility: 'private', workspaceId: 'ws-legal' })
    expect(apiFetch).toHaveBeenLastCalledWith(
      '/api/documents/upload?visibility=private&workspaceId=ws-legal',
      {
        method: 'POST',
        body: expect.any(FormData),
        skipContentType: true,
      },
    )
  })

  it('deleteDocument calls DELETE /api/documents/:id', async () => {
    apiFetch.mockResolvedValue(null)

    await deleteDocument('42')

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/42', { method: 'DELETE' })
  })

  it('deleteDocument appends permanent=true when requested', async () => {
    apiFetch.mockResolvedValue(null)

    await deleteDocument('42', { permanent: true })

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/42?permanent=true', { method: 'DELETE' })
  })

  it('listTrash calls GET /api/documents/trash', async () => {
    const trashed = [{ id: 't1', filename: 'old.pdf', deletedAt: '2026-12-01T10:00:00Z' }]
    apiFetch.mockResolvedValue(trashed)

    const result = await listTrash()

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/trash')
    expect(result).toEqual(trashed)
  })

  it('restoreDocument calls POST /api/documents/:id/restore', async () => {
    const restored = { id: 't1', filename: 'old.pdf', deletedAt: null }
    apiFetch.mockResolvedValue(restored)

    const result = await restoreDocument('t1')

    expect(apiFetch).toHaveBeenCalledWith('/api/documents/t1/restore', { method: 'POST' })
    expect(result).toEqual(restored)
  })

  it('getPreviewUrl builds correct URL with defaults', () => {
    expect(getPreviewUrl('abc')).toBe('/api/documents/abc/preview?page=1&dpi=150&format=webp')
  })

  it('getPreviewUrl accepts custom page and dpi', () => {
    expect(getPreviewUrl('abc', 3, 300)).toBe(
      '/api/documents/abc/preview?page=3&dpi=300&format=webp',
    )
  })

  it('getExportUrl exports the latest analysis by default', () => {
    expect(getExportUrl('abc', 'md')).toBe('/api/documents/abc/export?format=md')
  })

  it('getExportUrl scopes the export to an analysis when provided', () => {
    expect(getExportUrl('abc', 'json', 'analysis 1')).toBe(
      '/api/documents/abc/export?format=json&analysisId=analysis%201',
    )
  })

  it('getExportUrl requests the saved editor result when editing', () => {
    expect(getExportUrl('abc', 'md', 'analysis 1', true)).toBe(
      '/api/documents/abc/export?format=md&analysisId=analysis%201&edited=true',
    )
  })

  it('getExportUrl requests DocLang, edited included', () => {
    expect(getExportUrl('abc', 'doclang', 'a1', true)).toBe(
      '/api/documents/abc/export?format=doclang&analysisId=a1&edited=true',
    )
  })

  describe('downloadExport', () => {
    it('fetches the export URL via apiFetchResponse and returns the file with its disposition', async () => {
      const blob = new Blob(['# Title'])
      vi.mocked(apiFetchResponse).mockResolvedValue({
        ok: true,
        status: 200,
        blob: () => Promise.resolve(blob),
        headers: new Headers({ 'content-disposition': 'attachment; filename="a.md"' }),
      } as Response)

      const result = await downloadExport('abc', 'md', 'analysis 1', true)

      expect(apiFetchResponse).toHaveBeenCalledWith(
        '/api/documents/abc/export?format=md&analysisId=analysis%201&edited=true',
      )
      expect(result).toEqual({
        ok: true,
        blob,
        contentDisposition: 'attachment; filename="a.md"',
      })
    })

    it('returns the status of a failed export instead of throwing', async () => {
      const blob = vi.fn()
      vi.mocked(apiFetchResponse).mockResolvedValue({
        ok: false,
        status: 404,
        blob,
        headers: new Headers(),
      } as unknown as Response)

      const result = await downloadExport('abc', 'json')

      expect(result).toEqual({ ok: false, status: 404 })
      expect(blob).not.toHaveBeenCalled()
    })

    it('rejects on a network error', async () => {
      vi.mocked(apiFetchResponse).mockRejectedValue(new TypeError('Failed to fetch'))

      await expect(downloadExport('abc', 'pdf')).rejects.toThrow('Failed to fetch')
    })
  })
})

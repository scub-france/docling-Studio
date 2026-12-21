import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch, apiFetchResponse, readApiError } from '../../shared/api/http'
import {
  AnalysisEditConflictError,
  previewAnalysisEdits,
  saveAnalysisEdits,
  setAnalysisEditActive,
} from './api'

vi.mock('../../shared/api/http', () => ({
  apiFetch: vi.fn(),
  apiFetchResponse: vi.fn(),
  readApiError: vi.fn(),
}))

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: () => Promise.resolve(body),
  } as Response
}

describe('analysis editor API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('previews commands against the document editor endpoint', async () => {
    vi.mocked(apiFetch).mockResolvedValue({} as never)
    await previewAnalysisEdits('doc/1', {
      commands: [{ type: 'replaceText', elementId: 'e1', text: 'Edited' }],
      expectedAppliedThroughSequence: 3,
    })
    expect(apiFetch).toHaveBeenCalledWith('/api/documents/doc/1/analysis-edits/preview', {
      method: 'POST',
      body: JSON.stringify({
        commands: [{ type: 'replaceText', elementId: 'e1', text: 'Edited' }],
        expectedAppliedThroughSequence: 3,
      }),
      signal: undefined,
    })
  })

  it('saves commands without using the legacy analysis endpoint', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(jsonResponse(200, { appliedThroughSequence: 1 }))
    await saveAnalysisEdits('doc-1', {
      commands: [
        { type: 'moveElement', elementId: 'e1', targetElementId: 'e2', placement: 'before' },
      ],
      expectedAppliedThroughSequence: 0,
    })
    expect(apiFetchResponse).toHaveBeenCalledWith('/api/documents/doc-1/analysis-edits', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        commands: [
          { type: 'moveElement', elementId: 'e1', targetElementId: 'e2', placement: 'before' },
        ],
        expectedAppliedThroughSequence: 0,
      }),
    })
  })

  it('sends expectedHeadEditId and matching If-Match header on save', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(
      jsonResponse(200, { appliedThroughSequence: 2, headEditId: 'edit-2' }),
    )
    const saved = await saveAnalysisEdits('doc-1', {
      commands: [{ type: 'replaceText', elementId: 'e1', text: 'Updated' }],
      expectedAppliedThroughSequence: 1,
      expectedHeadEditId: 'edit-1',
    })
    expect(saved.headEditId).toBe('edit-2')
    expect(apiFetchResponse).toHaveBeenCalledWith('/api/documents/doc-1/analysis-edits', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'If-Match': '"edit-1"',
      },
      body: JSON.stringify({
        commands: [{ type: 'replaceText', elementId: 'e1', text: 'Updated' }],
        expectedAppliedThroughSequence: 1,
        expectedHeadEditId: 'edit-1',
      }),
    })
  })

  it('sends If-Match "0" when expectedHeadEditId is null (unedited document)', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(
      jsonResponse(200, { appliedThroughSequence: 1, headEditId: 'edit-1' }),
    )
    await saveAnalysisEdits('doc-1', {
      commands: [{ type: 'replaceText', elementId: 'e1', text: 'First' }],
      expectedAppliedThroughSequence: 0,
      expectedHeadEditId: null,
    })
    expect(apiFetchResponse).toHaveBeenCalledWith(
      '/api/documents/doc-1/analysis-edits',
      expect.objectContaining({
        headers: {
          'Content-Type': 'application/json',
          'If-Match': '"0"',
        },
      }),
    )
  })

  it('parses structured 409 Conflict details into AnalysisEditConflictError', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(
      jsonResponse(409, {
        detail: {
          message: 'Another editor saved a newer revision.',
          currentHeadEditId: 'edit-2',
          expectedHeadEditId: 'edit-1',
          currentSequence: 2,
          expectedSequence: 1,
        },
      }),
    )

    await expect(
      saveAnalysisEdits('doc-1', {
        commands: [{ type: 'replaceText', elementId: 'e1', text: 'Stale' }],
        expectedHeadEditId: 'edit-1',
      }),
    ).rejects.toSatisfy((error: unknown) => {
      expect(error).toBeInstanceOf(AnalysisEditConflictError)
      const conflict = error as AnalysisEditConflictError
      expect(conflict.status).toBe(409)
      expect(conflict.message).toBe('409: Another editor saved a newer revision.')
      expect(conflict.info).toEqual({
        message: 'Another editor saved a newer revision.',
        currentHeadEditId: 'edit-2',
        expectedHeadEditId: 'edit-1',
        currentSequence: 2,
        expectedSequence: 1,
      })
      return true
    })
    expect(readApiError).not.toHaveBeenCalled()
  })

  it('changes a saved edit with the expected stream sequence', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(jsonResponse(200, {}))
    await setAnalysisEditActive(
      'doc-1',
      {
        sequence: 2,
        active: false,
        expectedAppliedThroughSequence: 5,
        expectedHeadEditId: 'edit-5',
      },
      'analysis-1',
    )
    expect(apiFetchResponse).toHaveBeenCalledWith(
      '/api/documents/doc-1/analysis-edits/history/2?analysisId=analysis-1',
      {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          'If-Match': '"edit-5"',
        },
        body: JSON.stringify({
          active: false,
          expectedAppliedThroughSequence: 5,
          expectedHeadEditId: 'edit-5',
        }),
      },
    )
  })
})

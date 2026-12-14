import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./api', () => ({ importAnalysis: vi.fn() }))

import type { Analysis } from '../../shared/types'
import { importAnalysis } from './api'
import { importAnalysisFile, useAnalysisImport } from './useAnalysisImport'

const json = (body: string) => new File([body], 'doc.json', { type: 'application/json' })

describe('importAnalysisFile', () => {
  beforeEach(() => vi.mocked(importAnalysis).mockReset())

  it('sends the parsed Docling document for the document', async () => {
    vi.mocked(importAnalysis).mockResolvedValue({ id: 'a1' } as Analysis)

    await expect(importAnalysisFile('doc-1', json('{"name":"x"}'))).resolves.toEqual({ id: 'a1' })
    expect(importAnalysis).toHaveBeenCalledWith('doc-1', { name: 'x' })
  })
})

describe('useAnalysisImport', () => {
  beforeEach(() => vi.mocked(importAnalysis).mockReset())

  it('gives the analysis, and is busy only while it runs', async () => {
    vi.mocked(importAnalysis).mockResolvedValue({ id: 'a1' } as Analysis)
    const { importing, error, importFile } = useAnalysisImport()

    const running = importFile('doc-1', json('{}'))
    expect(importing.value).toBe(true)
    await expect(running).resolves.toEqual({ id: 'a1' })
    expect(importing.value).toBe(false)
    expect(error.value).toBeNull()
  })

  it('keeps the error of a failed import and gives null', async () => {
    vi.mocked(importAnalysis).mockRejectedValueOnce(new Error('Bad document'))
    const { error, importFile } = useAnalysisImport()

    await expect(importFile('doc-1', json('{}'))).resolves.toBeNull()
    expect(error.value).toBe('Bad document')
  })

  it('says the import failed when the file is not JSON', async () => {
    const { error, importFile } = useAnalysisImport()

    await expect(importFile('doc-1', json('not json'))).resolves.toBeNull()
    expect(error.value).toBeTruthy()
    expect(importAnalysis).not.toHaveBeenCalled()
  })
})

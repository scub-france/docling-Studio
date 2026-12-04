import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from '../../shared/api/http'
import { fetchHealth } from './api'

vi.mock('../../shared/api/http', () => ({ apiFetch: vi.fn() }))

describe('feature-flags API', () => {
  beforeEach(() => vi.clearAllMocks())

  it('fetchHealth reads GET /api/health', async () => {
    const health = { status: 'ok', engine: 'local' }
    vi.mocked(apiFetch).mockResolvedValue(health)

    const result = await fetchHealth()

    expect(apiFetch).toHaveBeenCalledWith('/api/health')
    expect(result).toEqual(health)
  })
})

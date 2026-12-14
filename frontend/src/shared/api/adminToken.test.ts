// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ADMIN_TOKEN_HEADER,
  buildAdminHeaders,
  forgetAdminToken,
  readAdminToken,
  rememberAdminToken,
} from './adminToken'

describe('the admin token of the session (#466)', () => {
  beforeEach(() => {
    sessionStorage.clear()
  })

  it('is kept for the session only, and sent as a header', () => {
    expect(buildAdminHeaders()).toEqual({})

    rememberAdminToken('test-admin-token')

    expect(readAdminToken()).toBe('test-admin-token')
    expect(buildAdminHeaders()).toEqual({ [ADMIN_TOKEN_HEADER]: 'test-admin-token' })
    // In the storage that ends with the tab.
    expect(sessionStorage.getItem('docling-admin-token')).toBe('test-admin-token')
  })

  it('is forgotten on demand', () => {
    rememberAdminToken('test-admin-token')

    forgetAdminToken()

    expect(readAdminToken()).toBeNull()
    expect(buildAdminHeaders()).toEqual({})
  })

  it('does without sessionStorage', () => {
    const blocked = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })

    expect(buildAdminHeaders()).toEqual({})
    blocked.mockRestore()
  })
})

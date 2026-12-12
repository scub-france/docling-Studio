// @vitest-environment jsdom
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { readAdminToken, rememberAdminToken } from '@/shared/api/adminToken'
import SettingsLock from './SettingsLock.vue'

const mockUnlock = vi.fn()
vi.mock('../api', () => ({ unlockSettings: (token: string) => mockUnlock(token) }))

const flags = { settingsProtected: true }
vi.mock('@/features/feature-flags', () => ({ useFeatureFlagStore: () => flags }))

const reasoning = { view: { locked: true } as object | null, load: vi.fn() }
const mcp = { view: { locked: true } as object | null, load: vi.fn() }
vi.mock('@/features/admin-config', () => ({ useAdminConfigStore: () => reasoning }))
vi.mock('@/features/mcp-config', () => ({ useMcpConfigStore: () => mcp }))

const TOKEN = 'test-admin-token-0123456789'
const hook = (name: string) => `[data-e2e="${name}"]`

async function mountLock(): Promise<VueWrapper> {
  const wrapper = mount(SettingsLock)
  await flushPromises()
  return wrapper
}

async function typeAndUnlock(wrapper: VueWrapper, token: string): Promise<void> {
  await wrapper.get(hook('settings-lock-token')).setValue(token)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

describe('SettingsLock (#466)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    sessionStorage.clear()
    flags.settingsProtected = true
    mockUnlock.mockReset()
    reasoning.load.mockReset()
    mcp.load.mockReset()
  })

  it('shows nothing when the server has no admin token', async () => {
    flags.settingsProtected = false

    const wrapper = await mountLock()

    expect(wrapper.find(hook('settings-lock')).exists()).toBe(false)
  })

  it('unlocks with the right token, keeps it for the session and reloads the sections', async () => {
    mockUnlock.mockResolvedValue(undefined)
    const wrapper = await mountLock()

    expect(wrapper.get(hook('settings-lock')).attributes('data-unlocked')).toBe('false')
    await typeAndUnlock(wrapper, `  ${TOKEN} `)

    expect(mockUnlock).toHaveBeenCalledWith(TOKEN)
    expect(readAdminToken()).toBe(TOKEN)
    expect(wrapper.get(hook('settings-lock')).attributes('data-unlocked')).toBe('true')
    expect(reasoning.load).toHaveBeenCalledTimes(1)
    expect(mcp.load).toHaveBeenCalledTimes(1)
    // The field is gone, and the token with it.
    expect(wrapper.find(hook('settings-lock-token')).exists()).toBe(false)
  })

  it('says so when the token is refused, and keeps nothing', async () => {
    mockUnlock.mockRejectedValue(new Error('401: locked'))
    const wrapper = await mountLock()

    await typeAndUnlock(wrapper, 'wrong-token')

    expect(wrapper.find(hook('settings-lock-refused')).exists()).toBe(true)
    expect(readAdminToken()).toBeNull()
    expect(reasoning.load).not.toHaveBeenCalled()
    expect((wrapper.get(hook('settings-lock-token')).element as HTMLInputElement).value).toBe('')
  })

  it('locks again on demand', async () => {
    mockUnlock.mockResolvedValue(undefined)
    const wrapper = await mountLock()
    await typeAndUnlock(wrapper, TOKEN)

    await wrapper.get(hook('settings-lock-relock')).trigger('click')

    expect(readAdminToken()).toBeNull()
    expect(wrapper.get(hook('settings-lock')).attributes('data-unlocked')).toBe('false')
    expect(reasoning.load).toHaveBeenCalledTimes(2)
  })

  it('checks a token kept from earlier in the session, and drops it when it no longer works', async () => {
    rememberAdminToken(TOKEN)
    mockUnlock.mockRejectedValue(new Error('401: locked'))

    const wrapper = await mountLock()

    expect(mockUnlock).toHaveBeenCalledWith(TOKEN)
    expect(readAdminToken()).toBeNull()
    expect(wrapper.get(hook('settings-lock')).attributes('data-unlocked')).toBe('false')
  })

  it('stays unlocked with a kept token that still works', async () => {
    rememberAdminToken(TOKEN)
    mockUnlock.mockResolvedValue(undefined)

    const wrapper = await mountLock()

    expect(wrapper.get(hook('settings-lock')).attributes('data-unlocked')).toBe('true')
  })
})

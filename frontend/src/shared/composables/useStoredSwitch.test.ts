import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { STORAGE_KEYS } from '../storage/keys'
import { readStoredSwitch, useStoredSwitch } from './useStoredSwitch'

const KEY = STORAGE_KEYS.readingLine

describe('useStoredSwitch', () => {
  let store: Map<string, string>

  beforeEach(() => {
    store = new Map()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('starts from its default until it was changed', () => {
    expect(useStoredSwitch(KEY, true).value).toBe(true)
    expect(useStoredSwitch(KEY, false).value).toBe(false)
  })

  it('reads the state it was left in', () => {
    store.set(KEY, 'off')
    expect(useStoredSwitch(KEY, true).value).toBe(false)
    store.set(KEY, 'on')
    expect(useStoredSwitch(KEY, false).value).toBe(true)
  })

  it('stores each change at once', () => {
    const on = useStoredSwitch(KEY, false)

    on.value = true
    expect(store.get(KEY)).toBe('on')
    on.value = false
    expect(store.get(KEY)).toBe('off')
  })

  it('still works when the storage is unavailable', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('denied')
      },
    })

    expect(readStoredSwitch(KEY, true)).toBe(true)
    const on = useStoredSwitch(KEY, true)
    expect(() => (on.value = false)).not.toThrow()
    expect(on.value).toBe(false)
  })
})

import { describe, expect, it } from 'vitest'
import { ROUTES } from './names'
import { resolveChat } from './resolveChat'

describe('resolveChat', () => {
  it('sends the Chat route to the documents while Chat is hidden', () => {
    expect(resolveChat(ROUTES.CHAT, false)).toBe(ROUTES.DOCS_LIBRARY)
  })

  it('lets it stand where Chat runs', () => {
    expect(resolveChat(ROUTES.CHAT, true)).toBeNull()
  })

  it('leaves every other route alone, whatever Chat does', () => {
    for (const enabled of [true, false]) {
      expect(resolveChat(ROUTES.DOCS_LIBRARY, enabled)).toBeNull()
      expect(resolveChat(ROUTES.SETTINGS, enabled)).toBeNull()
      expect(resolveChat(ROUTES.HOME, enabled)).toBeNull()
    }
  })
})

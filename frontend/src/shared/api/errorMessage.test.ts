import { describe, expect, it } from 'vitest'
import { toErrorMessage } from './errorMessage'

describe('toErrorMessage', () => {
  it("keeps an Error's message, and uses the fallback for anything else", () => {
    expect(toErrorMessage(new Error('503: down'), 'failed')).toBe('503: down')
    expect(toErrorMessage('oops', 'failed')).toBe('failed')
    expect(toErrorMessage(undefined, 'failed')).toBe('failed')
  })
})

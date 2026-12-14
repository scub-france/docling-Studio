import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { useI18n } from '../../../shared/i18n'
import { useAdminConfigStore } from '../store'
import { useRecipient } from './useRecipient'

describe('useRecipient', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it("names the company, else the host of the custom address, else 'this server'", () => {
    const store = useAdminConfigStore()
    expect(useRecipient(() => 'anthropic').value).toBe('Anthropic')

    const custom = useRecipient(() => 'custom')
    expect(custom.value).toBe(useI18n().t('settings.reasoning.customRecipient'))
    store.form.customBaseUrl = 'http://llm.lan:8000/v1'
    expect(custom.value).toBe('llm.lan')
  })
})

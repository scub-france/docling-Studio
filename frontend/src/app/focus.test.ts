// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'

const styles = readFileSync(join(import.meta.dirname, 'ui.css'), 'utf8')
const sheet = document.createElement('style')

afterEach(() => {
  sheet.remove()
  document.body.replaceChildren()
})

function installStyles(forcedColors = false) {
  sheet.textContent = styles
  document.head.append(sheet)
  if (!forcedColors) return

  // jsdom does not apply forced colors. Activate the actual rules from the stylesheet.
  const media = Array.from(sheet.sheet!.cssRules).find(
    (rule): rule is CSSMediaRule =>
      rule instanceof CSSMediaRule && rule.conditionText === '(forced-colors: active)',
  )
  expect(media).toBeDefined()
  sheet.textContent += Array.from(media!.cssRules, (rule) => rule.cssText).join('\n')
}

describe('keyboard focus', () => {
  it('draws an outline on the focused menu item', () => {
    installStyles()
    const item = document.createElement('button')
    item.className = 'ui-menu__item'
    document.body.append(item)
    item.focus()
    expect(getComputedStyle(item).outline).toContain('solid')
  })

  it('keeps an outline when forced colors suppress shadows', () => {
    installStyles(true)
    const button = document.createElement('button')
    button.className = 'ui-btn'
    document.body.append(button)
    button.focus()
    expect(getComputedStyle(button).outline).toContain('solid')
  })

  it('draws the forced-colors indicator on the visible switch', () => {
    installStyles(true)
    const input = document.createElement('input')
    input.type = 'checkbox'
    input.className = 'ui-switch-input'
    const track = document.createElement('span')
    track.className = 'ui-switch'
    document.body.append(input, track)
    input.focus()
    expect(getComputedStyle(track).outline).toContain('solid')
  })
})

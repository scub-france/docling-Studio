import { mkdir, readFile, rename, rm } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../..')
const baseUrl = process.env.BASE_URL || 'http://localhost:3000'
const chromePath =
  process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const videoDir = resolve(projectRoot, 'out/demo/headless-video')
const webmPath = resolve(projectRoot, 'out/demo/analysis-editor-headless.webm')
const outputPath = resolve(projectRoot, 'out/demo/analysis-editor-headless.mp4')
const fixtureDir = resolve(projectRoot, 'e2e/ui/src/test/resources/common/data/generated')

async function requestJson(path, options) {
  const response = await fetch(new URL(path, baseUrl), options)
  if (!response.ok) {
    throw new Error(
      `${options?.method ?? 'GET'} ${path} returned ${response.status}: ${await response.text()}`,
    )
  }
  return response.status === 204 ? null : response.json()
}

async function createCompletedAnalysis(filename, documentIds) {
  const bytes = await readFile(resolve(fixtureDir, filename))
  const form = new FormData()
  form.set('file', new File([bytes], filename, { type: 'application/pdf' }))
  const uploaded = await requestJson('/api/documents/upload', { method: 'POST', body: form })
  documentIds.push(uploaded.id)

  const analysis = await requestJson('/api/analyses', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ documentId: uploaded.id }),
  })
  let status = analysis.status
  for (let attempt = 0; attempt < 180 && status !== 'COMPLETED' && status !== 'FAILED'; attempt++) {
    await new Promise((resolveWait) => setTimeout(resolveWait, 2000))
    status = (await requestJson(`/api/analyses/${analysis.id}`)).status
  }
  if (status !== 'COMPLETED') throw new Error(`${filename} analysis failed (status: ${status})`)
  return analysis.id
}

async function pause(page, milliseconds = 900) {
  await page.waitForTimeout(milliseconds)
}

async function openEditor(page, analysisId) {
  await page.goto(new URL(`/analyses/${analysisId}`, baseUrl).toString())
  await page.locator('[data-e2e=analysis-edit-toggle]').click()
  await page.locator('[data-editor=analysis-editor]').waitFor()
  // Side by side lists every element of the page in view as a row: the
  // walkthrough reaches elements through these rows.
  await page.locator('[data-e2e=analysis-view-twin]').click()
  await page.locator('[data-editor=analysis-editor] [data-row-id]').first().waitFor()
}

/** The button of a row of Side by side, by the slug of its text. */
function row(page, slug) {
  return page.locator(`[data-e2e=analysis-editor-twin-row-${slug}] button`)
}

/** Show the rows of Side by side rather than the Markdown. */
async function showRows(page) {
  const toggle = page.locator('[data-e2e=analysis-editor-markdown-switch]')
  if ((await toggle.getAttribute('aria-checked')) === 'true') await toggle.click()
}

/** Select a row: the row of an editable element turns into its text field. */
async function openText(page, slug) {
  await showRows(page)
  await row(page, slug).click()
  return page.locator('[data-e2e=analysis-editor-text]')
}

/** Start a fresh multi-selection: clear the current one, show the rows. */
async function startSelecting(page) {
  const clear = page.locator('[data-e2e=analysis-editor-clear-selection]')
  if (await clear.isVisible()) await clear.click()
  await showRows(page)
}

async function showMarkdown(page) {
  const toggle = page.locator('[data-e2e=analysis-editor-markdown-switch]')
  if ((await toggle.getAttribute('aria-checked')) !== 'true') await toggle.click()
  await page.locator('[data-e2e=analysis-editor-markdown]').waitFor()
}

/** The reading line is on by default and remembered: make sure it shows. */
async function showReadingLine(page) {
  const toggle = page.locator('[data-e2e=analysis-editor-reading-order-toggle]')
  if ((await toggle.getAttribute('aria-checked')) !== 'true') await toggle.click()
}

async function saveAndWait(page) {
  await page.locator('[data-e2e=analysis-editor-save]').click()
  await page.locator('[data-e2e=analysis-editor-saved]').waitFor()
  await pause(page, 900)
}

async function waitForMarkdown(page, predicate) {
  await page.waitForFunction(predicate)
}

await mkdir(videoDir, { recursive: true })
await rm(webmPath, { force: true })
await rm(outputPath, { force: true })

const documentIds = []
let context
let browser
let video
let testError

try {
  const textAnalysisId = await createCompletedAnalysis('editor-text.pdf', documentIds)
  const structureAnalysisId = await createCompletedAnalysis('editor-structure.pdf', documentIds)

  browser = await chromium.launch({ headless: true, executablePath: chromePath })
  context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: videoDir, size: { width: 1440, height: 900 } },
  })
  const page = await context.newPage()
  video = page.video()
  page.on('dialog', (dialog) => dialog.accept())

  // Replace a paragraph, save it, and show that the edit survives a reload.
  await openEditor(page, textAnalysisId)
  await pause(page)
  await (await openText(page, 'editor-alpha-paragraph-marker')).fill('Editor alpha revised marker.')
  await page.locator('[data-e2e=analysis-editor-unsaved]').waitFor()
  await showMarkdown(page)
  await page.locator('[data-e2e=analysis-editor-undo]').click()
  await waitForMarkdown(page, () => {
    const markdown =
      document.querySelector('[data-e2e=analysis-editor-markdown]')?.textContent ?? ''
    return (
      markdown.includes('Editor alpha paragraph marker.') &&
      !markdown.includes('Editor alpha revised marker.')
    )
  })
  await page.locator('[data-e2e=analysis-editor-redo]').click()
  await waitForMarkdown(page, () =>
    document
      .querySelector('[data-e2e=analysis-editor-markdown]')
      ?.textContent.includes('Editor alpha revised marker.'),
  )
  await pause(page, 700)
  await pause(page)
  await saveAndWait(page)
  await page.reload()
  await openEditor(page, textAnalysisId)
  if (
    (await (await openText(page, 'editor-alpha-revised-marker')).inputValue()) !==
    'Editor alpha revised marker.'
  ) {
    throw new Error('Text replacement did not survive reload')
  }
  await showMarkdown(page)
  await waitForMarkdown(page, () =>
    document
      .querySelector('[data-e2e=analysis-editor-markdown]')
      ?.textContent.includes('Editor alpha revised marker.'),
  )
  await pause(page, 1000)

  // Merge two paragraphs, persist, reload, and show the merged projection.
  await startSelecting(page)
  await row(page, 'editor-alpha-revised-marker').click()
  await row(page, 'editor-bravo-paragraph-marker').click({ modifiers: ['Shift'] })
  await page.locator('[data-e2e=analysis-editor-merge]').click()
  await page.locator('[data-e2e=analysis-editor-unsaved]').waitFor()
  await saveAndWait(page)
  await page.reload()
  await openEditor(page, textAnalysisId)
  await showMarkdown(page)
  await waitForMarkdown(page, () =>
    document
      .querySelector('[data-e2e=analysis-editor-markdown]')
      ?.textContent.includes('Editor alpha revised marker. Editor bravo paragraph marker.'),
  )
  await pause(page, 1000)

  // Confirm and persist a range deletion.
  await startSelecting(page)
  await page.locator('[data-e2e=page-next]').click()
  await row(page, 'editor-charlie-paragraph-marker').click()
  await row(page, 'editor-delta-paragraph-marker').click({ modifiers: ['Shift'] })
  await page.locator('[data-e2e=analysis-editor-delete-range]').click()
  await page.locator('[data-e2e=analysis-editor-unsaved]').waitFor()
  await saveAndWait(page)
  await page.reload()
  await openEditor(page, textAnalysisId)
  await showMarkdown(page)
  await waitForMarkdown(page, () => {
    const markdown =
      document.querySelector('[data-e2e=analysis-editor-markdown]')?.textContent ?? ''
    return (
      !markdown.includes('Editor charlie paragraph marker.') &&
      !markdown.includes('Editor delta paragraph marker.')
    )
  })
  await pause(page, 1000)

  // Discard a local draft and return to the saved text.
  await (await openText(page, 'text-section-alpha')).fill('This local edit will be discarded.')
  await page.locator('[data-e2e=analysis-editor-unsaved]').waitFor()
  await page.locator('[data-e2e=analysis-editor-discard]').click()
  await showMarkdown(page)
  await waitForMarkdown(page, () =>
    document
      .querySelector('[data-e2e=analysis-editor-markdown]')
      ?.textContent.includes('Editor alpha revised marker. Editor bravo paragraph marker.'),
  )
  await pause(page, 800)

  // Open History to revert and reapply a saved edit.
  await page.locator('[data-e2e=analysis-editor-history]').click()
  await page.locator('[data-e2e=analysis-edit-history]').waitFor()
  await pause(page, 600)
  await page.locator('[data-e2e=analysis-editor-history-toggle-2]').click()
  await waitForMarkdown(page, () => {
    const markdown =
      document.querySelector('[data-e2e=analysis-editor-markdown]')?.textContent ?? ''
    return (
      markdown.includes('Editor alpha revised marker.') &&
      !markdown.includes('Editor alpha revised marker. Editor bravo paragraph marker.')
    )
  })
  await pause(page, 600)
  await page.locator('[data-e2e=analysis-editor-history-toggle-2]').click()
  await waitForMarkdown(page, () =>
    document
      .querySelector('[data-e2e=analysis-editor-markdown]')
      ?.textContent.includes('Editor alpha revised marker. Editor bravo paragraph marker.'),
  )
  await pause(page, 900)

  // Read a paragraph later with the reading line shown, change a heading level, then reload.
  await openEditor(page, structureAnalysisId)
  await showReadingLine(page)
  await pause(page, 600)
  await row(page, 'structure-one-alpha-paragraph-marker').click()
  await pause(page, 500)
  await page.locator('[data-e2e=analysis-editor-move-later]').click()
  await pause(page, 600)
  await page.locator('[data-e2e=page-next]').click()
  await row(page, 'structure-section-two').click()
  await page.locator('[data-e2e=analysis-editor-heading-level]').selectOption('2')
  await page.locator('[data-e2e=analysis-editor-unsaved]').waitFor()
  await saveAndWait(page)
  await page.reload()
  await openEditor(page, structureAnalysisId)
  await showReadingLine(page)
  await pause(page, 700)
  await showMarkdown(page)
  await waitForMarkdown(page, () => {
    const markdown =
      document.querySelector('[data-e2e=analysis-editor-markdown]')?.textContent ?? ''
    return (
      markdown.includes('### Structure section two') &&
      markdown.indexOf('Structure one beta paragraph marker.') <
        markdown.indexOf('Structure one alpha paragraph marker.')
    )
  })
  await pause(page, 1400)
} catch (error) {
  testError = error
} finally {
  if (context) await context.close()
  if (browser) await browser.close()
  if (video) {
    const recordedPath = await video.path()
    if (existsSync(recordedPath)) {
      await rename(recordedPath, webmPath)
      const conversion = spawnSync(
        'ffmpeg',
        [
          '-y',
          '-loglevel',
          'error',
          '-i',
          webmPath,
          '-c:v',
          'libx264',
          '-pix_fmt',
          'yuv420p',
          '-movflags',
          '+faststart',
          outputPath,
        ],
        { stdio: 'inherit' },
      )
      if (conversion.status !== 0 && !testError) {
        testError = conversion.error ?? new Error('ffmpeg failed to convert the headless recording')
      }
      if (conversion.status === 0) await rm(webmPath, { force: true })
    }
  }
  for (const documentId of documentIds) {
    try {
      await requestJson(`/api/documents/${documentId}`, { method: 'DELETE' })
    } catch (cleanupError) {
      console.warn(`Document cleanup failed for ${documentId}: ${cleanupError.message}`)
    }
  }
}

if (testError) throw testError
console.log(`Headless analysis editor walkthrough video: ${outputPath}`)

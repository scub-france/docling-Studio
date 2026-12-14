import { ref } from 'vue'

import { useI18n } from '../../shared/i18n'
import type { Analysis } from '../../shared/types'
import { importAnalysis } from './api'

/** A Docling JSON export, read from a picked file. */
export async function readDoclingFile(file: File): Promise<Record<string, unknown>> {
  return JSON.parse(await file.text()) as Record<string, unknown>
}

/** Import a Docling JSON file as a finished analysis of a document. */
export async function importAnalysisFile(documentId: string, file: File): Promise<Analysis> {
  return importAnalysis(documentId, await readDoclingFile(file))
}

/**
 * The import of an analysis behind a button or a menu item: busy while it
 * runs, and the error to show when it fails. `importFile` gives the new
 * analysis, or null when it failed.
 */
export function useAnalysisImport() {
  const { t } = useI18n()
  const importing = ref(false)
  const error = ref<string | null>(null)

  async function importFile(documentId: string, file: File): Promise<Analysis | null> {
    importing.value = true
    error.value = null
    try {
      return await importAnalysisFile(documentId, file)
    } catch (e) {
      error.value = (e as Error).message || t('analysisImport.failed')
      return null
    } finally {
      importing.value = false
    }
  }

  return { importing, error, importFile }
}

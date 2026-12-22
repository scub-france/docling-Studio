import { useI18n } from '../../shared/i18n'
import { downloadExport, type ExportFormat } from './api'

/** The formats a document or one of its analyses downloads as, in menu order. */
export const DOWNLOAD_OPTIONS: ReadonlyArray<{ format: ExportFormat; labelKey: string }> = [
  { format: 'pdf', labelKey: 'docs.downloadPdf' },
  { format: 'md', labelKey: 'docs.downloadMarkdown' },
  { format: 'json', labelKey: 'docs.downloadJson' },
  { format: 'doclang', labelKey: 'docs.downloadDoclang' },
]

function formatLabelKey(format: ExportFormat): string {
  return DOWNLOAD_OPTIONS.find((option) => option.format === format)?.labelKey ?? format
}

function resolveFilename(disposition: string | null, fallback: string): string {
  let filename = fallback
  if (disposition?.includes('attachment')) {
    const utf8FilenameRegex = /filename\*=utf-8''([^;\n]+)/i
    const utf8Match = utf8FilenameRegex.exec(disposition)
    if (utf8Match?.[1]) {
      filename = decodeURIComponent(utf8Match[1])
    } else {
      const filenameRegex = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/
      const matches = filenameRegex.exec(disposition)
      if (matches?.[1]) {
        filename = matches[1].replace(/['"]/g, '')
      }
    }
  }
  return filename
}

function clickDownloadLink(downloadUrl: string, filename: string) {
  const a = document.createElement('a')
  a.style.display = 'none'
  a.href = downloadUrl
  a.download = filename
  document.body.appendChild(a)
  a.click()
  window.URL.revokeObjectURL(downloadUrl)
  document.body.removeChild(a)
}

/** The server names the file; this is only used when it does not. */
function fallbackExtension(format: ExportFormat): string {
  return format === 'doclang' ? 'dclg.xml' : format
}

/**
 * Downloads an export of a document, or of one of its analyses, and says
 * why when it cannot: the download menu and the analysis menu share it.
 */
export function useExportDownload() {
  const { t } = useI18n()

  function alertDownloadFailure(status: number, format: ExportFormat) {
    // DocLang is built from the stored Docling JSON: same missing-JSON advice.
    if (status === 404 && (format === 'json' || format === 'doclang')) {
      window.alert(t('docs.downloadJsonUnavailable'))
    } else {
      window.alert(t('docs.downloadFailed', { format: t(formatLabelKey(format)) }))
    }
  }

  async function download(
    docId: string,
    format: ExportFormat,
    analysisId?: string,
    edited?: boolean,
  ): Promise<void> {
    try {
      const result = await downloadExport(docId, format, analysisId, edited)
      if (!result.ok) {
        alertDownloadFailure(result.status, format)
        return
      }
      const downloadUrl = window.URL.createObjectURL(result.blob)
      const filename = resolveFilename(
        result.contentDisposition,
        `${docId}.${fallbackExtension(format)}`,
      )
      clickDownloadLink(downloadUrl, filename)
    } catch (err) {
      console.error('Download error:', err)
      window.alert(t('docs.downloadUnexpectedError', { format: t(formatLabelKey(format)) }))
    }
  }

  return { download }
}

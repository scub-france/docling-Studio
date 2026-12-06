/**
 * Query string that scopes a document endpoint to one analysis, or '' so the
 * backend reads the document's current analysis.
 */
export function analysisIdQuery(analysisId?: string): string {
  return analysisId ? `?analysisId=${encodeURIComponent(analysisId)}` : ''
}

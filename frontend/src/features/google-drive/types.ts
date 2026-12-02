export type DriveMode = 'disabled' | 'fake' | 'google'

export interface DriveConnectionStatus {
  connected: boolean
  mode: DriveMode | string
  accountEmail: string | null
  accountName: string | null
  scopes: string[]
  updatedAt: string | null
}

export interface DriveAuthorizeUrlResponse {
  authorizationUrl: string
  state: string
}

export interface DriveSisterFile {
  id: string
  name: string
  sizeBytes: number | null
  modifiedTime: string | null
  md5Checksum: string | null
}

export interface DriveFolderItem {
  id: string
  name: string
  parentId: string
  modifiedTime: string | null
}

export interface DrivePdfItem {
  id: string
  name: string
  parentId: string
  sizeBytes: number | null
  modifiedTime: string | null
  md5Checksum: string | null
  hasDoclingSister: boolean
  sisterFile: DriveSisterFile | null
  openedDocumentId: string | null
  openedAnalysisId: string | null
}

export interface DriveFolderListing {
  folderId: string
  folders: DriveFolderItem[]
  pdfs: DrivePdfItem[]
  nextPageToken: string | null
}

export interface OpenDriveAnalysisResponse {
  documentId: string
  analysisId: string
  filename: string
  pageCount: number | null
  reused: boolean
}

export interface DriveBreadcrumbItem {
  id: string
  name: string
}

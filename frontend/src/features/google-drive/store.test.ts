import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  connectFakeDrive,
  disconnectDrive,
  exchangeDriveOAuthCode,
  fetchDriveConnection,
  fetchDriveNodes,
  openDriveAnalysis,
} from './api'
import { useGoogleDriveStore } from './store'
import type { DriveConnectionStatus, DriveFolderListing } from './types'

vi.mock('./api', () => ({
  fetchDriveConnection: vi.fn(),
  connectFakeDrive: vi.fn(),
  createDriveAuthorizeUrl: vi.fn(),
  exchangeDriveOAuthCode: vi.fn(),
  disconnectDrive: vi.fn(),
  fetchDriveNodes: vi.fn(),
  openDriveAnalysis: vi.fn(),
  getDrivePdfContentUrl: (id: string) => `/api/drive/files/${id}/content`,
}))

function connectedStatus(): DriveConnectionStatus {
  return {
    connected: true,
    mode: 'fake',
    accountEmail: 'alice@alpha.example',
    accountName: 'Alice Admin',
    scopes: ['https://www.googleapis.com/auth/drive.readonly'],
    updatedAt: '2026-12-02T12:00:00Z',
  }
}

function rootListing(): DriveFolderListing {
  return {
    folderId: 'root',
    folders: [
      { id: 'fld_research', name: 'Research Papers', parentId: 'root', modifiedTime: null },
    ],
    pdfs: [
      {
        id: 'file_raw',
        name: 'unprocessed-scan.pdf',
        parentId: 'root',
        sizeBytes: 2048,
        modifiedTime: null,
        md5Checksum: null,
        hasDoclingSister: false,
        sisterFile: null,
        openedDocumentId: null,
        openedAnalysisId: null,
      },
      {
        id: 'file_overview',
        name: 'studio-overview.pdf',
        parentId: 'root',
        sizeBytes: 4096,
        modifiedTime: null,
        md5Checksum: null,
        hasDoclingSister: true,
        sisterFile: {
          id: 'file_overview_json',
          name: 'studio-overview.docling.json',
          sizeBytes: 1024,
          modifiedTime: null,
          md5Checksum: 'abc12345',
        },
        openedDocumentId: null,
        openedAnalysisId: null,
      },
    ],
    nextPageToken: 'page-2',
  }
}

describe('useGoogleDriveStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('connects in fake mode, loads root folder, and selects paired PDF', async () => {
    vi.mocked(fetchDriveConnection).mockResolvedValueOnce({
      connected: false,
      mode: 'fake',
      accountEmail: null,
      accountName: null,
      scopes: [],
      updatedAt: null,
    })
    vi.mocked(connectFakeDrive).mockResolvedValueOnce(connectedStatus())
    vi.mocked(fetchDriveNodes).mockResolvedValueOnce(rootListing())

    const store = useGoogleDriveStore()
    await store.init()
    expect(store.connection?.connected).toBe(false)
    expect(store.folders).toHaveLength(0)

    await store.connect()
    expect(connectFakeDrive).toHaveBeenCalledTimes(1)
    expect(fetchDriveNodes).toHaveBeenCalledWith('root')
    expect(store.connection?.connected).toBe(true)
    expect(store.selectedPdfId).toBe('file_overview')
    expect(store.nextPageToken).toBe('page-2')
  })

  it('navigates folders, breadcrumbs, pagination, and opens sister analysis', async () => {
    vi.mocked(fetchDriveConnection).mockResolvedValueOnce(connectedStatus())
    vi.mocked(fetchDriveNodes)
      .mockResolvedValueOnce(rootListing())
      .mockResolvedValueOnce({
        folderId: 'fld_research',
        folders: [],
        pdfs: [
          {
            id: 'file_paper',
            name: 'attention.pdf',
            parentId: 'fld_research',
            sizeBytes: 3500,
            modifiedTime: null,
            md5Checksum: null,
            hasDoclingSister: true,
            sisterFile: {
              id: 'file_paper_json',
              name: 'attention.docling.json',
              sizeBytes: 900,
              modifiedTime: null,
              md5Checksum: 'def999',
            },
            openedDocumentId: null,
            openedAnalysisId: null,
          },
        ],
        nextPageToken: null,
      })
      .mockResolvedValueOnce(rootListing())

    vi.mocked(openDriveAnalysis).mockResolvedValueOnce({
      documentId: 'doc-99',
      analysisId: 'ana-99',
      filename: 'attention.pdf',
      pageCount: 2,
      reused: false,
    })

    const store = useGoogleDriveStore()
    await store.init()
    await store.openFolder(store.folders[0])
    expect(store.breadcrumbs.map((b) => b.name)).toEqual(['My Drive', 'Research Papers'])
    expect(store.selectedPdf?.id).toBe('file_paper')

    const opened = await store.openSisterAnalysis(store.pdfs[0])
    expect(opened).toEqual({
      documentId: 'doc-99',
      analysisId: 'ana-99',
      filename: 'attention.pdf',
      pageCount: 2,
      reused: false,
    })
    expect(store.pdfs[0].openedDocumentId).toBe('doc-99')
    expect(store.pdfs[0].openedAnalysisId).toBe('ana-99')

    await store.navigateToCrumb(0)
    expect(store.breadcrumbs).toHaveLength(1)
    expect(fetchDriveNodes).toHaveBeenLastCalledWith('root')
  })

  it('handles OAuth callback exchange and clean disconnect', async () => {
    vi.mocked(exchangeDriveOAuthCode).mockResolvedValueOnce(connectedStatus())
    vi.mocked(fetchDriveNodes).mockResolvedValueOnce(rootListing())
    vi.mocked(disconnectDrive).mockResolvedValueOnce()

    const store = useGoogleDriveStore()
    await store.init({ code: 'auth-code-1', state: 'state-1' })

    expect(exchangeDriveOAuthCode).toHaveBeenCalledWith(
      expect.objectContaining({ code: 'auth-code-1', state: 'state-1' }),
    )
    expect(store.connection?.connected).toBe(true)

    await store.disconnect()
    expect(disconnectDrive).toHaveBeenCalledTimes(1)
    expect(store.connection?.connected).toBe(false)
    expect(store.pdfs).toHaveLength(0)
    expect(store.selectedPdfId).toBeNull()
  })
})

@ui @regression
Feature: UI - The analysis page: one scene, read and edited in place

  # /analyses/:id shows the analysis scene: three views switched from the dock
  # (analysis-view-overview|page|twin, aria-pressed on the active one), the
  # reading line switch (aria-checked) with its key
  # (analysis-reading-legend-toggle), the Blocks switch
  # (analysis-show-blocks-toggle) and the structure drawer
  # (analysis-structure-toggle). There is no edit mode to enter: with the
  # editor on (ANALYSIS_EDITOR_ENABLED, the default) a completed analysis is
  # editable as soon as its draft has loaded. Until then the analysis as parsed
  # is on screen, with a read-only info bar (analysis-info-bar); then the
  # selected block carries the edit bar (analysis-editor-block-bar), docked
  # above the dock, never on the page. A block picked in Page view opens the
  # block panel beside the page (analysis-editor-text-panel): its text field
  # (analysis-editor-text) and its details (analysis-editor-details-panel).
  # A deep link ?ref=<self_ref>&page=<n> selects the element.
  # Uses editor-text.pdf and editor-structure.pdf from
  # e2e/generate-test-data.py (two pages each). Rows of Side by side are
  # addressed by the slug of their text (scene/sceneModel.ts textSlug); blocks
  # by the slug of their self_ref (refSlug), so "#/texts/1" is
  # analysis-editor-block-texts-1.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl

  Scenario: Switch the views and the reading line, select a block, read its facts
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab]')
    # Page is the view the read view opens on.
    * waitFor('[data-e2e=analysis-view-page][aria-pressed=true]')
    * waitFor('[data-e2e=analysis-editor-page]')

    # Overview: every page small, no page counter.
    * click('[data-e2e=analysis-view-overview]')
    * waitFor('[data-e2e=analysis-view-overview][aria-pressed=true]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-editor-page-number]')")

    # Side by side: the page beside what Docling read on it.
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e=analysis-view-twin][aria-pressed=true]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')

    # Back to Page.
    * click('[data-e2e=analysis-view-page]')
    * waitFor('[data-e2e=analysis-view-page][aria-pressed=true]')
    * waitFor('[data-e2e=analysis-editor-page-number]')

    # The reading line is on by default; off, its stations go; on again, they
    # come back (the switch is remembered by the browser, so leave it on).
    * waitFor('[data-e2e=analysis-editor-reading-order-toggle][aria-checked=true]')
    * waitFor('[data-e2e^=analysis-editor-station-]')
    * click('[data-e2e=analysis-editor-reading-order-toggle]')
    * waitFor('[data-e2e=analysis-editor-reading-order-toggle][aria-checked=false]')
    * waitUntil("!document.querySelector('[data-e2e^=analysis-editor-station-]')")
    * click('[data-e2e=analysis-editor-reading-order-toggle]')
    * waitFor('[data-e2e=analysis-editor-reading-order-toggle][aria-checked=true]')
    * waitFor('[data-e2e^=analysis-editor-station-]')

    # The key to the reading line opens above the dock, and closes.
    * click('[data-e2e=analysis-reading-legend-toggle]')
    * waitFor('[data-e2e=analysis-reading-legend]')
    * click('[data-e2e=analysis-reading-legend-close]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-reading-legend]')")

    # Select a block from its row, with no mode to enter: the edit bar docks
    # above the dock and the row itself becomes the text field. Details opens
    # the block panel, which says where the block is. Close drops the selection.
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * waitFor('[data-e2e=analysis-editor-text]')
    * match value('[data-e2e=analysis-editor-text]') == 'Editor alpha paragraph marker.'
    * click('[data-e2e=analysis-editor-details]')
    * waitFor('[data-e2e=analysis-editor-details-panel]')
    * match text('[data-e2e=analysis-editor-details-panel]') contains 'p1'
    * click('[data-e2e=analysis-editor-text-done]')
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-text-panel]') == null")
    * click('[data-e2e=analysis-editor-clear-selection]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-editor-block-bar]')")

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: The structure drawer and the block outlines open from the dock
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-structure.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=analysis-structure-toggle]')
    * match optional('[data-e2e=analysis-structure]').present == false

    # The drawer lists the headings; a row selects its element on the page.
    * click('[data-e2e=analysis-structure-toggle]')
    * waitFor('[data-e2e=analysis-structure-row]')
    * assert karate.sizeOf(locateAll('[data-e2e=analysis-structure-row]')) > 0
    * waitForEnabled('[data-e2e=analysis-structure-row]')
    * click('[data-e2e=analysis-structure-row]')
    * waitFor('[data-e2e=analysis-structure-row][aria-current=true]')

    # In Page view a selected block brings the block panel beside the page:
    # its text, ready to type once the draft is there, and its details.
    # Closed by hand, it stays closed.
    * waitFor('[data-e2e=analysis-editor-text-panel]')
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * waitFor('[data-e2e=analysis-editor-text-panel] [data-e2e=analysis-editor-text]')
    * waitFor('[data-e2e=analysis-editor-details-panel]')
    * click('[data-e2e=analysis-editor-text-done]')
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-text-panel]') == null")

    # All shows every element, not only the headings.
    * def headings = karate.sizeOf(locateAll('[data-e2e=analysis-structure-row]'))
    * click('[data-e2e=analysis-structure-filter-all]')
    * waitUntil("document.querySelectorAll('[data-e2e=analysis-structure-row]').length > " + headings)

    * click('[data-e2e=analysis-structure-close]')
    * waitUntil("document.querySelector('[data-e2e=analysis-structure]') == null")

    # The Blocks switch outlines every block of the page.
    * waitFor('[data-e2e=analysis-show-blocks-toggle][aria-checked=false]')
    * click('[data-e2e=analysis-show-blocks-toggle]')
    * waitFor('[data-e2e=analysis-show-blocks-toggle][aria-checked=true]')

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: A deep link with ?ref= selects the element in Page view
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    # The self_ref of the paragraph, and its page, from the page projection.
    * def pages = karate.fromString(analysis.response.pagesJson)
    * def findItem =
      """
      function(pages, text) {
        for (var i = 0; i < pages.length; i++) {
          var items = pages[i].elements;
          for (var j = 0; j < items.length; j++) {
            if (items[j].content == text && items[j].self_ref) {
              return { ref: items[j].self_ref, page: pages[i].page_number };
            }
          }
        }
        return null;
      }
      """
    * def target = findItem(pages, 'Editor alpha paragraph marker.')
    * match target == '#notnull'
    * def slug = target.ref.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '')
    * def encodedRef = java.net.URLEncoder.encode(target.ref, 'UTF-8')

    * driver uiBaseUrl + '/analyses/' + analysis.jobId + '?ref=' + encodedRef + '&page=' + target.page
    * waitFor('[data-e2e=parse-tab]')
    * waitFor('[data-e2e=analysis-view-page][aria-pressed=true]')
    * waitFor('[data-e2e=analysis-editor-block-' + slug + '][aria-pressed=true]')
    # The draft takes the selection over: the edit bar is up, and the block
    # panel says which page the block is on.
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * click('[data-e2e=analysis-editor-details]')
    * waitFor('[data-e2e=analysis-editor-details-panel]')
    * match text('[data-e2e=analysis-editor-details-panel]') contains 'p' + target.page

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

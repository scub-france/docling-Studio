@ui @regression
Feature: UI - Read view of a finished analysis

  # /analyses/:id shows the analysis scene in read mode: three views switched
  # from the dock (analysis-view-overview|page|twin, aria-pressed on the active
  # one), the reading line switch (aria-checked), and an info bar on the
  # selected block (analysis-info-bar). Edit in the info bar opens the editor
  # on that block, in the view the read view was in. A deep link
  # ?ref=<self_ref>&page=<n> selects the element. The dock also opens the
  # structure drawer (analysis-structure-toggle), outlines every block
  # (analysis-show-blocks-toggle, aria-checked) and opens the key to the
  # reading line (analysis-reading-legend-toggle). A block picked in Page view
  # opens the block panel beside the page (analysis-editor-text-panel).
  # It replaces the old Parse view features (layers bar, Show all, structure
  # rail, Properties panel).
  # Uses editor-text.pdf from e2e/generate-test-data.py (two pages). Rows of
  # Side by side are addressed by the slug of their text (scene/sceneModel.ts
  # textSlug); blocks by the slug of their self_ref (refSlug), so "#/texts/1"
  # is analysis-editor-block-texts-1.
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

    # Select a block from its row: the info bar says where it is, the read
    # view offers no edit bar; Close drops the selection.
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-info-bar]')
    * match text('[data-e2e=analysis-info-facts]') contains 'p. 1'
    * match text('[data-e2e=analysis-info-facts]') contains 'pt'
    * match optional('[data-e2e=analysis-editor-block-bar]').present == false
    * click('[data-e2e=analysis-info-close]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-info-bar]')")

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  # Needs ANALYSIS_EDITOR_ENABLED (on by default, docker-compose.yml): the
  # info bar offers Edit only when the editor is available.
  Scenario: Edit in the info bar opens the editor on that block
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-info-bar]')
    * waitForEnabled('[data-e2e=analysis-info-edit]')
    * click('[data-e2e=analysis-info-edit]')

    # The editor opens in the view the read view was in, with that block
    # selected: its edit bar is up and, in Side by side, its row is the text
    # field.
    * waitFor('[data-e2e=analysis-inspect-toggle]')
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * waitFor('[data-e2e=analysis-editor-text]')
    * match value('[data-e2e=analysis-editor-text]') == 'Editor alpha paragraph marker.'

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: Edit asked in Page view opens the text of the block in a panel beside the page
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    # Select the paragraph by its row, then come back to Page view.
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-view-page]')
    * waitForEnabled('[data-e2e=analysis-info-edit]')
    * click('[data-e2e=analysis-info-edit]')

    # Still Page view, on the same page: the block panel is open beside the
    # scene, the text ready to type. Nothing is laid over the page.
    * waitFor('[data-e2e=analysis-editor-text-panel]')
    * match value('[data-e2e=analysis-editor-text]') == 'Editor alpha paragraph marker.'
    * click('[data-e2e=analysis-editor-text-done]')
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-text-panel]') == null")
    * match optional('[data-e2e=analysis-editor-block-bar]').present == true

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: Edit analysis and Inspect analysis keep the page in view
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    * def onPageTwo = "document.querySelector('[data-e2e=analysis-editor-page-number]').textContent.trim().startsWith('2')"

    # Go to the second page in the read view.
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=analysis-editor-page-number]')
    * click('[data-e2e=page-next]')
    * waitUntil(onPageTwo)

    # The editor opens on the same scene: still the second page, still Page view.
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-inspect-toggle]')
    # The blocks answer again once the draft is loaded.
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-page] button:not(:disabled)') != null")
    * assert script(onPageTwo)
    * waitFor('[data-e2e=analysis-view-page][aria-pressed=true]')

    # And back.
    * click('[data-e2e=analysis-inspect-toggle]')
    * waitFor('[data-e2e=analysis-edit-toggle]')
    * assert script(onPageTwo)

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
    * click('[data-e2e=analysis-structure-row]')
    * waitFor('[data-e2e=analysis-info-bar]')
    * waitFor('[data-e2e=analysis-structure-row][aria-current=true]')

    # In Page view a selected block brings the block panel beside the page:
    # its text as read, and its details. Closed by hand, it stays closed.
    * waitFor('[data-e2e=analysis-editor-text-panel]')
    * waitFor('[data-e2e=analysis-panel-text]')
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
    * waitFor('[data-e2e=analysis-info-bar]')
    * match text('[data-e2e=analysis-info-facts]') contains 'p. ' + target.page

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

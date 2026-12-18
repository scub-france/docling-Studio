@ui @regression
Feature: UI - Verified pages: mark each page of an analysis as checked (#459)

  # On /analyses/:id a completed analysis has a verified mark per page. In
  # the Overview each thumbnail carries its mark and the button that sets it
  # (analysis-page-review, with data-page-number and data-review =
  # todo | verified | modified). In Page and Side by side the dock carries
  # the mark of the page in view (analysis-page-review-toggle, same
  # data-review). The header counts (analysis-verified-count, data-verified
  # and data-total). A saved edit on a verified page turns it to "modified";
  # while the edit is unsaved the mark waits, disabled.
  # Uses editor-text.pdf from e2e/generate-test-data.py: two pages, the
  # paragraph "Editor alpha paragraph marker." on the first.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/cleanup.feature', { docId: docId }) }
    * def thumbMark = function(page){ return "[data-e2e=analysis-page-review][data-page-number='" + page + "']" }
    * def dockMark = '[data-e2e=analysis-page-review-toggle]'
    * def count = '[data-e2e=analysis-verified-count]'

  @critical
  Scenario: Verify pages from the Overview and the dock, and find the marks after a reload
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    # Nothing verified: the header counts 0 of 2.
    * waitFor(count + "[data-verified='0'][data-total='2']")
    * waitFor(dockMark + '[data-review=todo][aria-pressed=false]')

    # The Overview: a mark per page, none in the dock (no page is in view).
    * click('[data-e2e=analysis-view-overview]')
    * waitFor(thumbMark(1) + '[data-review=todo]')
    * waitFor(thumbMark(2) + '[data-review=todo]')
    * match karate.sizeOf(locateAll('[data-e2e=analysis-page-review]')) == 2
    * match karate.sizeOf(locateAll(dockMark)) == 0

    * click(thumbMark(2))
    * waitFor(thumbMark(2) + '[data-review=verified][aria-pressed=true]')
    * waitFor(count + "[data-verified='1'][data-total='2']")
    * match attribute(thumbMark(1), 'data-review') == 'todo'

    # The server holds the mark.
    Given path '/api/analyses', analysis.jobId, 'page-reviews'
    When method GET
    Then status 200
    And match response.pages[*].pageNumber == [2]

    # It survives a reload; in Page view the dock shows the mark of page 1.
    * refresh()
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor(count + "[data-verified='1'][data-total='2']")
    * waitFor(dockMark + '[data-review=todo]')
    * click(dockMark)
    * waitFor(dockMark + '[data-review=verified][aria-pressed=true]')

    # Every page verified: the count says so.
    * waitFor(count + "[data-verified='2'][data-total='2']")
    * match attribute(count, 'class') contains 'review-progress--complete'

    # The dock takes the mark off again.
    * click(dockMark)
    * waitFor(dockMark + '[data-review=todo][aria-pressed=false]')
    * waitFor(count + "[data-verified='1'][data-total='2']")
    * match attribute(count, 'class') !contains 'review-progress--complete'

  Scenario: The dock follows the page in view
    Given path '/api/analyses', analysis.jobId, 'page-reviews', 2
    When method PUT
    Then status 200

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor(dockMark + '[data-review=todo]')
    # Side by side shows one page: step to the second.
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e=analysis-view-twin][aria-pressed=true]')
    * waitFor(dockMark + '[data-review=todo]')
    * click('[data-e2e=page-next]')
    * waitFor(dockMark + '[data-review=verified]')
    * click('[data-e2e=page-prev]')
    * waitFor(dockMark + '[data-review=todo]')

  Scenario: An edit on a verified page asks for another look once saved
    Given path '/api/analyses', analysis.jobId, 'page-reviews', 1
    When method PUT
    Then status 200
    Given path '/api/analyses', analysis.jobId, 'page-reviews', 2
    When method PUT
    Then status 200

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor(count + "[data-verified='2'][data-total='2']")

    # Edit the paragraph of page 1 in Side by side.
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * clear('[data-e2e=analysis-editor-text]')
    * input('[data-e2e=analysis-editor-text]', 'Editor alpha reviewed marker.')
    * waitFor('[data-e2e=analysis-editor-unsaved]')

    # Unsaved: the page no longer reads as verified, and cannot be verified yet.
    * waitFor(dockMark + '[data-review=modified]')
    * waitUntil("document.querySelector('[data-e2e=analysis-page-review-toggle]').disabled")
    # Nothing is saved, so the server and the header still count two.
    * match attribute(count, 'data-verified') == '2'

    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    # Saved: page 1 is modified since, page 2 keeps its mark.
    * waitFor(count + "[data-verified='1'][data-total='2']")
    * waitFor(dockMark + '[data-review=modified]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-page-review-toggle]').disabled")
    * click('[data-e2e=analysis-view-overview]')
    * waitFor(thumbMark(1) + '[data-review=modified]')
    * waitFor(thumbMark(2) + '[data-review=verified]')

    # Another look, another mark.
    * click(thumbMark(1))
    * waitFor(thumbMark(1) + '[data-review=verified]')
    * waitFor(count + "[data-verified='2'][data-total='2']")

  Scenario: Reverting the edit from the history gives the mark back
    Given path '/api/analyses', analysis.jobId, 'page-reviews', 1
    When method PUT
    Then status 200
    Given path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysis.jobId
    When method GET
    Then status 200
    * def targets = karate.filter(response.model.elements, function(e){ return e.text == 'Editor alpha paragraph marker.' })
    Given path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysis.jobId
    And request { commands: [{ type: 'replaceText', elementId: '#(targets[0].id)', text: 'A mistake.' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor(dockMark + '[data-review=modified]')
    * waitFor(count + "[data-verified='0'][data-total='2']")

    * click('[data-e2e=analysis-actions-trigger]')
    * click('[data-e2e=analysis-editor-history]')
    * waitFor('[data-e2e=analysis-editor-history-toggle-1]')
    * click('[data-e2e=analysis-editor-history-toggle-1]')

    * waitFor(dockMark + '[data-review=verified]')
    * waitFor(count + "[data-verified='1'][data-total='2']")

@ui @regression
Feature: UI - The documents library: each document with its analyses (#460)

  # /docs lists the documents (doc-row, with data-doc-id). A row says where
  # the analysis of its document stands (doc-analysis-status, data-status =
  # NONE | PENDING | RUNNING | COMPLETED | FAILED), how many analyses it has
  # once there are several (doc-analysis-count), a hint of a later run still
  # to come or failed (doc-analysis-later, data-status), and how far the
  # current one is verified (doc-verified, data-verified and data-total). A
  # click on the row opens the current analysis, or the PDF of a document never
  # analysed. Once the document has analyses, the chevron (doc-versions-toggle,
  # aria-expanded) unfolds them, its versions (doc-version, with data-analysis-id and
  # data-current): each opens on a click, a completed one can be made current
  # (doc-version-make-current), any can be deleted (doc-version-delete).
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    * def rowOf = function(docId){ return "[data-e2e=doc-row][data-doc-id='" + docId + "']" }
    * def versionOf = function(analysisId){ return "[data-e2e=doc-version][data-analysis-id='" + analysisId + "']" }
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/cleanup.feature', { docId: docId }) }

  Scenario: A document never analysed says so, and opens on its PDF
    * driver uiBaseUrl + '/docs'
    * waitFor(rowOf(docId))
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=NONE]')
    * match karate.sizeOf(locateAll(rowOf(docId) + ' [data-e2e=doc-verified]')) == 0

    # No analyses yet, so nothing to unfold.
    * match karate.sizeOf(locateAll(rowOf(docId) + ' [data-e2e=doc-versions-toggle]')) == 0

    * click(rowOf(docId) + ' [data-e2e=doc-open]')
    * waitForUrl('/docs/' + docId)
    * waitFor('[data-e2e=document-viewer]')

  @critical
  Scenario: A document opens on its current analysis, and shows how far it is verified
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    Given path '/api/analyses', analysis.jobId, 'page-reviews', 1
    When method PUT
    Then status 200

    * driver uiBaseUrl + '/docs'
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=COMPLETED]')
    * waitFor(rowOf(docId) + " [data-e2e=doc-verified][data-verified='1'][data-total='2']")
    # One analysis: no count to show.
    * match karate.sizeOf(locateAll(rowOf(docId) + ' [data-e2e=doc-analysis-count]')) == 0

    * click(rowOf(docId) + ' [data-e2e=doc-open]')
    * waitForUrl('/analyses/' + analysis.jobId)
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor("[data-e2e=analysis-verified-count][data-verified='1'][data-total='2']")

    # Verify the other page there; back in the library the row is complete.
    * click('[data-e2e=analysis-view-overview]')
    * click("[data-e2e=analysis-page-review][data-page-number='2']")
    * waitFor("[data-e2e=analysis-verified-count][data-verified='2']")
    * click('[data-e2e=nav-docs]')
    * waitForUrl('/docs')
    * waitFor(rowOf(docId) + " [data-e2e=doc-verified][data-verified='2'][data-total='2']")
    * match attribute(rowOf(docId) + ' [data-e2e=doc-verified]', 'class') contains 'verified--complete'

  Scenario: A later run does not take the place of the current analysis on the row
    * def first = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match first.response.status == 'COMPLETED'
    # A second run, not awaited. Whether the page reads it still to come
    # depends on timing, so the row is only checked for what holds either way:
    # it stays on the current analysis. The hint of a run still to come
    # (doc-analysis-later) is covered by target.test.ts and DocsLibraryPage.test.ts.
    Given path '/api/analyses'
    And request { documentId: '#(docId)' }
    When method POST
    Then status 200
    * def secondId = response.id

    * driver uiBaseUrl + '/docs'
    # The document opens on its current analysis, so the row says where that one stands.
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=COMPLETED]')
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-chip][data-status=COMPLETED]')
    # The new run is one unfold away.
    * click(rowOf(docId) + ' [data-e2e=doc-versions-toggle]')
    * waitFor(versionOf(secondId))
    * waitFor(versionOf(first.jobId))

    # Let it end before the cleanup deletes the document.
    Given path '/api/analyses', secondId
    And retry until response.status == 'COMPLETED' || response.status == 'FAILED'
    When method GET
    Then status 200
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=COMPLETED]')
    # Once it ended, nothing hints at a run still to come.
    * waitUntil("!document.querySelector(\"" + rowOf(docId) + " [data-e2e=doc-analysis-later][data-status=PENDING], " + rowOf(docId) + " [data-e2e=doc-analysis-later][data-status=RUNNING]\")")

  Scenario: Unfold the versions, make an older one current, and open on it
    * def first = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * def second = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match second.response.status == 'COMPLETED'

    * driver uiBaseUrl + '/docs'
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=COMPLETED]')
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-count]')
    * match text(rowOf(docId) + ' [data-e2e=doc-analysis-count]') contains '2'

    * click(rowOf(docId) + ' [data-e2e=doc-versions-toggle]')
    * waitFor(versionOf(first.jobId))
    * waitFor(versionOf(second.jobId) + '[data-current=true]')
    * match karate.sizeOf(locateAll('[data-e2e=doc-version]')) == 2
    # Newest first.
    * match script("document.querySelector('[data-e2e=doc-version]').dataset.analysisId") == second.jobId
    # Only the one that is not current offers to become it.
    * match karate.sizeOf(locateAll('[data-e2e=doc-version-make-current]')) == 1
    * match karate.sizeOf(locateAll(versionOf(second.jobId) + ' [data-e2e=doc-version-make-current]')) == 0

    * click(versionOf(first.jobId) + ' [data-e2e=doc-version-make-current]')
    * waitFor(versionOf(first.jobId) + '[data-current=true]')
    * waitFor(versionOf(second.jobId) + '[data-current=false]')
    * waitFor(versionOf(second.jobId) + ' [data-e2e=doc-version-make-current]')

    Given path '/api/documents', docId
    When method GET
    Then status 200
    And match response.currentAnalysisId == first.jobId

    # The document now opens on the first analysis; the second stays one click away.
    * click(rowOf(docId) + ' [data-e2e=doc-open]')
    * waitForUrl('/analyses/' + first.jobId)
    * waitFor('[data-e2e=parse-tab]')
    * click('[data-e2e=nav-docs]')
    * waitForUrl('/docs')
    * waitFor(rowOf(docId))
    * click(rowOf(docId) + ' [data-e2e=doc-versions-toggle]')
    * waitFor(versionOf(second.jobId))
    * click(versionOf(second.jobId) + ' [data-e2e=doc-version-open]')
    * waitForUrl('/analyses/' + second.jobId)

  Scenario: Delete a version; the document keeps the other
    * def first = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * def second = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }

    * driver uiBaseUrl + '/docs'
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-count]')
    * click(rowOf(docId) + ' [data-e2e=doc-versions-toggle]')
    * waitFor(versionOf(second.jobId) + '[data-current=true]')

    # Refuse the confirmation: nothing goes.
    * script("window.confirm = function(){ return false }")
    * click(versionOf(second.jobId) + ' [data-e2e=doc-version-delete]')
    * match karate.sizeOf(locateAll('[data-e2e=doc-version]')) == 2

    * script("window.confirm = function(){ return true }")
    * click(versionOf(second.jobId) + ' [data-e2e=doc-version-delete]')
    * waitUntil("document.querySelectorAll('[data-e2e=doc-version]').length == 1")
    * waitFor(versionOf(first.jobId) + '[data-current=true]')
    # One analysis left: the count goes.
    * waitUntil("!document.querySelector(\"[data-doc-id='" + docId + "'] [data-e2e=doc-analysis-count]\")")

    Given path '/api/analyses/summaries'
    And param documentId = docId
    When method GET
    Then status 200
    And match response[*].id == ['#(first.jobId)']

  Scenario: Start an analysis from the row and follow it there
    * driver uiBaseUrl + '/docs'
    * waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=NONE]')
    * click(rowOf(docId) + ' [data-e2e=doc-analyze]')
    # The analysis opens while it runs; the library follows it too.
    * waitForUrl('/analyses/')
    * driver uiBaseUrl + '/docs'
    * retry(300, 1000).waitFor(rowOf(docId) + ' [data-e2e=doc-analysis-status][data-status=COMPLETED]')

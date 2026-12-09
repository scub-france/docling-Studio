@ui @regression
Feature: UI - The sample document, offered while the library is empty (#458)

  # With no document, the library (/docs, where / leads) shows the sample
  # card (sample-card): the
  # first page of the paper, its title (sample-title), its size
  # (sample-facts), a button that opens it (sample-open) and a link that
  # waves it away (sample-dismiss, remembered by the browser), beside the link that imports
  # one's own document (docs-empty-import). Opening
  # creates the document with its analysis already made (no conversion), and
  # lands on /analyses/:id. The document then carries a chip in the list
  # (doc-sample-chip) and the card is gone: the library is no longer empty.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    * call read('classpath:common/helpers/empty-library.feature')
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/empty-library.feature') }

  @critical
  Scenario: Open the sample from the empty library and land on its analysis
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=docs-empty]')
    * waitFor('[data-e2e=sample-card]')
    * match text('[data-e2e=sample-title]') contains 'Tetra'
    * match text('[data-e2e=sample-facts]') contains '23'
    # The first page of the paper is drawn, not a broken image.
    * waitUntil("document.querySelector('[data-e2e=sample-card] img').naturalWidth > 0")
    # The way to bring one's own document stays beside it.
    * waitFor('[data-e2e=docs-empty-import]')

    * click('[data-e2e=sample-open]')
    * waitForUrl('/analyses/')
    * waitFor('[data-e2e=parse-tab]')
    # Nothing was converted: the analysis is complete, and editable at once.
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor('[data-e2e=analysis-view-page][aria-pressed=true]')
    * waitFor('[data-e2e=analysis-editor-page]')
    * waitFor('[data-e2e^=analysis-editor-station-]')

    # One document, marked as the sample, with one completed analysis.
    Given path '/api/documents'
    When method GET
    Then status 200
    And match response == '#[1]'
    And match response[0].isSample == true
    * def docId = response[0].id
    Given path '/api/analyses/summaries'
    And param documentId = docId
    When method GET
    Then status 200
    And match response == '#[1]'
    And match response[0].status == 'COMPLETED'

    # Back in the library: a row with the chip, and no card.
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=docs-table]')
    * waitFor("[data-doc-id='" + docId + "'] [data-e2e=doc-sample-chip]")
    * match karate.sizeOf(locateAll('[data-e2e=doc-sample-chip]')) == 1
    * match karate.sizeOf(locateAll('[data-e2e=sample-card]')) == 0

  Scenario: Opening the app lands on the library, which offers the sample
    * driver uiBaseUrl
    * waitForUrl('/docs')
    * waitFor('[data-e2e=sample-card]')
    * click('[data-e2e=sample-open]')
    * waitForUrl('/analyses/')
    * waitFor('[data-e2e=parse-tab]')

  Scenario: A library that holds a document does not offer the sample
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=docs-table]')
    * waitFor("[data-doc-id='" + upload.docId + "']")
    * match karate.sizeOf(locateAll('[data-e2e=sample-card]')) == 0
    * match karate.sizeOf(locateAll('[data-e2e=doc-sample-chip]')) == 0

  Scenario: Deleting the sample empties the library, which offers it again
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def docId = response.documentId

    * driver uiBaseUrl + '/docs'
    * waitFor("[data-doc-id='" + docId + "'] [data-e2e=doc-sample-chip]")

    Given path '/api/documents', docId
    When method DELETE
    Then status 204

    * refresh()
    * waitFor('[data-e2e=docs-empty]')
    * waitFor('[data-e2e=sample-card]')

  Scenario: Waving the sample away is remembered by the browser
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=sample-card]')
    * click('[data-e2e=sample-dismiss]')
    * waitUntil("!document.querySelector('[data-e2e=sample-card]')")
    # The empty library still says how to bring a document.
    * waitFor('[data-e2e=docs-empty-import]')

    * refresh()
    * waitFor('[data-e2e=docs-empty]')
    * waitFor('[data-e2e=docs-empty-import]')
    * match karate.sizeOf(locateAll('[data-e2e=sample-card]')) == 0
    # Nothing was created by looking.
    Given path '/api/documents'
    When method GET
    Then status 200
    And match response == '#[0]'

  @env=sample-off
  Scenario: Switched off, the empty library offers no sample
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=docs-empty]')
    * waitFor('[data-e2e=docs-empty-import]')
    * match karate.sizeOf(locateAll('[data-e2e=sample-card]')) == 0

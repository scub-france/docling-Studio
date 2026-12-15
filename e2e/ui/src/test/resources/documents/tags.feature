@ui @regression
Feature: UI - Docs library: tag several documents at once (#485)

  # Select documents in /docs: the bulk bar (docs-bulk-bar) offers a tag
  # button (docs-tag-btn) that opens a popover (tag-popover). Typing in its
  # field (tag-popover-input) filters the tags (tag-popover-option, with
  # data-tag) and offers the text as a new tag; Enter takes the first option.
  # A tag the selection carries can be taken off (tag-popover-remove, with
  # data-tag). Each row shows its tags as chips (doc-tag-chip, with data-tag),
  # and the search field (docs-search) finds documents by tag as by name.
  # Tags are shared by the whole library: the scenario uses a name of its own.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    * def suffix = java.util.UUID.randomUUID().toString().substring(0, 8)
    * def tag = 'Lot ' + suffix
    * def rowOf = function(docId){ return "[data-e2e=doc-row][data-doc-id='" + docId + "']" }
    * def chipOf = function(docId){ return rowOf(docId) + " [data-e2e=doc-tag-chip][data-tag='" + tag + "']" }
    * def small = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def medium = call read('classpath:common/helpers/upload.feature') { file: 'medium.pdf' }
    * def other = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * configure afterScenario =
      """
      function(){
        karate.call('classpath:common/helpers/cleanup.feature', { docId: small.docId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: medium.docId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: other.docId });
      }
      """

  Scenario: Tag two documents from the bulk bar, see the chips, find them by the tag, take it off
    # The selection and the tagging are the UI actions under test.
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=docs-table]')
    * click(rowOf(small.docId) + ' [data-e2e=doc-select]')
    * click(rowOf(medium.docId) + ' [data-e2e=doc-select]')
    * waitFor('[data-e2e=docs-bulk-bar]')
    * click('[data-e2e=docs-tag-btn]')
    * waitFor('[data-e2e=tag-popover-input]')
    * input('[data-e2e=tag-popover-input]', tag)
    # The text typed is offered as a new tag; Enter takes it.
    * waitFor("[data-e2e=tag-popover-option][data-tag='" + tag + "']")
    * input('[data-e2e=tag-popover-input]', Key.ENTER)

    # The popover closes and both rows carry the chip; the third does not.
    * waitFor(chipOf(small.docId))
    * waitFor(chipOf(medium.docId))
    * waitUntil("!document.querySelector('[data-e2e=tag-popover]')")
    * match karate.sizeOf(locateAll(chipOf(other.docId))) == 0
    # The selection is kept: the bar is still there.
    * waitFor('[data-e2e=docs-bulk-bar]')

    # The server holds it: one tag, on two documents.
    Given path '/api/tags'
    When method GET
    Then status 200
    * def mine = karate.filter(response, function(t){ return t.label == tag })
    And match mine == [{ key: '#string', label: '#(tag)', count: 2 }]

    # The search field finds the two documents by their tag, in any case.
    * click('[data-e2e=docs-clear-selection]')
    * input('[data-e2e=docs-search]', tag.toUpperCase())
    * waitUntil("document.querySelectorAll('[data-e2e=doc-row]').length == 2")
    * waitFor(rowOf(small.docId))
    * waitFor(rowOf(medium.docId))
    * match karate.sizeOf(locateAll(rowOf(other.docId))) == 0

    # Take the tag off one of them: its chip goes, the other keeps its own.
    * click(rowOf(small.docId) + ' [data-e2e=doc-select]')
    * waitFor('[data-e2e=docs-bulk-bar]')
    * click('[data-e2e=docs-tag-btn]')
    * waitFor("[data-e2e=tag-popover-remove][data-tag='" + tag + "']")
    * click("[data-e2e=tag-popover-remove][data-tag='" + tag + "']")
    * waitUntil("!document.querySelector(\"" + chipOf(small.docId) + "\")")
    * waitFor(chipOf(medium.docId))

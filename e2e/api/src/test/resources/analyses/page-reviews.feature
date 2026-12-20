@regression
Feature: Verified pages — mark each page of an analysis as checked (#459)

  # A page is marked verified with PUT and unmarked with DELETE; every answer
  # is the whole state of the analysis. A saved edit that changes a verified
  # page turns it to "modified since" until it is verified again, or until
  # the edit is reverted. Uses editor-text.pdf (two pages, its paragraphs
  # named "Editor alpha ..." on page 1 and "Editor beta ..." on page 2).

  Background:
    * url baseUrl
    * def stateSchema = read('classpath:common/data/schemas/page-reviews.json')
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    * def analysisId = analysis.jobId
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/cleanup.feature', { docId: docId }) }
    # The id of the first editable text element on a page, from the editor model.
    * def firstEditableOn =
      """
      function(model, page) {
        var found = model.elements.filter(function(e) {
          return e.editable && e.type == 'text' && e.provenance.length && e.provenance[0].page == page;
        });
        return found[0];
      }
      """
    # The verified pages as { pageNumber: modifiedSince }.
    * def marks = function(state){ var out = {}; state.pages.forEach(function(p){ out[p.pageNumber] = p.modifiedSince }); return out }

  Scenario: Nothing is verified at first
    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match response == stateSchema
    And match response == { analysisId: '#(analysisId)', pageCount: 2, verifiedCount: 0, pages: [] }

  Scenario: Verify a page, find it again, then take the mark off
    Given path '/api/analyses', analysisId, 'page-reviews', 2
    When method PUT
    Then status 200
    And match response == stateSchema
    And match response.verifiedCount == 1
    And match response.pages == [{ pageNumber: 2, verifiedAt: '#string', modifiedSince: false, verifiedByUserId: '#null', verifiedByName: '#null' }]
    * def marked = response

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match response == marked

    # Listings count it without loading the result.
    Given path '/api/analyses/summaries'
    And param documentId = docId
    When method GET
    Then status 200
    And match response[0].verifiedPageCount == 1

    Given path '/api/analyses', analysisId, 'page-reviews', 2
    When method DELETE
    Then status 200
    And match response.verifiedCount == 0
    And match response.pages == []

    # Taking off a mark that is not there answers the same.
    Given path '/api/analyses', analysisId, 'page-reviews', 2
    When method DELETE
    Then status 200
    And match response.pages == []

    Given path '/api/analyses/summaries'
    And param documentId = docId
    When method GET
    Then status 200
    And match response[0].verifiedPageCount == 0

  Scenario: A saved edit turns the verified page it touches to modified since
    Given path '/api/analyses', analysisId, 'page-reviews', 1
    When method PUT
    Then status 200
    Given path '/api/analyses', analysisId, 'page-reviews', 2
    When method PUT
    Then status 200
    And match response.verifiedCount == 2

    Given path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysisId
    When method GET
    Then status 200
    * def target = firstEditableOn(response.model, 1)
    * match target == '#object'

    # A preview saves nothing: both pages stay verified.
    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And param analysisId = analysisId
    And request { commands: [{ type: 'replaceText', elementId: '#(target.id)', text: 'Checked and corrected.' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200
    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match response.verifiedCount == 2

    Given path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysisId
    And request { commands: [{ type: 'replaceText', elementId: '#(target.id)', text: 'Checked and corrected.' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match marks(response) == { '1': true, '2': false }
    And match response.verifiedCount == 1

    Given path '/api/analyses/summaries'
    And param documentId = docId
    When method GET
    Then status 200
    And match response[0].verifiedPageCount == 1

    # Verifying again accepts the page as edited.
    Given path '/api/analyses', analysisId, 'page-reviews', 1
    When method PUT
    Then status 200
    And match marks(response) == { '1': false, '2': false }
    And match response.verifiedCount == 2

  Scenario: Reverting the edit in the history gives the verified mark back
    Given path '/api/analyses', analysisId, 'page-reviews', 1
    When method PUT
    Then status 200

    Given path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysisId
    When method GET
    Then status 200
    * def target = firstEditableOn(response.model, 1)

    Given path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysisId
    And request { commands: [{ type: 'replaceText', elementId: '#(target.id)', text: 'A mistake.' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match marks(response) == { '1': true }

    Given path '/api/documents', docId, 'analysis-edits', 'history', 1
    And param analysisId = analysisId
    And request { active: false, expectedAppliedThroughSequence: 1 }
    When method PATCH
    Then status 200

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match marks(response) == { '1': false }
    And match response.verifiedCount == 1

  Scenario: Deleting an element changes its page, not the others
    Given path '/api/analyses', analysisId, 'page-reviews', 1
    When method PUT
    Then status 200
    Given path '/api/analyses', analysisId, 'page-reviews', 2
    When method PUT
    Then status 200

    Given path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysisId
    When method GET
    Then status 200
    * def target = firstEditableOn(response.model, 1)

    Given path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysisId
    And request { commands: [{ type: 'deleteElement', elementId: '#(target.id)' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match marks(response) == { '1': true, '2': false }

  Scenario Outline: What does not exist is refused: <method> page <page>
    Given path '/api/analyses', analysisId, 'page-reviews', '<page>'
    When method <method>
    Then status <status>

    Examples:
      | method | page  | status |
      | PUT    | 3     | 404    |
      | DELETE | 3     | 404    |
      | PUT    | 0     | 422    |
      | PUT    | -1    | 422    |
      | PUT    | first | 422    |

  Scenario: An unknown analysis is not found
    Given path '/api/analyses', 'no-such-analysis', 'page-reviews'
    When method GET
    Then status 404
    Given path '/api/analyses', 'no-such-analysis', 'page-reviews', 1
    When method PUT
    Then status 404

  Scenario: The marks belong to one analysis, and go with it
    Given path '/api/analyses', analysisId, 'page-reviews', 1
    When method PUT
    Then status 200

    # A second analysis of the same document starts with nothing verified.
    * def second = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match second.response.status == 'COMPLETED'
    Given path '/api/analyses', second.jobId, 'page-reviews'
    When method GET
    Then status 200
    And match response.pages == []

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match marks(response) == { '1': false }

    Given path '/api/analyses', analysisId
    When method DELETE
    Then status 204
    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 404

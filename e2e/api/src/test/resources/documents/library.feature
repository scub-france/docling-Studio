@regression
Feature: Library — the analyses of each document, and the current one (#460)

  # GET /api/documents/analysis-overview sums up, for each listed document:
  # its current analysis (the one it opens on), how many analyses it has, the
  # most recent one whatever its status, and its verified pages. It carries
  # no analysis content. PUT /api/documents/{id}/current-analysis makes a
  # completed analysis of the document its current one.

  Background:
    * url baseUrl
    * def entryOf = function(list, docId){ return list.filter(function(e){ return e.documentId == docId })[0] }
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def docId = upload.docId
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/cleanup.feature', { docId: docId }) }

  Scenario: A document never analysed has no current analysis
    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    * def entry = entryOf(response, docId)
    And match entry == { documentId: '#(docId)', currentAnalysisId: '#null', analysisCount: 0, latestAnalysis: '#null', verifiedPageCount: 0 }

  Scenario: The overview is not taken for a document, and a document is not taken for it
    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    And match response == '#array'

    Given path '/api/documents', docId
    When method GET
    Then status 200
    And match response.id == docId

  Scenario: A completed analysis becomes the current one, and the overview carries no content
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    * def entry = entryOf(response, docId)
    And match entry.currentAnalysisId == analysis.jobId
    And match entry.analysisCount == 1
    And match entry.latestAnalysis.id == analysis.jobId
    And match entry.latestAnalysis.status == 'COMPLETED'
    And match entry.latestAnalysis.documentFilename == 'small.pdf'
    And match entry.latestAnalysis contains { contentMarkdown: '#notpresent', pagesJson: '#notpresent', contentHtml: '#notpresent' }
    And match entry.verifiedPageCount == 0

    # A verified page of the current analysis is counted.
    Given path '/api/analyses', analysis.jobId, 'page-reviews', 1
    When method PUT
    Then status 200
    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    And match entryOf(response, docId).verifiedPageCount == 1

  Scenario: The newest analysis is current by default; an older one can take its place
    * def first = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * def second = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match second.response.status == 'COMPLETED'
    Given path '/api/analyses', first.jobId, 'page-reviews', 1
    When method PUT
    Then status 200

    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    * def entry = entryOf(response, docId)
    And match entry.analysisCount == 2
    And match entry.currentAnalysisId == second.jobId
    And match entry.latestAnalysis.id == second.jobId
    # The verified page belongs to the first analysis, which is not the current one.
    And match entry.verifiedPageCount == 0

    Given path '/api/documents', docId, 'current-analysis'
    And request { analysisId: '#(first.jobId)' }
    When method PUT
    Then status 200
    And match response == { documentId: '#(docId)', currentAnalysisId: '#(first.jobId)' }

    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    * def entry = entryOf(response, docId)
    And match entry.currentAnalysisId == first.jobId
    # The latest run is still the latest; the verified page now counts.
    And match entry.latestAnalysis.id == second.jobId
    And match entry.verifiedPageCount == 1

    # Every document feature follows: the document, its exports, its editor.
    Given path '/api/documents', docId
    When method GET
    Then status 200
    And match response.currentAnalysisId == first.jobId

    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    * def anyId = response.model.elements[0].id
    And match anyId contains first.jobId

  Scenario: Deleting the current analysis hands the place to the one that remains
    * def first = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * def second = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }

    Given path '/api/analyses', second.jobId
    When method DELETE
    Then status 204

    Given path '/api/documents/analysis-overview'
    When method GET
    Then status 200
    * def entry = entryOf(response, docId)
    And match entry.analysisCount == 1
    And match entry.currentAnalysisId == first.jobId
    And match entry.latestAnalysis.id == first.jobId

  Scenario Outline: What cannot be made current is refused: <case>
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * def other = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def otherAnalysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(other.docId)' }
    * def targets = { foreign: '#(otherAnalysis.jobId)', unknown: 'no-such-analysis', blank: '' }
    * def documents = { mine: '#(docId)', unknown: 'no-such-document' }

    Given path '/api/documents', documents['<document>'], 'current-analysis'
    And request { analysisId: '#(targets["<analysis>"])' }
    When method PUT
    Then status <status>

    # Nothing moved.
    Given path '/api/documents', docId
    When method GET
    Then status 200
    And match response.currentAnalysisId == analysis.jobId
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(other.docId)' }

    Examples:
      | case                            | document | analysis | status |
      | an analysis of another document | mine     | foreign  | 404    |
      | an analysis that does not exist | mine     | unknown  | 404    |
      | a document that does not exist  | unknown  | foreign  | 404    |
      | no analysis named               | mine     | blank    | 422    |

@regression
Feature: Sample document — a ready-made analysis to open (#458)

  # The sample is shipped with the application: a PDF and the Docling
  # document of its analysis. Opening it creates both without converting
  # anything, and only once.

  Background:
    * url baseUrl
    * def sampleSchema = read('classpath:common/data/schemas/sample-document.json')
    * call read('classpath:common/helpers/drop-sample.feature')
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/drop-sample.feature') }

  Scenario: Health says the sample is offered
    Given path '/api/health'
    When method GET
    Then status 200
    And match response.sampleDocumentEnabled == true

  Scenario: The sample is described before it is opened
    Given path '/api/sample-document'
    When method GET
    Then status 200
    And match response == sampleSchema
    And match response.filename == '#regex .+\\.pdf'
    And match response.pageCount == '#? _ > 0'
    And match response.documentId == '#null'

  Scenario: The thumbnail is a cacheable WebP image
    Given path '/api/sample-document/thumbnail'
    When method GET
    Then status 200
    And match header Content-Type == 'image/webp'
    And match header Cache-Control contains 'max-age'
    And assert responseBytes.length > 1000

  Scenario: Opening creates the document and a completed analysis at once
    Given path '/api/sample-document'
    When method GET
    Then status 200
    * def sample = response

    Given path '/api/sample-document'
    When method POST
    Then status 201
    And match response == { documentId: '#string', analysisId: '#string' }
    * def docId = response.documentId
    * def analysisId = response.analysisId

    # No polling: nothing was converted, the analysis is complete on arrival.
    Given path '/api/analyses', analysisId
    When method GET
    Then status 200
    And match response.status == 'COMPLETED'
    And match response.documentId == docId
    And match response.documentFilename == sample.filename
    And match response.hasDocumentJson == true
    And match response.contentMarkdown == '#? _.length > 1000'
    * def pages = karate.fromString(response.pagesJson)
    And assert pages.length == sample.pageCount

    # The document is marked as the sample and reads that analysis by default.
    Given path '/api/documents', docId
    When method GET
    Then status 200
    And match response.isSample == true
    And match response.filename == sample.filename
    And match response.pageCount == sample.pageCount
    And match response.currentAnalysisId == analysisId
    And match response.lifecycleState == 'Parsed'

    Given path '/api/sample-document'
    When method GET
    Then status 200
    And match response.documentId == docId

  Scenario: Opening twice gives the same document and analysis
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def first = response

    Given path '/api/sample-document'
    When method POST
    Then status 200
    And match response == first

    Given path '/api/documents'
    When method GET
    Then status 200
    * def samples = karate.filter(response, function(d){ return d.isSample })
    And match samples == '#[1]'
    And match samples[0].id == first.documentId

    Given path '/api/analyses/summaries'
    And param documentId = first.documentId
    When method GET
    Then status 200
    And match response == '#[1]'

  Scenario: The sample is a document like any other — preview, export, editor
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def docId = response.documentId

    Given path '/api/documents', docId, 'preview'
    And param page = 1
    And param dpi = 72
    When method GET
    Then status 200

    Given path '/api/documents', docId, 'export'
    And param format = 'md'
    When method GET
    Then status 200
    And match response contains 'Leech'

    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    And match response.appliedThroughSequence == 0
    * def tables = karate.filter(response.model.elements, function(e){ return e.type == 'table' })
    * def editable = karate.filter(response.model.elements, function(e){ return e.editable })
    And assert tables.length > 0
    And assert editable.length > 0

  Scenario: A deleted sample can be opened again
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def first = response

    Given path '/api/documents', first.documentId
    When method DELETE
    Then status 204

    Given path '/api/sample-document'
    When method GET
    Then status 200
    And match response.documentId == '#null'

    Given path '/api/sample-document'
    When method POST
    Then status 201
    And match response.documentId != first.documentId

  Scenario: A sample that lost its analysis gets one back, without a second document
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def first = response

    Given path '/api/analyses', first.analysisId
    When method DELETE
    Then assert responseStatus == 204 || responseStatus == 200

    Given path '/api/sample-document'
    When method POST
    Then status 200
    And match response.documentId == first.documentId
    And match response.analysisId != first.analysisId

    Given path '/api/analyses', response.analysisId
    When method GET
    Then status 200
    And match response.status == 'COMPLETED'

  Scenario: An uploaded document is not the sample
    Given path '/api/documents/upload'
    And multipart file file = { read: 'classpath:common/data/generated/small.pdf', filename: 'small.pdf', contentType: 'application/pdf' }
    When method POST
    Then status 200
    And match response.isSample == false
    * def docId = response.id

    Given path '/api/sample-document'
    When method GET
    Then status 200
    And match response.documentId == '#null'

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

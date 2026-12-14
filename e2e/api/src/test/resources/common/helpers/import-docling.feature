@ignore
Feature: Helper — Upload a file and import a Docling document as its analysis

  # Callable feature: the document is then analysed, with the structure of
  # the fixture (common/data/fixtures/).
  # Usage: * def manual = call read('classpath:common/helpers/import-docling.feature') { file: 'medium.pdf', fixture: 'manual.docling.json' }
  # Returns: { docId, analysisId }

  Scenario:
    * def uploaded = call read('classpath:common/helpers/upload.feature') { file: '#(file)' }
    * def docId = uploaded.docId
    * def document = read('classpath:common/data/fixtures/' + fixture)
    Given url baseUrl
    And path '/api/analyses/import'
    And request { documentId: '#(docId)', document: '#(document)' }
    When method POST
    Then status 200
    * def analysisId = response.id

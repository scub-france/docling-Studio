@ignore
Feature: Helper — Read the editor model of a document's current analysis

  # Callable feature: returns { response } with the saved editor model.
  # Usage: * def editor = call read('classpath:common/helpers/editor-model.feature') { docId: '#(docId)' }

  Scenario:
    Given url baseUrl
    And path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200

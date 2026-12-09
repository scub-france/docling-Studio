@ignore
Feature: Helper — Remove the sample document when it has been opened

  # Callable feature: the sample is one of a kind, so a scenario that opens it
  # starts and ends by removing it.
  # Usage: * call read('classpath:common/helpers/drop-sample.feature')

  Scenario:
    Given url baseUrl
    And path '/api/sample-document'
    When method GET
    Then status 200
    * def sampleId = response.documentId
    * if (sampleId) karate.call('classpath:common/helpers/cleanup.feature', { docId: sampleId })

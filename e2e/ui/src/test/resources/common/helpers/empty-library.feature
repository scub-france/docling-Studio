@ignore
Feature: Helper — Delete every document

  # Callable feature: leaves the library empty, which is when the sample
  # document is offered. Features run one after the other and each one makes
  # its own documents, so nothing another scenario needs is lost.
  # Usage: * call read('classpath:common/helpers/empty-library.feature')

  Scenario:
    Given url baseUrl
    And path '/api/documents'
    When method GET
    Then status 200
    * def drop = function(doc){ karate.call('classpath:common/helpers/cleanup.feature', { docId: doc.id }) }
    * karate.forEach(response, drop)

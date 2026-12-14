@regression
Feature: Sample document switched off (#458)

  # Runs only against a backend started with SAMPLE_DOCUMENT_ENABLED=false:
  #   mvn test -f e2e/api/pom.xml -Dkarate.env=sample-off -DbaseUrl=...

  Background:
    * url baseUrl

  @env=sample-off
  Scenario: Health says the sample is not offered
    Given path '/api/health'
    When method GET
    Then status 200
    And match response.sampleDocumentEnabled == false

  @env=sample-off
  Scenario Outline: The sample has no route: <method> <path>
    Given path '<path>'
    When method <method>
    Then status 404
    And match response.detail == 'Sample document is disabled'

    Examples:
      | method | path                           |
      | GET    | /api/sample-document           |
      | GET    | /api/sample-document/thumbnail |
      | POST   | /api/sample-document           |

  @env=sample-off
  Scenario: Documents still upload and list without it
    Given path '/api/documents/upload'
    And multipart file file = { read: 'classpath:common/data/generated/small.pdf', filename: 'small.pdf', contentType: 'application/pdf' }
    When method POST
    Then status 200
    And match response.isSample == false
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(response.id)' }

@ignore
Feature: Helper — Re-check the citations of a chat turn

  # Callable feature: asks the server to look for the passage of each
  # citation of a finished turn again, in its document as it is now.
  # Usage: * def rechecked = call read('classpath:common/helpers/chat-recheck.feature') { turnId: '#(turnId)' }
  # Returns: { response: { citations: [{ n, anchorState, certainty }], summary } }

  Scenario:
    Given url baseUrl
    And path '/api/chat/turns', turnId, 'recheck'
    And request ''
    When method POST
    Then status 200
    And match response == { citations: '#[]', summary: '##object' }

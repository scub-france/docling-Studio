@ignore
Feature: Helper — Open a chat conversation over a perimeter

  # Callable feature: returns { conversationId, response }
  # Usage: * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(docId)' } }

  Scenario:
    Given url baseUrl
    And path '/api/chat/conversations'
    And request { perimeter: '#(perimeter)' }
    When method POST
    Then status 201
    * def conversationId = response.id

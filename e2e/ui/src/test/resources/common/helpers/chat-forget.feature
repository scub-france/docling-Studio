@ignore
Feature: Helper — Delete a chat conversation and its turns

  # Callable feature: cleans up test data
  # Usage: * call read('classpath:common/helpers/chat-forget.feature') { conversationId: '#(conversationId)' }

  Scenario:
    Given url baseUrl
    And path '/api/chat/conversations', conversationId
    When method DELETE
    # Accept both 204 (deleted) and 404 (already gone)
    Then assert responseStatus == 204 || responseStatus == 404

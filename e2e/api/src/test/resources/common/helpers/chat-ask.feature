@ignore
Feature: Helper — Ask a question of a chat conversation

  # Callable feature: posts the question as the turn `turnId` and returns at
  # once; the turn runs on the server. Read its events with chat-events.feature.
  # Usage: * def asked = call read('classpath:common/helpers/chat-ask.feature') { conversationId: '#(conversationId)', turnId: '#(turnId)', question: 'How often?' }
  # Returns: { response: { turn } }

  Scenario:
    Given url baseUrl
    And path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(turnId)', question: '#(question)' }
    When method POST
    Then status 201

@ignore
Feature: Helper — Read a chat conversation with its turns

  # Callable feature: returns { response }, the conversation as
  # GET /api/chat/conversations/{id} gives it: its turns oldest first, each
  # citation with where it stands against its document now (anchorState).
  # Usage: * def read = call read('classpath:common/helpers/chat-read.feature') { conversationId: '#(conversationId)' }

  Scenario:
    Given url baseUrl
    And path '/api/chat/conversations', conversationId
    When method GET
    Then status 200

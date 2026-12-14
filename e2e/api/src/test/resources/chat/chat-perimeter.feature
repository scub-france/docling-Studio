@regression
Feature: Chat — a question asked over the library or a tag keeps a few documents (#488)

  # A conversation is asked over the whole library, the documents carrying
  # one tag, or one document. Over the first two, the card of every readable
  # document is scored for the question and a few are kept and read; the
  # others are set aside. `documents.selected` tells both: `ranked` cards
  # were scored, `notShown` documents of the perimeter are not listed.
  # GET /api/chat/perimeters?q= is the menu a perimeter is chosen from: the
  # library, the tags whose label holds `q` and the readable documents whose
  # title or file name holds it, 8 of each at most.
  #
  # Three documents, imported as Docling documents (common/data/fixtures/):
  # the manual, a warranty and a contract. Only the warranty speaks of frost.
  # The library is shared with the other features: what is asserted of it is
  # what holds whatever else it contains, and the tag is one of this run.
  #
  # Every scenario needs a backend started with CHAT_MODE=visible and
  # ASK_RANKER=lexical: run with -Dkarate.env=chat.

  Background:
    * url baseUrl
    * def manual = call read('classpath:common/helpers/import-docling.feature') { file: 'medium.pdf', fixture: 'manual.docling.json' }
    * def warranty = call read('classpath:common/helpers/import-docling.feature') { file: 'small.pdf', fixture: 'warranty.docling.json' }
    * def contract = call read('classpath:common/helpers/import-docling.feature') { file: 'small.pdf', fixture: 'contract.docling.json' }
    * def manualId = manual.docId
    * def warrantyId = warranty.docId
    * def contractId = contract.docId
    * def suffix = java.util.UUID.randomUUID().toString().substring(0, 8)
    * def label = 'Contrats ' + suffix
    * def key = 'contrats ' + suffix
    * def inTag = { kind: 'tag', tag: '#(key)' }
    * def question = 'Is frost damage excluded?'
    * def newId = function(){ return java.util.UUID.randomUUID().toString() }
    * def follow = function(turnId){ return karate.call('classpath:common/helpers/chat-events.feature', { turnId: turnId, after: 0 }) }
    * def of = function(stream, name){ return karate.map(karate.filter(stream.events, function(e){ return e.event == name }), function(e){ return e.data }) }
    * def about = function(list, docId){ return karate.filter(list, function(d){ return d.documentId == docId }) }
    * configure afterScenario =
      """
      function(){
        var conversationId = karate.get('conversationId', null);
        if (conversationId) karate.call('classpath:common/helpers/chat-forget.feature', { conversationId: conversationId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: manualId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: warrantyId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: contractId });
      }
      """

  # ------------------------------------------------------------------ the menu

  @env=chat
  Scenario: The menu offers the library, the matching tags with their counts and the matching documents
    Given path '/api/documents/tags'
    And request { documentIds: ['#(manualId)', '#(contractId)'], tag: '#(label)' }
    When method POST
    Then status 204

    # Typing the tag: it is offered with the documents it holds that can be read.
    Given path '/api/chat/perimeters'
    And param q = suffix
    When method GET
    Then status 200
    And match response == { library: { size: '#number', preparing: '#number' }, tags: '#[1]', documents: '#[]' }
    And match response.tags[0] == { key: '#(key)', label: '#(label)', size: 2 }
    And assert response.library.size >= 3

    # Typing a title, whatever its case: the document is offered by its card.
    Given path '/api/chat/perimeters'
    And param q = 'WARRANTY terms'
    When method GET
    Then status 200
    And assert response.documents.length <= 8
    And match about(response.documents, warrantyId) == [{ documentId: '#(warrantyId)', title: 'Warranty terms 2024', filename: 'small.pdf', pageCount: '##number' }]
    And match about(response.documents, manualId) == []

    # Typing nothing a tag or a document is called: the library alone.
    Given path '/api/chat/perimeters'
    And param q = 'zz-' + suffix
    When method GET
    Then status 200
    And match response.tags == []
    And match response.documents == []
    And assert response.library.size >= 3

    Given path '/api/chat/perimeters'
    And param q = 'x'.repeat(121)
    When method GET
    Then status 422

  # --------------------------------------------------- the library, then a tag

  @env=chat
  Scenario: The document that answers is kept over the library, and not over a tag that leaves it out
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'library' } }
    * def conversationId = opened.conversationId
    * def first = newId()

    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(first)', question: '#(question)' }
    When method POST
    Then status 201
    And match response.turn.perimeter contains { kind: 'library', label: '' }
    And assert response.turn.perimeter.size >= 3

    * def stream = follow(first)
    * match stream.names[1] == 'documents.selected'
    * def selected = of(stream, 'documents.selected')[0]
    * match selected contains { confidence: '#regex ok|low', ranked: '#number', notShown: '#number', skipped: '#[]' }
    * assert selected.documents.length <= 8
    * assert selected.ranked >= 3
    # Kept by the ranking, named by its card, and labelled for the conversation.
    * def kept = about(selected.documents, warrantyId)
    * match kept == '#[1]'
    * match kept[0] contains { kept: true, reason: 'ranked', analysisId: '#(warranty.analysisId)', title: 'Warranty terms 2024', filename: 'small.pdf', sectionCount: 2 }
    * match kept[0].label == '#regex D[0-9]+'
    # The kept ones come first; one set aside has no reason to be read.
    * def aside = karate.filter(selected.documents, function(d){ return !d.kept })
    * match each aside contains { reason: '#null' }
    * def reads = of(stream, 'section.read')
    * match about(reads, warrantyId) == '#[_ > 0]'
    * match about(reads, warrantyId)[0] contains { title: 'Exclusions', label: '#(kept[0].label)' }

    # The same conversation, now over a tag the warranty does not carry.
    Given path '/api/documents/tags'
    And request { documentIds: ['#(manualId)', '#(contractId)'], tag: '#(label)' }
    When method POST
    Then status 204
    Given path '/api/chat/conversations', conversationId
    And request { perimeter: '#(inTag)' }
    When method PATCH
    Then status 200
    And match response.perimeterLabel == label

    * def second = newId()
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(second)', question: '#(question)' }
    When method POST
    Then status 201
    And match response.turn.perimeter == { kind: 'tag', label: '#(label)', size: 2, preparing: 0 }

    * def stream = follow(second)
    * def selected = of(stream, 'documents.selected')[0]
    * match selected contains { ranked: 2, notShown: 0 }
    * match selected.documents == '#[2]'
    # Read the turn before, but no longer in the perimeter: not kept.
    * match about(selected.documents, warrantyId) == []
    * match about(of(stream, 'section.read'), warrantyId) == []
    * match each selected.documents contains { kept: true, reason: 'ranked' }

    # What each turn was asked over stays with it.
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[0].perimeter.kind == 'library'
    And match response.turns[1].perimeter == { kind: 'tag', label: '#(label)', size: 2, preparing: 0 }

  # -------------------------------------------------------- a tag that is gone

  @env=chat
  Scenario: A tag that lost its last document refuses the next question, and earlier turns keep its label
    Given path '/api/documents/tags'
    And request { documentIds: ['#(warrantyId)'], tag: '#(label)' }
    When method POST
    Then status 204
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inTag)' }
    * def conversationId = opened.conversationId
    * def first = newId()
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(first)', question: '#(question)' }
    When method POST
    Then status 201
    * def stream = follow(first)
    * match stream.names[stream.names.length - 1] == 'turn.completed'

    Given path '/api/documents/tags/remove'
    And request { documentIds: ['#(warrantyId)'], tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(newId())', question: '#(question)' }
    When method POST
    Then status 409
    And match response == { detail: '#string', code: 'perimeter_empty', reason: 'tag_gone' }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.perimeterLabel == ''
    And match response.turns == '#[1]'
    And match response.turns[0].perimeter == { kind: 'tag', label: '#(label)', size: 1, preparing: 0 }

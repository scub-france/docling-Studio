@regression
Feature: Chat — conversations, turns that run on the server, a stream that can be taken up again (#487)

  # A conversation is asked over a perimeter: here, one document.
  # POST /api/chat/conversations/{id}/turns accepts a question as a turn whose
  # id the client makes, stores it and returns at once: 201, or 200 when that
  # id was already asked. The turn then runs on the server whoever listens.
  # GET /api/chat/turns/{turnId}/events streams its events as server-sent
  # events, each with its number (`id:`), from the start or from a number on
  # (`after`); the stream closes after the last event of the turn.
  # GET /api/chat/conversations/{id} returns the turn those events built.
  # Without a model a turn stops at the sections read: level "find". With one
  # it answers: chat-answer.feature.
  #
  # The document is the small manual imported as a Docling document
  # (common/data/fixtures/manual.docling.json): a title, a preamble and four
  # sections, Installation, Maintenance (with a table), Warranty, Safety.
  #
  # Two backends, two sets of scenarios:
  # - @env=chat: a backend started with CHAT_MODE=visible and
  #   ASK_RANKER=lexical, and no model that answers. Run with
  #   -Dkarate.env=chat and -Dkarate.options naming this feature.
  # - @envnot=chat: the default of a backend, CHAT_MODE unset: Chat does not
  #   run, and every route says so. These run in the usual suite.

  Background:
    * url baseUrl
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'medium.pdf' }
    * def docId = upload.docId
    # Each scenario that opens a conversation names it `conversationId`.
    * configure afterScenario =
      """
      function(){
        var conversationId = karate.get('conversationId', null);
        if (conversationId) karate.call('classpath:common/helpers/chat-forget.feature', { conversationId: conversationId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: docId });
      }
      """
    * def manual = read('classpath:common/data/fixtures/manual.docling.json')
    Given path '/api/analyses/import'
    And request { documentId: '#(docId)', document: '#(manual)' }
    When method POST
    Then status 200
    * def analysisId = response.id
    * def newId = function(){ return java.util.UUID.randomUUID().toString() }
    * def question = 'How often should the water filter be replaced?'
    * def inDocument = { kind: 'document', documentId: '#(docId)' }
    * def follow = function(turnId, after){ return karate.call('classpath:common/helpers/chat-events.feature', { turnId: turnId, after: after }) }
    * def of = function(stream, name){ return karate.map(karate.filter(stream.events, function(e){ return e.event == name }), function(e){ return e.data }) }

  # ------------------------------------------------------------- where it runs

  Scenario: Health says how far Chat goes and whether it shows
    Given path '/api/health'
    When method GET
    Then status 200
    And match response.chatLevel == '#regex off|find|answer'
    And match response.chatMode == '#regex hidden|visible'

  @envnot=chat,chat-stub
  Scenario: Hidden, Chat does not run and every route says so
    Given path '/api/chat/conversations'
    And request { perimeter: { kind: 'library' } }
    When method POST
    Then status 503
    And match response == { detail: '#string', code: 'chat_off' }

    Given path '/api/chat/conversations'
    When method GET
    Then status 503
    And match response.code == 'chat_off'

    Given path '/api/chat/conversations', 'any'
    When method GET
    Then status 503
    And match response.code == 'chat_off'

    Given path '/api/chat/conversations', 'any', 'turns'
    And request { turnId: '#(newId())', question: 'Anything?' }
    When method POST
    Then status 503
    And match response.code == 'chat_off'

    Given path '/api/chat/turns', 'any', 'events'
    When method GET
    Then status 503
    And match response.code == 'chat_off'

    Given path '/api/chat/turns', 'any', 'cancel'
    And request ''
    When method POST
    Then status 503
    And match response.code == 'chat_off'

    Given path '/api/chat/turns', 'any', 'recheck'
    And request ''
    When method POST
    Then status 503
    And match response.code == 'chat_off'

  # ------------------------------------------------------------- conversations

  @env=chat
  Scenario: A conversation is opened, read, renamed, listed and deleted
    Given path '/api/chat/conversations'
    And request { perimeter: '#(inDocument)' }
    When method POST
    Then status 201
    And match response == { id: '#string', title: '', perimeter: { kind: 'document', tag: '#null', documentId: '#(docId)' }, perimeterLabel: 'medium.pdf', createdAt: '#string', updatedAt: '#string' }
    * def conversationId = response.id

    Given path '/api/chat/conversations', conversationId
    And request { title: '  Heat pump upkeep ' }
    When method PATCH
    Then status 200
    And match response contains { id: '#(conversationId)', title: 'Heat pump upkeep' }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response contains { id: '#(conversationId)', title: 'Heat pump upkeep', runningTurnId: '#null', turns: [] }

    Given path '/api/chat/conversations'
    When method GET
    Then status 200
    And match response == { items: '#[_ > 0]', nextBefore: '##string', nextBeforeId: '##string' }
    * def listed = karate.filter(response.items, function(c){ return c.id == conversationId })
    And match listed == '#[1]'
    And match listed[0] contains { title: 'Heat pump upkeep', turnCount: 0, runningTurnId: '#null' }

    Given path '/api/chat/conversations', conversationId
    And request { perimeter: { kind: 'library' } }
    When method PATCH
    Then status 200
    And match response.perimeter == { kind: 'library', tag: '#null', documentId: '#null' }
    And match response.perimeterLabel == ''

    Given path '/api/chat/conversations', conversationId
    When method DELETE
    Then status 204

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 404
    And match response == { detail: '#string', code: 'conversation_not_found' }

  # --------------------------------------------------------------------- turns

  @env=chat
  Scenario: A question becomes a turn that runs on the server, and its events tell it in order
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inDocument)' }
    * def conversationId = opened.conversationId
    * def turnId = newId()

    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(turnId)', question: '#(question)' }
    When method POST
    Then status 201
    And match response.turn contains { id: '#(turnId)', conversationId: '#(conversationId)', position: 1, level: 'find', question: '#(question)' }
    And match response.turn.status == '#regex running|completed'
    And match response.turn.lastEventId == '#number'
    And match response.turn.perimeter == { kind: 'document', label: 'medium.pdf', size: 1, preparing: 0 }

    # The stream closes after the last event: reading it to its end is waiting for the turn.
    * def stream = follow(turnId, 0)
    * def count = stream.events.length
    # Numbered 1, 2, 3… with no gap.
    * def numbered = function(first, last){ var out = []; for (var n = first; n <= last; n++) out.push(n); return out }
    * match stream.ids == numbered(1, count)
    * match stream.names[0] == 'turn.started'
    * match stream.names[1] == 'documents.selected'
    * match stream.names[2] == 'sections.ranked'
    * def tail = stream.names.slice(-2)
    * match tail == ['sources.summarised', 'turn.completed']
    * def middle = stream.names.slice(3, -2)
    * assert middle.length > 0
    * match each middle == 'section.read'

    * def started = of(stream, 'turn.started')[0]
    * match started == { protocol: 1, turnId: '#(turnId)', conversationId: '#(conversationId)', position: 1, question: '#(question)', level: 'find', perimeter: { kind: 'document', label: 'medium.pdf', size: 1, preparing: 0 }, modelId: '#null', remoteProvider: '#null', createdAt: '#string' }

    # One document in the perimeter: it is kept without being ranked.
    * def selected = of(stream, 'documents.selected')[0]
    * match selected == { confidence: 'ok', ranked: 0, notShown: 0, documents: '#[1]', skipped: [] }
    * match selected.documents[0] == { label: 'D1', documentId: '#(docId)', analysisId: '#(analysisId)', appliedSequence: 0, title: '#string', filename: 'medium.pdf', pageCount: '##number', sectionCount: '#number', rank: 1, score: 1.0, kept: true, reason: 'perimeter' }

    # Every section is ranked; the one that speaks of the filter comes first.
    * def ranked = of(stream, 'sections.ranked')[0]
    * match ranked contains { sectionCount: '#number', unreadableSections: 0 }
    * assert ranked.sectionCount >= 4
    * assert ranked.candidates.length <= 12
    * match each ranked.candidates == { label: 'D1', documentId: '#(docId)', ref: '#string', title: '#string', breadcrumb: '#string', position: '#number', pageStart: '#number', pageEnd: '#number', estTokens: '#number', rank: '#number', score: '#number', snippet: '#string' }
    * match ranked.candidates[0] contains { rank: 1, score: 1.0 }
    * match ranked.candidates[0].title contains 'Maintenance'
    * match ranked.candidates[0].snippet contains 'water filter'

    # The best sections are opened, in the order ranked.
    * def reads = of(stream, 'section.read')
    * match each reads == { order: '#number', round: 1, label: 'D1', documentId: '#(docId)', analysisId: '#(analysisId)', ref: '#string', title: '#string', position: '#number', pageStart: '#number', pageEnd: '#number', tokens: '#number', elementRefs: '#[_ > 0] #string' }
    * match karate.map(reads, function(r){ return r.order }) == numbered(1, reads.length)
    * match reads[0].ref == ranked.candidates[0].ref

    * def sources = of(stream, 'sources.summarised')[0]
    * match sources.totals == { sectionsRead: '#(reads.length)', sectionsTotal: '#(ranked.sectionCount)', tokensRead: '#number', tokensTotal: '#number', percent: '#number' }
    * match sources.byDocument == '#[1]'
    * match sources.byDocument[0] contains { label: 'D1', documentId: '#(docId)', analysisId: '#(analysisId)', sectionsRead: '#(reads.length)', unreadableSections: 0, cited: [] }
    # No model answered: every section read is one the turn does not cite.
    * match sources.byDocument[0].readUncited == karate.map(reads, function(r){ return r.ref })

    * def completed = of(stream, 'turn.completed')[0]
    * match completed == { found: true, answer: '#null', summary: { documentsRead: 1, sectionsRead: '#(reads.length)', sectionsTotal: '#(ranked.sectionCount)', citations: { total: 0, solid: 0, uncertain: 0 }, claims: { total: 0, unsourced: 0 }, droppedMarkers: 0 }, sent: { provider: '#null', sections: 0, documents: 0 }, durationsMs: { selection: '#number', ranking: '#number', reading: '#number', answering: 0, proving: 0, total: '#number' }, finishedAt: '#string' }

    # The conversation returns the turn those events built, and is named after its first question.
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response contains { title: '#(question)', runningTurnId: '#null' }
    And match response.turns == '#[1]'
    * def turn = response.turns[0]
    * match turn contains { id: '#(turnId)', status: 'completed', lastEventId: '#(count)', found: true, failure: '#null', finishedAt: '#(completed.finishedAt)', createdAt: '#(started.createdAt)' }
    * match turn.documents == selected.documents
    * match turn.candidates == ranked.candidates
    * match turn.reads == reads
    * match turn.sources == sources
    * match turn.summary == completed.summary
    * match turn contains { level: 'find', modelId: '#null', standalone: '#null', answer: '', citations: [], claims: [], relatesMethod: '#null', sent: '#(completed.sent)' }

  @env=chat
  Scenario: The same turn id posted twice starts one turn
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inDocument)' }
    * def conversationId = opened.conversationId
    * def turnId = newId()

    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(turnId)', question: '#(question)' }
    When method POST
    Then status 201
    * def stream = follow(turnId, 0)

    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(turnId)', question: 'Asked again, in other words?' }
    When method POST
    Then status 200
    And match response.turn contains { id: '#(turnId)', status: 'completed', question: '#(question)', position: 1 }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns == '#[1]'

    # A new id is a new turn, at the next position.
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(newId())', question: 'What does the warranty cover?' }
    When method POST
    Then status 201
    And match response.turn.position == 2

  @env=chat
  Scenario: The stream is taken up again from a number, by the query or by the header
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inDocument)' }
    * def conversationId = opened.conversationId
    * def turnId = newId()
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(turnId)', question: '#(question)' }
    When method POST
    Then status 201
    * def whole = follow(turnId, 0)
    * def count = whole.events.length

    # After 3: the events 4 and on, each once, the same as the first time.
    * def resumed = follow(turnId, 3)
    * def numbered = function(first, last){ var out = []; for (var n = first; n <= last; n++) out.push(n); return out }
    * match resumed.ids == numbered(4, count)
    * def rest = whole.events.slice(3)
    * match resumed.events == rest

    # After the last: nothing more, and the stream closes.
    * def nothing = follow(turnId, count)
    * match nothing.events == []

    # What a browser sends when it reconnects by itself.
    Given path '/api/chat/turns', turnId, 'events'
    And header Last-Event-ID = '' + (count - 1)
    When method GET
    Then status 200
    * def text = '' + response
    * assert text.indexOf('id: ' + count + '\n') == 0

  @env=chat
  Scenario: Cancelling a turn that is over changes nothing
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inDocument)' }
    * def conversationId = opened.conversationId
    * def turnId = newId()
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(turnId)', question: '#(question)' }
    When method POST
    Then status 201
    * def stream = follow(turnId, 0)

    Given path '/api/chat/turns', turnId, 'cancel'
    And request ''
    When method POST
    Then status 200
    And match response == { status: 'completed' }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[0] contains { status: 'completed', lastEventId: '#(stream.events.length)' }

  # ------------------------------------------------------------- what is refused

  @env=chat
  Scenario: A perimeter with nothing to read refuses the question, and no turn is made
    # A tag no document carries.
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'tag', tag: '#(newId())' } }
    * def conversationId = opened.conversationId
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(newId())', question: '#(question)' }
    When method POST
    Then status 409
    And match response == { detail: '#string', code: 'perimeter_empty', reason: 'tag_gone' }

    # A document that no longer exists.
    Given path '/api/chat/conversations', conversationId
    And request { perimeter: { kind: 'document', documentId: 'no-such-document' } }
    When method PATCH
    Then status 200
    Given path '/api/chat/conversations', conversationId, 'turns'
    And request { turnId: '#(newId())', question: '#(question)' }
    When method POST
    Then status 409
    And match response == { detail: '#string', code: 'perimeter_empty', reason: 'document_gone' }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns == []

  @env=chat
  Scenario Outline: A question that cannot be a turn is refused before any turn exists: <case>
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inDocument)' }
    * def conversationId = opened.conversationId
    Given path '/api/chat/conversations', '<conversation>' == 'mine' ? conversationId : '<conversation>', 'turns'
    And request <body>
    When method POST
    Then status <status>
    And match response == { detail: '#string', code: '<code>' }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns == []

    Examples:
      | case                      | conversation | body                                                      | status | code                   |
      | an unknown conversation   | no-such      | { turnId: '#(newId())', question: 'Anything?' }           | 404    | conversation_not_found |
      | an empty question         | mine         | { turnId: '#(newId())', question: '   ' }                 | 422    | question_invalid       |
      | a question too long       | mine         | { turnId: '#(newId())', question: '#("x".repeat(2001))' } | 422    | question_invalid       |
      | a turn id that is no UUID | mine         | { turnId: 'seven', question: 'Anything?' }                | 422    | question_invalid       |

  @env=chat
  Scenario: What is asked of a conversation or a turn that does not exist, or with values that fit neither, is refused by name
    Given path '/api/chat/conversations', 'no-such-conversation'
    When method GET
    Then status 404
    And match response == { detail: '#string', code: 'conversation_not_found' }

    Given path '/api/chat/turns', newId(), 'events'
    When method GET
    Then status 404
    And match response == { detail: '#string', code: 'turn_not_found' }

    Given path '/api/chat/turns', newId(), 'cancel'
    And request ''
    When method POST
    Then status 404
    And match response == { detail: '#string', code: 'turn_not_found' }

    Given path '/api/chat/turns', newId(), 'recheck'
    And request ''
    When method POST
    Then status 404
    And match response == { detail: '#string', code: 'turn_not_found' }

    Given path '/api/chat/conversations'
    And request { perimeter: { kind: 'shelf' } }
    When method POST
    Then status 422
    And match response == { detail: '#string', code: 'perimeter_invalid' }

    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inDocument)' }
    * def conversationId = opened.conversationId
    Given path '/api/chat/conversations', conversationId
    And request { perimeter: { kind: 'tag' } }
    When method PATCH
    Then status 422
    And match response == { detail: '#string', code: 'perimeter_invalid' }

    Given path '/api/chat/conversations', conversationId
    And request { title: '#("x".repeat(121))' }
    When method PATCH
    Then status 422
    And match response == { detail: '#string', code: 'title_invalid' }

@regression
Feature: Chat — an answer across documents, each citation the document's own text (#489)

  # With a model, a turn goes on from the sections read to an answer: level
  # "answer". The model writes a few sentences and, after each fact, points
  # at the passage it comes from: a handle, and maybe a few words. The server
  # finds the passage and sends the document's own text as the quote, never
  # what the model wrote. `proof.passage.anchoring` says how it was found:
  #   exact      the words given are in the passage pointed at
  #   relocated  they are in another passage read of the same document
  #   selected   no words were given: the sentence closest to the answer's
  #   mismatch   the document does not hold the words: they are not sent
  # Each citation carries its anchor: analysisId, ref, the saved-edit
  # sequence and the hash of the passage.
  #
  # The model is the test one (ASK_CHAT_MODEL=stub), which a word of the
  # question drives: it quotes the first sentence of the first excerpt of
  # each document, the first word for word, the others by their handle
  # alone; "bare" points without words, "misquote" gives words no passage
  # holds, "nowhere" says the excerpts do not answer (and "S2" asks for the
  # second section offered), "unplugged" fails after the first sentence.
  #
  # The documents are imported as Docling documents
  # (common/data/fixtures/*.docling.json): the manual, a warranty and a
  # contract.
  #
  # Every scenario needs a backend started with CHAT_MODE=visible,
  # ASK_RANKER=lexical and ASK_CHAT_MODEL=stub: run with
  # -Dkarate.env=chat-stub and -Dkarate.options naming this feature.

  Background:
    * url baseUrl
    * def manual = call read('classpath:common/helpers/import-docling.feature') { file: 'medium.pdf', fixture: 'manual.docling.json' }
    * def warranty = call read('classpath:common/helpers/import-docling.feature') { file: 'small.pdf', fixture: 'warranty.docling.json' }
    * def contract = call read('classpath:common/helpers/import-docling.feature') { file: 'small.pdf', fixture: 'contract.docling.json' }
    * def manualId = manual.docId
    * def warrantyId = warranty.docId
    * def contractId = contract.docId
    * def inManual = { kind: 'document', documentId: '#(manualId)' }
    * def newId = function(){ return java.util.UUID.randomUUID().toString() }
    * def follow = function(turnId){ return karate.call('classpath:common/helpers/chat-events.feature', { turnId: turnId, after: 0 }) }
    * def of = function(stream, name){ return karate.map(karate.filter(stream.events, function(e){ return e.event == name }), function(e){ return e.data }) }
    * def about = function(list, docId){ return karate.filter(list, function(d){ return d.documentId == docId }) }
    * def spell = function(stream){ return karate.map(of(stream, 'answer.delta'), function(d){ return d.text }).join('') }
    * def citationShape = { n: '#number', label: '#regex D[0-9]+', documentId: '#string', analysisId: '#string', documentTitle: '#string', ref: '#string', elementLabel: '#string', sectionRef: '#string', sectionTitle: '#string', sectionPosition: '#number', page: '##number', bbox: '##[4] #number', quote: '#string', marks: '#[]', anchor: { appliedSequence: '#number', passageHash: '#regex sha256:[0-9a-f]{64}' }, proof: { passage: { anchoring: '#regex exact|relocated|selected|mismatch', onPage: '#boolean' } } }
    * def ask =
      """
      function(conversationId, question){
        var turnId = newId();
        var asked = karate.call('classpath:common/helpers/chat-ask.feature', { conversationId: conversationId, turnId: turnId, question: question });
        return { turnId: turnId, turn: asked.response.turn, stream: follow(turnId) };
      }
      """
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

  # ---------------------------------------------------------------- an answer

  @env=chat-stub
  Scenario: A question is answered from the sections read, and its citation is the document's own sentence
    Given path '/api/health'
    When method GET
    Then status 200
    And match response.chatLevel == 'answer'

    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId
    * def asked = ask(conversationId, 'How often should the water filter be replaced?')
    * def stream = asked.stream
    * match asked.turn contains { level: 'answer', modelId: 'stub' }

    # The order a client relies on: the sections of the round, then the
    # answer piece by piece, each citation right after the piece that
    # carries its mark.
    * match stream.names[0] == 'turn.started'
    * match of(stream, 'turn.started')[0] contains { level: 'answer', modelId: 'stub', remoteProvider: '#null' }
    * match stream.names[1] == 'documents.selected'
    * match stream.names[2] == 'sections.ranked'
    * def firstDelta = stream.names.indexOf('answer.delta')
    * def lastRead = stream.names.lastIndexOf('section.read')
    * assert lastRead < firstDelta
    * def cited = stream.names.indexOf('citation.added')
    * match stream.events[cited - 1] contains { event: 'answer.delta', data: { text: '⟦1⟧' } }
    * def tail = stream.names.slice(-2)
    * match tail == ['sources.summarised', 'turn.completed']

    * def citations = of(stream, 'citation.added')
    * match citations == '#[1]'
    * match citations[0] == citationShape
    * match citations[0] contains { n: 1, label: 'D1', documentId: '#(manualId)', analysisId: '#(manual.analysisId)', quote: 'Replace the water filter every six months.' }
    * match citations[0].sectionTitle contains 'Maintenance'
    * match citations[0].proof.passage.anchoring == 'exact'
    * match citations[0].anchor.appliedSequence == 0

    * def completed = of(stream, 'turn.completed')[0]
    * match completed contains { found: true, answer: '#(spell(stream))' }
    * match completed.answer contains '⟦1⟧'
    * match completed.summary contains { documentsRead: 1, droppedMarkers: 0 }
    * def reads = of(stream, 'section.read')
    * match completed.sent == { provider: '#null', sections: '#(reads.length)', documents: 1 }
    * match completed.durationsMs == { selection: '#number', ranking: '#number', reading: '#number', answering: '#number', total: '#number' }
    * def sources = of(stream, 'sources.summarised')[0]
    * match sources.byDocument[0] contains { cited: [1] }
    * match sources.byDocument[0].readUncited == '#[] #string'
    * assert sources.byDocument[0].readUncited.length == reads.length - 1

    # The conversation returns what the events built.
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    * def turn = response.turns[0]
    * match turn contains { status: 'completed', level: 'answer', modelId: 'stub', answer: '#(completed.answer)', found: true, sent: '#(completed.sent)' }
    * match turn.citations == citations

  @env=chat-stub
  Scenario: An answer over two documents cites each in its own text, with words or by pointing
    * def suffix = java.util.UUID.randomUUID().toString().substring(0, 8)
    Given path '/api/documents/tags'
    And request { documentIds: ['#(warrantyId)', '#(contractId)'], tag: '#("Contrats " + suffix)' }
    When method POST
    Then status 204
    * def inTag = { kind: 'tag', tag: '#("contrats " + suffix)' }
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inTag)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'Is frost damage excluded, and which notice ends the contract?')
    * def citations = of(asked.stream, 'citation.added')
    * match citations == '#[2]'
    * match each citations == citationShape
    # The first document is quoted word for word, the second pointed at.
    * match citations[0].proof.passage.anchoring == 'exact'
    * match citations[1].proof.passage.anchoring == 'selected'
    * def ofWarranty = about(citations, warrantyId)
    * def ofContract = about(citations, contractId)
    * match ofWarranty == '#[1]'
    * match ofContract == '#[1]'
    * match ofWarranty[0] contains { documentTitle: 'Warranty terms 2024', analysisId: '#(warranty.analysisId)' }
    * match 'Frost damage is excluded from the cover. A power surge is excluded too.' contains ofWarranty[0].quote
    * match ofContract[0] contains { documentTitle: 'Service contract', analysisId: '#(contract.analysisId)' }
    * match ['The contract is renewed every twelve months.', 'Either party ends the contract with a notice of sixty days.'] contains ofContract[0].quote
    * match ofWarranty[0].label != ofContract[0].label

    * def sources = of(asked.stream, 'sources.summarised')[0]
    * match about(sources.byDocument, warrantyId)[0].cited == [ '#(ofWarranty[0].n)' ]
    * match about(sources.byDocument, contractId)[0].cited == [ '#(ofContract[0].n)' ]
    * match of(asked.stream, 'turn.completed')[0].sent contains { documents: 2 }

  # ------------------------------------------------------- pointing, misquoting

  @env=chat-stub
  Scenario: A handle without words cites the sentence of the passage closest to the answer
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'How often should the water filter be replaced? A bare handle will do.')
    * def citations = of(asked.stream, 'citation.added')
    * match citations == '#[1]'
    * match citations[0] contains { quote: 'Replace the water filter every six months.' }
    * match citations[0].proof.passage.anchoring == 'selected'

  @env=chat-stub
  Scenario: Words the document does not hold are flagged, and are sent nowhere
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'How often should the water filter be replaced? Please misquote it.')
    * def citations = of(asked.stream, 'citation.added')
    * match citations == '#[1]'
    * match citations[0].proof.passage.anchoring == 'mismatch'
    # What is shown is the passage pointed at, in the document's words.
    * match citations[0].quote == 'Replace the water filter every six months.'
    * def invented = 'These words are in none of the passages.'
    * match karate.toString(asked.stream.events) !contains invented

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[0].citations == citations
    And match karate.toString(response) !contains invented
    And match karate.toString(response) !contains 'claimed'

  # -------------------------------------------------- not found, and a failure

  @env=chat-stub
  Scenario: A turn that finds nothing reads a second round, opening first the section the model asked for
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'Is a heat exchanger named nowhere? Try S2.')
    * def stream = asked.stream
    * match of(stream, 'round.started') == [{ round: 2 }]
    * def reads = of(stream, 'section.read')
    * def second = karate.filter(reads, function(r){ return r.round == 2 })
    * assert second.length > 0
    # The first "not found" is not shown: nothing is written before the second round is read.
    * def lastRead = stream.names.lastIndexOf('section.read')
    * assert stream.names.indexOf('answer.delta') > lastRead
    * match of(stream, 'citation.added') == []
    * def completed = of(stream, 'turn.completed')[0]
    * match completed contains { found: false, answer: 'The sections read do not answer this question.' }
    * match completed.sent contains { sections: '#(reads.length)', documents: 1 }
    * def sources = of(stream, 'sources.summarised')[0]
    * match sources.byDocument[0] contains { cited: [], sectionsRead: '#(reads.length)' }

  @env=chat-stub
  Scenario: A model that fails ends the turn as failed, and what it had written is kept
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'How often should the water filter be replaced, unplugged?')
    * def stream = asked.stream
    * match stream.names[stream.names.length - 1] == 'turn.failed'
    * match of(stream, 'turn.failed')[0] contains { code: 'model_unavailable', retryable: true }
    * match of(stream, 'sources.summarised') == []
    * def written = spell(stream)
    * match written contains 'Replace the water filter every six months.'

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    * def turn = response.turns[0]
    * match turn contains { status: 'failed', answer: '#(written)', found: '#null', sent: '#null' }
    * match turn.failure contains { code: 'model_unavailable', retryable: true }
    * match turn.citations == of(stream, 'citation.added')

    # The conversation takes the next question, and answers it.
    * def again = ask(conversationId, 'How often should the water filter be replaced?')
    * match of(again.stream, 'turn.completed')[0] contains { found: true }

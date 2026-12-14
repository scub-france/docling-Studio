@regression
Feature: Chat — an answer across documents, each citation the document's own text and its proof (#489, #490)

  # With a model, a turn goes on from the sections read to an answer: level
  # "answer". The model writes a few sentences and, after each fact, points
  # at the passage it comes from: a handle, and maybe a few words. The server
  # finds the passage and sends the document's own text as the quote, never
  # what the model wrote. `proof.passage.anchoring` says how it was found:
  #   exact      the words given are in the passage pointed at
  #   relocated  they are in another passage read of the same document
  #   selected   no words were given: the sentence closest to the answer's
  #   mismatch   the document does not hold the words: they are not sent
  # When the document holds the words given, `proof.passage.pointed` says
  # where they stand in the quote: the place of the first character and one
  # past the last. Each citation carries its anchor: analysisId, ref, the
  # saved-edit sequence and the hash of the passage; and `anchorState`,
  # where it stands against its document: `current` when it is sent (what
  # becomes of it afterwards is chat-stale.feature).
  #
  # A citation is trusted as far as its proof (#490): `proof.extraction`
  # says how far the reading of its page can be trusted (checked, corrected,
  # sound, fragile, unmeasured); once the answer is whole, `proof.updated`
  # gives the sentences of the answer (`claims`, one without `cites` is
  # backed by nothing) and, for each citation, `figures`: whether the
  # numbers of its sentence are in the passage. `certainty` is `uncertain`
  # when a reason holds, and every reason is named.
  #
  # The model is the test one (ASK_CHAT_MODEL=stub), which a word of the
  # question drives: it quotes the first sentence of the first excerpt of
  # each document, the first word for word, the others by their handle
  # alone; "bare" points without words, "misquote" gives words no passage
  # holds, "nowhere" says the excerpts do not answer (and "S2" asks for the
  # second section offered), "unplugged" fails after the first sentence,
  # "doubtful" misquotes, then states a figure of its own, then adds a
  # sentence that cites nothing.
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
    * def citationShape = { n: '#number', label: '#regex D[0-9]+', documentId: '#string', analysisId: '#string', documentTitle: '#string', ref: '#string', elementLabel: '#string', sectionRef: '#string', sectionTitle: '#string', sectionPosition: '#number', page: '##number', bbox: '##[4] #number', quote: '#string', marks: '#[]', anchor: { appliedSequence: '#number', passageHash: '#regex sha256:[0-9a-f]{64}' }, proof: { passage: { anchoring: '#regex exact|relocated|selected|mismatch', onPage: '#boolean', pointed: '##[2] #number' }, extraction: { status: '#regex checked|corrected|sound|fragile|unmeasured', reasons: '#[] #string', ocr: '#boolean', scores: '#object', block: '##number' }, figures: '##regex none|match|mismatch|unchecked', missingFigures: '#[] #string', relates: '##object' }, certainty: { level: '#regex solid|uncertain', reasons: '#[] #string' }, anchorState: { state: 'current', recheck: '#null' } }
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
    * match stream.names[stream.names.length - 1] == 'turn.completed'

    * def citations = of(stream, 'citation.added')
    * match citations == '#[1]'
    * match citations[0] == citationShape
    * match citations[0] contains { n: 1, label: 'D1', documentId: '#(manualId)', analysisId: '#(manual.analysisId)', quote: 'Replace the water filter every six months.' }
    * match citations[0].sectionTitle contains 'Maintenance'
    * match citations[0].proof.passage.anchoring == 'exact'
    # The model gave the sentence: its words are the quote, but for the full stop it left out.
    * def pointed = citations[0].proof.passage.pointed
    * match citations[0].quote.substring(pointed[0], pointed[1]) == 'Replace the water filter every six months'
    * match citations[0].anchor.appliedSequence == 0

    * def completed = of(stream, 'turn.completed')[0]
    * match completed contains { found: true, answer: '#(spell(stream))' }
    * match completed.answer contains '⟦1⟧'
    * match completed.summary contains { documentsRead: 1, droppedMarkers: 0, citations: { total: 1, solid: 1, uncertain: 0 }, claims: { total: 1, unsourced: 0 } }
    # The answer proved, once, between what was read and the end.
    * def beforeEnd = stream.names.slice(-3)
    * match beforeEnd == ['sources.summarised', 'proof.updated', 'turn.completed']
    * def proved = of(stream, 'proof.updated')[0]
    * match proved == { claims: [{ index: 0, start: 0, end: '#(completed.answer.length)', cites: [1] }], citations: [{ n: 1, figures: 'none', missingFigures: [], relates: { status: 'unmeasured', closer: '#null' }, certainty: { level: 'solid', reasons: [] } }], relatesMethod: 'off' }
    # As it was sent, the citation had its passage and the reading of its page.
    * match citations[0].proof contains { figures: '#null', relates: '#null' }
    * match citations[0].certainty == { level: 'solid', reasons: [] }
    * def reads = of(stream, 'section.read')
    * match completed.sent == { provider: '#null', sections: '#(reads.length)', documents: 1 }
    * match completed.durationsMs == { selection: '#number', ranking: '#number', reading: '#number', answering: '#number', proving: '#number', total: '#number' }
    * def sources = of(stream, 'sources.summarised')[0]
    * match sources.byDocument[0] contains { cited: [1] }
    * match sources.byDocument[0].readUncited == '#[] #string'
    * assert sources.byDocument[0].readUncited.length == reads.length - 1

    # The conversation returns what the events built.
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    * def turn = response.turns[0]
    * match turn contains { status: 'completed', level: 'answer', modelId: 'stub', answer: '#(completed.answer)', found: true, sent: '#(completed.sent)', relatesMethod: 'off' }
    * match turn.claims == proved.claims
    * match turn.citations == '#[1]'
    * match turn.citations[0] contains { n: 1, quote: '#(citations[0].quote)', anchor: '#(citations[0].anchor)', certainty: '#(proved.citations[0].certainty)' }
    * match turn.citations[0].proof contains { passage: '#(citations[0].proof.passage)', extraction: '#(citations[0].proof.extraction)', figures: 'none', relates: { status: 'unmeasured', closer: '#null' } }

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
    * match citations[0].proof.passage == { anchoring: 'selected', onPage: '#boolean', pointed: '#null' }

  @env=chat-stub
  Scenario: Words the document does not hold are flagged, and are sent nowhere
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'How often should the water filter be replaced? Please misquote it.')
    * def citations = of(asked.stream, 'citation.added')
    * match citations == '#[1]'
    # No place is given in the quote: the words are not the document's.
    * match citations[0].proof.passage == { anchoring: 'mismatch', onPage: '#boolean', pointed: '#null' }
    # What is shown is the passage pointed at, in the document's words.
    * match citations[0].quote == 'Replace the water filter every six months.'
    * def invented = 'These words are in none of the passages.'
    * match karate.toString(asked.stream.events) !contains invented

    # Uncertain from the moment it is sent, and it stays so.
    * match citations[0].certainty == { level: 'uncertain', reasons: ['words_not_in_document'] }
    * match of(asked.stream, 'proof.updated')[0].citations[0].certainty == { level: 'uncertain', reasons: ['words_not_in_document'] }
    * match of(asked.stream, 'turn.completed')[0].summary.citations == { total: 1, solid: 0, uncertain: 1 }

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[0].citations[0].certainty.level == 'uncertain'
    And match karate.toString(response) !contains invented
    And match karate.toString(response) !contains 'claimed'

  @env=chat-stub
  Scenario: A figure the passage does not hold makes its citation uncertain, and a sentence nothing backs is counted
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: '#(inManual)' }
    * def conversationId = opened.conversationId

    * def asked = ask(conversationId, 'How often should the water filter be replaced? A doubtful answer.')
    * def stream = asked.stream
    * def proved = of(stream, 'proof.updated')[0]
    # Three sentences: the first two cite, the last does not.
    * match karate.map(proved.claims, function(c){ return c.cites }) == [[1], [2], []]
    # The second states "30", which the passage it points at does not hold.
    * match proved.citations[1] contains { n: 2, figures: 'mismatch', missingFigures: ['30'] }
    * match proved.citations[1].certainty == { level: 'uncertain', reasons: ['figure_mismatch'] }
    * match proved.citations[0].certainty == { level: 'uncertain', reasons: ['words_not_in_document'] }
    * def completed = of(stream, 'turn.completed')[0]
    * match completed.summary.citations == { total: 2, solid: 0, uncertain: 2 }
    * match completed.summary.claims == { total: 3, unsourced: 1 }
    * match completed.durationsMs contains { proving: '#number' }
    # Each claim is a piece of the answer as sent.
    * def last = proved.claims[2]
    * match completed.answer.substring(last.start, last.end) == 'Nothing else is said.'

    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    * def turn = response.turns[0]
    * match turn.claims == proved.claims
    * match turn.citations[1].proof contains { figures: 'mismatch', missingFigures: ['30'] }
    * match turn.citations[1].certainty.level == 'uncertain'
    * match turn.summary == completed.summary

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
    # Nothing was found: there is no answer to prove.
    * match of(stream, 'proof.updated') == []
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

@regression
Feature: Chat — a citation says what became of its document, and can be re-checked (#493)

  # A citation is anchored to the text its turn read: an analysis, at a
  # saved-edit sequence. The document goes on living after the answer. Each
  # time a conversation is read, every citation of its turns says where it
  # stands, `anchorState.state`, at no cost (no document is loaded):
  #   current     the same analysis, no edit saved since
  #   edited      an edit was saved since: the passage may or may not have changed
  #   superseded  another analysis of the document is the current one
  #   gone        the document was deleted
  # `edited` and `superseded` do not make a citation uncertain: nothing says
  # its passage changed. `gone` does, with the reason `changed_since`.
  #
  # POST /api/chat/turns/{turnId}/recheck looks for the passage of each
  # citation of the turn again, in its document as it is now, and answers
  # { citations: [{ n, anchorState, certainty }], summary }.
  # `anchorState.recheck` is { result, analysisId, ref, page, checkedAt }:
  #   unchanged   the element the turn read still holds the words shown
  #   moved       they are found elsewhere: `ref` and `page` say where
  #   changed     the document no longer holds them: the citation is
  #               uncertain, with the reason `changed_since`
  # A citation is never repointed: it keeps the quote, the ref and the page
  # its turn read. What a re-check found is kept with the turn, and the
  # conversation says it again until the document moves once more.
  #
  # The model is the test one (ASK_CHAT_MODEL=stub): asked how often the
  # water filter is replaced, it cites the first sentence of "2 Maintenance"
  # of the manual, "Replace the water filter every six months.", element
  # #/texts/5. The manual is imported as a Docling document
  # (common/data/fixtures/manual.docling.json).
  #
  # Every scenario needs a backend started with CHAT_MODE=visible,
  # ASK_RANKER=lexical and ASK_CHAT_MODEL=stub: run with
  # -Dkarate.env=chat-stub and -Dkarate.options naming this feature.

  Background:
    * url baseUrl
    * def manual = call read('classpath:common/helpers/import-docling.feature') { file: 'medium.pdf', fixture: 'manual.docling.json' }
    * def manualId = manual.docId
    * def analysisId = manual.analysisId
    * def quote = 'Replace the water filter every six months.'
    * def newId = function(){ return java.util.UUID.randomUUID().toString() }
    # Ask the question the stub answers by citing the manual, and wait for the turn to end.
    * def askAndWait =
      """
      function(conversationId){
        var turnId = java.util.UUID.randomUUID().toString();
        karate.call('classpath:common/helpers/chat-ask.feature', { conversationId: conversationId, turnId: turnId, question: 'How often should the water filter be replaced?' });
        karate.call('classpath:common/helpers/chat-events.feature', { turnId: turnId, after: 0 });
        return turnId;
      }
      """
    # The one citation of the first turn of a conversation, as it reads now, and its turn.
    * def readCitation = function(conversationId){ var read = karate.call('classpath:common/helpers/chat-read.feature', { conversationId: conversationId }); return { turn: read.response.turns[0], citation: read.response.turns[0].citations[0] } }
    # Save one edit of the manual in the editor: the text of the element holding `holding`.
    * def editElement = function(holding, text, sequence){ return karate.call('classpath:common/helpers/edit-text.feature', { docId: manualId, analysisId: analysisId, holding: holding, text: text, sequence: sequence }) }
    * def recheck = function(turnId){ return karate.call('classpath:common/helpers/chat-recheck.feature', { turnId: turnId }).response }
    * def recheckShape = { result: '#regex unchanged|moved|changed', analysisId: '#string', ref: '##string', page: '##number', checkedAt: '#string' }
    * configure afterScenario =
      """
      function(){
        var conversationId = karate.get('conversationId', null);
        if (conversationId) karate.call('classpath:common/helpers/chat-forget.feature', { conversationId: conversationId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: manualId });
      }
      """

  # ---------------------------------------------------- the state of an anchor

  @env=chat-stub
  Scenario: A citation reads current, then edited once an edit of its document is saved, and stays solid
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)

    * def before = readCitation(conversationId).citation
    * match before contains { n: 1, quote: '#(quote)', analysisId: '#(analysisId)', ref: '#/texts/5' }
    * match before.anchor.appliedSequence == 0
    * match before.anchorState == { state: 'current', recheck: '#null' }
    * match before.certainty == { level: 'solid', reasons: [] }

    # Another element than the one cited: the document was edited, whatever of.
    * editElement('This manual covers', 'This manual covers the unit.', 0)

    * def after = readCitation(conversationId).citation
    * match after.anchorState == { state: 'edited', recheck: '#null' }
    # Nothing else of the citation moved: it is what its turn read, and not to check.
    * set before.anchorState = after.anchorState
    * match after == before

  @env=chat-stub
  Scenario: A new analysis that becomes current makes the citation superseded, and a re-check finds its words in it
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)

    # The same Docling document imported again: a new analysis, the current one from now on.
    * def document = read('classpath:common/data/fixtures/manual.docling.json')
    Given path '/api/analyses/import'
    And request { documentId: '#(manualId)', document: '#(document)' }
    When method POST
    Then status 200
    * def again = response.id
    * assert again != analysisId

    * def read = readCitation(conversationId)
    * match read.citation.anchorState == { state: 'superseded', recheck: '#null' }
    * match read.citation.certainty.level == 'solid'

    # Looked for in the analysis that replaced the one read: found, said moved, with where.
    * def found = recheck(turnId)
    * match found.citations == '#[1]'
    * match found.citations[0].anchorState.state == 'superseded'
    * match found.citations[0].anchorState.recheck == recheckShape
    * match found.citations[0].anchorState.recheck contains { result: 'moved', analysisId: '#(again)', ref: '#/texts/5', page: 1 }
    * match found.citations[0].certainty == { level: 'solid', reasons: [] }
    # The citation itself is not repointed.
    * match readCitation(conversationId).citation contains { analysisId: '#(analysisId)', ref: '#/texts/5', quote: '#(quote)' }

  @env=chat-stub
  Scenario: Once its document is deleted a citation reads gone: uncertain, with the quote and the title its turn showed
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)
    * def before = readCitation(conversationId).citation

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(manualId)' }

    * def read = readCitation(conversationId)
    * match read.citation.anchorState == { state: 'gone', recheck: '#null' }
    * match read.citation.certainty == { level: 'uncertain', reasons: ['changed_since'] }
    * match read.citation contains { quote: '#(before.quote)', documentTitle: '#(before.documentTitle)', page: '#(before.page)', proof: '#(before.proof)' }
    * match read.turn.summary.citations == { total: 1, solid: 0, uncertain: 1 }
    # There is nothing left to look in: a re-check says the same.
    * def found = recheck(turnId)
    * match found.citations[0] == { n: 1, anchorState: { state: 'gone', recheck: '#null' }, certainty: { level: 'uncertain', reasons: ['changed_since'] } }

  # ------------------------------------------------------------- the re-check

  @env=chat-stub
  Scenario: A passage an edit left alone is re-checked unchanged
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)
    * editElement('This manual covers', 'This manual covers the unit.', 0)

    * def found = recheck(turnId)
    * match found.citations == '#[1]'
    * match found.citations[0].anchorState.state == 'edited'
    * match found.citations[0].anchorState.recheck == recheckShape
    * match found.citations[0].anchorState.recheck contains { result: 'unchanged', analysisId: '#(analysisId)', ref: '#null', page: '#null' }
    * match found.citations[0].certainty == { level: 'solid', reasons: [] }
    * match found.summary.citations == { total: 1, solid: 1, uncertain: 0 }

  @env=chat-stub
  Scenario: A passage reworded in the editor is re-checked changed: uncertain for that reason, and still showing its original quote
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)
    * def reworded = 'Replace the water filter every twelve months. Clean the evaporator fins with a soft brush.'
    * editElement('water filter', reworded, 0)

    # Edited since, and not looked at yet: nothing says the passage changed.
    * def stale = readCitation(conversationId)
    * match stale.citation.anchorState == { state: 'edited', recheck: '#null' }
    * match stale.citation.certainty.level == 'solid'
    * match stale.turn.summary.citations == { total: 1, solid: 1, uncertain: 0 }

    * def found = recheck(turnId)
    * match found.citations == '#[1]'
    * match found.citations[0].n == 1
    * match found.citations[0].anchorState.state == 'edited'
    * match found.citations[0].anchorState.recheck == recheckShape
    * match found.citations[0].anchorState.recheck contains { result: 'changed', analysisId: '#(analysisId)', ref: '#null', page: '#null' }
    * match found.citations[0].certainty == { level: 'uncertain', reasons: ['changed_since'] }
    * match found.summary.citations == { total: 1, solid: 0, uncertain: 1 }

    # The conversation then says the same, and the citation is the one its turn made.
    * def rechecked = readCitation(conversationId)
    * match rechecked.citation.anchorState == found.citations[0].anchorState
    * match rechecked.citation.certainty == found.citations[0].certainty
    * match rechecked.turn.summary.citations == found.summary.citations
    * match rechecked.citation contains { quote: '#(quote)', ref: '#/texts/5', analysisId: '#(analysisId)', proof: '#(stale.citation.proof)', anchor: '#(stale.citation.anchor)' }
    * match karate.toString(rechecked.citation) !contains 'twelve months'

    # Asked again while nothing moved: the same answer, the same instant it was looked at.
    * def twice = recheck(turnId)
    * match twice == found

  @env=chat-stub
  Scenario: A sentence moved under another heading is re-checked moved, with where it is now
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)
    * editElement('water filter', 'Clean the evaporator fins with a soft brush.', 0)
    * editElement('The compressor is covered', 'The compressor is covered for five years. ' + quote, 1)

    * def found = recheck(turnId)
    * match found.citations[0].anchorState.recheck contains { result: 'moved', analysisId: '#(analysisId)', ref: '#/texts/7', page: 2 }
    * match found.citations[0].certainty == { level: 'solid', reasons: [] }
    * match readCitation(conversationId).citation contains { ref: '#/texts/5', page: 1, quote: '#(quote)' }

  @env=chat-stub
  Scenario: What a re-check found holds until the document moves again
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = askAndWait(conversationId)
    * editElement('water filter', 'Replace the water filter every twelve months.', 0)
    * def found = recheck(turnId)
    * match found.citations[0].anchorState.recheck.result == 'changed'
    * match readCitation(conversationId).citation.anchorState == found.citations[0].anchorState

    # The words are written back: the document is no longer the one re-checked.
    * editElement('water filter', quote + ' Clean the evaporator fins with a soft brush.', 1)
    * def moved = readCitation(conversationId)
    * match moved.citation.anchorState == { state: 'edited', recheck: '#null' }
    * match moved.citation.certainty == { level: 'solid', reasons: [] }
    * match moved.turn.summary.citations == { total: 1, solid: 1, uncertain: 0 }

    # Looked at again, in the document as it is now.
    * def again = recheck(turnId)
    * match again.citations[0].anchorState.recheck.result == 'unchanged'
    * match again.citations[0].certainty == { level: 'solid', reasons: [] }

  @env=chat-stub
  Scenario: A turn that cites nothing is re-checked to nothing
    * def opened = call read('classpath:common/helpers/chat-open.feature') { perimeter: { kind: 'document', documentId: '#(manualId)' } }
    * def conversationId = opened.conversationId
    * def turnId = newId()
    * call read('classpath:common/helpers/chat-ask.feature') { conversationId: '#(conversationId)', turnId: '#(turnId)', question: 'Is a heat exchanger named nowhere?' }
    * call read('classpath:common/helpers/chat-events.feature') { turnId: '#(turnId)', after: 0 }

    * def found = recheck(turnId)
    * match found.citations == []

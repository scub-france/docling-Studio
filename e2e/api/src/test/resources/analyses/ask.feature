@regression
Feature: Ask — the page answers: sections found, then an answer with verified quotes (#462)

  # POST /api/analyses/{id}/ask streams one turn as server-sent events:
  # selection (the sections considered and which are read), read (one per
  # section opened), then, when a model writes the answer, delta (its text),
  # citation (each quote, verified against the document, with its marks on
  # the page) and round (more sections being opened), then sources and done.
  # Without a model the turn stops after the sections: level "find".
  #
  # The scenarios use a small manual imported as a Docling document
  # (common/data/fixtures/manual.docling.json): a title, a preamble and four
  # sections, Installation, Maintenance (with a table), Warranty, Safety.
  #
  # Two backends, two sets of scenarios:
  # - @envnot=ask-stub: Ask without a model, the default of a backend
  #   (REASONING_ENABLED unset). These run in the usual suite.
  # - @env=ask-stub: a backend started with ASK_CHAT_MODEL=stub, a
  #   deterministic model that quotes the first sentence it was given, and
  #   says "not found" to a question holding the word "nowhere". Run with
  #   -Dkarate.env=ask-stub and -Dkarate.options naming this feature.
  # Start the test backend with ASK_RANKER=lexical in both cases: the ranking
  # asserted here is the lexical one, which needs no model file (a backend
  # without torch, as the remote image, uses it anyway).

  Background:
    * url baseUrl
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'medium.pdf' }
    * def docId = upload.docId
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/cleanup.feature', { docId: docId }) }
    * def manual = read('classpath:common/data/fixtures/manual.docling.json')
    Given path '/api/analyses/import'
    And request { documentId: '#(docId)', document: '#(manual)' }
    When method POST
    Then status 200
    * def analysisId = response.id
    * def ask = function(body){ return karate.call('classpath:common/helpers/ask.feature', { analysisId: analysisId, body: body }) }
    * def titled = function(list, word){ return karate.filter(list, function(c){ return c.title.indexOf(word) >= 0 }) }
    * def candidate = { rank: '#number', ref: '#string', title: '#string', breadcrumb: '#string', pageStart: '#number', pageEnd: '#number', estTokens: '#number', score: '#number', read: '#boolean', snippet: '#string' }

  # ------------------------------------------------------------- without a model

  Scenario: Health says how far Ask can go
    Given path '/api/health'
    When method GET
    Then status 200
    And match response.askLevel == '#regex off|find|answer'
    And match response.askMode == '#regex hidden|visible'

  @envnot=ask-stub
  Scenario: Without a model, a turn finds where the document speaks of it
    * def turn = ask({ question: 'How often should the water filter be replaced?' })

    # The order of the turn: what was chosen, what was opened, what was read, the end.
    * def tail = turn.names.slice(-2)
    * match turn.names[0] == 'selection'
    * match tail == ['sources', 'done']
    * match turn.names !contains 'delta'
    * match turn.names !contains 'citation'
    * match turn.names !contains 'error'

    * match turn.selection contains { messageId: '#string', level: 'find', confidence: '#regex ok|low', sectionCount: '#number', unreadableSections: 0, scope: '#null' }
    * match each turn.selection.candidates == candidate
    * assert turn.selection.candidates.length <= 8
    * assert turn.selection.sectionCount >= 4
    # The section that speaks of the filter comes first, and is read.
    * match turn.selection.candidates[0] contains { rank: 1, read: true, score: 1 }
    * match turn.selection.candidates[0].title contains 'Maintenance'
    * match turn.selection.candidates[0].snippet contains 'water filter'
    # The candidates read come before those only offered.
    * def flags = karate.map(turn.selection.candidates, function(c){ return c.read })
    * def firstOffered = flags.indexOf(false)
    * def readAfterOffered = firstOffered < 0 ? [] : karate.filter(flags.slice(firstOffered), function(f){ return f })
    * match readAfterOffered == []

    # One read per section opened, with the elements to light on the page.
    * def readRefs = karate.map(karate.filter(turn.selection.candidates, function(c){ return c.read }), function(c){ return c.ref })
    * match karate.map(turn.reads, function(r){ return r.ref }) == readRefs
    * match each turn.reads == { ref: '#string', title: '#string', pageStart: '#number', pageEnd: '#number', tokens: '#number', elementRefs: '#[_ > 0] #string' }

    * match turn.sources == { sectionsRead: '#(turn.reads.length)', sectionsTotal: '#(turn.selection.sectionCount)', tokensRead: '#number', tokensTotal: '#number', percent: '#number' }
    * assert turn.sources.tokensRead > 0 && turn.sources.tokensRead <= turn.sources.tokensTotal
    * match turn.done == { messageId: '#(turn.selection.messageId)', found: true, answer: '#null', modelId: '#null', durationMs: '#number' }

  @envnot=ask-stub
  Scenario: Asking inside a section reads that section only
    * def first = ask({ question: 'warranty' })
    * def warranty = titled(first.selection.candidates, 'Warranty')[0]

    * def turn = ask({ question: 'How often should the water filter be replaced?', scopeRef: warranty.ref })

    * match turn.selection.scope == { ref: '#string', title: '#string' }
    * match turn.selection.scope.title contains 'Warranty'
    * match each turn.selection.candidates contains { title: '#regex .*Warranty.*' }
    * match karate.map(turn.reads, function(r){ return r.title }) == ['#regex .*Warranty.*']

  @envnot=ask-stub
  Scenario: "Also read" opens a section whatever its rank
    * def first = ask({ question: 'How often should the water filter be replaced?' })
    * def safety = titled(first.selection.candidates, 'Safety')[0]
    * match safety == '#object'

    * def turn = ask({ question: 'How often should the water filter be replaced?', alsoRead: [safety.ref] })

    * def titles = karate.map(turn.reads, function(r){ return r.title })
    * match titles contains '#regex .*Safety.*'
    * match titles contains '#regex .*Maintenance.*'
    * match titled(turn.selection.candidates, 'Safety')[0].read == true

  Scenario Outline: A request that cannot be a turn is refused before any stream: <case>
    Given path '/api/analyses', '<analysis>' == 'mine' ? analysisId : '<analysis>', 'ask'
    And request <body>
    When method POST
    Then status <status>

    Examples:
      | case                  | analysis         | body                               | status |
      | an unknown analysis   | no-such-analysis | { question: 'Anything?' }          | 404    |
      | no question           | mine             | {}                                 | 422    |
      | an empty question     | mine             | { question: '   ' }                | 422    |
      | a question too long   | mine             | { question: '#("x".repeat(2001))' } | 422    |

  # ---------------------------------------------------------------- the thread

  @envnot=ask-stub
  Scenario: The conversation is kept with the analysis, and cleared on request
    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method GET
    Then status 200
    And match response == { analysisId: '#(analysisId)', messages: [] }

    * def turn = ask({ question: 'How often should the water filter be replaced?' })

    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method GET
    Then status 200
    And match response.messages == '#[2]'
    And match response.messages[0] contains { role: 'user', content: 'How often should the water filter be replaced?', scope: '#null' }
    And match response.messages[1] contains { role: 'assistant', id: '#(turn.done.messageId)', level: 'find', found: true, stale: false, appliedSequence: 0 }
    And match response.messages[1].candidates == turn.selection.candidates
    And match response.messages[1].sources == turn.sources
    And match response.messages[1].reads == '#[_ > 0]'

    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method DELETE
    Then status 204

    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method GET
    Then status 200
    And match response.messages == []

  @envnot=ask-stub
  Scenario: Ask reads the saved edits, and an older answer says the document changed since
    * def before = ask({ question: 'How often should the water filter be replaced?' })
    * match before.selection.candidates[0].snippet contains 'every six months'

    Given path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysisId
    When method GET
    Then status 200
    * def paragraph = karate.filter(response.model.elements, function(e){ return e.text && e.text.indexOf('water filter') >= 0 })[0]
    Given path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysisId
    And request { commands: [{ type: 'replaceText', elementId: '#(paragraph.id)', text: 'Replace the water filter every three months. Clean the evaporator fins with a soft brush.' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    * def after = ask({ question: 'How often should the water filter be replaced?' })
    * match after.selection.candidates[0].snippet contains 'every three months'

    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method GET
    Then status 200
    And match response.messages == '#[4]'
    # The first answer was read before the edit, the second after it.
    And match response.messages[1] contains { stale: true, appliedSequence: 0 }
    And match response.messages[3] contains { stale: false, appliedSequence: 1 }

  Scenario: The thread of an unknown analysis is not found
    Given path '/api/analyses', 'no-such-analysis', 'ask', 'thread'
    When method GET
    Then status 404

  # ------------------------------------------------------------ with the stub model

  @env=ask-stub
  Scenario: With a model, the answer streams with its quotes, each checked in the document
    * def turn = ask({ question: 'How often should the water filter be replaced?' })

    * match turn.selection.level == 'answer'
    * match turn.names contains 'delta'
    * match turn.names !contains 'error'
    # Sections are opened before the first word of the answer.
    * assert turn.names.indexOf('read') < turn.names.indexOf('delta')
    * def last = turn.names.slice(-1)[0]
    * match last == 'done'

    # The answer is what was streamed, and it carries its mark.
    * match turn.done contains { found: true, modelId: '#string' }
    * match turn.done.answer == turn.answer
    # The server's marks are written in brackets the model cannot produce.
    * match turn.answer contains '⟦1⟧'
    * match turn.answer !contains '[E'

    * match turn.citations == '#[_ > 0]'
    * match each turn.citations == { n: '#number', ref: '#string', label: '#string', sectionRef: '#string', sectionTitle: '#string', page: '#number', bbox: '##[4] #number', quote: '#string', verified: '#boolean', marks: '#array' }
    * match turn.citations[0] contains { n: 1, verified: true }
    * match turn.citations[0].sectionTitle contains 'Maintenance'
    # A citation never comes before the text that carries its mark.
    * def firstCitation = turn.names.indexOf('citation')
    * assert firstCitation > turn.names.indexOf('delta')

    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method GET
    Then status 200
    And match response.messages[1] contains { level: 'answer', found: true, content: '#(turn.answer)' }
    And match response.messages[1].citations == turn.citations

  @env=ask-stub
  Scenario: When the sections read do not answer, more are opened, then the turn says so
    * def turn = ask({ question: 'Is the unit sold nowhere else?' })

    * match turn.names contains 'round'
    * match turn.done contains { found: false }
    * match turn.done.answer == '#string'
    * match turn.citations == []
    # Every round opened sections: more were read than a single round reads.
    * def rounds = karate.filter(turn.names, function(n){ return n == 'round' })
    * assert turn.reads.length > 3 || turn.reads.length == turn.selection.sectionCount
    * assert rounds.length >= 1

  @env=ask-stub
  Scenario: On a real PDF, the quoted words are placed on the page
    # The sample document has a text layer: the marks are where the words are.
    * call read('classpath:common/helpers/drop-sample.feature')
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def sampleAnalysis = response.analysisId
    * def turn = karate.call('classpath:common/helpers/ask.feature', { analysisId: sampleAnalysis, body: { question: 'What is the abstract about?' } })

    * match turn.done.found == true
    * def placed = karate.filter(turn.citations, function(c){ return c.verified && c.marks.length > 0 })
    * match placed == '#[_ > 0]'
    * match each placed[0].marks == { page: '#number', rect: '#[4] #number' }
    # Fractions of the page, not points.
    * def rect = placed[0].marks[0].rect
    * assert rect[0] >= 0 && rect[2] <= 1 && rect[1] >= 0 && rect[3] <= 1 && rect[0] < rect[2] && rect[1] < rect[3]
    * call read('classpath:common/helpers/drop-sample.feature')

@ui @regression
Feature: UI - Chat: a question over the library, and the rail shows what was read (#491)

  # The Chat door of the sidebar (nav-chat) leads to the page (chat-page).
  # A question is typed in chat-composer-input and sent with chat-run; while
  # its turn runs, chat-stop stops it. Under the field, a sentence names the
  # perimeter (chat-perimeter-menu, with data-kind = library | tag | document
  # and data-size) and opens the one menu that changes it: a search field
  # (chat-perimeter-search), the library (chat-perimeter-library), the tags
  # (chat-perimeter-tag, data-tag) and, once something is typed, documents
  # (chat-perimeter-doc, data-doc). Each question is a chat-turn (data-status
  # = running | completed | failed | cancelled | interrupted, data-level,
  # data-found). The rail shows the turn as one chat-staff per document
  # (data-label, data-kept, data-reason), one chat-bar per section
  # (data-position, data-read), the citations on their sections
  # (chat-staff-cite, data-n, data-certainty), the documents the ranking set
  # aside folded under chat-set-aside (data-count), and those not listed
  # (chat-not-shown, data-count). A model's answer is chat-answer, its marks
  # chat-cite (data-n, data-doc, data-certainty), its sentences without a
  # source chat-unsourced, and the line under it chat-summary (data-solid,
  # data-uncertain, data-unsourced). Without a model, the sections read are
  # listed (chat-found-section). A change of perimeter between two questions
  # is written in the thread (chat-perimeter-divider). The conversations fold
  # under chat-conversations-toggle (chat-conversation, chat-new).
  # The clippings of the citations are in the margin (chat-margin), closed
  # until asked for with chat-margin-toggle (data-mode = none | uncertain |
  # all; its three buttons are chat-margin-mode, with data-mode). A clipping
  # is chat-clip (data-n, data-certainty): the piece of page
  # (chat-clip-image), the sentence of the document (chat-clip-quote), where
  # it comes from (chat-clip-where), and one line per link of its proof
  # (chat-proof-passage, chat-proof-relation, chat-proof-extraction, each
  # with data-status), with the reasons it is to check for (chat-reason,
  # data-reason), each explained in the key (chat-key-reason, data-reason).
  # In the sentence, the words the model pointed with are marked
  # (chat-clip-pointed), when the document holds them. Clicking the clipping
  # unfolds its page (chat-page-unfolded, with chat-page-cite,
  # chat-page-next, chat-page-close).
  # A citation whose document moved since says so on its clipping
  # (chat-anchor, data-state = edited | superseded | gone, data-status = the
  # state, or what a re-check found: unchanged | moved | changed) and offers
  # to look for its passage again (chat-recheck).
  #
  # Chat is hidden by default. Three backends, three sets of scenarios:
  # - @env=chat: started with CHAT_MODE=visible, ASK_RANKER=lexical and
  #   CHAT_DOCUMENTS_PER_TURN=2, no model: a turn stops at the sections read.
  #   Run with -Dkarate.env=chat.
  # - @env=chat-stub: the same with ASK_CHAT_MODEL=stub, the test model. It
  #   quotes the first sentence it is given; a question holding the word
  #   "misquote" makes it quote words the passage does not hold, "slowly"
  #   makes it wait before each piece of its answer. Run with
  #   -Dkarate.env=chat-stub.
  # - @envnot=chat,chat-stub: the default of a backend, CHAT_MODE unset.
  #   Runs in the usual suite.
  #
  # Three documents are imported as Docling documents
  # (common/data/fixtures/): the manual of a heat pump, its warranty terms
  # and a service contract. The warranty and the contract carry a tag of the
  # scenario's own. Assertions avoid translated labels: the UI may be in
  # French or English.

  Background:
    * url baseUrl
    * def count = function(selector){ return karate.sizeOf(locateAll(selector)) }
    * def lastTurnData = function(name){ return script("Array.from(document.querySelectorAll('[data-e2e=chat-turn]')).pop().dataset." + name) }
    * def lastTurnOver = "['completed','failed','cancelled','interrupted'].indexOf(Array.from(document.querySelectorAll('[data-e2e=chat-turn]')).pop().dataset.status) >= 0"
    # Type a question and send it; the turn is then on screen, running or over.
    * def askQuestion =
      """
      function(text) {
        var before = karate.sizeOf(locateAll('[data-e2e=chat-turn]'));
        input('[data-e2e=chat-composer-input]', text);
        waitForEnabled('[data-e2e=chat-run]');
        click('[data-e2e=chat-run]');
        waitUntil("document.querySelectorAll('[data-e2e=chat-turn]').length == " + (before + 1));
      }
      """
    # The conversation on screen, by the last part of its address.
    * def conversationOnScreen = function(){ return script("location.pathname.split('/').pop()") }

  # ------------------------------------------------------------------ helpers

  # The three documents, the tag on two of them, and their removal afterwards.
  # Usage: * def library = karate.call('@library')
  @ignore @library
  Scenario: Three analysed documents, two of them under a tag
    * def manual = call read('classpath:common/helpers/import-docling.feature') { file: 'medium.pdf', fixture: 'manual.docling.json' }
    * def warranty = call read('classpath:common/helpers/import-docling.feature') { file: 'small.pdf', fixture: 'warranty.docling.json' }
    * def contract = call read('classpath:common/helpers/import-docling.feature') { file: 'editor-text.pdf', fixture: 'contract.docling.json' }
    * def tag = 'Lot ' + java.util.UUID.randomUUID().toString().substring(0, 8)
    Given url baseUrl
    And path '/api/documents/tags'
    And request { documentIds: ['#(warranty.docId)', '#(contract.docId)'], tag: '#(tag)' }
    When method POST
    Then status 204

  # Usage: * karate.call('@forget', { library: library, conversationId: conversationId })
  @ignore @forget
  Scenario: Forget a conversation and the three documents
    * if (conversationId) karate.call('classpath:common/helpers/chat-forget.feature', { conversationId: conversationId })
    * karate.call('classpath:common/helpers/cleanup.feature', { docId: library.manual.docId })
    * karate.call('classpath:common/helpers/cleanup.feature', { docId: library.warranty.docId })
    * karate.call('classpath:common/helpers/cleanup.feature', { docId: library.contract.docId })

  # ------------------------------------------------- hidden: no door (scenario 10)

  @envnot=chat,chat-stub
  Scenario: Hidden, Chat has no door and its address leads to the documents
    * driver uiBaseUrl
    * waitFor('[data-e2e=sidebar]')
    * waitFor('[data-e2e=nav-docs]')
    * match count('[data-e2e=nav-chat]') == 0

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=sidebar]')
    * waitUntil("location.pathname == '/docs'")
    * match count('[data-e2e=chat-page]') == 0

  # ------------------------------------- over the library: the rail (scenario 2)

  @env=chat
  Scenario: A question over the library: the rail shows the documents kept, their sections read, and the others
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl
    * waitFor('[data-e2e=nav-chat]')
    * click('[data-e2e=nav-chat]')
    * waitFor('[data-e2e=chat-page]')
    # Before any question: the invitation, an empty rail, the whole library as the perimeter.
    * waitFor('[data-e2e=chat-invitation]')
    * match attribute('[data-e2e=chat-perimeter-menu]', 'data-kind') == 'library'
    * match count('[data-e2e=chat-staff]') == 0

    * askQuestion('How often should the water filter be replaced?')
    * waitUntil(lastTurnOver)
    * match lastTurnData('status') == 'completed'
    * match lastTurnData('level') == 'find'
    * def conversationId = conversationOnScreen()

    # One staff per document kept, in rank order: the manual, which speaks of the filter, first.
    * assert count("[data-e2e=chat-staff][data-kept='true']") >= 1
    * assert count("[data-e2e=chat-staff][data-kept='true']") <= 2
    # A staff is named by the title of its document's card.
    * match text("[data-e2e=chat-staff][data-kept='true']") contains 'Heat pump manual'
    # Its bars: one per section, those read lit.
    * assert count("[data-e2e=chat-staff][data-kept='true'] [data-e2e=chat-bar]") >= 5
    * assert count("[data-e2e=chat-bar][data-read='true']") >= 1
    # No model wrote: the sections read are listed, and no answer is shown.
    * assert count('[data-e2e=chat-found-section]') >= 1
    * match count('[data-e2e=chat-answer]') == 0

    # The rest of the perimeter, as the server counted it: set aside by the
    # ranking under one row, and the documents not listed at all on a line.
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    * def turn = response.turns[0]
    * def kept = karate.filter(turn.documents, function(d){ return d.kept })
    * def aside = karate.filter(turn.documents, function(d){ return !d.kept })
    * match count("[data-e2e=chat-staff][data-kept='true']") == karate.sizeOf(kept)
    * assert karate.sizeOf(aside) >= 1
    * match attribute('[data-e2e=chat-set-aside]', 'data-count') == karate.sizeOf(aside) + ''
    * click('[data-e2e=chat-set-aside]')
    * waitFor("[data-e2e=chat-staff][data-kept='false']")
    * match count("[data-e2e=chat-staff][data-kept='false']") == karate.sizeOf(aside)
    * def notShownOnPage = count('[data-e2e=chat-not-shown]') > 0 ? parseInt(attribute('[data-e2e=chat-not-shown]', 'data-count')) : 0
    * match notShownOnPage == turn.notShown

    # The conversation is listed, and reopens from the list.
    * click('[data-e2e=chat-conversations-toggle]')
    * waitFor("[data-e2e=chat-conversation][data-id='" + conversationId + "']")

  # --------------------------- the perimeter changes: a divider (scenario 5)

  @env=chat
  Scenario: Changing the perimeter to a tag between two questions draws a divider that names the change
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    * askQuestion('How often should the water filter be replaced?')
    * waitUntil(lastTurnOver)
    * def conversationId = conversationOnScreen()
    * match count('[data-e2e=chat-perimeter-divider]') == 0

    # One menu: type the tag, click it.
    * click('[data-e2e=chat-perimeter-menu]')
    * waitFor('[data-e2e=chat-perimeter-search]')
    * waitFor('[data-e2e=chat-perimeter-library]')
    * input('[data-e2e=chat-perimeter-search]', library.tag)
    * waitFor("[data-e2e=chat-perimeter-tag][data-tag='" + library.tag + "']")
    * click("[data-e2e=chat-perimeter-tag][data-tag='" + library.tag + "']")
    * waitFor("[data-e2e=chat-perimeter-menu][data-kind=tag]")
    * match attribute('[data-e2e=chat-perimeter-menu]', 'data-size') == '2'
    # The change is written in the thread at once: what is above searched elsewhere.
    * waitFor('[data-e2e=chat-perimeter-divider]')
    * match text('[data-e2e=chat-perimeter-divider]') contains library.tag

    # The next question is asked over the tag, which leaves the manual out.
    * askQuestion('How often should the water filter be replaced?')
    * waitUntil(lastTurnOver)
    * match count('[data-e2e=chat-turn]') == 2
    * match count('[data-e2e=chat-perimeter-divider]') == 1
    * match text('[data-e2e=chat-perimeter-divider]') contains library.tag
    # The rail shows the last turn: no staff for the manual.
    * def staffs = scriptAll('[data-e2e=chat-staff]', '_.textContent')
    * assert staffs.length > 0
    * def ofManual = karate.filter(staffs, function(text){ return text.indexOf('Heat pump manual') >= 0 })
    * match ofManual == []
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[1].perimeter contains { kind: 'tag', label: '#(library.tag)', size: 2 }

  # ----------------------------------- one document: one staff (scenario 6)

  @env=chat
  Scenario: Choosing one document gives a single staff
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    # A document is found by typing its name.
    * click('[data-e2e=chat-perimeter-menu]')
    * waitFor('[data-e2e=chat-perimeter-search]')
    * match count('[data-e2e=chat-perimeter-doc]') == 0
    * input('[data-e2e=chat-perimeter-search]', 'medium')
    * waitFor("[data-e2e=chat-perimeter-doc][data-doc='" + library.manual.docId + "']")
    * click("[data-e2e=chat-perimeter-doc][data-doc='" + library.manual.docId + "']")
    * waitFor("[data-e2e=chat-perimeter-menu][data-kind=document]")
    * match attribute('[data-e2e=chat-perimeter-menu]', 'data-size') == '1'

    * askQuestion('How often should the water filter be replaced?')
    * waitUntil(lastTurnOver)
    * def conversationId = conversationOnScreen()
    * match lastTurnData('status') == 'completed'
    * match count('[data-e2e=chat-staff]') == 1
    * match attribute('[data-e2e=chat-staff]', 'data-reason') == 'perimeter'
    * match attribute('[data-e2e=chat-staff]', 'data-label') == 'D1'
    * match count('[data-e2e=chat-staff] [data-e2e=chat-bar]') == 5
    * assert count("[data-e2e=chat-bar][data-read='true']") >= 1
    * match count('[data-e2e=chat-set-aside]') == 0
    * match count('[data-e2e=chat-not-shown]') == 0

  # ----------------------- a reload during a turn: still there (scenario 7)

  @env=chat
  Scenario: Reloading the page while a turn runs: the turn is still there, and finishes
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    * askQuestion('How often should the water filter be replaced?')
    # The first question gave the conversation its address: reload it at once,
    # whether the turn still runs or has just ended.
    * waitUntil("location.pathname.split('/').pop() != 'chat'")
    * def conversationId = conversationOnScreen()
    * refresh()

    # The question was stored when it was accepted: it is there after the reload…
    * waitFor('[data-e2e=chat-turn]')
    * match count('[data-e2e=chat-turn]') == 1
    * match text('[data-e2e=chat-question]') contains 'water filter'
    # …and the turn, which ran on the server whoever listened, comes to its end.
    * waitUntil(lastTurnOver)
    * match lastTurnData('status') == 'completed'
    * assert count("[data-e2e=chat-bar][data-read='true']") >= 1
    * waitFor('[data-e2e=chat-summary]')
    # Once over, a question can be asked again and the perimeter changed.
    * waitFor('[data-e2e=chat-run]')
    * match count('[data-e2e=chat-stop]') == 0
    * waitUntil("!document.querySelector('[data-e2e=chat-perimeter-menu]').disabled")

  # ------------------- an uncertain citation, margin closed (scenario 3)

  @env=chat-stub
  Scenario: An uncertain citation shows as a hollow number, in the answer and on its staff, and the summary counts it
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    # "misquote": the test model quotes words the passage does not hold.
    * askQuestion('Please misquote how often the water filter should be replaced')
    * waitUntil(lastTurnOver)
    * def conversationId = conversationOnScreen()
    * match lastTurnData('status') == 'completed'
    * match lastTurnData('level') == 'answer'
    * waitFor('[data-e2e=chat-answer]')

    # In the answer: the mark of that citation is told apart, and says so by its shape.
    * waitFor("[data-e2e=chat-cite][data-certainty=uncertain]")
    * def n = attribute("[data-e2e=chat-cite][data-certainty=uncertain]", 'data-n')
    * match text("[data-e2e=chat-cite][data-certainty=uncertain]") contains '?'
    # On the staff of its document: the same number, hollow too.
    * waitFor("[data-e2e=chat-staff-cite][data-certainty=uncertain][data-n='" + n + "']")
    * match text("[data-e2e=chat-staff-cite][data-certainty=uncertain]") contains '?'
    # In the summary line: it is counted.
    * def uncertain = parseInt(attribute('[data-e2e=chat-summary]', 'data-uncertain'))
    * assert uncertain >= 1
    * match uncertain == count("[data-e2e=chat-cite][data-certainty=uncertain]")
    # All of it with the margin closed, as it is when a conversation opens.
    * match attribute('[data-e2e=chat-margin-toggle]', 'data-mode') == 'none'
    * match count('[data-e2e=chat-clip]') == 0
    # Its count in the summary opens exactly the clippings of the citations to check.
    * click('[data-e2e=chat-summary-check]')
    * waitFor('[data-e2e=chat-clip]')
    * match count('[data-e2e=chat-clip]') == uncertain
    * match count('[data-e2e=chat-clip][data-certainty=solid]') == 0
    # Each says why it is to check, and every reason shown has its entry in the key.
    * def shown = scriptAll('[data-e2e=chat-reason]', '_.dataset.reason')
    * assert shown.length >= uncertain
    * def keyed = scriptAll('[data-e2e=chat-key-reason]', '_.dataset.reason')
    * match keyed contains only karate.distinct(shown)

  # ---------------- the margin, the three links, the unfolded page (scenario 4)

  @env=chat-stub
  Scenario: The margin opens on demand: a clipping shows its three links, and unfolds into its page
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    * askQuestion('How often should the water filter be replaced?')
    * waitUntil(lastTurnOver)
    * def conversationId = conversationOnScreen()
    * match lastTurnData('status') == 'completed'
    * waitFor('[data-e2e=chat-answer]')
    * waitFor('[data-e2e=chat-cite]')

    # The margin is closed when a conversation opens: one control asks for the clippings.
    * match attribute('[data-e2e=chat-margin-toggle]', 'data-mode') == 'none'
    * match count('[data-e2e=chat-clip]') == 0
    * match count('[data-e2e=chat-margin-mode]') == 3
    * click('[data-e2e=chat-margin-mode][data-mode=all]')
    * waitFor('[data-e2e=chat-clip]')
    * match count('[data-e2e=chat-clip]') == count('[data-e2e=chat-cite]')

    # A clipping: the piece of page, the sentence of the document, where it comes from…
    * def n = attribute('[data-e2e=chat-clip]', 'data-n')
    * waitFor('[data-e2e=chat-clip] [data-e2e=chat-clip-image]')
    * match text('[data-e2e=chat-clip] [data-e2e=chat-clip-quote]') contains 'water filter'
    * match text('[data-e2e=chat-clip] [data-e2e=chat-clip-where]') contains 'Maintenance'
    # The model gave the words of that sentence: they are marked in it.
    * match text('[data-e2e=chat-clip] [data-e2e=chat-clip-pointed]') contains 'water filter'
    # Read just now: nothing to say of what became of the document since.
    * match count('[data-e2e=chat-anchor]') == 0
    * match count('[data-e2e=chat-recheck]') == 0
    # …and one line per link of its proof, each with its status.
    * match attribute('[data-e2e=chat-clip] [data-e2e=chat-proof-passage]', 'data-status') == '#regex exact|relocated|selected|mismatch'
    * match attribute('[data-e2e=chat-clip] [data-e2e=chat-proof-relation]', 'data-status') == '#regex pending|figure_mismatch|weak|unchecked|match|related|unmeasured'
    * match attribute('[data-e2e=chat-clip] [data-e2e=chat-proof-extraction]', 'data-status') == '#regex checked|corrected|sound|fragile|unmeasured'

    # Clicking the clipping unfolds its page, in a column of its own: the answer stays whole.
    * click('[data-e2e=chat-clip] [data-e2e=chat-clip-open]')
    * waitFor('[data-e2e=chat-page-unfolded]')
    * match attribute('[data-e2e=chat-page-unfolded] [data-e2e=chat-page-cite]', 'data-n') == n
    * match count('[data-e2e=chat-clip]') == 0
    * waitFor('[data-e2e=chat-answer]')
    * def apart = script("(function(){ var a = document.querySelector('[data-e2e=chat-answer]').getBoundingClientRect(); var p = document.querySelector('[data-e2e=chat-page-unfolded]').getBoundingClientRect(); return a.right <= p.left })()")
    * match apart == true
    # The page is the analysis itself, with the citation flagged on it by its
    # number, in view. The PDF under this imported document does not hold its
    # words, so no word is passed over (ask-mark): the block is lit instead.
    * waitFor("[data-e2e=chat-page-unfolded] [data-e2e=ask-flag][data-n='" + n + "']")
    * def inView = script("(function(){ var m = document.querySelector('[data-e2e=chat-page-unfolded] [data-e2e=ask-flag]').getBoundingClientRect(); var p = document.querySelector('[data-e2e=chat-page-unfolded]').getBoundingClientRect(); return m.top >= p.top && m.bottom <= p.bottom })()")
    * match inView == true

    # Folded back, the clippings return where the page was.
    * click('[data-e2e=chat-page-close]')
    * waitFor('[data-e2e=chat-clip]')
    * match count('[data-e2e=chat-page-unfolded]') == 0
    * match attribute('[data-e2e=chat-margin-toggle]', 'data-mode') == 'all'

  # ------------------------- stopping a turn: what was written stays (scenario 8)

  # "slowly": the test model waits before each piece of its answer, so the
  # turn lasts long enough to be stopped by hand.
  @env=chat-stub
  Scenario: Stopping a turn leaves the partial answer on screen, marked stopped, after a reload too
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    * askQuestion('How often should the water filter be replaced, slowly?')
    * waitFor('[data-e2e=chat-stop]')
    # While it runs, the perimeter cannot change.
    * match script("document.querySelector('[data-e2e=chat-perimeter-menu]').disabled") == true
    * click('[data-e2e=chat-stop]')
    * waitUntil(lastTurnOver)
    * def conversationId = conversationOnScreen()
    * match lastTurnData('status') == 'cancelled'
    * waitFor('[data-e2e=chat-stopped]')
    * def written = karate.sizeOf(locateAll('[data-e2e=chat-answer]')) > 0 ? text('[data-e2e=chat-answer]') : ''

    * refresh()
    * waitFor('[data-e2e=chat-turn]')
    * match lastTurnData('status') == 'cancelled'
    * waitFor('[data-e2e=chat-stopped]')
    * def after = karate.sizeOf(locateAll('[data-e2e=chat-answer]')) > 0 ? text('[data-e2e=chat-answer]') : ''
    * match after == written
    # The server holds the same: a turn that was stopped, with what it wrote.
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[0].status == 'cancelled'
    And match response.runningTurnId == '#null'

  # ------------- a document edited since: said, then re-checked (scenario 9)

  @env=chat-stub
  Scenario: A cited passage is corrected in the editor: the citation says edited since, and a re-check says changed
    * def library = karate.call('@library')
    * def conversationId = null
    * configure afterScenario = function(){ karate.call('@forget', { library: library, conversationId: karate.get('conversationId') }) }

    # One document, so one citation: the sentence of the manual about the filter.
    * driver uiBaseUrl + '/chat'
    * waitFor('[data-e2e=chat-page]')
    * click('[data-e2e=chat-perimeter-menu]')
    * waitFor('[data-e2e=chat-perimeter-search]')
    * input('[data-e2e=chat-perimeter-search]', 'medium')
    * waitFor("[data-e2e=chat-perimeter-doc][data-doc='" + library.manual.docId + "']")
    * click("[data-e2e=chat-perimeter-doc][data-doc='" + library.manual.docId + "']")
    * waitFor("[data-e2e=chat-perimeter-menu][data-kind=document]")
    * askQuestion('How often should the water filter be replaced?')
    * waitUntil(lastTurnOver)
    * def conversationId = conversationOnScreen()
    * match lastTurnData('status') == 'completed'
    * waitFor('[data-e2e=chat-cite][data-certainty=solid]')
    * match count('[data-e2e=chat-cite]') == 1
    * click('[data-e2e=chat-margin-mode][data-mode=all]')
    * waitFor('[data-e2e=chat-clip]')
    * def quote = text('[data-e2e=chat-clip-quote]')
    * match quote contains 'every six months'
    * match count('[data-e2e=chat-anchor]') == 0

    # The passage is corrected in the editor: what the editor saves, saved through the API.
    # Assigned: a shared call would bring its 'text' argument in, over the driver's text().
    * def edited = call read('classpath:common/helpers/edit-text.feature') { docId: '#(library.manual.docId)', analysisId: '#(library.manual.analysisId)', holding: 'water filter', text: 'Replace the water filter every twelve months. Clean the evaporator fins with a soft brush.', sequence: 0 }

    # Back in the conversation: the citation says its document was edited
    # since. It is not to check yet: nobody looked at the passage again.
    * refresh()
    * waitFor('[data-e2e=chat-turn]')
    * waitFor('[data-e2e=chat-cite][data-certainty=solid]')
    * match attribute('[data-e2e=chat-summary]', 'data-uncertain') == '0'
    * click('[data-e2e=chat-margin-mode][data-mode=all]')
    * waitFor('[data-e2e=chat-clip] [data-e2e=chat-anchor][data-state=edited]')
    * match attribute('[data-e2e=chat-anchor]', 'data-status') == 'edited'
    * match attribute('[data-e2e=chat-clip]', 'data-certainty') == 'solid'

    # Looked for again on demand: the document no longer holds these words.
    * click('[data-e2e=chat-recheck]')
    * waitFor('[data-e2e=chat-anchor][data-status=changed]')
    * match attribute('[data-e2e=chat-anchor]', 'data-state') == 'edited'
    * match count('[data-e2e=chat-recheck]') == 0
    # Asking did not unfold the page of the clipping.
    * match count('[data-e2e=chat-page-unfolded]') == 0
    # The citation is now to check, wherever it shows, and says why.
    * waitFor('[data-e2e=chat-clip][data-certainty=uncertain]')
    * waitFor('[data-e2e=chat-cite][data-certainty=uncertain]')
    * match text('[data-e2e=chat-cite]') contains '?'
    * waitFor('[data-e2e=chat-staff-cite][data-certainty=uncertain]')
    * match attribute('[data-e2e=chat-summary]', 'data-uncertain') == '1'
    * match attribute('[data-e2e=chat-summary]', 'data-solid') == '0'
    * match scriptAll('[data-e2e=chat-clip] [data-e2e=chat-reason]', '_.dataset.reason') == ['changed_since']
    * match scriptAll('[data-e2e=chat-key-reason]', '_.dataset.reason') == ['changed_since']
    # It still shows the sentence its turn read, not the corrected one.
    * match text('[data-e2e=chat-clip-quote]') == quote

    # A reload: the server kept what the re-check found, and offers nothing more to look for.
    * refresh()
    * waitFor('[data-e2e=chat-cite][data-certainty=uncertain]')
    * click('[data-e2e=chat-margin-mode][data-mode=all]')
    * waitFor('[data-e2e=chat-anchor][data-status=changed]')
    * match count('[data-e2e=chat-recheck]') == 0
    * match text('[data-e2e=chat-clip-quote]') == quote
    Given path '/api/chat/conversations', conversationId
    When method GET
    Then status 200
    And match response.turns[0].citations[0].anchorState contains { state: 'edited' }
    And match response.turns[0].citations[0].anchorState.recheck contains { result: 'changed' }
    And match response.turns[0].citations[0].certainty == { level: 'uncertain', reasons: ['changed_since'] }

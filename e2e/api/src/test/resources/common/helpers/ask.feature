@ignore
Feature: Helper — Ask one question and read the stream of the turn

  # Callable feature: POSTs the question and returns the events of the stream,
  # parsed, plus a few lookups.
  # Usage: * def turn = call read('classpath:common/helpers/ask.feature') { analysisId: '#(id)', body: { question: '…' } }
  # Returns: { events: [{ event, data }], names: ['selection', …], selection, reads, citations, sources, done, answer }

  Scenario:
    * def parseEvents =
      """
      function(text) {
        var out = [];
        var frames = ('' + text).split(/\r?\n\r?\n/);
        for (var i = 0; i < frames.length; i++) {
          var name = null, data = [];
          var lines = frames[i].split(/\r?\n/);
          for (var j = 0; j < lines.length; j++) {
            var line = lines[j];
            if (line.indexOf('event:') == 0) name = line.substring(6).trim();
            else if (line.indexOf('data:') == 0) data.push(line.substring(5).trim());
          }
          if (name) out.push({ event: name, data: JSON.parse(data.join('\n')) });
        }
        return out;
      }
      """
    Given url baseUrl
    And path '/api/analyses', analysisId, 'ask'
    And header Accept = 'text/event-stream'
    And request body
    When method POST
    Then status 200
    And match header Content-Type contains 'text/event-stream'
    * def events = parseEvents(response)
    * def names = karate.map(events, function(e){ return e.event })
    * def of = function(name){ return karate.map(karate.filter(events, function(e){ return e.event == name }), function(e){ return e.data }) }
    * def selection = of('selection')[0]
    * def reads = of('read')
    * def citations = of('citation')
    * def sources = of('sources')[0]
    * def done = of('done')[0]
    * def answer = karate.map(of('delta'), function(d){ return d.text }).join('')

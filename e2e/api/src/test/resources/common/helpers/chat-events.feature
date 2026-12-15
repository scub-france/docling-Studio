@ignore
Feature: Helper — Read the event stream of a chat turn

  # Callable feature: GETs the events of a turn and returns them parsed. The
  # stream closes after the last event of the turn, so the call returns once
  # the turn is over.
  # Usage: * def stream = call read('classpath:common/helpers/chat-events.feature') { turnId: '#(turnId)', after: 0 }
  # Returns: { events: [{ id, event, data }], ids: [1, 2, …], names: ['turn.started', …] }

  Scenario:
    * def parseEvents =
      """
      function(text) {
        var out = [];
        var frames = ('' + text).split(/\r?\n\r?\n/);
        for (var i = 0; i < frames.length; i++) {
          var id = null, name = null, data = [];
          var lines = frames[i].split(/\r?\n/);
          for (var j = 0; j < lines.length; j++) {
            var line = lines[j];
            if (line.indexOf('id:') == 0) id = parseInt(line.substring(3).trim());
            else if (line.indexOf('event:') == 0) name = line.substring(6).trim();
            else if (line.indexOf('data:') == 0) data.push(line.substring(5).trim());
          }
          if (name) out.push({ id: id, event: name, data: JSON.parse(data.join('\n')) });
        }
        return out;
      }
      """
    Given url baseUrl
    And path '/api/chat/turns', turnId, 'events'
    And param after = after
    And header Accept = 'text/event-stream'
    When method GET
    Then status 200
    And match header Content-Type contains 'text/event-stream'
    * def events = parseEvents(response)
    * def ids = karate.map(events, function(e){ return e.id })
    * def names = karate.map(events, function(e){ return e.event })

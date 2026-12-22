@ui
Feature: UI — Ask flags in the navigation and in Settings

  # The CI backend runs with Ask off (REASONING_ENABLED unset → false), so
  # `askLevel` in /api/health is not "answer".
  #
  # The navigation has had no Reasoning entry since the Ask of #462 lives in the
  # analysis page, and the /reasoning links of the removed agent redirect into
  # the doc workspace: the first two scenarios keep watch that none comes back.

  @ask-off
  Scenario: The navigation has no entry for the removed reasoning agent
    * driver uiBaseUrl
    * waitFor('[data-e2e=topnav]')

    # The other nav items must still render
    * waitFor('[data-e2e=nav-docs]')
    * waitFor('[data-e2e=nav-settings]')

    * match karate.sizeOf(locateAll('[data-e2e=nav-reasoning]')) == 0

  @ask-off
  Scenario: A /reasoning link of the removed agent lands in the app, with no entry for it
    * driver uiBaseUrl + '/reasoning'

    # The route redirects so an old deep link does not 404, and the navigation
    # shows no entry for the removed page.
    * waitFor('[data-e2e=topnav]')
    * match karate.sizeOf(locateAll('[data-e2e=nav-reasoning]')) == 0

  # ASK_MODE is unset on the CI backend, so Ask is hidden: Settings must not
  # offer the Ask model section, where Ask would otherwise be turned on.
  @ask-hidden
  Scenario: Settings has no Ask model section while ASK_MODE hides Ask
    * driver uiBaseUrl + '/settings'
    * waitFor('[data-e2e=settings-panel]')
    * match karate.sizeOf(locateAll('[data-e2e=ask-model-config-section]')) == 0

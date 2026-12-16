# Spec Delta

## ADDED Requirements

### Requirement: Location suggestions are fetched as JSON
The access layer SHALL fetch tabelog.com's location suggestions for a text (`/web-api/v1/search-suggestions/area`) and return them as data. It SHALL apply the same language, identification, pacing, caching, robots.txt and challenge detection as page fetches. A challenged or unreadable answer SHALL fail with the same typed errors.

#### Scenario: Suggestions for a station name
- **WHEN** the suggestions for `神谷町駅` are fetched
- **THEN** the result lists 神谷町駅 with its type `RailroadStation` and its id

#### Scenario: Nothing suggested
- **WHEN** the suggestions for `ほげほげ` are fetched
- **THEN** the result is an empty list, not an error

#### Scenario: Challenged suggestions
- **WHEN** the suggestion request is answered with a Cloudflare challenge
- **THEN** it fails with a challenge-blocked error

### Requirement: Search-form redirects are read without being followed
The access layer SHALL request the search form's address for a suggestion (`/rst/rstsearch/` with the suggestion's name, id and type) and return the location path of its redirect target, without its `rstLst/` segment and query, and without following it. It SHALL apply the same pacing, robots.txt and challenge detection as page fetches. An answer that is not a redirect to a tabelog.com path SHALL fail as an upstream error.

#### Scenario: Station redirect
- **WHEN** the redirect for 上野駅 (`RailroadStation` 1157) is read
- **THEN** the path returned is `/tokyo/A1311/A131101/R1157/`, and the target page is not requested

#### Scenario: Town redirect
- **WHEN** the redirect for 本町(東京都 中野区) (`Town` 36655) is read
- **THEN** the path returned is `/tokyo/C13114/C36655/`

#### Scenario: No redirect
- **WHEN** the search form answers with status 200 instead of a redirect
- **THEN** it fails with an upstream error

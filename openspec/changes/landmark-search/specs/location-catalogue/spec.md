# Spec Delta

## ADDED Requirements

### Requirement: Landmarks are places of two more kinds
A landmark SHALL be a place of kind `spot` (a code `S` and digits, e.g. `S111538`) or `premise` (a code `P` and digits, e.g. `P002691`), in one prefecture. It SHALL have a Japanese name and MAY have a nearest station, read from its page's breadcrumb. Landmarks SHALL be learnt at runtime into the catalogue and never shipped or committed.

#### Scenario: A spot is a place
- **WHEN** a spot page's breadcrumb ends with a station and the spot's name
- **THEN** the landmark has kind `spot`, its code, its name and that station

#### Scenario: Landmarks are not shipped
- **WHEN** the server starts with an empty catalogue
- **THEN** it knows no spot and no premise

### Requirement: Unknown names are looked up in the prefecture's spot index
When a name resolves to nothing through the site's suggestions, and the kind is none or `spot`, the system SHALL read the prefecture's spot index pages (`/<prefecture>/S<category>/`, then `/<prefecture>/S<category>/<n>/`) and look for a spot with exactly that name, under the resolver's usual exact-match rules. Every spot an index page lists SHALL be kept in the catalogue. A match SHALL end the lookup.

#### Scenario: A landmark the suggestions don't know
- **GIVEN** the suggestions for 東京タワー are empty and a `tokyo` spot index page lists a spot of that name
- **WHEN** 東京タワー is resolved in `tokyo`
- **THEN** the spot is returned, with its code, and every spot on the pages read is kept

#### Scenario: A kept spot costs no request
- **GIVEN** a spot was learnt from an index page and the catalogue is fresh
- **WHEN** its name is resolved again
- **THEN** no request is sent

#### Scenario: Names shared by two spots
- **WHEN** two spots in `tokyo` have the same name
- **THEN** the name is ambiguous and both are the alternatives

### Requirement: Premises are learnt from station pages
When a station's page is fetched for a search and links premises near it, each premise SHALL be kept in the catalogue as a place of kind `premise`, with its code, its name and that station, in the station's prefecture. A premise that no fetched station page has linked SHALL NOT be known.

#### Scenario: A premise near a station
- **GIVEN** a station's page links the premise `P002691`
- **WHEN** that station is searched
- **THEN** the premise is kept in the catalogue under its prefecture, with that station, and resolving its name sends no request

#### Scenario: A premise never linked
- **WHEN** a premise's name is resolved and no station page linked it
- **THEN** it fails as a place not found

### Requirement: A landmark belongs to one prefecture
A landmark's code SHALL be searched only under its own prefecture. When the catalogue knows the code under another prefecture, the search SHALL fail as an invalid query naming `location`, before any request. A code the catalogue does not know SHALL be sent as given.

#### Scenario: A known spot under another prefecture
- **GIVEN** the catalogue holds the spot `S111538` in `tokyo`
- **WHEN** a search is made in `osaka` for `S111538`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["location"]`

#### Scenario: An unknown spot code
- **GIVEN** the catalogue does not know `S999999`
- **WHEN** a search is made in `tokyo` for `S999999`
- **THEN** its page is requested as given

### Requirement: A landmark lookup is bounded
One lookup SHALL fetch at most the configured number of spot index pages (default 12), the categories of the most visited places first. A name not found within that bound, or not on any index, SHALL fail as a place not found, with the alternatives the catalogue knows, and SHALL NOT be guessed.

#### Scenario: Not found within the bound
- **WHEN** a name is on none of the pages the bound allows
- **THEN** exactly that many index pages are requested and the lookup fails as `location_not_found`

## MODIFIED Requirements

### Requirement: Kind narrows a name to one kind of place
Resolution SHALL accept an optional kind with a name: `prefecture`, `area`, `sub_area`, `city`, `town`, `station`, `spot` or `premise`. The kind SHALL only filter the suggestions and the learnt landmarks; it SHALL NOT complete or change the name. Each suggestion's kind SHALL come from its type, and suggestions of any other type SHALL be ignored.

#### Scenario: Kind narrows an ambiguous name
- **GIVEN** `hiroshima` has a sub-area, a town and a district named 府中町
- **WHEN** `府中町` is resolved in `hiroshima` with kind `sub_area`
- **THEN** the sub-area at `/hiroshima/A3401/A340105/` is returned

#### Scenario: Kind does not complete names
- **WHEN** `恵比寿` is resolved in `tokyo` with kind `station`
- **THEN** 恵比寿駅 is not returned

#### Scenario: A kind of landmark
- **WHEN** a name is resolved with kind `premise` and no premise has been learnt with it
- **THEN** it fails as a place not found, and no spot index page is requested

### Requirement: Name resolution sends a bounded number of requests
Resolving a name not in the cache SHALL send one suggestion request and at most three redirects, and for a landmark at most the spot index pages its own bound allows. When more than three suggestions match before the prefecture check, it SHALL report the name as ambiguous with those suggestions as alternatives, without redirecting any.

#### Scenario: Many candidates
- **GIVEN** five suggestions match a name in the requested prefecture before the prefecture check
- **WHEN** the name is resolved
- **THEN** only the suggestion request is sent, and the name is ambiguous with those five as alternatives

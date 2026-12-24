# Spec Delta

## ADDED Requirements

### Requirement: A radius that does not fit the place is rejected early
A radius that is not a supported distance, or that is given with codes and no station, SHALL fail as an invalid query naming `radius`, before any request; so SHALL one given with a name and a `kind` other than `station`. One given with any other name SHALL fail the same way once the name resolves to a place that is not a station, before any restaurant page is fetched. A radius of 800, the default, is no radius and is never rejected for the place.

#### Scenario: Radius with a name of another kind
- **WHEN** a radius is given with the name `中野区` and kind `city`
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["radius"]`

#### Scenario: The default radius with a name of another kind
- **WHEN** a search is made with the name `中野区`, kind `city` and radius 800
- **THEN** it is searched as a search with no radius

#### Scenario: Radius with a name that is not a station
- **WHEN** a radius is given with the name `中野区` and no kind, and the name resolves to a city
- **THEN** no restaurant page is requested, and it fails as an invalid query whose fields are `["radius"]`

#### Scenario: Radius with a station name
- **GIVEN** a solver is configured
- **WHEN** a search is made with the name `上野駅` and radius 300
- **THEN** the page requested carries `LstRange=SF`

## MODIFIED Requirements

### Requirement: Station searches take a radius
A search at a station SHALL take a radius in metres: 300, 500, 800, 1000, 3000, 5000 or 10000. 800 is the site's default and SHALL send nothing. The others SHALL be sent as the site's own links send them, `LstRange` with `SF` (300), `SG` (500), `SB` (1000), `SC` (3000), `SD` (5000) or `SE` (10000), after the sort parameters. A radius that does not fit the search SHALL be rejected, as `A radius that does not fit the place is rejected early` says.

#### Scenario: 300 m around a station
- **GIVEN** a solver is configured
- **WHEN** a search is made around station `R1157` within 300 m
- **THEN** the query string of the page requested carries `LstRange=SF`

#### Scenario: The default radius
- **WHEN** a search is made around a station with radius 800
- **THEN** the query string has no `LstRange`, and it is requested as a search with no radius

#### Scenario: Radius with a sort
- **GIVEN** a solver is configured
- **WHEN** a search is made around station `R1157` within 1000 m with sort `ranking`
- **THEN** the page requested ends `?Srt=D&SrtT=rt&sort_mode=1&LstRange=SB`

#### Scenario: Radius without a station
- **WHEN** a radius is given for an area search
- **THEN** no request is sent, and the tool returns an error whose text is `{"error": "invalid_query", "fields": ["radius"]}`

#### Scenario: Unsupported radius
- **WHEN** a search around a station gives radius 400
- **THEN** no request is sent, and it fails as an invalid query whose fields are `["radius"]`

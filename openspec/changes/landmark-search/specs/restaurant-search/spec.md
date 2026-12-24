# Spec Delta

## ADDED Requirements

### Requirement: Searches can be around a landmark
A search SHALL accept a landmark, by name (`location` with kind `spot` or `premise`, or a name that resolves to one) or by code, and fetch its page: `/<prefecture>/S<category>/<code>/` for a spot and `/<prefecture>/P<code>/` for a premise, with no solver. The result SHALL name the landmark, with its code, and its nearest station when the page gives one.

#### Scenario: Around a spot by name
- **WHEN** a search is made in `tokyo` for the name 東京タワー and it resolves to the spot `S111538`
- **THEN** the page requested is `/tokyo/S7/S111538/`, and the result holds its total and its restaurants

#### Scenario: Around a premise by code
- **WHEN** a search is made in `tokyo` for the premise `P002691`
- **THEN** the page requested is `/tokyo/P002691/`

#### Scenario: A landmark that does not exist
- **WHEN** a search is made for a spot code the site answers with "not found"
- **THEN** it fails as a place not found

### Requirement: A landmark search takes a page and a sort
A landmark search SHALL send the page as `PG=<n>` for page 2 and later, and the sort as the usual sort parameters, in the query string of the landmark's page, never as another path. The standard sort and page 1 SHALL send no query string.

#### Scenario: Page 2
- **WHEN** a search is made around `S111538` for page 2
- **THEN** the page requested is `/tokyo/S7/S111538/?PG=2`

#### Scenario: Ranking
- **WHEN** a search is made around `S111538` with sort `ranking`
- **THEN** the query string is `Srt=D&SrtT=rt&sort_mode=1`

#### Scenario: A page past the end
- **WHEN** a search is made around a landmark for a page the site answers with a total of 0
- **THEN** it fails as an invalid query naming `page`

### Requirement: Criteria a landmark's page can't apply make the search partial
A landmark search given a genre, meal, budget or radius SHALL NOT send them, and SHALL report the result as partial, with `criteria.requested` holding what was asked for and `criteria.applied` what the page reflects.

#### Scenario: Genre around a landmark
- **WHEN** a search around `S111538` gives genre `ramen`
- **THEN** the page requested has no genre, `status` is `partial`, and `criteria.applied` has no genre

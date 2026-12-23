# Spec Delta

## ADDED Requirements

### Requirement: Listed restaurants carry their details
Each restaurant a search returns SHALL have its tabelog id, name and restaurant page URL, and, when the page shows them, its rating, review count, dinner and lunch budget, location text and genres. Values the page shows as missing (for example `-`) SHALL be returned as absent. Promoted entries without a restaurant id SHALL be left out. Text SHALL be NFKC-normalised.

#### Scenario: Fields the page shows
- **WHEN** a listed restaurant shows a rating, a review count and a dinner budget
- **THEN** the result has them for that restaurant, with its id, name and URL

## MODIFIED Requirements

### Requirement: Search returns the listed restaurants and the total count
A search SHALL return the total number of matching restaurants reported by the page, and the restaurants the page counts as its results, in page order: those within the range it shows (`1~5 件を表示`), never more. A page that shows no range SHALL give every restaurant it lists.

#### Scenario: Results are returned
- **WHEN** a search for udon in `tokyo` / `A1302` sorted by `ranking` succeeds
- **THEN** the result has a total count greater than zero and at least one restaurant, each with an id, a name and a URL on `https://tabelog.com/`

#### Scenario: Page order is kept
- **WHEN** a ranking page lists restaurants ranked 1, 2 and 3
- **THEN** the result lists them in that order

#### Scenario: Promoted entries are skipped
- **WHEN** the page includes a promoted entry without a restaurant id
- **THEN** that entry is not in the result

#### Scenario: Missing values are absent
- **WHEN** a restaurant shows `-` as its dinner budget
- **THEN** its dinner budget is absent, not the text `-`

#### Scenario: No matches
- **WHEN** a valid search matches no restaurants, and the page shows a total of zero followed by restaurants it suggests instead
- **THEN** the result has a total count of zero and no restaurants

#### Scenario: Fewer matches than the page lists
- **WHEN** a list page shows `1~5 件を表示 / 全 5 件` and lists 15 restaurants
- **THEN** the result has a total of 5 and the first 5 restaurants, in page order

#### Scenario: A full page is unchanged
- **WHEN** a list page shows `1~20 件を表示 / 全 98 件` and lists 20 restaurants
- **THEN** the result has a total of 98 and all 20 restaurants

#### Scenario: A later page
- **WHEN** a list page shows `41~53 件を表示 / 全 53 件` and lists 13 restaurants
- **THEN** the result has all 13 restaurants

#### Scenario: No range shown
- **WHEN** a list page shows a total but no range, and lists 15 restaurants
- **THEN** the result has all 15 restaurants

# Spec Delta

## ADDED Requirements

### Requirement: Location lists are fetched as JSON
The access layer SHALL fetch tabelog.com's location lists (`/web-api/v1/area1-list` by prefecture id, `/web-api/v1/area2-list` by area code, `/web-api/v1/station-list` by sub-area code) and return them as data. It SHALL apply the same language, identification, pacing, caching, robots.txt and challenge detection as page fetches, and fail with the same typed errors.

#### Scenario: Tokyo's areas
- **WHEN** the area list of prefecture id 13 is fetched
- **THEN** the result lists areas with their names and codes, including `A1311` 上野・浅草・日暮里

#### Scenario: A sub-area's stations
- **WHEN** the station list of `A131101` is fetched
- **THEN** the result lists stations with their names and numeric codes, including 上野駅 with code 1157

#### Scenario: Challenged list
- **WHEN** a location list request is answered with a Cloudflare challenge
- **THEN** it fails with a challenge-blocked error

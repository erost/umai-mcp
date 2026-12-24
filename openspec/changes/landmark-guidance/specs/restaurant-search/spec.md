# Spec Delta

## ADDED Requirements

### Requirement: The tool description guides landmark searches
The `search_restaurants` tool description SHALL tell the model that, for a landmark (a tower, temple, mall or park), it chooses the nearest station itself, or asks the user when unsure, and searches that station by name with `kind` `station` and a `radius`, instead of passing the landmark's name as `location`. It SHALL tell the model to say that the results are around the station, not the landmark.

#### Scenario: The description names the steps
- **WHEN** the tools are listed
- **THEN** the description of `search_restaurants` names a landmark, the nearest station, `station`, `radius` and asking the user, and has none of `Cloudflare`, `solver` or `challenge`

#### Scenario: A landmark name is not a place
- **WHEN** a search is made in `tokyo` for the name 東京タワー
- **THEN** it fails as `location_not_found`, with no landmark searched and no prose in the result

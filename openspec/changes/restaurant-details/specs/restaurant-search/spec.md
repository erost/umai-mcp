# Spec Delta

## ADDED Requirements

### Requirement: Searched restaurants are remembered for their details
A successful search SHALL keep each restaurant it lists, with its summary, in memory for the restaurant cache TTL (`UMAI_MCP_RESTAURANT_CACHE_TTL`, default 12 hours), so that `get_restaurant_details` can return it when its page cannot be retrieved. A later search listing the same restaurant SHALL replace its summary. Failed searches SHALL remember nothing.

#### Scenario: Search remembers its results
- **WHEN** a search lists restaurant `13009310`
- **THEN** `get_restaurant_details` for `13009310` can return that summary without any request for it

#### Scenario: Later search replaces the summary
- **WHEN** a second search lists `13009310` with a different rating
- **THEN** the details tool's summary for it has the newer rating

#### Scenario: Failed search
- **WHEN** a search fails
- **THEN** no restaurant from it is remembered

### Requirement: Searches never fetch restaurant pages
A search SHALL NOT request any restaurant's page, whatever the number of results. Restaurant pages are requested only by `get_restaurant_details`.

#### Scenario: No prefetch
- **WHEN** `search_restaurants` returns a page of 20 restaurants
- **THEN** the requests it sent were for list or top pages and location lookups, none for a restaurant's page

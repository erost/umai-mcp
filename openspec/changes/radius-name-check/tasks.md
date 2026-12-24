# Tasks

## 1. Check

- [x] 1.1 In `run_search`, before resolving a name, raise `InvalidQueryError` naming `radius` when a radius is given with a `kind` other than `station` (D1)
- [x] 1.2 Tests for every scenario: a name with another kind sends no request, and radius 800 with it is a plain search (`run_search` and the tool), a city name without a kind fails before any restaurant page, a station name with a radius is searched

## 2. Docs and checks

- [x] 2.1 README: what a radius with a name needs
- [x] 2.2 Run `mise run check`, `openspec validate radius-name-check --strict`, `mise run docker:build` and `mise run docker:smoke`

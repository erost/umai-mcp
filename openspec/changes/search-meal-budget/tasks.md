## 1. Confirm the site's parameters

- [ ] 1.1 With a solver, request each URL of the spec's scenarios (lunch with and without a genre, a later page, the lunch ranking, review count and newly-opened sorts at lunch, dinner and lunch budgets, with and without the lower bound) and confirm each answers with a list page whose title and total fit; revise D2, D3 and the spec if any differs

## 2. Query and paths

- [ ] 2.1 Add `Meal` and `BudgetBand` (with `LstCos` numbers); add `meal`, `budget_min` and `budget_max` to `SearchQuery` and `SearchCriteria`; validate the amounts and the order, with `fields` naming the arguments
- [ ] 2.2 Build the list path with the `lunch/` segment and the query string (sort, budget, radius); map `ranking` to the lunch ranking at lunch; update `needs_list_page`; unit tests for every path scenario

## 3. Search and tool

- [ ] 3.1 Carry the meal and the budget through `run_search` and the criteria comparison, so a search that falls back to the top page is `partial`
- [ ] 3.2 Add `meal`, `budget_min` and `budget_max` to `search_restaurants`, with enum schemas, and update the description (D6)
- [ ] 3.3 Tests for every scenario: lunch paths, lunch ranking, budget parameters and numbers, bad amounts and order, genre `lunch`, no solver and failed solve (`partial`), criteria, the listed tool and the output schema with its snapshot

## 4. Docs and checks

- [ ] 4.1 README: the new arguments, the bands, and what a lunch search returns
- [ ] 4.2 Live test (opt-in, needs a solver): a lunch search returns a different total from the same search without a meal, and a budget narrows the total
- [ ] 4.3 Run `mise run check`, `openspec validate search-meal-budget --strict`, `mise run docker:build` and `mise run docker:smoke`

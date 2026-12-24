# Design

## Context

See proposal.md (Why). The behaviour is in `specs/restaurant-search/spec.md`.

Current state: `run_search` resolves a name (`_resolve`, which may send the suggestion request and the redirect) and only then builds the `SearchQuery`, whose validator rejects a radius when no `station` code is set. For codes the validator runs before any request. For a name the query exists only after resolution, so the radius is checked late. The request for a name is not wasted in a successful search (it finds the place), and its answers are kept in the catalogue.

## Goals / Non-Goals

**Goals:**
- No request for a radius that the arguments already show is wrong.
- A spec that says what is promised for a name, instead of an "any request" it can't keep.

**Non-Goals:**
- Guessing from the text of a name (a trailing 駅) whether it is a station.
- Changing the error, its fields, or the radius rules for codes.

## Decisions

### D1. Check `kind` first, the place after

`run_search` raises `InvalidQueryError(fields=("radius",))` before resolving a name when a radius other than 800 is given with a `kind` other than `station`: the one case the arguments settle. 800 is the site's default and `SearchQuery` already turns it into no radius, so it is never rejected for the place. With no `kind`, resolution runs as today and the existing `SearchQuery` check fails after it. The alternative of resolving every name before anything else is what happens now; the alternative of rejecting any radius with a name that doesn't say `kind: "station"` would fail searches that are valid (`上野駅` with a radius), and was rejected.

### D2. The spec says what it promises

"Before any request" stays for codes and for a `kind` other than `station`. For a name that may be a station it is "before any restaurant page is fetched", which is already true and is what the "One page of results" requirement allows (resolving a name MAY send requests first).

## Risks / Trade-offs

- [A radius with a city name and no `kind` still costs the lookup] → accepted: the lookup is what tells the place's kind, its answers are cached, and the error comes before any restaurant page. The description already asks the model to send a radius with stations only.

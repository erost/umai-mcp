# Spec Delta

## ADDED Requirements

### Requirement: Restaurant ids are resolved to page paths by redirect
The access layer SHALL resolve a restaurant id to its page path by requesting the detail address `/<prefecture>/rstdtl/<id>/` (any prefecture slug) without following the redirect, and returning the target's path (`/tokyo/A1303/A130302/13009310/`). It SHALL apply the same pacing, robots.txt and challenge detection as page fetches. An answer of 404 SHALL fail as a not-found error. An answer that is not a redirect to a tabelog.com path SHALL fail as an upstream error.

#### Scenario: Known id
- **WHEN** the detail address of restaurant `13009310` is requested
- **THEN** the path returned is `/tokyo/A1303/A130302/13009310/`, and the target page is not requested

#### Scenario: Unknown id
- **WHEN** the detail address of `99999999` is answered with 404
- **THEN** the lookup fails with a not-found error naming the path

#### Scenario: Challenged lookup
- **WHEN** the detail address is answered with a Cloudflare challenge
- **THEN** it fails with a challenge-blocked error, and is not retried through the solver

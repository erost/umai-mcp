## MODIFIED Requirements

### Requirement: Requests identify the client honestly
The system SHALL identify direct requests to tabelog.com with a User-Agent that names `umai-mcp`, its version and the project URL (`https://github.com/erost/umai-mcp`), and SHALL NOT present itself as a web browser. The only exception is a request that carries reused solver clearance, which SHALL send the solver's User-Agent because Cloudflare binds the clearance to it.

#### Scenario: User-Agent on direct requests
- **WHEN** a page is fetched directly from tabelog.com without solver clearance
- **THEN** the `User-Agent` header starts with `umai-mcp/` followed by the server version and contains `https://github.com/erost/umai-mcp`

#### Scenario: User-Agent with reused clearance
- **GIVEN** the solver mode is `reuse` and clearance is held
- **WHEN** a page is fetched directly from tabelog.com
- **THEN** the `User-Agent` header is the one the solver returned with that clearance

### Requirement: Solver clearance can be reused
In `reuse` mode the system SHALL keep the tabelog.com cookies and User-Agent returned by a successful solve in memory, and SHALL send them on later direct requests until the clearance expires or is challenged. A challenged request with clearance SHALL drop it and be solved once more. In `solve` mode clearance SHALL NOT be kept. Clearance SHALL NOT be persisted or logged.

#### Scenario: Clearance replayed after a solve
- **GIVEN** the solver mode is `reuse` and a previous fetch was solved
- **WHEN** another page is fetched
- **THEN** the request goes directly to tabelog.com with the solver's cookies and User-Agent, and the solver is not contacted if the page returns status 200

#### Scenario: Clearance challenged
- **GIVEN** the solver mode is `reuse` and clearance is held
- **WHEN** a direct request with that clearance is challenged
- **THEN** the clearance is dropped, the page is fetched through the solver once, and any new clearance it returns is kept

#### Scenario: Clearance expired
- **GIVEN** the solver mode is `reuse` and the held clearance has passed its expiry
- **WHEN** a page is fetched
- **THEN** the direct request carries no solver cookies and uses the `umai-mcp` User-Agent

#### Scenario: Solve mode keeps nothing
- **GIVEN** the solver mode is `solve` and a previous fetch was solved
- **WHEN** another page is fetched
- **THEN** the direct request carries no solver cookies and uses the `umai-mcp` User-Agent


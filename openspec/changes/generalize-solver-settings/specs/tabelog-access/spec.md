## MODIFIED Requirements

### Requirement: Challenged requests can fall back to a solver
The system SHALL support three solver modes: `off` (default), `solve` and `reuse`. In `solve` and `reuse` mode it SHALL retry a challenged request once through the configured FlareSolverr-compatible solver and return the page it yields. In `off` mode, or when the solver fails, the fetch SHALL fail with a challenge-blocked error. Pages that are not challenged SHALL be fetched directly.

#### Scenario: Solver resolves a challenge
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver returns the page with status 200
- **THEN** the fetch returns that page

#### Scenario: Solver off
- **GIVEN** the solver mode is `off`
- **WHEN** a direct fetch is challenged
- **THEN** the fetch fails with a challenge-blocked error that says a solver can be configured with `TABELOG_MCP_SOLVER_MODE`, without naming a solver product

#### Scenario: Solver fails
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver errors, times out, or returns another challenge
- **THEN** the fetch fails with a challenge-blocked error that refers to the solver without naming a solver product

#### Scenario: Unchallenged page skips the solver
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch returns status 200
- **THEN** the solver is not contacted

#### Scenario: Inconsistent solver configuration
- **WHEN** the server starts with mode `solve` or `reuse` and no solver URL, or with a solver URL and mode `off`
- **THEN** startup fails with a configuration error

## ADDED Requirements

### Requirement: Solver settings and messages name no product
The system SHALL read the solver configuration from `TABELOG_MCP_SOLVER_MODE`, `TABELOG_MCP_SOLVER_URL` and `TABELOG_MCP_SOLVER_TIMEOUT` (default 60 seconds). Error messages and logs SHALL refer to "the solver" and SHALL NOT name a specific solver product.

#### Scenario: Solver settings by their generic names
- **GIVEN** `TABELOG_MCP_SOLVER_MODE=solve` and `TABELOG_MCP_SOLVER_URL` set to a solver endpoint
- **WHEN** a direct fetch is challenged
- **THEN** the request is retried through that endpoint, with the solve time limit taken from `TABELOG_MCP_SOLVER_TIMEOUT` (60 seconds by default)

#### Scenario: Configuration error names the generic settings
- **WHEN** the server starts with `TABELOG_MCP_SOLVER_MODE=solve` and no `TABELOG_MCP_SOLVER_URL`
- **THEN** startup fails with a configuration error that names the solver URL setting and no solver product

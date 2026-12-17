# Spec Delta

## ADDED Requirements

### Requirement: Startup warns when no solver is configured
When the server starts with solver mode `off`, it SHALL log one warning to stderr saying that searches needing a genre or a sort order will be served without them, and naming `UMAI_MCP_SOLVER_MODE`. It SHALL log no such warning in `solve` or `reuse` mode.

#### Scenario: Solver off at startup
- **GIVEN** the solver mode is `off`
- **WHEN** the server starts
- **THEN** exactly one warning about the missing solver is logged to stderr, naming `UMAI_MCP_SOLVER_MODE`

#### Scenario: Solver on at startup
- **GIVEN** the solver mode is `solve` and a solver URL is set
- **WHEN** the server starts
- **THEN** no warning about the missing solver is logged

### Requirement: Challenge-blocked errors carry their cause
A challenge-blocked error SHALL carry its cause: `solver_off` when no solver is configured, `solver_failed` when the solver errors, times out or gives an unreadable answer, and `still_challenged` when the solver returns another challenge. The cause SHALL NOT name a solver product.

#### Scenario: Cause without a solver
- **GIVEN** the solver mode is `off`
- **WHEN** a direct fetch is challenged
- **THEN** the fetch fails with a challenge-blocked error with cause `solver_off`

#### Scenario: Cause when the solver fails
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver errors or times out
- **THEN** the fetch fails with a challenge-blocked error with cause `solver_failed`

#### Scenario: Cause when the solver is still challenged
- **GIVEN** the solver mode is `solve` or `reuse`
- **WHEN** a direct fetch is challenged and the solver returns another challenge
- **THEN** the fetch fails with a challenge-blocked error with cause `still_challenged`

## RENAMED Requirements
- FROM: `### Requirement: Catalogue survives restarts when a data directory is set`
- TO: `### Requirement: A data directory is required and the catalogue survives restarts`

## MODIFIED Requirements

### Requirement: A data directory is required and the catalogue survives restarts
The server SHALL require `UMAI_MCP_DATA_DIR`, SHALL store the catalogue in that directory and SHALL reload it from there at startup. Startup SHALL fail with a configuration error that names the setting and what it is for when it is not set or is empty, and with one naming it when the directory cannot be created or written. There SHALL be no default directory.

#### Scenario: Restart keeps learnt locations
- **GIVEN** `UMAI_MCP_DATA_DIR` is set and the catalogue has learnt area `A1311`
- **WHEN** the server is restarted with the same directory
- **THEN** area `A1311` is known without any request to tabelog.com

#### Scenario: No data directory
- **GIVEN** `UMAI_MCP_DATA_DIR` is not set
- **WHEN** the server starts
- **THEN** startup fails with a configuration error that names `UMAI_MCP_DATA_DIR` and says it is where what the server learns is kept, as one line on stderr with no traceback on both the stdio and streamable-http transports, and nothing is written to stdout

#### Scenario: An empty data directory setting
- **GIVEN** `UMAI_MCP_DATA_DIR` is set to an empty value
- **WHEN** the server starts
- **THEN** it fails as if the setting were not set, and nothing is written in the working directory

#### Scenario: Unwritable data directory
- **WHEN** the server starts with `UMAI_MCP_DATA_DIR` pointing to a directory it cannot write
- **THEN** startup fails with a configuration error naming the setting

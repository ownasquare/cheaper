# Fixture: a plan with gaps

## User stories

### User Story 1 (P1)
1. **Given** a folder, **When** I score it, **Then** I see a number.

### User Story 2 (P2)
The score is shown.

## Requirements
- **FR-001** The tool MUST score a folder.
- **FR-002** The tool MUST name each finding.
- **FR-003** The tool MUST use no network.
- **FR-004** The tool MUST write nothing.

## Success criteria
- **SC-001** 100% of the findings carry an id.
- **SC-002** The exit code is `0` on a pass.
- **SC-003** It answers in under 1 second.
- **SC-004** People find it useful.

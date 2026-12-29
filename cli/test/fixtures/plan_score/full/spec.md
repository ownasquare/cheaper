# Fixture: a complete plan

## User stories

### User Story 1 (P1)
1. **Given** a folder, **When** I score it, **Then** I see a number.

### US2 (P2)
1. **Given** an empty folder, **When** I score it, **Then** I see an error.

## Requirements
- **FR-001** The tool MUST score a folder.
- **FR-002** The tool MUST name each finding.

## Success criteria
- **SC-001** 100% of the findings carry an id.
- **SC-002** The exit code is `0` on a pass.

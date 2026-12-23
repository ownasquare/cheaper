# Specification Quality Checklist: feature evaluation, machine cost and automatic routing

**Purpose**: check that the specification is complete and clear before planning

**Created**: 2026-12-22 | **Feature**: [spec.md](../spec.md)

## Content Quality

- [ ] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [ ] No implementation details leak into specification

## Notes

- **The two boxes about implementation details are left open on purpose.** The owner's rule for these documents also asks for *Where* and
  *How*, so "The brief", "Current state" and "Acceptance criteria" name folders, features and test files. The user stories,
  requirements and success criteria name only what the work is about: Claude Code, its settings file and `/status`, and the header and field
  names that a gateway must pass on (FR-011, FR-068).
- The boxes were set by the author before the review. The one fresh maximum-effort review of the spec was done on 2026-12-22; its changes are listed
  in the spec under "Review of 2026-12-22". It is not repeated. The boxes were not set again after it.
- "Feature meets measurable outcomes" means the outcomes are defined and can be measured. Nothing is built.
- Checked again after the clarification session of 2026-12-22, and again after the plan and the contracts were written: seven questions answered
  from the brief, code and documentation, none by the owner. FR-068 (permission checks) was added, which makes 68 requirements. FR-025 now
  replaces an engine instead of restarting it, and SC-001 and SC-005 name the one refusal that save mode accepts.
- The review added FR-069 to FR-074 and SC-012, which makes 74 requirements and 12 outcomes, and open questions 7 and 8. The plan, contracts, data
  model, tasks and quickstart follow it.
- Limits marked `proposed` are measurable but not yet calibrated. FR-019 stops them from blocking anything until they are.

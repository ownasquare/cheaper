# Requirements checklist: Script runs on the cheapest model

Checked by the author on 2026-12-29 against spec.md, plan.md and tasks.md, and again after the high review on 2026-12-30. It checks the documents, not a build.

## Content

- [x] Who, what, when, where, how, why, current state, acceptance criteria and definition of done are present.
- [x] The owner's words are quoted; everything calculated is called calculated.
- [x] In scope, out of scope and must-not-touch are named.
- [x] No private name, path of a private project, credential or amount really spent appears.

## Requirements

- [x] Every requirement can be tested, and each has a task (FR-001 to FR-016, with FR-001a and FR-008a).
- [x] Every success criterion has a number or an exact comparison.
- [x] Each user story has Given, When, Then scenarios and can be tested alone.
- [x] Off is defined for a new session, a running session, a resumed or compacted one, a stored profile, the kill switch and a damaged file.
- [x] The case "the helper could not run it" is separate from pass and fail.
- [x] "Cheapest" and "very small" have a source and a number.
- [x] The conflict with spec 007 FR-019 is named and bounded, not hidden.

## Reach

- [x] Plugin and plain install are both covered, in either order, with a disabled plugin and uninstall.
- [x] Harnesses without support are listed as such.
- [x] Release steps have a readback each; owner-only steps are separate.

## Open on purpose

- [ ] Helper start-up size and a real hand-off (T008).
- [ ] Desktop app starts on this Mac (T010).
- [ ] npm login and go-ahead (T011, owner).

# Checklist: are the requirements good enough to build from?

**Created**: 2026-12-24 | **Feature**: [spec.md](../spec.md) | Filled in by the author. A reviewer confirms or unticks.

- [x] Who, what, when, where, how, why, scope and "must not be touched" are in "The brief"
- [x] The present state is backed by code or by a run, and the most important part comes first
- [x] Every feature has a row, taken from the registry and not from memory
- [x] "Zero loss" can be tested, and what cannot be shown is said
- [x] Every requirement has a task, and every acceptance test fails today for a stated reason
- [x] A copy that the model cannot reach is excluded
- [x] The conflict between cheaper models and zero loss is stated, with a recommended default
- [x] The profiles are checked, not redesigned
- [x] Errors, restarts, damaged files, large and unusual input are covered
- [x] No task needs a paid run except T054, which stays inside $5 for all runs together
- [x] Every requirement has a task and every acceptance test is named in one (checked by script, 2026-12-24)
- [x] Without evidence nothing acts, and no setting can change that
- [x] The answer and Cheaper's own faults are covered, not only the request
- [ ] The class of each single row was read at the code (T001)
- [ ] The outside figures were checked at their source (T050)
- [x] The spec had its one review at maximum effort (2026-12-24, [review.md](../review.md))
- [ ] Each feature that changes content has a case in which it must act (T005)
- [ ] The owners of specs 002, 005, 006 and 008 agreed to the conflicts listed in the review
- [ ] The owner answered the seven questions (3 and 5 are answered)

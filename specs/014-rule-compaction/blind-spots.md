# 014 blind spots: questions and answers from the code

2026-12-30. Line numbers are as of dc65c070; the fixes for the review's defects moved them.

| Question | Answer | Fix |
|---|---|---|
| Two sessions start at once? | Each guard writes through its own temporary file and renames it, so a place is whole and both write the same bytes (`rule_guard.js:143-148`); it stops if an install or restore moved the epoch (`:235`). | none needed |
| The watch and a build by hand at once? | Both take `watch.lock`; the second ends at once (`rule_watch.js:295`, `:384`). A lock of a dead process is taken over. `install <work folder>` by hand takes only the set's lock (`rule_compact.js:539`). | none needed |
| `off` during a build? | Corrected after the max review (M8): this did not hold for a build by hand; now the install refuses under the lock. Before: By hand a stored `off` or the kill switch ends the run, automatically any switch-off (`rule_watch.js:275`), and only a stored `off` restores (`:198`). The install reads the stored choice again under the lock (`rule_compact.js:979`). | dc65c070 |
| Uninstall during a build? | Corrected after the max review (M6): the marker did not cover the model calls of a run; uninstall now removes the run lock first and a run that lost it writes nothing. Before: A marker written before the self-check must still exist under the lock (`rule_compact.js:954`, `:975`); it also covers a work folder outside `~/.cheaper`. An uninstall between that check and the writes is not covered. | dc65c070 |
| Windows? | Nothing is built (`rule_watch.js:308`, `:368`), install refuses (`rule_compact.js:485`), `status` says so (`:258`). The plugin's first notice does not. | dc65c070 |
| Other harnesses? | Their user file is watched and reported, never built (`HARNESS_FILES` in `rule_guard.js`, FR-020). | none needed |
| A project or folder file? | Report only until a session is seen to get an edit back (`FOLDER_SWAP`, `rule_compact.js:158`). | 4772befe |

## What no test here can catch

- Whether a real model behaves the same with the shorter text.
- How strict a real reviewer model is; the stand-in answers from fixed text.
- The desktop app's own window and its streaming input, Cowork, and Linux.
- Whether a real Claude Code reads folder places as research P10 to P12 did, and in the same session.

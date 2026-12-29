# Cheaper Constitution

## Core Principles

### I. Never break the harness

Claude, or any other tool Cheaper serves, MUST keep working when Cheaper is slow, broken, stopped, updating or removed.
Anything placed in the path of a request MUST have a tested way round it. A change to a request MUST NOT make the
provider refuse it or drop the model's earlier reasoning.

*Why*: a user who cannot work gains nothing from a saving.

### II. The user's machine comes first

Time, memory, CPU, disk and process limits are vetoes. No saving buys back a broken limit. Cheaper MUST measure its own
cost, show it, and do less by itself when it passes a limit.

*Why*: the owner, 2026-12-22: "if people are seeing that they can't use their machines, doesn't matter how much money
they're saving... that's a problem."

### III. Honest numbers

Every saving MUST carry its basis: what was billed, what was measured with a control, what was estimated. Different bases
MUST NOT be added together. Savings from separate features MUST NOT be summed. Missing data MUST be shown as missing,
never as zero. A test result says only what it tested.

*Why*: the owner asked to "know for a fact whether or not we actually have saved tokens".

### IV. Evidence before promotion and before removal

A feature MUST NOT be switched on for users without evidence from real traffic. A feature MUST NOT be removed without a
recorded reason, its evidence and the owner's approval. A limit that nobody has calibrated MUST be marked `proposed`
and MUST NOT block or remove anything.

### V. The user is in control

Routing, profiles and features MUST each have an off switch that works at once, survives restarts and updates, and is
never undone by Cheaper. A change to another program's settings MUST be asked for, shown, limited to the named key and
reversible.

### VI. Everything started is stopped, everything stored is bounded

Each process MUST have an owner, a stop path and a longest life. Each file store MUST have an owner, a limit and a
clean-up, and MUST be named in one registry. The user's own usage history is never deleted without their choice.

### VII. Content stays on the machine

Prompt text, file contents, credentials and account details MUST NOT be logged, stored by the measuring tools, committed
to this public repository or sent anywhere except the provider the user already uses.

### VIII. Source ships with its test and its document

A commit that changes source MUST carry a test that fails without the change and a document that says what changed, why
and what else it touches. A new check MUST be shown to fail on a planted fault before its pass is quoted.

### IX. A plan is scored before code

Work that has a spec MUST have its spec, plan and tasks scored with `cheaper plan-score` after speckit-analyze and before implementation. The score MUST be at least 0.80 on a scale of 0 to 1. Each finding MUST be fixed in the spec, plan or tasks as part of the updates after speckit-analyze, or be listed there with the reason it stays. The formula is `proposed` until it has been checked against finished work, so no hook or CI step blocks on it. The score shows that things are written down, not that they are right, and does not replace a review.

*Why*: the owner, 2026-12-29: a rating and coverage check should decide "if a plan is good enough".

## Shared Ownership

- The router's decide path and its callers in `cli/assets/gateway/app/app.py` have one owner. Everyone else sends a patch
  with a test.
- No two people or agents edit the same file at the same time. Each plan names the owner of every shared file.
- The desktop app and the website live in their own repositories. This one MUST NOT gain a `desktop/` folder again.
- Billing and plan tiers belong to the website repository.

## Development Workflow

- Work starts from the current `origin/dev` in a sparse checkout outside the main folder. It is committed and pushed as each
  file is finished, and never force-pushed.
- Tests are chosen by what the change can reach and run through the shared heavy-run tool. Nobody runs the whole suite to
  make a claim look broader.
- A production deploy, a package publish, spending money and deleting user data each need the owner's explicit request.
- Large work runs the Spec Kit steps before code. Its tasks name their files, their test and their done condition.
- After speckit-analyze, run `cheaper plan-score specs/<NNN>-<slug>` (principle IX). Specs written before this principle are not rescored.

## Governance

This constitution applies to every spec, plan, task and review in this repository. Where it conflicts with the owner's
standing rules, those rules win and this text is corrected.

**Amending it**: change this file in its own commit, say what changed and why, and update the version. Removing or redefining a
principle is a major version, adding one is a minor version, and a clearer wording is a patch.

**Checking it**: every plan has a "Constitution Check" that names each principle and how the plan meets it. A plan that
breaks one must say so and give the owner's approval, or be changed.

**Version**: 1.1.0 | **Ratified**: TODO(RATIFICATION_DATE): the owner has not reviewed this text; it was assembled from
rules already in force | **Last Amended**: 2026-12-29

# Feature Specification: Judge every saving feature, keep the machine fast, and work whenever Claude is used

**Feature Branch**: `wt/spec-feature-eval` (feature directory `specs/002-feature-evaluation`)

**Created**: 2026-12-22

**Status**: Reviewed once at maximum effort on 2026-12-22, as the owner's rule asks. The corrections are in this text; "Review of 2026-12-22"
lists them. The plan, tasks and contracts do not follow them yet.

**Corrected 2026-12-24** for newer decisions of the owner: FR-030 and FR-074 (reports on the web, if the user turns them on), FR-059, story 7 and row 11 (switches for single features only on
the paid plan), FR-072 and open question 4 (paid comparisons, at most $5 in total). The last two decisions came through the coordinator's brief and are not quoted.

**Input**: The owner, by voice and pasted text, 2026-12-22 (speech-to-text, shortened where marked):

> 1. "we have a lot of new features we've added to cheaper to be able to reduce the token spend... we haven't implemented
>    anything, in terms of actually running it on real Claude sessions to see if it actually lands. So we can be able to
>    know which features actually need to stay and which features are candidate to be removed... we should be able to
>    know for a fact whether or not we actually have saved tokens."
> 2. "it should be able to work anytime I'm using Claude, or if Claude's not on and off, it should just work
>    automatically. Also, we need to get these subthreads that were supposed to be part of the build fixed so that when
>    we do a build, we can expect to see what's needed to be seen on the build because of the actual fix."
> 3. "for each of the features, we have to test to see what actually happens with the features over time... does it eat up
>    a lot of RAM? ... CPU? Does it store too many files... gigs or even hundreds of megabytes of space over time? ... Does
>    it not clear any running processes... stale or... orphaned? ... by its performance, by its reliability, by its
>    interoperability, by its... usability... starting something, stopping something, onboarding something, off ramping
>    something... whether they can self manage themselves."
> 4. "We need to understand whether or not it's something that we can course correct on"
> 5. "let cheaper do what it does, but we need to be monitoring how much resources it actually is using compared to how much
>    dollars it's saving... if people are seeing that they can't use their machines, doesn't matter how much money they're
>    saving... that's a problem."

Evidence, sources and decisions are in [research.md](research.md). Its section and decision numbers (D1 to D23) are cited
below.

## The brief

**Who**: the owner asked for it and approves removals and defaults. Affected: anyone who runs Claude Code or another
supported tool through Cheaper. Built by separate implementer threads, one per task. The router's owner applies every
change to the decide path. A fresh reviewer checked this spec once, on 2026-12-22, before any work started.

**What**: five things. (1) Claude goes through Cheaper by itself, and never breaks when Cheaper does. (2) Cheaper's use of the
machine is limited, measured and shown beside the money. (3) Each saving feature gets a scorecard and a decision: keep,
fix, remove or hold. (4) Storage and processes clean themselves up. (5) One local build of the command line tool,
gateway, desktop app and website shows the work that was meant to be in it.

**When**: routing applies from the moment the user connects, at every login and every Claude session after that. Limits are
checked all the time the gateway runs. Lab evidence can start now. Evidence from real use starts when the owner connects Cheaper, and that
needs the routing safety and the machine limits first. Order of work: first stop the hooks that start for nothing, because they delay every
tool call today (FR-070). Next come the local build, routing safety, machine limits, the shared view and the scorecard. Then real use, first only
watching, then saving (FR-072), with clean-up, the profile switch and removals beside it.

**Where**: this repository (`cli/`, `cli/assets/gateway/app/`, `cli/assets/plugin/`, `scripts/`, `tests/`, `docs/`), and the
sibling repositories `cheaper-desktop` and `cheaper-web`. It runs on the user's own machine. This spec changes no hosted service; the
account and reports on the web are spec 008's.

**How**: a small always-on front door owns the gateway's address and can go round the engine (D1). One command connects and
disconnects Claude (D2, D3). Conversations keep the edits they started with (D5). A lab with made-up conversations and a
strict stand-in provider tests every feature (D8, D9). A resource recorder and a step-by-step back-off protect the
machine (D11, D13). The details, contracts and file owners are in [plan.md](plan.md).

**Why**: 351 features exist and none has evidence from real traffic. Nothing in Cheaper sends Claude's requests to the gateway, so its features
cannot save anything on Claude today. Only the plugin's hooks and advice run there, and what those save is only estimated. With 326 features in
shadow, one replayed request took about 1.2 seconds (one run, cause unknown) against a budget of 200 milliseconds. The review found no memory or
CPU figure for the gateway in this repository.

**In scope**: everything in the "What" line. The plugin's hooks and advice, and the model router, are rows on the scorecard too. All of it has
to hold for someone who runs about 50 chats at once ("full load", under "Words used").

**Out of scope**: production deploys, package publishing, new saving features, changes to billing or accounts, moving the
desktop app back into this repository, and any change to the router's decisions except through its owner.

**Must not be touched**: the user's usage history without their choice; other tools' settings beyond the one named key; the
verdict policy's constants and version; session transcripts, which no implementer or test may open.

## Current state

Short form. A line with a section number is evidenced in research.md. The others name their source or come from the review of this spec.

- Nothing in Cheaper sets the address Claude uses, so Claude goes through it only if someone set it by hand. A dead gateway would then stop
  Claude (section 2).
- The Claude desktop app ignores the setting a local gateway needs (section 1). The plugin's hooks do run there; this was seen once, during the
  review of this spec.
- `hoist` and `delta`, off by default and switched on where this was measured, are expected to do nothing on Claude Code: the session id is
  read from a header Claude Code does not send, and both also stand down when the client manages its own cache (section 4).
- A feature that changes earlier text can make the provider refuse the request, and the latency breaker can cause that by
  switching a feature off in mid-conversation (section 3).
- In auto mode, Claude Code's safety check travels inside its requests. A gateway that damages it makes Claude refuse actions or ask for each
  one (section 1). Whether Cheaper leaves it whole has not been tested.
- Every tool call starts a Node process of Cheaper, and a Bash or MCP call a second one. With default settings both do nothing, because the
  limits they enforce are off (`hooks.json`, `thrift.js`). Timed during the review, three runs on one busy computer: 35 MB and at most 0.02
  seconds of CPU each, but 0.2 to 1.4 seconds of waiting. The savings line starts another process at each prompt and each stop: 57 to 72 MB,
  about 0.1 to 0.2 seconds of CPU, and 0.08 to 13.8 seconds of waiting (the longest was a first run), on made-up conversations of 203 and 1,201
  calls.
- The plugin adds its own text to conversations: 3,854 bytes at a session start and a line with instructions at each prompt. No report counts
  those tokens as a cost.
- The engine is one Python process. It can have 100 provider requests open at once; the next one waits for a free connection for up to 600
  seconds (`app.py:483` with the client library's defaults). The design of the front door would count that request as already forwarded.
- Of 351 features, 19 are not connected to anything and none has real-traffic evidence, so every savings profile switches on
  nothing (section 5).
- On the measured computer usage history takes hundreds of megabytes and has never been sealed, because the housekeeping runs under only one of the
  two ways to start the gateway. Several small stores are never cleaned (section 6).
- No feature's saving has ever been counted on real requests or compared with chats that ran without it. The baseline documents describe such
  runs; none was made (`docs/attribution/baseline-protocol.md`).
- The savings profile cannot be turned off from the screen. A first switch exists on a branch that is not merged (section 8).
- A build from today's folders would miss landed work: both sibling folders are over 40 commits behind (section 8).

## Clarifications

Answered by the author from the brief, the code and the official documentation. The owner has not confirmed them and may overrule any.

### Session 2026-12-22

- Q: Which uses of Claude must "anytime I'm using Claude" cover? → A: Claude Code in a terminal and in editors that read its settings file.
  The desktop app and cloud sessions are shown as not covered, with the reason, until the owner decides open question 1. So the ask is met
  only as far as those are not used, and the status shows the share of all sessions that is covered (FR-010).
- Q: For how many chats at once must the limits hold? → A: About 50, the owner's figure (FR-069).
- Q: What does "know for a fact" that tokens were saved mean? → A: Two facts, kept apart. How many tokens a feature takes out of real requests
  can be counted, with a stated error. Whether the whole bill went down needs a comparison with chats that ran without it, and one person's chats
  can show only a large difference (FR-072).
- Q: When a user switches a feature or profile, does it change conversations already running? → A: No. It applies to new conversations. The
  provider refuses a conversation whose earlier text changes (FR-014).
- Q: Does turning the savings profile off forget the choice or pause it? → A: Pause. On brings back the last choice (FR-058).
- Q: May a feature be judged before any real Claude traffic exists? → A: Yes, to fix it, hold it or propose its removal for being unsafe, too
  costly or unable to act. Never to keep it (FR-039). The owner approves every removal (FR-061).
- Q: What may housekeeping delete without asking? → A: Only stores marked temporary. Usage history is packed and never deleted (FR-052).
- Q: What happens to a conversation Cheaper has edited when the engine fails? → A: The request goes to the provider unedited, and the provider
  may refuse it once. Claude Code repairs that by itself. It is counted, and that conversation is not edited again (Edge Cases).
- Q: May Cheaper touch the requests with which Claude Code checks whether an action is allowed? → A: Never, in any mode (FR-068).

### Review of 2026-12-22

- **New**: FR-069 full load, FR-070 cost of hooks, FR-071 login, FR-072 evidence in three steps, FR-073 from "keep" to a profile, FR-074 what may
  be published, SC-012, open questions 7 and 8.
- **Changed**: FR-004, FR-006, FR-007, FR-010, FR-012, FR-014, FR-017, FR-019 to FR-024, FR-030, FR-031, FR-033, FR-034, FR-036, FR-037,
  FR-039, FR-042, FR-043, FR-049, FR-051, FR-059, FR-066; rows 7 and 12; rules 1, 3 and 8; SC-001 to SC-004, SC-006, SC-007, SC-009, SC-011; the
  definition of done and the order of work.
- **Dropped**: resource figures on the website (FR-030).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Claude always works, with Cheaper or without it (Priority: P1)

I connect Cheaper once. From then on my Claude Code sessions go through it by themselves, after a login or a restart too. If any
part of Cheaper dies, hangs or is removed, I lose at most the answer that was being written. I do not have to repair Claude myself, as long as
Node is still installed.

**Why this priority**: nothing can be saved or measured until requests go through Cheaper, and nobody will leave it on if it can
stop them working.

**Independent Test**: on a test machine profile, connect, run a scripted 100-request conversation, and kill each part of Cheaper
in turn. Every request must finish.

**Acceptance Scenarios**:

1. **Given** Claude Code is installed and Cheaper is not connected, **When** the user runs the connect command, **Then** the next
   Claude request goes through Cheaper, and every other key in the settings file is unchanged.
2. **Given** Claude is connected, **When** the engine is killed in the middle of a conversation, **Then** the next request reaches the
   provider with at most 1.1 seconds of extra waiting. (For a conversation Cheaper has already edited, see Edge Cases.)
3. **Given** Claude is connected, **When** the whole of Cheaper is killed and cannot restart, **Then** the running session returns to
   the provider's own address at its next prompt, without being restarted. A turn that was under way may stop after Claude Code's own
   retries (up to 10); then it needs one new prompt.
4. **Given** the user turned routing off, **When** Cheaper is updated, the machine restarts or a new session begins, **Then** routing
   stays off.
5. **Given** another gateway's address is already set, **When** the user runs connect, **Then** nothing is changed and the message
   says why.
6. **Given** a machine that has just started, **When** the user logs in and opens Claude Code, **Then** it goes through Cheaper with no
   command typed.
7. **Given** the user works in the Claude desktop app, **When** they ask for Cheaper's status, **Then** it says that requests from that app
   are not covered and why, that the plugin's hooks do run there, and what share of all sessions is covered.

---

### User Story 2 - Cheaper never slows my machine down (Priority: P1)

Cheaper keeps within fixed limits for waiting time, memory, CPU, disk and processes, with one chat open or about 50. When it passes one it
does less by itself, tells me, and comes back when things are calm.

**Why this priority**: the owner ranks this above money.

**Independent Test**: plant a slow feature, a leaking feature and a busy machine in turn, and check that Cheaper backs off, says so,
and recovers, while every request still finishes.

**Acceptance Scenarios**:

1. **Given** every feature that allows it is in shadow, **When** 200 requests are sent, **Then** the waiting Cheaper adds is at most 200
   milliseconds for 95 in 100 of them.
2. **Given** a planted feature takes 5 seconds, **When** a request arrives, **Then** it leaves unchanged within 1.1 seconds.
3. **Given** a planted feature keeps 1 MB per request and the test has made the memory limit an acting one, **When** memory passes it,
   **Then** a fresh engine takes over, every request is answered through it or the old one, and the event is shown with the reason.
4. **Given** the computer reports that memory is short, **When** the next check runs, **Then** Cheaper stops all optional work.
5. **Given** Cheaper has backed off, **When** ten quiet minutes pass, **Then** it returns one step and records it.
6. **Given** a conversation whose earlier text Cheaper has edited, **When** a feature is switched, a limit trips or the engine is
   replaced, **Then** that conversation's requests are still accepted by the provider.
7. **Given** full load, **When** all 50 chats send at the same moment, **Then** every request finishes, none waits in Cheaper for more than 1.1
   seconds, and no conversation is broken by the waiting.
8. **Given** 150 answers are being received at once, **When** one more request arrives, **Then** it leaves without waiting for one of them to end.
9. **Given** the default settings, **When** Claude uses a tool, **Then** no process of Cheaper starts.

---

### User Story 3 - I can see what it costs me and what it saves me, side by side (Priority: P1)

On one screen, and with one command, I see how much memory, CPU, disk and waiting Cheaper used, next to the money it saved in the
same period, with one plain sentence that says whether it is worth it.

**Why this priority**: it is the owner's test for the whole product.

**Independent Test**: feed known resource and money figures for four cases and check the sentence, the figures and their labels on the
command line and in the dashboard.

**Acceptance Scenarios**:

1. **Given** a day of traffic, **When** the user opens the view, **Then** both columns cover the same period and each amount says how it is
   known: proven, billed or estimated.
2. **Given** a hard machine limit that is no longer `proposed` was passed in the last hour, **When** the user looks, **Then** the sentence says
   Cheaper is slowing the machine, whatever the savings are.
3. **Given** no samples exist for a period, **When** the user looks, **Then** it says there is no data, not zero.
4. **Given** the engine is stopped, **When** the user runs the command, **Then** it still reports the last known state and says the engine
   is stopped.
5. **Given** the gateway only watches, **When** the user looks, **Then** the sentence says that it saves nothing yet, whatever the estimates are.

---

### User Story 4 - Every feature has a scorecard and a decision (Priority: P1)

For each feature I can see how it scored on safety, speed, memory, CPU, disk, processes, life cycle, working with other tools,
ease of use and savings, and whether it stays, gets fixed, goes, or waits for evidence and until when. I can see how many tokens it took out of
real requests, counted and with the possible error, and whether my whole bill went down: yes, no or not known yet.

**Why this priority**: this is the first thing the owner asked for.

**Independent Test**: run the lab on a small set of planted features (one good, one slow, one leaking, one that breaks the
conversation, one that never acts) and check that each gets the expected decision and reason.

**Acceptance Scenarios**:

1. **Given** the feature list, **When** the scorecard is built, **Then** it has exactly one row per listed feature, plus one for the model
   router, one for each thing the plugin does (FR-036) and one for Cheaper as a whole.
2. **Given** a feature that breaks a conversation, **When** it is scored, **Then** it is marked "fix" for safety and cannot be switched on,
   whatever it saves.
3. **Given** only lab evidence, **When** a feature passes everything, **Then** the decision is "hold", not "keep".
4. **Given** two features that save the same tokens, **When** they are scored, **Then** the second is shown as adding nothing.
5. **Given** a feature on hold whose missing evidence could be collected, **When** its date passes without it, **Then** it becomes a removal
   candidate. If the evidence could not be collected, the row says so and the time does not run.
6. **Given** any decision, **When** the user opens it, **Then** it names the rule that decided, the figures used and what was not
   measured.
7. **Given** real requests that a feature shortened, **When** the user opens its row, **Then** it shows the tokens removed as a count with its
   possible error, not the feature's own guess, the number of requests counted, and what is known about the whole bill.
8. **Given** the owner accepts a "keep", **When** the next build runs, **Then** each profile the feature is allowed in switches it on for new
   conversations.

---

### User Story 5 - A local build shows the work that was meant to be in it (Priority: P1)

With one command I get the command line tool, gateway, desktop app and website built from current code and running on my own machine,
apart from my installed copy, with a check that each finished piece of work is really there.

**Why this priority**: the owner reports builds that do not show what they should. Every other story is proven on this build.

**Independent Test**: run the build, open each surface, and compare it with the list of finished work.

**Acceptance Scenarios**:

1. **Given** clean copies of the three repositories, **When** the build command runs, **Then** all three start and report the same build
   identity.
2. **Given** one piece of finished work is missing, **When** the check runs, **Then** it fails and names the piece, its thread and what to
   look for.
3. **Given** a folder is behind the shared branch, **When** the build starts, **Then** it stops and says so.
4. **Given** the build is running, **When** it is stopped, **Then** no process or file of it is left, and the user's installed copy was
   never touched.
5. **Given** a thread was meant to be in this build and its work is not finished, **When** the list is made, **Then** the work is finished and
   landed first, or the report names it with the reason, its owner and the next step.

---

### User Story 6 - Cheaper cleans up after itself (Priority: P2)

Temporary files go away, history is packed, helper processes end, and I can see each store with its size and limit.

**Why this priority**: it is a real fault today, but it harms slowly.

**Independent Test**: run a simulated 90 days of use in a sandbox and check sizes, file counts and processes.

**Acceptance Scenarios**:

1. **Given** 90 simulated days, **When** housekeeping has run, **Then** each temporary store is within its limit and working data is within
   the total limit.
2. **Given** either way of starting the gateway, **When** a day passes, **Then** housekeeping has run.
3. **Given** a helper process whose parent died, **When** one minute passes, **Then** it is gone.
4. **Given** usage history, **When** housekeeping runs, **Then** no call is lost: the totals before and after are equal.
5. **Given** the user uninstalls, **When** it finishes, **Then** only what it names is left, and Claude still works.

---

### User Story 7 - I can turn the savings profile off, and on again (Priority: P2)

There is a switch. Off means no profile applies. On brings back my last choice. It looks and works the same on each surface.

**Why this priority**: small, asked for directly, and mostly drafted.

**Independent Test**: pick Speed, turn it off, reload, turn it on, and check that Speed returns, in the dashboard, command line,
desktop app and website.

**Acceptance Scenarios**:

1. **Given** Speed is chosen, **When** the user turns the profile off and on again, **Then** Speed is chosen.
2. **Given** no choice was ever made, **When** the user turns it on, **Then** Balanced is chosen.
3. **Given** a profile is on but no feature has passed yet, **When** the user looks, **Then** it says that nothing is switched on yet and
   why.
4. **Given** the paid plan (FR-059) and a feature that was switched on by hand, **When** the profile is turned off, **Then** that feature stays on, and the screen names it and
   the one action that stops everything.

---

### User Story 8 - Features that fail are removed cleanly (Priority: P3)

When a feature is judged not worth keeping, it leaves the product, and nothing that mentioned it breaks.

**Why this priority**: it depends on the scorecard and on the owner's approval.

**Independent Test**: remove one planted feature and check saved settings, history, the feature list and all surfaces.

**Acceptance Scenarios**:

1. **Given** a removed feature is still in a user's saved settings, **When** Cheaper starts, **Then** it starts normally and says once that the
   feature was removed and why.
2. **Given** history that mentions it, **When** reports run, **Then** the old figures are still there under its old name.
3. **Given** a removal batch, **When** the owner has not approved it, **Then** nothing is removed.

### Edge Cases

- The engine began forwarding a request and then dies. The request may already be paid for, so Cheaper does not send it again;
  the connection ends and Claude's own retry goes straight through. If part of the answer had arrived, Claude Code may end the turn instead.
- The engine is alive but stuck. The front door takes the request back after 1 second. Three failed health checks in a row mark the
  engine unhealthy, so later requests go straight through.
- The front door is alive but stuck. Its port still opens, so the check asks for an answer and does not trust the port. The front door is ended and
  started again. If that fails, the address is changed back.
- The computer is offline for a while. The provider can be reached neither way, so the address stays. Changing it would send every running chat
  round the engine and break the edited ones for nothing.
- The computer is short of memory for most of the day, which is likely with 50 chats. Cheaper then watches little (level 1) and evidence comes
  slowly. The view says for what share of the requests watching was paused, so that a missing result is not read as "no effect".
- A conversation Cheaper has edited has to go round the engine: a crash, the deadline, or level 3. Its older reasoning belongs to the edited
  text, so the provider may refuse that one request. Claude Code then drops the older reasoning and repeats the request by itself (research.md,
  section 3). The user loses some seconds and that reasoning, not the work. The provider's cache of the conversation is lost too, so that
  request costs about 25 to 50 times a normal one of the same size (estimate at list prices). It is counted as a side cost, and the
  conversation is not edited again.
- About 50 chats send at the same moment. Waiting in line counts inside the one deadline (FR-022), and conversations with edits go first, so
  that none of them has to go round the engine (FR-069).
- Node is upgraded and its program file moves. The login service names one file, so the front door cannot start, while the plugin's check uses
  whatever `node` the user has. The check changes the address back and says how to repair the service. If Node is gone altogether, neither can
  run: connect says beforehand which line of the settings file to change by hand.
- The plugin is switched off or removed after connecting. Then nothing would notice a dead front door, so the front door looks for the plugin
  at its start and once an hour. When the plugin is gone, it changes the address back and says so.
- Claude Code runs in auto mode and asks whether an action is safe. That request, and the check inside ordinary requests, passes untouched
  (FR-068). The lab and the first real session both test it, because a damaged check makes Claude refuse actions.
- The gateway is shared on a network address. The front door is not used: behind it every caller looks like this computer, and local callers
  are about to need no token, so a stranger could read the user's records. Connect refuses and says why.
- A request from another tool, for another provider, while the engine is down. The front door uses the same provider table as the
  engine. If it cannot tell where the request belongs, it answers "try again shortly" and never guesses.
- The port is held by another program. Connect refuses; nothing is written.
- The settings file is missing, empty, read-only, a link, or not valid. Missing is created with one key; the rest are refused with the
  exact manual step.
- A project's own settings set a different address. That project's sessions are reported as not covered.
- The Cheaper plugin is missing, so nothing would notice a dead front door. Connect refuses and names the install command.
- The user uses a cloud provider mode, or needs a network proxy to get out. Connect checks both paths first and refuses if either fails.
- A conversation started before Cheaper was connected. It is passed on but never edited.
- The conversation is summarised or branched. It counts as a new conversation from the first changed message.
- Two sub-agents of one session run at once. They are separate conversations.
- The saved list of conversation edits is lost or was made by an older version. Edits stop for those conversations, the event is
  counted, and at most one refused request per conversation is accepted as the cost.
- The computer sleeps for hours. Rates are computed from time awake, and no limit trips because of the gap.
- The clock moves backwards. Samples keep their order and no period is negative.
- The disk is full. Requests still go through; recording stops and says so.
- Two copies of Cheaper are installed (package and desktop app). Only one front door runs, and status names it.
- A feature has a lock on a file it owns when it is switched off. It is closed within its stop time or reported.
- The user has no savings yet. While the gateway only watches, or with too few requests, the view says so. It says "costing more than it saves" only
  when there is enough data and the saving is not above zero.
- The user pays by subscription. No dollars leave the account per request, so the view leads with tokens and calls the amount "worth at list
  price".

## Requirements *(mandatory)*

Words used below. *Front door*: the small process that owns the address Claude talks to. *Engine*: the process that decides, edits and
records. *Byte-changing feature*: one that alters the text sent to the provider. *Shadow*: a feature that works out what it would do and
changes nothing. *Observe mode*: the gateway only watches (FR-012). *Save mode*: kept features act, and features on trial act in some new
conversations (FR-072).

*Full load*: 50 chats at once with their sub-agents and hooks. The 50 is the owner's figure. Request sizes, and half of all requests coming from
sub-agents, are measured (`docs/infra-savings/2026-12-21-step-one-traffic-measurement.md`). The rest is `proposed` until a recording gives better
figures: 150 answers under way at once, five requests a second (one per chat every ten seconds) for ten minutes, one moment in which all 50 send
together, and ten of the 50 chats holding a conversation that Cheaper has edited.

*Side costs*: what using Cheaper itself adds to the bill. They are its own extra model calls, cache that has to be written again because of an
edit, a model change or a broken conversation, and the text its hooks and advice add to conversations.

### Functional Requirements

#### Connecting and staying safe (US1)

- **FR-001**: One command MUST connect Claude Code and one MUST disconnect it. Running either twice changes nothing more. All other keys
  and values in the settings file stay equal, and the previous value is recorded.
- **FR-002**: Before writing anything, connect MUST prove two paths with a request that costs nothing: through the engine, and
  straight through the front door. If either fails, nothing is written.
- **FR-003**: Connect MUST refuse, change nothing and name the reason when: the settings file is not valid; another gateway's address is
  present; a cloud provider mode is set; the port belongs to another program; the plugin that checks the address is missing; the gateway is
  shared on a network address.
- **FR-004**: The front door MUST start at login, restart after a crash or when it stops answering, and exist at most once. Every way of starting
  the gateway on the user's computer, the desktop app included, MUST end in the same arrangement. The container image and a shared address keep
  the engine alone.
- **FR-005**: When the engine is stopped, starting, stuck or too slow, a request MUST go to the provider unchanged. Extra waiting: at most 50
  milliseconds when the engine is known to be down, and at most 1.1 seconds for a request it accepted but did not begin to forward.
- **FR-006**: Cheaper MUST NOT send a request a second time after the engine began forwarding it. The engine MUST claim a request before it
  forwards it, and a request the front door has taken back can no longer be claimed. The one exception is a fallback the user has set up, after
  the provider refused the request. The engine MUST NOT claim a request that it cannot send at once, for instance while all its connections to
  the provider are in use.
- **FR-007**: At each session start, prompt and failed turn the plugin MUST check that the front door answers. An open port is not an answer. If it
  does not answer, or if the provider can be reached directly but not through it, Claude's address MUST be changed back to the provider's within
  2 seconds. If the provider can be reached neither way, the computer is offline and nothing is changed. The check itself MUST take at most 100
  milliseconds when all is well. At the
  next session start, once both paths pass again, the address is set again, unless the user turned routing off. The front door MUST change the
  address back by itself when it starts and cannot serve, and when the plugin that makes this check is gone. It looks for the plugin at its
  start and once an hour.
- **FR-008**: Stop, uninstall and disconnect MUST change the address back before they stop anything.
- **FR-009**: After the user turns routing off, nothing in Cheaper may turn it on again: not an update, a login, a hook or a repair.
- **FR-010**: Status MUST list each Claude surface as covered, not covered or unknown, with the reason. It MUST give two shares of today's
  sessions that went through Cheaper: of the Claude Code sessions, and of all sessions in which the plugin ran, the desktop app's included. When
  the plugin cannot tell which app started a session, it counts as unknown. The dashboard MUST show the same. The plugin counts sessions when they
  start, which needs no routing, so this count SHOULD run before anything else is built: it shows the most that routing can reach.
- **FR-011**: The gateway MUST pass on, unchanged: provider errors, status codes, retry and rate-limit headers, streaming keep-alives, every
  `anthropic-*` header, unknown body fields, and the address query without Cheaper's own token.
- **FR-012**: In observe mode the gateway MUST NOT change any byte or the model, and MUST NOT send a paid request of its own. It records what it
  would have done, and never counts that as a saving. The first connection starts in this mode. A gateway already in use without the connect
  command keeps its present behaviour. Observe mode MUST NOT go on unnoticed. Once each feature that can be watched has been looked at on 300
  requests over at least 3 days, and at the latest after 30 days (`proposed`), the view says what was found and asks whether to save, to go on
  watching or to disconnect.
- **FR-013**: The front door MUST listen on this computer only, and MUST NOT log or store a header value, credential or message text.
- **FR-068**: Cheaper MUST NOT weaken Claude Code's own permission checks, in any mode. A request that only checks whether an action is allowed
  MUST go out unchanged, with the model Claude Code chose. The fields, header values and tool-use ids that the provider's built-in check needs
  MUST pass unchanged in both directions.
- **FR-071**: Claude's login or key MUST be passed on unchanged, and only to the provider it was sent for. No part of Cheaper may store it, log
  it or show it. A subscription login MUST NOT be used for a request Cheaper makes by itself, such as the optional triage call, token counting
  or a test.

#### Conversation safety (US1, US2)

- **FR-014**: The set of byte-changing features of a conversation, with their versions, MUST be fixed at its first request and applied the same
  way on every later request, including after a restart, a switch, a profile change, a latency trip and back-off levels 1 and 2. The only
  exceptions are requests sent straight through (FR-005, FR-022, level 3 of FR-023, whether Cheaper or the user chose it), the switch that stops
  every feature, and a request whose sender opted out. A conversation this happens to is counted as broken and is not edited again.
- **FR-015**: A conversation that already had an answer when Cheaper first saw it MUST NOT be edited.
- **FR-016**: Two agents of one session MUST be treated as two conversations.
- **FR-017**: Cheaper MUST detect a provider refusal caused by a changed conversation, count it, show it, and stop giving that conversation's
  byte-changing features to new conversations until the lab clears them. Only conversations Cheaper has edited are counted. For those that were
  never sent round the engine the count MUST be zero.
- **FR-018**: A model change inside a conversation MUST be scored with its full cost: lost cache and lost reasoning included.

#### Machine limits and back-off (US2)

- **FR-019**: The limits in the table below MUST be stored in one versioned place that every part reads, each with its source and its status:
  `owner`, `policy` (a constant already in force), `design` (a safety value that can only make Cheaper do less, in force from the start),
  `calibrated` or `proposed`. A `proposed` limit warns. It MUST NOT block, back off or decide. It becomes `calibrated` when recordings with one
  chat and at full load exist (FR-069) and the figure is written down with its source. A figure looser than the table's goes to the owner first.
- **FR-020**: Cheaper MUST sample its own waiting time, memory, CPU, disk and processes at least once a minute while the engine runs, for
  the front door, engine and helper separately and together. Hooks live too briefly to be sampled, so they report for themselves (FR-070).
- **FR-021**: Shadow and observe-only work MUST run after the request has left, off the request's path, with at most 5% of one core on average
  over ten minutes (`design`), and MUST be dropped rather than queued when it falls behind.
- **FR-022**: All work on a request before it leaves MUST share one deadline. An extra model call that helps to choose the model, and waiting in
  line for the engine or for a free connection, count inside it. When it passes, the original request is sent and the event is counted.
- **FR-023**: Cheaper MUST back off in this order: (1) stop shadow and observe-only work, and the extra model call of the optional triage mode;
  (2) give new conversations no byte-changing features; (3) pass everything straight through. Level 1 also applies when the computer reports
  memory pressure. Waiting alone MUST NOT lead to level 3: FR-022 already bounds it, and level 3 breaks every conversation with edits. Level 3
  needs an unstable engine (the restart limit), memory or CPU over a hard limit that may act, or the user's choice.
- **FR-024**: It MUST go up a level after two bad minutes in a row, or at once on a hard limit, and come down one level after ten good
  minutes. A minute is bad when a limit that may act is over its "warn" figure. For coming down, a bad minute counts as good when none of
  its limits could have caused the present level. When it has to go up again within ten minutes of coming down, the
  good time needed doubles, up to two hours.
- **FR-025**: An engine over its hard memory limit for three samples in a row MUST be replaced by a fresh one, at most once in ten minutes. The
  fresh one MUST be ready before the old one stops taking requests, so that no request goes round Cheaper because of it.
- **FR-026**: Each change of level MUST be recorded with its time, cause and figure, be visible to the user, and be overridable by the user.
- **FR-027**: Only modules of features that are switched on may load before the first request, and that MUST happen before the engine reports ready.
- **FR-028**: The recorder MUST have its own limits: at most 0.5% of one core on average and 5 MB of disk. Its history is kept up to
  400 days, as many as fit in 5 MB.
- **FR-029**: After 30 minutes without a request the engine SHOULD stop, and SHOULD start again at the next session start. Build this only if
  the measured idle memory of the engine is over 100 MB.
- **FR-069**: Every limit below MUST be tested with one chat and at full load, and both results published. At full load every request MUST
  finish. Requests of conversations with edits MUST be served first. When room runs short, for connections too, new conversations MUST go without
  edits before an edited one is sent round the engine. The memory, CPU and disk limits MUST be `calibrated` from such a run in the lab before save
  mode is offered.
- **FR-070**: Hooks run in every chat. With default settings a tool call MUST NOT start a process of Cheaper. Each hook MUST report its own time,
  CPU and peak memory when it ends. The tokens that its text adds to conversations MUST be counted as a side cost.

| Limit (whole of Cheaper) | Warn, back off | Hard limit | Source and status |
|---|---|---|---|
| Waiting added per request, 95th percentile of the last 100 requests of the last 10 minutes | 100 ms | 200 ms | `policy`: the verdict policy's and the latency budget's figures for one feature, used here for all of Cheaper. A starting point, not derived from data |
| Waiting added to any single request | none | 1,000 ms, then sent unchanged | `design` |
| Waiting per dollar saved, proven or billed | 60 s | 120 s | `proposed`; 120 s is one dollar of time at 30 dollars an hour |
| Memory, all processes together | 300 MB | 500 MB | `proposed` |
| Memory growth after warm-up, per 1,000 requests | 1 MB | 5 MB | `proposed` |
| CPU while idle (10 minutes without a request), mean, one core | 1% | 3% | `proposed` |
| CPU while busy (10 minutes with at least one), mean, one core | 15% | 40% | `proposed` |
| Working data on disk, without sealed history and program files | 100 MB | 200 MB | `proposed`, from the owner's "hundreds of megabytes" |
| Growth of temporary stores after clean-up | 0 | 1 MB per 1,000 requests | `proposed` |
| Background processes at once | 4 | 6 | `design` |
| Orphaned processes older than 60 seconds | none | 1 | `design` |
| Hook time per event, 95th percentile | 100 ms | 250 ms | `proposed` |
| Time of any single hook | none | 3,000 ms, then its child process is ended | `proposed`. The limits of 8 and 12 seconds in today's hooks stay until this is measured |
| Engine restarts in 10 minutes | 3 | 5, then pass through for one hour | `design` |

At first release, then, only waiting, processes, engine restarts and the computer's own memory warning make Cheaper do less. Memory, CPU and disk
only warn until they are `calibrated`. Whether a memory stop should act before that is open question 7.

#### Resources beside dollars (US3)

- **FR-030**: One view, on the command line and in the dashboard, MUST show waiting, memory, CPU, disk and processes beside tokens and dollars
  saved, for the same period: now, today, 7 days, 30 days. The desktop app shows the same screen. *(Changed 2026-12-24)* The
  website shows figures only to a user who turned on "Reports on the web" on that computer, which is off by default: counts, tokens, prices, tool, model, level and feature,
  as spec 008 FR-073 to FR-085 say. The website still never reads a person's computer; a program on that computer sends the counts. The machine figures of this view (waiting,
  memory, CPU, disk, processes) stay on the computer: the owner asked for savings, usage and reports only (008 FR-074, FR-077).
  *Reason*: this said that the website shows nothing, because nobody had asked for it. On 2026-12-24 the owner asked for reports that can be read online and on a phone.
- **FR-031**: Each amount MUST carry its basis, and the three are never added. *Proven*: measured with a control, a held-back group or a paired run.
  *Billed*: worked out from the usage the provider billed: the price of the model the user asked for against that of the one that answered, and the
  tokens counted as removed (FR-072), less side costs.
  *Estimated*: a feature's own estimate. Side costs MUST be shown as a line of their own. Under a subscription login the view leads with tokens
  and calls the amount "worth at list price".
- **FR-032**: The view MUST show seconds of waiting and CPU seconds per dollar saved, using only proven or billed dollars. With none, it says
  so.
- **FR-033**: The view MUST open with one sentence, chosen by the first rule that matches. Rules 2 to 7 always look at the last 30 days, whatever
  period is on the screen:
  1. a hard limit that is not `proposed` was passed in the last hour: "Slowing your machine";
  2. the gateway is in observe mode: "Watching only: the gateway changes nothing and saves nothing yet";
  3. fewer than 300 requests or 3 days of data: "Not enough data yet";
  4. a proven or billed saving exists and is at or below zero: "Costing more than it saves";
  5. only estimated savings exist: "Not proven yet";
  6. waiting per dollar saved is over its hard limit: "Saves money, but costs you more in waiting" (this only informs, so the limit may still be
     `proposed`; then the sentence says so);
  7. otherwise: "Worth it", with the basis: proven, or by the provider's bill.
- **FR-034**: Missing samples MUST be shown as missing. A period that is only partly covered says how much is covered. A request to a model that
  has no price in the table counts its tokens and is shown as "price unknown", never as zero dollars. When back-off paused the watching, the view
  says for what share of the requests.
- **FR-035**: The command MUST work when the engine is stopped, from the last saved state.

#### Scorecard and decision (US4)

- **FR-036**: Every feature in the list MUST have one scorecard row, and every row one decision. The model router, each thing the plugin does and
  Cheaper as a whole have rows too. The plugin's rows are: the routing advice with its agents, the savings line, the reminders, the guide for
  summarising a chat, and each limit it can enforce.
- **FR-037**: Each row MUST hold the figures in the table below, how each was obtained, its date, the build it was measured on, and what
  was not measured. For each dimension that failed it MUST say whether the fault can be corrected, and how. Once a saving is counted, the row MUST
  also show seconds of waiting and CPU seconds per dollar saved.
- **FR-038**: The decision MUST be worked out by rule, first match wins, in the order given under "Decision rule". Same input, same decision.
- **FR-039**: Lab evidence MAY decide safety, machine cost, reach and life cycle, and that a feature only repeats a kept one. It MUST NOT decide
  "keep", which needs real traffic that meets the verdict policy's sample sizes and step 2 of FR-072. An observe-only feature and the
  savings line remove no text: for them real traffic at step 1 (watched) is enough, and the sample sizes of a saving do not apply.
- **FR-040**: Features that work on the same text MUST be scored in families, by what each adds to those already chosen.
- **FR-041**: Each lab run MUST include planted features with known faults and one harmless one. If any planted fault is missed or the harmless one
  is flagged, the whole run is void.
- **FR-042**: A failed feature gets one repair, tested again by the same test. A second failure makes it a removal candidate. So does a fault that
  is recorded as not correctable without losing the saving, with the reason and who judged it. The owner sees the features to fix with the largest
  estimated saving first.
- **FR-043**: "Hold" MUST name what is missing and the date from which that evidence could be collected. It ends 30 days after that date. Then the
  feature is a removal candidate. The time MUST NOT run for a feature that passed the lab and was never given a trial (FR-072), and the row says so.
- **FR-044**: An observe-only feature stays only while a kept feature or a named decision reads its output and it counts as light (defined below).
- **FR-045**: The total waiting of all kept features MUST fit the budget. If not, those with the least saving per millisecond wait on hold.
- **FR-046**: Only lab conversations that are made up may be used, stored or committed. No test may open a session transcript.
- **FR-047**: The scorecard MUST NOT change the verdict policy, its version or its stored verdicts.
- **FR-072**: Evidence from real use comes in three steps, and each row MUST say which one it has reached:
  1. *Watched*: in observe mode, what the feature would have removed from real requests. This can end a feature (rule 3) but never keep a saver (FR-039: it
     is enough for an observe-only feature and the savings line).
  2. *Tried*: in save mode, and only after the user agreed, features that passed rows 1 to 11 act in a share of new conversations chosen by
     chance, those with the largest watched effect first. The provider reports only the size of what was sent. So the removed text is counted on
     the user's computer, scaled by the provider's figure for the same request, and shown with the possible error. With an API key, a sample is
     also checked with the provider's own token counting.
  3. *Compared*: the whole bill with the feature against the whole bill without it, from those conversations or from a paired run of the baseline
     protocol. With half the chats running without the feature, the verdict policy's own example shows only a difference of some 17 to 52% of the
     bill (section 8). Ten times as many chats show about a third of that. So for most single features only the paired run can give an answer.
     Until then the row says "not known yet", never "no effect". All paid comparison runs together, spec 007's included, MUST cost at most $5
     (the owner, 2026-12-24; open question 4).

  A "keep" MUST rest on step 2 at least, and MUST name its step. In the view (FR-031) the three steps count as estimated, billed and proven. In a
  feature's evidence record the first is `estimate_only` and the other two are `measured_real_traffic`. The policy's own grade `counted` means how
  often a feature acted, which is something else.
- **FR-073**: A "keep" that the owner accepts MUST reach the savings profiles: the next build changes that feature's evidence record, through the
  same review as any other change to it. Without that change a "keep" switches nothing on. A feature without a record (122 of 351 today) gets one
  first. A profile holds at most 12 features; when more are kept, the surface names those that did not fit.
- **FR-074**: The repository is public. Figures from a person's own use (how many requests, chats or tokens, when, and what they cost) MUST NOT be in
  it. They MUST stay on that person's computer, with one exception *(added 2026-12-24)*: a user who turned on "Reports on the web" sends the fields that
  008 FR-074 names to their own account, and nothing else. That consent never allows a figure in this repository. *Reason*: the owner asked on
  2026-12-24 to see savings and usage on the web and on a phone. A published scorecard gives the decision, the rule, the evidence step and lab figures, plus any percentage the owner has
  approved. What observe mode, trials and the scorecard record MUST hold no message text.

The owner's words map to the rows below like this. Performance: 4 to 6. Reliability: 2, 3 and 9. Interoperability: 10. Usability: 11. RAM, CPU, files
and processes left behind: 6, 5, 7 and 8. Starting, stopping, onboarding and off-ramping: 9. "Self manage": 7 to 9. "Know for a fact": 12 with
FR-072.

| Dimension | Pass | Not passed when | How it is measured |
|---|---|---|---|
| **1. Reach**: can it act at all? | Acts on at least one supported tool and request type | Never acts, and one missing input explains it | Lab, with a count of every reason it gave for not acting |
| **2. Safety**: does the provider accept every later request? | 0 refusals and 0 changed earlier bytes in all seven situations: next turn, restart, switch, profile change, latency trip, back-off (levels 1 and 2), two agents | Any | Lab, strict stand-in provider |
| **3. Answer quality** | No loss beyond the margin in the existing baseline protocol | Loss. A feature that drops content and was never tested has not passed, so it waits on hold | Baseline protocol, real model |
| **4. Waiting added**, 95th percentile | Under 100 ms | 100 ms or more | Lab, then real traffic |
| **5. CPU** per request, mean | At most 20 ms | Over 20 ms | Lab |
| **6. Memory** kept after 2,000 requests, and growth | At most 10 MB, and at most 0.5 MB per 1,000 | More | Lab |
| **7. Disk** | Every file is on the store list, and clean-up keeps it within its limit without the user | An unlisted file, or growth past the limit | Lab, by listing the sandbox |
| **8. Processes and threads** | None left 60 seconds after switching off | Any left | Lab |
| **9. Life cycle**: start, stop, first use, removal | Switching off returns output, memory and files to the starting point; it says whether state survives a restart | Any step missing | Lab |
| **10. Working with other tools** | Acts correctly or stands down with a reason for each supported tool and request type; no error | An error, or a damaged request | Lab, one made-up request shape per tool |
| **11. Ease of use** | Plain name and description, visible state, reason when idle, switch on both command line and dashboard (offered to users on the paid plan only, 005 FR-022) | Any missing | Static check |
| **12. Savings** | At least 0.1% of spend, lower bound above zero (the policy's price range, not a statistical bound), tokens counted, dollars with basis | Less, or not enough data | Real traffic only, by the verdict policy and FR-072 |

A feature is *light* when it adds under 20 ms (95th percentile) and under 5 ms of CPU, keeps under 1 MB, and has no store and no process.
The limits in rows 5, 6 and in this line are `proposed`. Rows 4 and 12 use the verdict policy's constants. Until the `proposed` ones are
`calibrated`, the scorecard lists every feature over them, worst first, so that nothing heavy hides behind a limit that cannot decide yet.

**Decision rule**, first match wins. A row fails only on a limit that is not `proposed`.

1. **Remove: failed repair** if any of rows 2 to 11 failed, and the fault was repaired once and failed again, or is recorded as not correctable
   (FR-042).
2. **Remove: cannot act** if row 1 shows it can never act on any supported tool, by its own code or in every lab shape, and no missing
   input explains it.
3. **Remove: no value** if it had enough *eligible* calls and even the most generous estimate is under 0.1% of spend, or it adds under 0.1%
   to its family, or the lab shows that a kept feature already removes the same text.
4. **Fix: safety** if row 2 fails.
5. **Fix: missing input** if row 1 is explained by an input Cheaper could supply.
6. **Fix: answers** if row 3 fails.
7. **Fix: machine** if any of rows 4 to 11 fails.
8. **Keep** if rows 1 to 11 pass and row 12 passes. Between 0.1% and 1% of spend it must also be light. If it is not, the decision is **fix:
   machine**, or, while the limits for "light" are `proposed`, "keep" with a warning.
9. **Hold** otherwise, with what is missing and the end date. After that date (FR-043): **remove: hold ended**.

Whatever its decision, a feature that fails row 2 is locked off until it passes. An observe-only feature skips row 12 and uses FR-044 in
place of rules 3 and 8. The plugin's rows follow the same rules, with the text they add counted as a cost. Only the savings line skips row 12,
because it is not meant to save anything. A row that cannot apply says so and counts as passed. The row for Cheaper as a whole is never a removal
candidate. "Remove" always means *candidate*: FR-061 applies.

#### Storage and processes (US6)

- **FR-048**: Each file store MUST be on one list with its owner, purpose, limit, clean-up and whether uninstall removes it. A file written outside
  the list MUST fail the tests.
- **FR-049**: Housekeeping MUST run under every way of starting the gateway, once a day, at low priority, with at most 512 MB of memory for its
  whole process. That limit is its own, beside the 500 MB for the rest of Cheaper, so it MUST wait while Cheaper is backed off or the computer
  reports memory pressure. When it has not run for seven days, the health command says so.
- **FR-050**: Sealing MUST prove that the packed history gives the same call count and the same token totals before it removes a source file.
- **FR-051**: These stores MUST gain a limit: hook session files and cursor files 7 days after last use; settings backups 7 days, but the newest
  one of each file always stays; daily price files 400 days; per-feature rows in the metrics store 400 days (`proposed`, set after their growth is
  measured), with daily totals kept.
- **FR-052**: Usage history MUST NOT be deleted automatically. A limit that the user can set is not built until the owner answers open question 5.
- **FR-053**: Each background process MUST be recorded with its role, parent, start time and longest life, and MUST end itself when its parent goes
  away. One that does not MUST be ended within 60 seconds, after its identity is checked. A process Cheaper did not start is never touched.
- **FR-054**: Each hook MUST end within its time limit, with its child processes, even when the gateway is dead.
- **FR-055**: The health command MUST list every store with size and limit and every process with age and parent.
- **FR-056**: Uninstall MUST stop every recorded process, remove every store marked for removal, and name what it leaves.

#### Profile switch (US7)

- **FR-057**: The profile MUST have an on/off switch in the dashboard, command line, desktop app and website, all reading the same state.
- **FR-058**: Off MUST keep the last choice and apply no profile. On MUST bring it back, or Balanced if there was none.
- **FR-059**: The surface MUST say how many features the profile switches on now, and why when it is none. It MUST also say that a change applies
  to new conversations. On the paid plan a feature switched on by hand stays on when the profile is off; the surface names it, with the one action that
  stops every feature. *(Changed 2026-12-24)* The free plan has no switches for single features (005 FR-022): there a stored "on" does not act and a
  stored "off" stays in force, as 008 FR-098 says. *Reason*: the owner decided that free users choose Speed, Balanced or Quality only.

#### Removal (US8)

- **FR-060**: Each removed feature MUST be named in a marker list with version, date, reason and evidence. Saved switches for it are ignored without
  an error, and the user is told once.
- **FR-061**: A removal batch MUST NOT start without the owner's recorded approval of that exact list.
- **FR-062**: History recorded under a removed feature MUST stay readable.

#### Local build (US5)

- **FR-063**: One command MUST build and start the command line tool, gateway, desktop app and website from three clean copies of the shared
  branch, with their own home folder and free ports.
- **FR-064**: It MUST stop if a copy is behind the shared branch or has local changes, unless told to go on, and then it says so in its report.
- **FR-065**: Every surface MUST show the same build identity, worked out from content and commit, not only the version number.
- **FR-066**: A list of finished work MUST name, for each piece, its thread or branch, its commit and one thing that proves it is in the build. The
  build MUST fail if one is missing. The list MUST start from every thread, branch and pull request that was meant for this build. Work that is not
  finished is finished and landed first, or the report names it with the reason, its owner and the next step.
- **FR-067**: Stopping the build MUST leave no process, port or file behind, and MUST NOT touch the installed copy or the user's settings.

### Key Entities

- **Connection**: which Claude settings were changed, the earlier value, the mode (observe or save), and whether the user turned it off.
- **Runtime state**: whether the front door and engine are up, back-off level, restarts, requests passed straight through, last error.
- **Conversation plan**: the fixed set of byte-changing features and versions for one conversation.
- **Machine limit**: name, warn value, hard value, source, status.
- **Resource sample**: time, process role, memory, CPU, waiting, disk by store.
- **Store** and **process** records: owner, limit, clean-up, life.
- **Scorecard row**: a feature, twelve dimensions, evidence step (FR-072), decision, rule, dates.
- **Trial**: which features act in which share of new conversations, from when to when, and the user's consent.
- **Finished-work item**: thread, commit, proof.
- **Removal marker**: feature, reason, evidence, approval.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In observe mode, in a scripted conversation of 100 requests with 20 forced engine failures, all 100 finish and no error is shown to
  the user. A request that the engine had not begun to forward waits at most 1.1 seconds longer. One that it had begun to forward is repeated by
  the client, which takes as long as that takes; Cheaper adds nothing to it. After the front door itself is killed, it answers again within 15
  seconds, or Claude's address is the provider's at the next prompt. No open chat loses more than the turn it was in.
- **SC-002**: After connecting, at least 95% of a day's Claude Code sessions on covered surfaces go through Cheaper without a command. The share of
  all sessions in which the plugin ran is shown beside it, whatever it is.
- **SC-003**: Cheaper adds at most 200 milliseconds for 95 in 100 requests with everything allowed in shadow, and at most 20 milliseconds with
  every feature off. The 20 milliseconds are `proposed`: nobody has measured the bare gateway yet, and the first baseline confirms or changes
  them. Both hold with one chat and at full load.
- **SC-004**: Over 2,000 requests with one chat, and in the full-load run, memory and disk stay within the table's limits, `proposed` ones included,
  and no process is left behind. A missed limit goes to the owner with its figure.
- **SC-005**: No conversation is refused by the provider because of a change Cheaper made, in the lab's seven situations and in real use. The one
  exception is a conversation that had to go round the engine (Edge Cases): at most one refused request, repaired by Claude Code and counted.
- **SC-006**: All 351 features (or the number listed on the day) have a decision, and none that cannot act is still offered to users. The table says
  how many are only on hold, and why.
- **SC-007**: The sentence of FR-033 is the first thing on the screen, visible without scrolling, and the command prints it within 2 seconds.
- **SC-008**: After 90 simulated days, working data is at most 200 MB and no call is missing from history.
- **SC-009**: The local build shows every item on the finished-work list, and its report names every thread meant for this build that is not on it.
- **SC-010**: After uninstalling, Claude works at once and nothing is left that the uninstaller did not name.
- **SC-011**: The savings called "proven" rest only on measurements with a control and on the usage the provider reported. Until such data exists
  the figure reads "not proven yet". For each feature that had a trial, the tokens it removed are a count with a stated error.
- **SC-012**: At full load, with everything allowed in shadow and ten chats already edited by a planted feature, every request finishes, none waits
  in Cheaper for more than 1.1 seconds, and none of the ten is broken. The memory and CPU of all of Cheaper's processes during that run, hooks
  included, are published.

## Acceptance criteria

Acceptance criteria are the scenarios above. Each is proven by a named test that fails before the change:

| Story | Proof |
|---|---|
| US1 | `cli/test/front_door.test.js`, `cli/test/engine_keeper.test.js`, `cli/test/connect.test.js`, `cli/test/link.test.js`, `test_transparency.py`, `test_observe_mode.py`, `test_request_scope.py`, `tests/e2e/fail-safe.spec.js` (kills each part in turn) |
| US2 | gateway tests `test_shadow_worker.py`, `test_stage_deadline.py`, `test_backoff.py`, `test_conversation_plan.py`; the 2,000-request soak; the full-load run |
| US3 | `test_resources.py`, `cli/test/resources.test.js`, `tests/e2e/resources.spec.js` |
| US4 | `scripts/scorecard/tests/`, `test_scorecard.py`; the planted-feature run |
| US5 | `scripts/local-build/test/`, and one recorded run with screenshots of all surfaces |
| US6 | `cli/test/stores.test.js`, `cli/test/processes.test.js`, the 90-day simulation |
| US7 | `cli/test/profile_dashboard.test.js`, `cli/test/profile_cmd.test.js`, `test_profiles_store.py`, desktop and website feature tests |
| US8 | `test_tombstones.py`, one approved batch |

The requirements added by the review need these tests. The tasks do not name them yet:

| Requirement | Test |
|---|---|
| FR-069, SC-012 | A full-load run beside the soak, `scripts/scorecard/tests/test_full_load.py`: ten chats with real edits, and a planted slow feature. Taking away "served first" makes it fail |
| FR-070 | `cli/test/thrift_hooks.test.js`: no process on a tool call with default settings; each hook's own report; its tokens booked as a cost |
| FR-071 | `test_transparency.py` and `cli/test/front_door.test.js`: the login leaves as it came, only to its provider; no file or log holds it; no request of Cheaper's own carries a subscription login |
| FR-072 | `cli/assets/gateway/tests/test_trials.py`: nothing acts before consent; chosen by chance at a conversation's start and never changed; the count agrees with a planted feature whose removal is known |
| FR-073 | The profile tests: an accepted "keep" switches the feature on in each allowed profile, and without the evidence record nothing changes |
| FR-074 | `scripts/scorecard/tests/test_build.py`: a made-up ledger with known counts, dates and amounts, none of which is in the published file |

## Definition of done

There are two finish lines. Work that has passed only the first is called "built, not judged on real use".

**Built**

- Every requirement above has a passing test, or is listed as not done with the reason.
- The machine limits are calibrated on at least two machines, with one chat and at full load, or still marked `proposed` and warn-only.
- The first scorecard is published in the repository with a decision for every feature (FR-074 says what it may hold), and the owner has the first
  removal list.
- One local build has been run and checked on all three surfaces.
- A running Claude Code session has left a dead front door at its next prompt without being restarted.
- One real Claude Code conversation has gone through Cheaper in observe mode, and its record was read back. In auto mode, `/status` showed the
  server's safety check as enabled before and after the first answer.
- Each source change shipped with its test and document. No production deploy or package publish was made.
- What was not verified is written down: at least the desktop app, JetBrains, SSH sessions, auto mode with a smaller model, and the machine limits
  on Windows and Linux.

**Judged on real use**, which answers the owner's first question

- Observe mode has run on real chats until it had enough data (FR-012), and the user has seen the result and chosen how to go on.
- Each feature that had a trial has a decision resting on step 2 or 3 of FR-072, or is a removal candidate.
- At least one accepted "keep" is switched on by a profile, or the scorecard says that no feature passed.
- The view has shown resources beside money during a real day with many chats at once.

## Assumptions

- The user runs Claude Code from a terminal or an editor for at least part of their work. How much happens in the desktop app is not measured.
- A running Claude Code session uses a changed address for its next request. This is not verified. Its documentation says that changed values reach
  a running session, except for parts that read them only at the start, and does not say which applies to the address. The first connect task tests
  it. If it is not so, a dead front door means restarting each open session, and the owner has to know that before connecting.
- Claude Code's own retries, up to 10 with growing pauses by its documentation, cover the seconds the front door needs to restart.
- The provider accepts edited requests that carry a subscription login. This has not been tested, so the first trial is a single conversation.
- The verdict policy's thresholds and sample sizes are used as they are. By its own words they are starting points and not derived from data. This
  work does not revisit them.
- The owner's strict floor stays: a profile switches a feature on only with real-traffic evidence.
- macOS is measured first. Linux and Windows get the same code paths, and their limits stay `proposed` until measured.

## Open questions only the owner can decide

1. **The Claude desktop app cannot be covered by a settings file.** Accept terminal and editor coverage only, or try the app's third-party
   setup, which probably gives up the subscription login? *Until decided*: not covered, and the status says so. The count in FR-010 shows how
   much this choice is worth.
2. **While Cheaper is connected, Claude Code turns off Remote Control and similar features.** Is that acceptable? *Until decided*: connect
   says it before it writes anything.
3. **Observe first, or save from the first request?** *Until decided*: observe. Later the same question comes again for trials: may features that
   passed the lab act in a share of new conversations (FR-072)? Saving also accepts this: if the engine fails while a conversation
   is being edited, one request is refused once and Claude Code repeats it without the older reasoning (Edge Cases). A change of model in
   mid-conversation loses older reasoning too (FR-018).
4. **May a small amount be spent on API keys that have a spending limit?** *Decided 2026-12-24*: a limit of at most **$5 in total** for all paid
   comparison runs, not for each. The limit is not permission to start: a run still needs its written plan, its estimate, the confirmation flag and the word that 007
   FR-028 asks for. The runner's `--cap-usd` limits one run only, so before each run the cost of earlier ones is added up, outside this repository
   (FR-074), and only the rest is passed as the cap. *The question was*: a paired run with a real model is the only way to show whether a single
   feature lowers the whole bill (FR-072), to count removed tokens exactly, and to clear features that drop content (row 3). The repository's own
   estimates are at most $0.05 for a pilot and $0.52 for a paired run, for a handful of features. Until such a run was made, those answers stay "not
   known yet".
5. **Keep usage history for ever, or set a limit?** *Until decided*: kept, packed.
6. **Are the proposed machine limits right**, once calibrated?
7. **Should a memory stop act before anything is measured?** *Until decided*: no. Memory limits only warn, and the computer's own memory warning
   stops optional work. If yes, a starting figure could be 1,000 MB for all of Cheaper (`proposed`), an eighth of an 8 GB computer.
8. **May Cheaper carry a Claude subscription login for other people?** Anthropic's gateway guide describes logins passing through a gateway. Its
   legal page limits what other companies' products may do with subscription logins. This spec takes no side; Anthropic can answer. *Until
   answered*: the connect command exists, but the installer does not offer to connect.

Approval of each removal list (FR-061) is also the owner's.

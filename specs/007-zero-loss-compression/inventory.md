# Inventory: everything in Cheaper that can lower the quality of the model's result

**Read at** commit `ee5c65a5`, 2026-12-24; corrected by the review at `472ecf2a` (the table "Outside the registry", the two rows about left-out tools, and what follows them). **For** [spec.md](spec.md), which holds the short list of what is on today.

## How this list was made

- **Enumerated, not sampled.** The gateway's own registry was loaded and every entry listed: 351 features, 332 of them connected to the request path.
  Every place outside the registry that changes a request, or tells the model how to work, was then found by reading `app.py`, `router.py`,
  `layers.py`, `more_layers.py`, `meta_gateway.py`, the plugin (`cli/assets/plugin`), and the installer (`cli/src`).
- **Probed.** Each of the 326 features that the request stage can run was switched on, one at a time, over 11 made-up request bodies. The probe recorded
  which part of the request changed. No provider was called and no transcript was read.
- **The probe has limits.** 155 features that can change content did not act on those 11 bodies. That says nothing about them: their row is
  classed from their code and description only. `dead_code`, `docstring_compress`, `resize`, `branch_prune` and `error_template` are among them. A second probe with 100 bodies in 27 growing
  conversations left 154 of 206 that neither had seen act (research R2). Task T005 gives each a case in which it must act.
- **Classed by hand-written rules**, applied by family. The class of a single row in a family was not checked by reading that module line by line.

## The classes

| Class | Meaning | Count |
|---|---|---|
| `same` | The model reads exactly the same content. Only cache marks differ. | 3 |
| `recoverable?` | Text is replaced by a pointer or a shorter layout, and the original is meant to be rebuilt from text in the same request. The question mark means that this is a claim until the proof in the spec has passed. | 58 |
| `rewritten` | Code or text is replaced by a different text with the same program result or the same meaning. The original wording is gone. | 130 |
| `lossy` | Content, comments, tool results or tools are removed. | 16 |
| `behaviour` | The content stays, but another model, effort, length or answerer is used, or the model is asked to answer differently. | 10 |
| `unknown` | Not decided: it would add stored facts from earlier in the chat. | 1 |
| `on_request` | Something is left out, the request says what, and the model can get it back. `tool_diet` moves here once its way back exists (T019). | 0 |
| `added` | Cheaper adds a text that asks for nothing less. Used only outside the registry. | 0 |
| `user_choice` | Off until a person sets it for themselves, outside the gateway. | 0 |
| `observer` | Measures or advises. By its code it returns the request unchanged; the probe saw no change from any of the 121 it could run. | 133 |

None of the 351 has a loss proof as the spec defines it.

## Outside the registry

"On" means after a plain `cheaper install`, or whenever the gateway is in use, as the row says.

| Id | What it changes | Class | On today | Evidence |
|---|---|---|---|---|
| `route.decide` | Replaces the model the user asked for with a cheaper one. Reads the last message only; does not ask whether the other model can take the request's size, effort or tools | behaviour | **On** whenever a request passes the gateway | `app.py` `messages()` and `chat_completions()`; `router.py` `decide()` |
| `route.account_map` | Picks the concrete model id for a tier from the account's model list | behaviour | **On** with `route.decide` | `app.py` `_account_model_map` |
| `route.triage` | An extra call to a cheap model picks the tier, from the first 6,000 characters of the turn | behaviour | Opt-in (`ROUTER_MODE=triage`) | `app.py` `_triage_tier` |
| `route.vendor` | Kimi, Qwen, Gemini, Grok, DeepSeek and Mistral model choice | behaviour | Opt-in (`OPENAI_COMPAT_FAMILY`) | `app.py` `chat_completions()` |
| `route.openrouter` | Model choice for OpenRouter requests | behaviour | Opt-in (vendor list or low-stakes model) | `app.py` `_provider_decision` |
| `route.meta` | Sends the request to another company's model and removes `thinking`, `reasoning` and `reasoning_effort` | behaviour and lossy | Opt-in (`ROUTER_META_UPSTREAMS`, `ROUTER_META_FALLBACK`) | `meta_gateway.py` `_STRIP_FIELDS` |
| `route.hf_cheapest` | Picks the cheapest provider for a Hugging Face model; the same model name can be served at another precision or limit | behaviour | Opt-in (`CHEAPER_HF_CHEAPEST_PROVIDER`), for Hugging Face requests | `app.py` `_provider_decision`, 2090 to 2109 |
| `route.refusal` | Cheaper's own refusal in place of the provider's answer: 410 for Kimi K2, 403 for a refused Qwen route | behaviour | With `route.vendor` | `app.py` 1861 to 1898 |
| `route.pins` | Models that an operator names for each tier, and leave to choose a dearer one (`ROUTER_MODEL_*`, `OPENAI_MODEL_*`, `*_MODEL_MAP`, `ROUTER_ALLOW_UPGRADE`) | behaviour | Opt-in. A cheaper or older model needs a record, because an operator's choice is not that of the person who sends the request. A stronger one is left alone | `app.py`, `router.py` |
| `wire.query` | The address query is lost (`?beta=true`), also with `x-router-bypass: 1` | lossy | **On** for `/v1/messages` | Observed: research R10 |
| `wire.headers` | Of a header sent twice only the last arrives | lossy | **On** | Observed: research R10; `_fwd_headers` |
| `wire.answer` | A packed answer without streaming arrives unpacked but labelled as packed; bypass and other paths hold a stream back to its end | lossy (the answer) | **On**, if the provider packs such answers | Observed with a stand-in: research R10; `_forward`, `passthrough` |
| `wire.fault` | A fault in the choice of model or a body that is no object: error 500, nothing sent | lossy | **On** | Observed: research R10 |
| `wire.reencode` | Rebuilds the whole request with a JSON library | lossy for some inputs | **On** for `/v1/messages` and `/v1/chat/completions` | Probe: a repeated key loses its first value, `1e400` becomes `Infinity` (not valid JSON), `1.10` becomes `1.1` |
| `policy.full` | Tells the model to answer in the fewest words, read line ranges and not whole files, lower effort for mechanical work, and give subtasks to Haiku or Sonnet | behaviour | **On**. The `hook` component prints the full text at session start and at **every** prompt (`cat`); the plugin prints it once per session | `router-policy.md`; `install.js` `cheaperHookCmd`, `DEFAULT_KEYS` |
| `policy.reminder` | "cheapest sufficient tier, short complete answers, diffs not rewrites" every 25 prompts | behaviour | **On** with the plugin | `thrift.js` `REMINDER` |
| `compact.guide` | Tells the summariser to drop raw tool output, file contents, logs and stack traces, and to write pointers | lossy | **On** with the plugin, unless the user typed their own instructions | `thrift.js` `COMPACT_GUIDE`. Claude Code's documentation says this text becomes the instructions for the summary |
| `compact.threshold` | Makes Claude Code, Gemini CLI or OpenCode compact earlier | user_choice (lossy) | Opt-in (`cheaper compaction --at`) | `compaction.js` |
| `hook.output_cap` | Cuts the middle out of long Bash and MCP results | user_choice (lossy) | Opt-in (`CHEAPER_TOOL_OUTPUT_CAP`) | `thrift.js` `truncateText` |
| `hook.call_cap`, `hook.session_cap` | Refuses tool calls, or a prompt, above a number the user set | user_choice | Opt-in | `thrift.js` |
| `agents.bundled` | Subagents fixed to Haiku (`effort: low`), Sonnet (`medium`) and Opus (`high`, which is below a user's `xhigh` or `max`) | behaviour | **Installed by default**, used when `policy.full` tells the model to | `cli/assets/plugin/agents/` |
| `skill.router`, `skill.thrift` | The same advice in longer form, loaded on demand | behaviour | **Installed by default** | `cli/assets/plugin/skills/` |
| `tools.host` | Switches heavy helper servers off in Claude Code, so their tools do not exist in the session | user_choice (lossy, tools) | Since `4d9df89b`: install names them and asks; Enter is no, no terminal is no. **Servers that an earlier install switched off are still off** until `cheaper tools restore` | `install.js` `askToolDiet`, `installToolDiet`; `cli/src/tool_diet.js` |
| `tagline` | Asks the model to end with the savings line; other tools are told to run a command first | added | **On** with the plugin, and for every other tool that a default install finds (`installEverywhereElse`) | `inject-tagline-cmd.js`, `tagline_install.js` |
| `rules.stop_trippin` | Adds the "verify first" rules to every tool's instruction file | added | **On**: in the default install set | `stop_trippin.js` `ruleBody` |
| `rules.thrift` | In the same file, for Codex, Cursor, Copilot, Gemini, Grok, OpenCode and Pi: fewest words, line ranges and not whole files, lower effort, smaller helpers, compact or start again | behaviour | **On**: in the default install set, read on every request of those tools, with or without the gateway | `stop_trippin.js` `thriftBody`, lines 150 to 171 |
| `nudge.compact` | Tells the user to run `/compact` or `/clear`, from 100,000 tokens and at each further step | user_choice (lossy), without saying what is lost | **On** with the plugin | `thrift.js` 366 to 369 |
| `nudge.stale`, `nudge.memory`, `nudge.unused` | Tells the user that the cache is cold, that memory files are long, or that servers and plugins are unused | user_choice, without saying what is lost | **On** with the plugin | `thrift.js` `memoryNotice`, `unusedNotice`, line 359 |

**Not found**: a stored answer given instead of asking the model. No response cache is connected. `local_test_gen` would answer locally and is not
connected. An answer is never cut in mid-stream: `terminate_shadow`, `midstream_cap` and `constrain` only watch.

**Checked**: with `x-router-bypass`, and on every path other than the two above, the gateway forwards the original **body** (`app.py` `passthrough`). **It is not an exact way through** (corrected by the review): the bypass loses the address query,
both lose all but the last of a repeated header, and both hold a streamed answer back until its end. An OpenRouter, Hugging Face or TGI request keeps its bytes unless its model is changed.

## Three gaps in the switches themselves

1. **The environment can switch on what the screen forbids.** Seven features offer only `off` and `shadow` (`max_tokens_adapt`, `midstream_cap`,
   `session_tool_share`, `tool_subset`, `prune`, `docstring_compress`, `constrain`). With their environment variable at `on`, `layer_mode` answers `on` for
   all seven (observed). Six only watch all the same (read in each module); `docstring_compress` then edits the request (read in its code at the `mode == "on"` branch; the probe
   did not make it act).
2. **"Lossless" in the profile facts means something else.** `layer_class.py` marks a layer lossless when it changes nothing or only the cache. Of its 229
   rows, 14 lack fields. 122 connected or listed features have no row at all, and `tool_diet`, the one that watches by default, is one of them.
3. **A second setting changes what a feature does.** A feature that is `on` can be widened by another variable, for example `CHEAPER_ERROR_TEMPLATE_ALLOW_THINKING`, `CHEAPER_ERROR_TEMPLATE_KEEP_NEWEST`,
   `CHEAPER_ERROR_TEMPLATE_SKIP_IS_ERROR`, `CHEAPER_SCHEMA_DELTA_SCOPE`, `CHEAPER_VAR_ELISION_KINDS`, `CHEAPER_SUBSTRING_HOIST_ZONES`, `CHEAPER_DIFF_CONTEXT_TOOLS`, `CHEAPER_ARRAY_TRUNC_TOOLS`, `CHEAPER_NONLLM_FULL_TOOLS`,
   `CHEAPER_RESIZE_KEEP_TOOLS`, `CHEAPER_TOOL_DIET_MIN_DROP`, `CHEAPER_LAYER_TRIM_MODE` and `CHEAPER_SUCCESS_BIAS_TAU` (read). A proof holds only for the values it was made with.

## Every registry entry

Columns: id, class, state today, what the probe saw, what it does (from the registry, shortened).

| Feature | Class | State | Probe | What it does |
|---|---|---|---|---|
| `budget` | behaviour | off, can be switched on | changed: user block_added_or_removed | Adds a length hint for the request's task class; it never lowers max_tokens (the provider bills the discarded turns) |
| `cascade` | behaviour | not connected | not probed | Answers with the cheap model first and re-fires one tier up when its confidence is low |
| `decompose` | behaviour | not connected | not probed | Splits an oversized single-turn request into pieces that fit a cheaper model. |
| `grok_effort` | behaviour | off, on at gateway start | not probed | On the xAI route, sets a reasoning effort when the caller wrote none |
| `local_test_gen` | behaviour | not connected | not probed | Answers one narrow kind of request (an equality assert on literals, or the boundary values of a bounded int) with locally generated text and no ... |
| `meta_fallback` | behaviour | off, on at gateway start | not probed | When an answer is quota-exhausted, overflows it to the configured Meta upstream |
| `multi_probe` | behaviour | not connected | not probed | Models what sending one request to two or three providers at once would cost |
| `quota` | behaviour | off, can be switched on | no change seen | Observer only: records what it would do when the upstream's rate-limit headroom is low (hold a background request, ask for a shorter answer, ... |
| `structured_output` | behaviour | off, can be switched on | changed: stop_sequences, user block_added_or_removed | For a caller that sends x-cheaper-structured, asks for only the JSON, XML or code block and sets one stop marker, so the reply carries no preamble ... |
| `success_bias` | behaviour | off, can be switched on | not probed | Serves a small, randomised share of eligible Claude requests one tier cheaper (sonnet to haiku in practice) and widens that share only while a ... |
| `array_trunc` | lossy | off, can be switched on | changed: user tool_result | Keeps the first and last three elements of a tool result that is one JSON array and says how many were omitted |
| `branch_prune` | lossy | off, can be switched on | no change seen | Drops runs of read-only tool rounds that nothing written later names |
| `comment_strip` | lossy | off, can be switched on | changed: user text | Python `#` comments (found with tokenize, so a `#` inside a string is never touched) are removed; a comment containing keep or essential, a ... |
| `dead_branch` | lossy | off, can be switched on | changed: user text | `if <constant false>:` with no else, and statements after an unconditional return, raise, continue or break in the same block, are deleted as ... |
| `dead_code` | lossy | off, can be switched on | no change seen | In a whole-file Python read, hides unused imports and unreachable statements from the model's copy and says so in one line; the file on disk is ... |
| `docstring_compress` | lossy | off, shadow only | no change seen | Cuts a non-essential, unmentioned Python docstring in a file read to its first sentence and leaves a marker line |
| `import_prune` | lossy | off, can be switched on | changed: user text | Top-level standard-library imports whose bound name appears nowhere in the block (as a Name or as a word in any string) are removed; third-party, ... |
| `incremental_inject` | lossy | off, can be switched on | no change seen | Replaces a large Read or Grep result with a short manifest, the same manifest on every later turn; the model fetches a part through the harness's ... |
| `nonllm_compress` | lossy | off, can be switched on | changed: user tool_result | Shortens a large text tool result once, when it first arrives, and sends the same shortened text on every later turn |
| `prompt_drop` | lossy | not connected | not probed | Library only, not callable from the request path yet: a phase-two library with no pre_forward. |
| `resize` | lossy | off, can be switched on | no change seen | Replaces old tool output with a one-line pointer, but only when that brings a call back under its model's long-context price tier and the ... |
| `rewrite` | lossy | off, can be switched on | changed: user text | A deterministic compressor over the user-visible part of a prompt; version 1, rule based. |
| `synonym_compress` | lossy | off, can be switched on | changed: user text | A curated dictionary of 40 verbose phrases (`in order to` to `to`, `due to the fact that` to `because`) applied as a final pass over prose only: ... |
| `template_select` | lossy | not connected | not probed | Library only, not callable from the request path yet: it picks a system-prompt template for the decide path. |
| `tool_diet` | lossy | default watching since `4d9df89b`, can be switched on | changed: tools | Counts the helper-server tools (Chrome DevTools, Desktop Commander, from tool_diet_registry.json) a request carries that nothing in the ... |
| `trim` | lossy | off, on at gateway start | not probed | Asks the provider to clear old tool results itself (a context_management edit); the history is never rewritten by the gateway. |
| `external_memory` | unknown | not connected | not probed | Library only, not callable from the request path yet: a per-session store with its own ingest and no mode switch. |
| `alias_control` | rewritten | off, can be switched on | no change seen | In a comment of the same python block, the full name of a module imported once as `import pkg as alias` becomes the alias (`numpy.linalg` to ... |
| `append_collapse` | rewritten | off, can be switched on | changed: user text | Three or more consecutive `.append(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `array_byteswap_collapse` | rewritten | off, can be switched on | no change seen | A run of three or more `x.byteswap()` statements becomes N mod 2 of them, only when `x` is bound once to `array.array(...)` earlier in the same block. |
| `attr_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical attribute chains (`self.config.settings.timeout`) in one straight-line run of one function body: the first copy becomes ... |
| `bool_simplify` | rewritten | off, can be switched on | changed: user text | A pure-constant boolean sub-expression (comparison, not, and/or) becomes True/False or its exact value, and a LEADING constant operand of and/or ... |
| `bytes_decode_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<bytes literal>.decode(<utf-8\|ascii\|latin-1>)` calls in a block that decode cleanly are each replaced by the str literal. |
| `bytes_split_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<bytes literal>.split(<literals>)` calls in a block are each replaced by their list of bytes literals. |
| `capitalize_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.capitalize()` calls on a str literal is folded to one literal; on a name it is only counted (no proof of idempotence). |
| `casefold_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.casefold()` calls on a str literal is folded to one literal; on a name it is only counted. |
| `center_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.center(...)` calls is folded to one literal on a literal receiver, or to one call when every link repeats the same pure ... |
| `cf_flatten` | rewritten | off, can be switched on | changed: user text | An if/elif/else chain with pure-constant conditions is flattened to what can still run: a first constant condition inlines the taken arm; ... |
| `clear_collapse` | rewritten | off, can be switched on | no change seen | Three or more `.clear()` calls on a list, with only pure additions between, become one list construction when the list is bound just before; ... |
| `concat_collapse` | rewritten | off, can be switched on | changed: user text | Adjacent str literals in a `+` chain of three or more are merged into one literal, but only when everything to their left is provably a str (a str ... |
| `const_bytearray_pack` | rewritten | off, can be switched on | no change seen | `bytearray(b"")`, `bytearray([])`, `bytearray(())` and `bytearray(0)` become `bytearray()` |
| `const_bytes_simp` | rewritten | off, can be switched on | no change seen | `bytes([104, 105])` becomes `b'hi'`, `bytes()` becomes `b''`, and two bytes literals added become one |
| `const_complex_pack` | rewritten | off, can be switched on | no change seen | `complex(1, 2)` becomes `1+2j` (the edit is parenthesised when the context needs it) |
| `const_datetime_simp` | rewritten | off, can be switched on | no change seen | `datetime(2020, 1, 2, 0, 0, 0)` becomes `datetime(2020, 1, 2)`: trailing positional arguments equal to their defaults (hour, minute, second, ... |
| `const_decimal_simp` | rewritten | off, can be switched on | no change seen | `Decimal(" +1.50 ")` becomes `Decimal("1.50")`: only surrounding whitespace and a leading plus are dropped |
| `const_dict_simplify` | rewritten | off, can be switched on | changed: user text | `dict()` becomes `{}`; a dict literal of pure constants with a repeated key keeps the key at its FIRST position with the LAST value (what building ... |
| `const_fold` | rewritten | off, can be switched on | changed: user text | A pure-constant arithmetic, string, comparison, boolean or conditional expression (const_eval: literals only, nothing that could raise) is ... |
| `const_fraction_simp` | rewritten | off, can be switched on | no change seen | `Fraction(6, 4)` becomes `Fraction(3,2)` and `Fraction(4, 2)` becomes `Fraction(2)`: lowest terms with a positive denominator |
| `const_frozenset_pack` | rewritten | off, can be switched on | no change seen | `frozenset([])`, `frozenset(())`, `frozenset({})` and `frozenset("")` become `frozenset()`; a literal of pure constants loses its repeated elements |
| `const_list_simplify` | rewritten | off, can be switched on | no change seen | `list()` becomes `[]`, `list([..])` becomes the literal itself, and `[..] + [..]` becomes one literal |
| `const_namedtuple_pack` | rewritten | off, can be switched on | no change seen | `namedtuple("P", ["x", "y"])` becomes `namedtuple("P", "x y")` |
| `const_pathlib_simp` | rewritten | off, can be switched on | no change seen | `Path("a") / "b" / "c"` becomes `Path("a/b/c")` |
| `const_prop` | rewritten | off, can be switched on | no change seen | Replaces later uses of a name assigned one literal once (WRITE_ATTEMPTS = 3 becomes 3 at each use) in Python the user pasted into a fence, in a ... |
| `const_range_pack` | rewritten | off, can be switched on | no change seen | `range(a, b, 1)` becomes `range(a, b)` and `range(0, n)` becomes `range(n)`; the defaults are 0 and 1 |
| `const_slice_pack` | rewritten | off, can be switched on | no change seen | `slice(None, 5, None)` becomes `slice(5)`; a trailing `None` step and a leading `None` start are the defaults |
| `const_tuple_pack` | rewritten | off, can be switched on | no change seen | `tuple()` becomes `()`, `tuple([..])` / `tuple((..))` becomes the tuple literal (a one-element tuple keeps its trailing comma), and `(..) + (..)` ... |
| `const_uuid_simp` | rewritten | off, can be switched on | no change seen | `UUID("urn:uuid:..")`, `UUID("{..}")` and `UUID(hex="..")` become `UUID("..")` |
| `copy_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `b = a.copy()`, `c = b.copy()`, `d = c.copy()` becomes `d = a.copy()` when the intermediate names appear nowhere else in ... |
| `count_collapse` | rewritten | off, can be switched on | no change seen | `xs.count(<literal>)` repeated three or more times (the same call) on a list bound once by a literal and never mutated is replaced by the integer |
| `counter_update_collapse` | rewritten | off, can be switched on | no change seen | Three or more `c.update(<literal>)` on a Counter fold into the final `Counter({...})` literal, or on a proven Counter into one `c.update({...})` ... |
| `deque_append_collapse` | rewritten | off, can be switched on | no change seen | Three or more `d.append(x)` on a deque fold into the final `deque([...])` literal, or on a proven deque into one `d.extend([...])`, only when shorter |
| `deque_appendleft_collapse` | rewritten | off, can be switched on | no change seen | Three or more `d.appendleft(x)` on a deque fold into the final `deque([...])` literal, or on a proven deque into one `d.extendleft([...])` (the ... |
| `deque_clear_collapse` | rewritten | off, can be switched on | no change seen | Three or more `.clear()` on a deque built by a literal fold into `d = deque()`; on a proven deque, everything before the last `.clear()` of a run ... |
| `deque_popleft_collapse` | rewritten | off, can be switched on | no change seen | Three or more `d.popleft()` statements on a deque built by a literal fold into the remaining literal, only when shorter |
| `deque_rotate_collapse` | rewritten | off, can be switched on | no change seen | Three or more `d.rotate(n)` on a deque built by a literal fold into the rotated literal, only when shorter |
| `dict_clear_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.clear(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `dict_expand` | rewritten | off, can be switched on | no change seen | A dict comprehension over a small constant source (5 items or fewer) whose key and value are pure constants is replaced by the dict literal it ... |
| `dict_get_collapse` | rewritten | off, can be switched on | no change seen | `d.get(<literal key>)` (or with a literal default) repeated three or more times (the same call) on a dict bound once by a literal and never ... |
| `dict_norm` | rewritten | off, can be switched on | changed: user text | In a dict display of 6+ entries, a repeated constant key is deduplicated the way Python does (first position, last value) when every value of that ... |
| `dict_update_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.update(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `discard_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.discard(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `endswith_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.endswith(<literals>)` calls in a block are each replaced by their `True` or `False` value. |
| `expandtabs_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.expandtabs(n)` calls is folded to one literal on a str literal, or to its first call on any receiver (the first call ... |
| `extend_iter_collapse` | rewritten | off, can be switched on | no change seen | Three or more `.extend(<literal iterable>)` on a list bound by a literal fold into the final list literal; on any proven list, three or more ... |
| `finally_simplify` | rewritten | off, can be switched on | no change seen | A finally block that is only `pass` or constant expressions runs nothing, so `try: B finally: pass` becomes B and a finally is dropped from a ... |
| `fmt_simplify` | rewritten | off, can be switched on | no change seen | A `.format(...)` or `%` call on a LITERAL template whose arguments are pure constants is replaced by the string it produces (Python's own ... |
| `for_else_const_simplify` | rewritten | off, can be switched on | no change seen | A for-else over a NON-EMPTY constant sequence (tuple/list of constants, a non-empty string, a literal non-empty range) whose body has no break ... |
| `for_else_simplify` | rewritten | off, can be switched on | no change seen | A for-else over a literal empty iterable (`()`, `[]`, `''`, `{}`) has a dead body and an else that always runs, so the whole statement becomes the ... |
| `for_range_simplify` | rewritten | off, can be switched on | changed: user text | `for i in range(<int literals>)` of at most 6 iterations is replaced by its body repeated once per value, only when the result is shorter |
| `for_seq_simplify` | rewritten | off, can be switched on | no change seen | `for x in (<=5 constants)` (a tuple or list literal of constants) is replaced by its body repeated once per item with `x` replaced by the item's ... |
| `format_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.format(...)` or `%` links over a literal template with pure-constant arguments is folded to one string literal (the ... |
| `fstring_simplify` | rewritten | off, can be switched on | no change seen | An f-string whose every interpolation is a pure constant becomes a plain string literal (`f'v{1+1}'` becomes `'v2'`) |
| `gen_expand` | rewritten | off, can be switched on | no change seen | A generator expression over a small constant source (5 elements or fewer), as the sole argument of ... |
| `if_const_simplify` | rewritten | off, can be switched on | changed: user text | A constant `if` with no else and no elif keeps its body when the test is true and disappears when it is false |
| `if_elif_simplify` | rewritten | off, can be switched on | changed: user text | In an if/elif/else chain a constant `elif` is decided: a false one is removed (what followed it takes its place), a true one becomes `else:` and ... |
| `if_else_simplify` | rewritten | off, can be switched on | changed: user text | An if-else whose condition is a pure constant (const_eval) keeps only the taken branch, dedented, and drops the if-else syntax and the untaken ... |
| `incr_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `n += <int>` / `n -= <int>` statements on one name collapse to a single `n += <sum>`, but only when the statement just ... |
| `index_collapse` | rewritten | off, can be switched on | no change seen | `xs.index(<literal>)` repeated three or more times (the same call) on a list bound once by a literal and never mutated is replaced by the integer ... |
| `insert_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.insert(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `join_collapse` | rewritten | off, can be switched on | no change seen | A nested chain of three or more `sep.join(...)` calls over str literals is folded to one literal. |
| `lambda_simplify` | rewritten | off, can be switched on | no change seen | `(lambda x, y=2: x * y + 1)(3)` is replaced by its value when the arguments, defaults and body are all pure constants (const_eval substitution), ... |
| `list_expand` | rewritten | off, can be switched on | no change seen | A list comprehension over a small constant iterable (6 elements or fewer: a tuple, list, str or builtin range) whose element expression and ... |
| `list_extend_collapse` | rewritten | off, can be switched on | no change seen | Three or more `.extend([...])` literals on a list merge into one call (or one literal when the list is bound just above), only when shorter |
| `list_pop_collapse` | rewritten | off, can be switched on | no change seen | Three or more `.pop()` / `.pop(<int>)` statements on a list bound by a literal just above fold into the remaining literal, only when shorter |
| `ljust_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.ljust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when ... |
| `loop_unroll` | rewritten | off, can be switched on | changed: user text | Rewrites a Python for-loop over a small literal range, tuple or list into its body repeated, in a python fence of an explain, summarize or review ... |
| `lower_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.lower()` calls on a str literal is folded to one literal; on a name it is only counted. |
| `lstrip_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.lstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every ... |
| `maketrans_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.translate(str.maketrans(<literals>))` calls on a str literal is folded to one literal; three or more identical ... |
| `match_const_simplify` | rewritten | off, can be switched on | no change seen | Same engine as match_simplify (one shared implementation) but it also accepts an `\|` of literal patterns such as `case 1 \| 2:` |
| `match_simplify` | rewritten | off, can be switched on | no change seen | A match statement over a pure-constant subject keeps the body of the first case whose single literal (or `_`) pattern matches with no guard or a ... |
| `memoryview_release_collapse` | rewritten | off, can be switched on | no change seen | A run of three or more `x.release()` statements keeps one, only when `x` is bound once to `memoryview(...)` earlier in the same block (release is ... |
| `method_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical calls of an allow-listed pure str-style method (`label.replace(...)`) on the same receiver in one straight-line run of one ... |
| `multiline_collapse` | rewritten | off, can be switched on | no change seen | A str literal spread over lines (implicit concatenation, or a triple-quoted string) is rewritten as one single-line literal of the identical VALUE ... |
| `num_compress` | rewritten | off, can be switched on | changed: user text | An int or float literal is rewritten as the shortest text of the identical value AND type: ints choose decimal or hex, floats plain, `.5`, `5.` or ... |
| `paren_reduce` | rewritten | off, can be switched on | changed: user text | A grouping pair of parentheses is removed only when the re-parsed text has an `ast.dump` identical to the original block, so `x = (a * b) + c` ... |
| `partial_eval` | rewritten | off, can be switched on | no change seen | Replaces pure integer-literal expressions (60 * 60 * 24 becomes 86400) in Python the user pasted into a fence, in a message that asks to explain, ... |
| `partition_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.partition(<literal>)` calls in a block are each replaced by their 3-tuple, written without spaces. |
| `path_norm` | rewritten | off, can be switched on | changed: user tool_result | Strips the leading ./ from the path field of find and grep -n output, only where the command that produced it is known |
| `pop_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.pop(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `popitem_collapse` | rewritten | off, can be switched on | no change seen | Three or more `d.popitem()` statements on a dict bound by a literal just above fold into the remaining literal (popitem is LIFO), only when shorter |
| `pure_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical calls to a pure builtin or math function on the same arguments in one straight-line run of one function body: the first ... |
| `range_unroll` | rewritten | off, can be switched on | changed: user text | `for i in range(<int literals>)` of at most 5 iterations is replaced by its body repeated once per value, only when shorter |
| `regex_simplify` | rewritten | not connected | not probed | Library only, not callable from the request path yet: a pure library with no request stage: its measured ceiling is near zero, so it has no mode ... |
| `reverse_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.reverse(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final ... |
| `rfind_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.rfind(<literals>)` calls in a block are each replaced by their integer value (negative values are ... |
| `rindex_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.rindex(<literals>)` calls in a block are each replaced by their integer value; a call that would raise is ... |
| `rjust_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.rjust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when ... |
| `rpartition_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.rpartition(<literal>)` calls in a block are each replaced by their 3-tuple, written without spaces. |
| `rsplit_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.rsplit(<literals>)` calls in a block are each replaced by their list literal, written without spaces. |
| `rstrip_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.rstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every ... |
| `set_add_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.add(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `set_clear_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.clear(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, ... |
| `set_difference_collapse` | rewritten | off, can be switched on | no change seen | Three or more `s.difference_update(..)`, `s -= {..}`, `s = s - {..}` or `s = s.difference(..)` fold into the final literal, or into one operation ... |
| `set_intersection_collapse` | rewritten | off, can be switched on | no change seen | Three or more `s.intersection_update(..)`, `s &= {..}`, `s = s & {..}` or `s = s.intersection(..)` fold into the final literal, or into one ... |
| `set_norm` | rewritten | off, can be switched on | changed: user text | Duplicate elements of a set literal in fenced Python are cut; the order is never changed. |
| `set_symdiff_collapse` | rewritten | off, can be switched on | no change seen | Three or more `s.symmetric_difference_update(..)`, `s ^= {..}`, `s = s ^ {..}` or `s = s.symmetric_difference(..)` fold into the final literal, or ... |
| `set_union_collapse` | rewritten | off, can be switched on | no change seen | Three or more `s \|= {..}`, `s = s \| {..}` or `s = s.union(<literal>)` on a set merge into one operation with the union of the operands, only ... |
| `set_update_collapse` | rewritten | off, can be switched on | no change seen | Three or more `s.update(<literal>)` statements on a set merge into one update, or into the final literal when the set is bound just above, only ... |
| `slice_simplify` | rewritten | off, can be switched on | changed: user text | `x[None:5]`, `x[1:None]`, `x[::None]` drop the None bounds (the identical slice object, so sound for any receiver) |
| `sort_collapse` | rewritten | off, can be switched on | no change seen | Three or more consecutive `.sort()` calls on a list bound by a literal become the sorted literal, only when shorter; identical `.sort(...)` ... |
| `split_collapse` | rewritten | off, can be switched on | no change seen | `"...".split(a)[i].split(b)[j].split(c)[k]` on a str literal receiver (three or more indexed links) is evaluated and replaced by the resulting ... |
| `splitlines_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.splitlines(<keepends>)` calls in a block are each replaced by their list literal; Python's own splitlines ... |
| `startswith_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.startswith(<literals>)` calls in a block are each replaced by their `True` or `False` value. |
| `string_count_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.count(<literals>)` calls in a block are each replaced by their integer value. |
| `string_index_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical `<str literal>.index(<literals>)` calls in a block are each replaced by their integer value; a call that would raise is ... |
| `string_intern` | rewritten | off, can be switched on | changed: user text | A str literal of 16+ characters used 2+ times in a python block becomes a module-level constant `_S1 = "..."` defined in the SAME block before its ... |
| `sub_collapse` | rewritten | off, can be switched on | no change seen | Three or more identical constant-index subscripts (`data["key"]`) in one straight-line run of one function body: the first copy becomes `(_sc1 := ... |
| `swapcase_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.swapcase()` calls on a str literal is folded to one literal; on a name it is only counted (swapcase twice is NOT the ... |
| `ternary_flat` | rewritten | off, can be switched on | no change seen | A conditional expression `a if c else b` whose condition is a pure constant becomes the taken branch (parenthesised when the proved edit needs it) |
| `ternary_to_if` | rewritten | off, can be switched on | no change seen | `name = a if c else b` and `return a if c else b` become an if/elif/else statement only when that text is shorter |
| `title_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.title()` calls on a str literal is folded to one literal; on a name it is only counted (no proof of idempotence). |
| `tokenizer_norm` | rewritten | off, can be switched on | no change seen | Collapses redundant whitespace in the user's own prose (never code, fences, quotes or tool results) |
| `translate_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.translate(table)` calls on a str literal, each table a dict literal or `str.maketrans(<literals>)`, is folded to one ... |
| `try_else_simplify` | rewritten | off, can be switched on | no change seen | A try whose body is only constant no-raise statements never reaches a handler, so the else always runs: the statement becomes the body followed by ... |
| `try_simplify` | rewritten | off, can be switched on | no change seen | A try-except whose body is only pass, constant expressions and constant-to-name assignments (so it cannot raise) keeps the body and drops the ... |
| `tuple_expand` | rewritten | off, can be switched on | no change seen | A tuple unpacking of up to 4 pure constants into plain names becomes `a=1;b=2;c=3` only when that is shorter (it usually is for ints and short ... |
| `tuple_unpack_elide` | rewritten | off, can be switched on | no change seen | `a, b, c = 1, 1, 1` becomes `a = b = c = 1` when the targets are plain names and every value is the same immutable literal |
| `type_strip` | rewritten | off, can be switched on | changed: user text, user tool_result | Removes `: int`-style annotations from Python that only repeat the type of a literal (`x: int = 0`) in Read listings and fenced code |
| `upper_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.upper()` calls on a str literal is folded to one literal; on a name it is only counted. |
| `while_const_simplify` | rewritten | off, can be switched on | no change seen | `while <false constant>:` never runs its body: the statement is removed, or becomes its else block when it has one |
| `while_else_simplify` | rewritten | off, can be switched on | no change seen | `while <false constant>: .. |
| `while_true_simplify` | rewritten | off, can be switched on | no change seen | `while True:` whose body ends in ONE unconditional `break`, with no other break and no continue for this loop, runs its body exactly once: the ... |
| `with_else_simplify` | rewritten | off, can be switched on | no change seen | Python has no with-else |
| `with_simplify` | rewritten | off, can be switched on | no change seen | Python has no constant context manager, so the sound form is implemented: `with nullcontext():` / `with contextlib.nullcontext():` with no `as`, ... |
| `ws_norm` | rewritten | off, can be switched on | changed: user text | In python-tagged fences, runs of blank lines collapse to one and trailing spaces are stripped, never inside a multi-line string literal (found ... |
| `zfill_collapse` | rewritten | off, can be switched on | no change seen | A chain of three or more `.zfill(n)` calls is folded to one literal on a str-literal receiver, or to the single call with the largest width on any ... |
| `add_extract` | recoverable? | off, can be switched on | no change seen | A `__add__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `ast_diff` | recoverable? | off, can be switched on | changed: user tool_result | When a model re-reads a Python file it already read in the same request, sends the changed definitions and one marker per unchanged run instead of ... |
| `boilerplate_extract` | recoverable? | off, can be switched on | changed: user text | A prose paragraph of 40+ tokens (140 chars) repeated more than twice in the system and user text of one request: the third and later copies become ... |
| `bool_extract` | recoverable? | off, can be switched on | no change seen | A `__bool__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `call_extract` | recoverable? | off, can be switched on | no change seen | A `__call__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `class_hoist` | recoverable? | off, can be switched on | no change seen | A plain class-body assignment whose whole statement repeats; only the assigned value is shortened |
| `classmethod_extract` | recoverable? | off, can be switched on | no change seen | A `@classmethod` whose definition (receiver `cls` masked) repeats across classes |
| `classprop_extract` | recoverable? | off, can be switched on | no change seen | A `@property` (also cached_property, `.setter`, `.getter`, `.deleter`) whose definition repeats across classes |
| `classstatic_extract` | recoverable? | off, can be switched on | no change seen | A class-level static member (`ClassVar[...]` annotated, `__slots__`, `__match_args__`) whose whole statement repeats across classes |
| `comment_promote` | recoverable? | off, can be switched on | no change seen | A comment carrying IMPORTANT, NOTE:, WARNING or CRITICAL repeated more than twice in the python blocks of one request keeps its first two copies; ... |
| `const_expr` | recoverable? | off, can be switched on | no change seen | A numeric constant expression of 12+ characters (`60 * 60 * 24 * 365 * 100 * ...`) seen three times in the python blocks of one request keeps ... |
| `const_table` | recoverable? | off, can be switched on | changed: user text | A literal dict/list/tuple/set of constants (24+ chars) or a long string constant (30+ chars) seen three times in the python blocks of one request ... |
| `decorator_extract` | recoverable? | off, can be switched on | no change seen | A decorator CALL with arguments (for example `@retry(times=3, delay=2.0)`) repeated identically on several functions or classes; only the argument ... |
| `del_extract` | recoverable? | off, can be switched on | no change seen | A `__del__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `delattr_extract` | recoverable? | off, can be switched on | no change seen | A `__delattr__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `deleter_extract` | recoverable? | off, can be switched on | no change seen | A `@x.deleter` accessor whose whole definition, with the class name and receiver masked, repeats across classes |
| `diff_context` | recoverable? | off, can be switched on | changed: user tool_result | A later read of a file already read in the same request is replaced by the lines that changed. |
| `dunder_extract` | recoverable? | off, can be switched on | no change seen | A any dunder no named layer owns whose whole definition, with the class name and receiver masked, repeats across classes |
| `dup_line` | recoverable? | off, can be switched on | changed: user tool_result | Collapses a run of three or more identical lines of 10 or more characters in a command's tool result to the first line plus a '[previous line ... |
| `enter_extract` | recoverable? | off, can be switched on | no change seen | A `__enter__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `entity_coref` | recoverable? | off, can be switched on | changed: user text | After one full mention in prose, a repeated file path becomes `.../basename` and a qualified dotted name `...Class.method`, only when that tail ... |
| `eq_extract` | recoverable? | off, can be switched on | changed: user text | A `__eq__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `error_template` | recoverable? | off, can be switched on | no change seen | From the third result with the same error shape in one request, replaces its text with one sentence naming the first result and the exact ... |
| `format_extract` | recoverable? | off, can be switched on | no change seen | A `__format__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `ge_extract` | recoverable? | off, can be switched on | no change seen | A `__ge__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `getattribute_extract` | recoverable? | off, can be switched on | no change seen | A `__getattribute__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `getitem_extract` | recoverable? | off, can be switched on | no change seen | A `__getitem__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `getter_extract` | recoverable? | off, can be switched on | no change seen | A `@x.getter` accessor whose whole definition, with the class name and receiver masked, repeats across classes |
| `gt_extract` | recoverable? | off, can be switched on | no change seen | A `__gt__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `hash_extract` | recoverable? | off, can be switched on | no change seen | A `__hash__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `init_extract` | recoverable? | off, can be switched on | no change seen | A `__init__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `inst_extract` | recoverable? | off, can be switched on | changed: user text | An instance method (a class-body function other than a classmethod, staticmethod, property accessor, dunder or `cls`-receiver method; other ... |
| `iter_extract` | recoverable? | off, can be switched on | no change seen | A `__iter__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `lambda_to_def` | recoverable? | off, can be switched on | no change seen | `name = lambda ...` repeated in one statement list of one scope |
| `le_extract` | recoverable? | off, can be switched on | no change seen | A `__le__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `len_extract` | recoverable? | off, can be switched on | no change seen | A `__len__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `log_extract` | recoverable? | off, can be switched on | changed: user text | A logging call statement (`logger.info(...)`, receiver name containing `log`) repeated identically; only the arguments are shortened |
| `lt_extract` | recoverable? | off, can be switched on | no change seen | A `__lt__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `magic_extract` | recoverable? | off, can be switched on | changed: user text | A dunder method (`__repr__`, `__eq__`, `__hash__`, ...) whose definition repeats across classes |
| `method_extract` | recoverable? | off, can be switched on | no change seen | The owner's `class-method` kind: a method whose first parameter is `cls` but which has no `@classmethod` (a metaclass method, `__new__`, ... |
| `ne_extract` | recoverable? | off, can be switched on | no change seen | A `__ne__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `repr_extract` | recoverable? | off, can be switched on | changed: user text | A `__repr__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `result_hash` | recoverable? | off, can be switched on | changed: user tool_result | A tool result of 100+ estimated tokens identical to an earlier result in the same request becomes a one-line back-reference to it |
| `schema_delta` | recoverable? | off, can be switched on | changed: user text, user tool_result | A JSON array of 3+ objects that mostly share the first row's keys, in one text block of 1,200+ characters, is rewritten as {"columns": [...], ... |
| `setattr_extract` | recoverable? | off, can be switched on | no change seen | A `__setattr__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `setitem_extract` | recoverable? | off, can be switched on | no change seen | A `__setitem__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `setter_extract` | recoverable? | off, can be switched on | no change seen | A `@x.setter` accessor whose whole definition, with the class name and receiver masked, repeats across classes |
| `sig_cache` | recoverable? | off, can be switched on | no change seen | A function whose parameters, defaults and return annotation equal an earlier one already sent in full: the header from `(` to the colon becomes ... |
| `static_extract` | recoverable? | off, can be switched on | changed: user text | A module-level function pasted again, unchanged, in several python blocks of the session |
| `staticmethod_extract` | recoverable? | off, can be switched on | no change seen | A `@staticmethod` whose definition repeats across classes |
| `sub_extract` | recoverable? | off, can be switched on | no change seen | A `__sub__` method whose whole definition, with the class name and receiver masked, repeats across classes |
| `substring_hoist` | recoverable? | off, can be switched on | no change seen | Replaces text a session repeats (long path prefixes, boilerplate paragraphs) with a short pointer defined once inline at its first use |
| `template_specialize` | recoverable? | off, can be switched on | changed: user text | A prose line of 60+ characters that carries filled values (a digit, a quoted string, a CamelCase name or a path) and has appeared twice in full in ... |
| `tool_result_reuse` | recoverable? | off, can be switched on | no change seen | A repeated, policy-allowed tool result is replaced by a back-reference to its earlier copy. |
| `type_cache` | recoverable? | off, can be switched on | no change seen | A type annotation of 18+ characters already sent in full once in the request: a later value-less field annotation becomes `name: .. |
| `url_short` | recoverable? | off, can be switched on | changed: user text | A URL of 40+ characters already written in full earlier in the system or user text of one request becomes `[=URL "unique head..."]`; shorter URLs, ... |
| `valid_extract` | recoverable? | off, can be switched on | no change seen | A guard `if <test>: raise X(<args>)` with no else, repeated identically; the test stays, only the raise arguments are shortened |
| `var_elision` | recoverable? | off, can be switched on | changed: user tool_result | Replaces the newest copy of a JSON dump or name = value listing that already appears in full earlier in the same request with a short pointer to ... |
| `delta` | same | off, can be switched on | changed: user text cache mark, user tool_result cache mark | Places one cache breakpoint at the end of the run of leading blocks identical to the previous call, so a client with no caching of its own pays ... |
| `hoist` | same | off, can be switched on | changed: system | From a session's second call on, marks the repeated head (tools, system prompt) for the provider's prompt cache |
| `packing` | same | not connected | not probed | Library only, not callable from the request path yet: it edits cache_control lifetimes, whose order against hoist and delta those layers own. |
| `age_compress` | observer | off, can be switched on | no change seen | ADVISORY |
| `age_density_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `arg_elide` | observer | not connected | not probed | Measures which never-used optional tool parameters could be dropped from `tools` and what that nets after the cache break it causes |
| `assert_extract` | observer | off, can be switched on | no change seen | MEASURE ONLY |
| `assert_false_remove` | observer | off, can be switched on | no change seen | MEASURE ONLY |
| `await_simplify` | observer | off, can be switched on | no change seen | MEASURE ONLY: counts `await <pure constant>` in the event detail and rewrites nothing, because awaiting a constant raises TypeError and no rewrite ... |
| `block_merge` | observer | off, can be switched on | no change seen | Measurement only: counts the tokens that shortening a repeated opening of adjacent user text blocks to a one-line reference would save |
| `budget_allocator` | observer | not connected | not probed | Library only, not callable from the request path yet: advice for other layers, no request entry. |
| `cheap_validate` | observer | not connected | not probed | Library only, not callable from the request path yet: it watches the response stream, which the request stage cannot see. |
| `cluster` | observer | off, can be switched on | no change seen | Observer only: records a text-free structural signature of each human turn and how often it recurred in another session |
| `complexity_temp` | observer | off, can be switched on | no change seen | For a low-complexity request (no code fence, under 400 characters, none of the complexity keywords) it records lowering temperature by 0.2, never ... |
| `constrain` | observer | off, shadow only | not probed | Observer only: for a request that declares a grammar (the x-cheaper-grammar header, or output_config.format), notes when the streamed JSON value ... |
| `context_pack` | observer | not connected | not probed | Library only, not callable from the request path yet: a scorer that returns a plan and records no event. |
| `cost_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `default_elide` | observer | off, can be switched on | no change seen | ADVISORY |
| `density_recency_age_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `density_recency_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `density_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `density_sum` | observer | off, can be switched on | no change seen | ADVISORY |
| `density_value_trunc` | observer | off, can be switched on | no change seen | ADVISORY |
| `dependency_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `depth_limit` | observer | off, can be switched on | no change seen | Observer only: reads the trailing tool rounds of a request, works out how far the loop has got, and scores a would-be depth ceiling against the ... |
| `early_exit` | observer | off, can be switched on | no change seen | Observer only: after two consecutive low-value agent-loop steps it records that a client could have stopped, then adds up what the loop spent ... |
| `effort_downgrade` | observer | off, can be switched on | no change seen | Advises, per request, whether a lower effort level would be safe, on the models that take a cache-safe per-message effort |
| `elision` | observer | not connected | not probed | Library only, not callable from the request path yet: an observer; the client harness runs the tools. |
| `env_collapse` | observer | not connected | not probed | Library only, not callable from the request path yet: a shadow measurement and exact-span planner with no entry point in the request path. |
| `eta_adapt` | observer | off, can be switched on | no change seen | For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from ... |
| `eviction_predict` | observer | off, can be switched on | no change seen | ADVISORY |
| `except_extract` | observer | off, can be switched on | no change seen | Counts repeated except handlers an extraction could save; shadow measurement only. |
| `field_prune` | observer | not connected | not probed | Library only, not callable from the request path yet: a library nothing calls. |
| `fieldentropy_truncate` | observer | off, can be switched on | no change seen | ADVISORY |
| `fmt_spec` | observer | off, can be switched on | no change seen | MEASURE ONLY: counts f-string format specs and `format(x, "spec")` specs repeated beyond the third time in `skipped.measured_repeat` and rewrites ... |
| `fragment_cache` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_adapt` | observer | off, can be switched on | no change seen | For a task class whose logged rate (repeat_rate) is at least 0.25 on at least 200 requests it records moving frequency_penalty by +0.2, never past 1 |
| `freq_age_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_anneal` | observer | off, can be switched on | no change seen | Once a conversation has more than 6 user turns (counted from the request body) it records moving frequency_penalty by +0.03 per further turn, ... |
| `freq_compress` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_compress2` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_density_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_recency_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_reorder2` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_tokencount_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_tokencount_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `freq_tokencount_truncate` | observer | off, can be switched on | no change seen | ADVISORY |
| `incremental_tools` | observer | off, can be switched on | no change seen | ADVISORY |
| `last_access_compress` | observer | off, can be switched on | no change seen | ADVISORY |
| `last_access_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `last_access_evict` | observer | off, can be switched on | no change seen | ADVISORY |
| `last_access_sum` | observer | off, can be switched on | no change seen | ADVISORY |
| `length_eta` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving eta_cutoff by -0.01 per further turn, never past ... |
| `length_freq` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns it records ONE step of -0.02 on frequency_penalty, never past 0 (the second, longer-session ... |
| `length_minp` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving min_p by -0.01 per further turn, never past ... |
| `length_mirostat` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving mirostat_tau by -0.1 per further turn, never ... |
| `length_mirostat_eta` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving mirostat_eta by -0.02 per further turn, never ... |
| `length_presence` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving presence_penalty by -0.02 per further turn, ... |
| `length_prior` | observer | off, can be switched on | no change seen | For a task class whose logged median output is under 120 tokens it records adding one short system note of the typical length |
| `length_temp` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns it records ONE step of -0.03 on temperature, never past 0.05 (the second, longer-session threshold). |
| `length_topa` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving top_a by -0.02 per further turn, never past 0 ... |
| `length_topk` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving top_k by -4 per further turn, never past 8 (floor). |
| `length_topp` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns it records ONE step of -0.02 on top_p, never past 0.5 (the second, longer-session threshold). |
| `length_typicalp` | observer | off, can be switched on | no change seen | Once a conversation has more than 20 user turns (counted from the request body) it records moving typical_p by -0.02 per further turn, never past ... |
| `lowdensity_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `lowfreq_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `lowtoolref_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `max_tokens_adapt` | observer | off, shadow only | no change seen | Observe-only: estimates a per-class output cap from past completions and counts how many turns it would have cut |
| `midstream_cap` | observer | off, shadow only | no change seen | Observe-only: for a tool-free, thinking-free, short-form streamed answer, records where the early-termination sentinel says the answer was already ... |
| `mirostat_eta_adapt` | observer | off, can be switched on | no change seen | For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from ... |
| `model_race` | observer | off, can be switched on | no change seen | LIBRARY + SHADOW, SEAM NOT WIRED |
| `model_switch` | observer | off, can be switched on | no change seen | Advises, per request of a keyed conversation, whether a cheaper model would repay the cache re-write a switch costs |
| `msg_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `parallelism_throttle` | observer | off, can be switched on | no change seen | Observer and advice only: counts a session's in-flight calls and records the width a budget-aware throttle would have advised |
| `pattern` | observer | off, can be switched on | no change seen | Counts, in memory only, how much of each typed turn is removable filler and how often the same core recurs |
| `pre_inject` | observer | off, can be switched on | no change seen | Observer only: predicts the model's next tool call from the request's own history and scores itself on the next request |
| `prefetch` | observer | off, can be switched on | no change seen | Observer only: records what it would predict |
| `prefetch_elide` | observer | not connected | not probed | Library only, not callable from the request path yet: a pure library with no entry. |
| `prefix_fork` | observer | off, can be switched on | no change seen | Observer only: notes when two sessions or agents send the same tools and system prompt inside the cache lifetime, and whether the provider already ... |
| `preflight_budget` | observer | off, can be switched on | no change seen | ADVISORY |
| `presence_adapt` | observer | not connected | not probed | Library only, not callable from the request path yet: it needs the family, served model and tier that only the decide path knows. |
| `presence_anneal` | observer | off, can be switched on | no change seen | Once a conversation has more than 6 user turns (counted from the request body) it records moving presence_penalty by +0.02 per further turn, never ... |
| `prompt_compress` | observer | off, can be switched on | no change seen | Scores which system-prompt segments are irrelevant to the task class; never writes the system prompt. |
| `prune` | observer | off, shadow only | no change seen | Observer only: on a request that follows a cache-cold gap it scores each earlier turn against the request and counts what it would drop, and what ... |
| `recency_freq_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `recency_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `recency_reorder2` | observer | off, can be switched on | no change seen | ADVISORY |
| `relevance_decay` | observer | not connected | not probed | Scores each old tool result and assistant note by the rounds since it was last mentioned and advises keep, compress or digest |
| `remaining_ctx_frequency` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving ... |
| `remaining_ctx_presence` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving ... |
| `remaining_ctx_repetition` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving ... |
| `remaining_ctx_topk` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving top_k by -10, ... |
| `remaining_ctx_topp` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving top_p by -0.05, ... |
| `remaining_out_frequency` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_minp` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_mirostat` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_presence` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_topa` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_topk` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_topp` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `remaining_out_typicalp` | observer | off, can be switched on | no change seen | When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is ... |
| `rep_adapt` | observer | off, can be switched on | no change seen | For a task class whose logged rate (loop_rate) is at least 0.25 on at least 200 requests it records moving repetition_penalty by +0.25, never past 1.2 |
| `repetition_freq` | observer | off, can be switched on | no change seen | For a task class whose logged repeat_rate (n-gram repetition over the recent window) is at least 0.25 on at least 200 requests it records moving ... |
| `request_collapse` | observer | off, can be switched on | no change seen | LIBRARY + SHADOW, SEAM NOT WIRED |
| `result_fingerprint` | observer | off, can be switched on | no change seen | ADVISORY |
| `session_tool_share` | observer | off, shadow only | no change seen | Observer only: counts tool results that are byte-identical to an earlier one in the same request, to size a later dedupe |
| `short_answer` | observer | off, can be switched on | no change seen | For a short single-line question classed yes_no, status or lookup, whose class has a logged short-answer success rate of at least 90 percent ... |
| `sim_merge` | observer | off, can be switched on | no change seen | ADVISORY |
| `size_sum` | observer | off, can be switched on | no change seen | ADVISORY |
| `skeleton_reuse` | observer | off, can be switched on | no change seen | ADVISORY |
| `stop_extend` | observer | off, can be switched on | no change seen | For a task class where one stop sequence ended at least 70 percent of prior answers (history kind stop_end, 200+ answers) it records appending ... |
| `stop_opt` | observer | off, can be switched on | no change seen | For a vendor with an explicitly tested entry in sampling_plan.VENDOR_STOPS (empty today) it records the extra stop sequences it would append to ... |
| `sum_trigger` | observer | off, can be switched on | no change seen | Ranks tool results and assistant text by cost per reference; advisory, shadow only. |
| `sys_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `sys_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `temp_adapt` | observer | off, can be switched on | no change seen | Plans a lower temperature for deterministic requests and records it; writes nothing without the write gate. |
| `temp_anneal` | observer | off, can be switched on | no change seen | Once a conversation has more than 6 user turns (counted from the request body) it records moving temperature by -0.02 per further turn, never past ... |
| `terminate_shadow` | observer | off, on at gateway start | not probed | Observe-only: notes when a streamed answer could have been stopped |
| `tool_batch` | observer | off, can be switched on | no change seen | ADVISORY |
| `tool_compress` | observer | off, can be switched on | no change seen | ADVISORY |
| `tool_density_age_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `tool_subset` | observer | off, shadow only | no change seen | Observer only: decides which tools it would keep and what dropping the rest would be worth net of the cache break a change causes |
| `toolerror_cache` | observer | off, can be switched on | no change seen | MEASURE ONLY |
| `toolref_compress` | observer | off, can be switched on | no change seen | ADVISORY |
| `toolref_reorder` | observer | off, can be switched on | no change seen | ADVISORY |
| `toolref_trunc` | observer | off, can be switched on | no change seen | ADVISORY |
| `topa_adapt` | observer | off, can be switched on | no change seen | For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from ... |
| `topk_adapt` | observer | off, can be switched on | no change seen | For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from ... |
| `topk_anneal` | observer | off, can be switched on | no change seen | Once a conversation has more than 6 user turns (counted from the request body) it records moving top_k by -5 per further turn, never past 10. |
| `topp_adapt` | observer | off, can be switched on | no change seen | Shadow-only planner for a lowered top_p on deterministic requests |
| `topp_anneal` | observer | off, can be switched on | no change seen | Once a conversation has more than 6 user turns (counted from the request body) it records moving top_p by -0.01 per further turn, never past 0.6. |
| `typicalp_adapt` | observer | off, can be switched on | no change seen | For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from ... |
| `unusedfield_drop` | observer | off, can be switched on | no change seen | ADVISORY |
| `window_slide` | observer | off, can be switched on | no change seen | ADVISORY |
| `zero_ref_drop` | observer | off, can be switched on | no change seen | ADVISORY |

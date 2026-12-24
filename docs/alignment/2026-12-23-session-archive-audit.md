# Session archive audit (2026-12-23)

Audit of the Cheaper sessions on the current account before archiving. Six read-only subagents read each work thread and checked `origin/dev` at `161ef846`; the 12 watchdog runs were read by tail. Most child threads were read from their last 10 to 40 messages only, so **DONE means the work is on `origin/dev` (or the thread was never given work), not that every message was read, and not that tests passed**.

Why it exists: transcripts get cleaned up (one already was), so the open items are recorded here. Archiving is reversible (`unarchive_session`). No source changed, so no test change; affects only this record.

Counts: DONE: 121, DONE (watchdog run): 12, DONE, not archived: 4, HOLD: 14, OPEN: 6.

## Held or open

| Verdict | Session | Title | What is open |
|---|---|---|---|
| HOLD | `local_3332ae42-944a-4f47-bb59-1c14347f0239` | Layer: incremental tool-result injection | Uncommitted seam in .claude/worktrees/layer-incremental-tools-add073. |
| DONE, not archived | `local_f13dfe02-4509-47d8-9a78-86e8a755c540` | Six net-new token-saving layers | child be409256 is open |
| OPEN | `local_aa92aba1-ce56-4ffb-afe9-cbd024e91132` | Six token-saving infrastructure layers | Transcript was cleaned up; cannot be verified. |
| HOLD | `local_95d03b10-900e-40a1-9923-a9da64d94c5b` | Cheaper: default-on tool diet | Tool diet landed (8f62a4e1) but is off by default; the owner asked in the b2b07f1b thread for default-on. Owner call. |
| HOLD | `local_b2b07f1b-965f-41f6-955f-f772b226f951` | Take a look at the existing | Owner actions: Desktop Commander app plugin; may the watchdog merge PRs; user-level start gate; may it stop idle sessions. |
| OPEN | `local_6db01878-0661-4415-a6e9-6a52c740453f` | Layer: external conversation-state memory | external_memory has code and tests on dev, no lane doc found. |
| HOLD | `local_07a5167d-2afc-4722-8585-868212c21ee2` | Six token-saving layers spec | Card task_fa3eb08e: app.py:1226/1824/2185 read only x-session-id, which Claude Code does not send (read, not run live). |
| OPEN | `local_be409256-3608-45a7-a332-0858e33e1931` | Layer 6: quota- and waste-aware scheduler | quota handler seam patch committed, not applied to app.py. |
| HOLD | `local_bdd501d8-9ca5-4f3b-965a-874c3d51da07` | Six token-saving layers spec | Prompt-derived memos on disk; temp_adapt on code; pointer-mechanism ownership; stage order. |
| HOLD | `local_9d8b8a57-9b66-4386-9782-633d1731849c` | Layer: local test-case generation (phase two) | local_test_gen held: apply the local-answer hook? model id, usage, valuation, hook placement, reply shape. |
| HOLD | `local_63c943dd-0a54-401c-9b65-2360b226ad31` | Six token-saving infrastructure layers spec | Should metrics.py get an output-token price class? |
| HOLD | `local_5821758c-83e4-4ffd-b6eb-6a2b385e570b` | Six token-saving infrastructure layers spec | Unanswered owner questions: may prompts/originals be written to disk; who owns the shared sampling-field writer; add the app.py patch for live presence_adapt shadow measurement? |
| HOLD | `local_76047597-43a6-463f-9fb8-881050865d91` | Six token-saving layers spec | Delete local branch backup-pop-prerebase-rewritten (needs branch -D)? |
| HOLD | `local_04be30f2-f9d9-4c2f-9021-d64c4ea28279` | Layer: cost-aware prompt-template selection | Apply seam patch; 5% success rule; evidence floors; variant approval; success label. |
| HOLD | `local_2c086a4e-1c48-49f7-92be-7d50c7d51959` | Layer: adaptive parallelism throttling (phase two) | Should a client send x-session-id? |
| OPEN | `local_c94ae174-9c15-4531-9d22-a02aa9a7c97f` | Layer 5: preflight_budget (token pre-flight, phase two) | preflight_budget calibration step (doc and script) not found on any ref. |
| HOLD | `local_07fdaec4-e8cd-4c29-b914-323ef9756533` | Layer 6: success-rate-driven model preference | Uncommitted success-bias-patch worktree; decide-path owner call. |
| OPEN | `local_9b6bed50-3a06-4529-8d62-637ad51c4133` | Layer 3: cheap-model validation and early stop | cheap_validate (held, unwired) has no behaviour test. |
| HOLD | `local_68efda1e-d428-4aa7-a572-48e45f5683b5` | Layer 2: intra-session tool-result sharing | Optional transcript counting pass never authorized or run. |
| OPEN | `local_69ec9303-9986-4d04-9e54-1f1c68e670b9` | Token-saving layers spec | Parent of 9b6bed50: cheap_validate has no behaviour test. |
| DONE, not archived | `local_890913b7-f48c-43aa-b107-45351719dccd` | Six token-saving layers spec for cheaper | children 9d8b8a57, 2c086a4e are on hold |
| DONE, not archived | `local_1c85dd37-ff07-4743-b608-5074b1258e5c` | Six token-saving layers spec | children 07fdaec4, 68efda1e are on hold |
| DONE, not archived | `local_9755c9e7-0b55-4108-8033-1fb571ce1e16` | Six token-saving layers spec | child c94ae174 is open |
| HOLD | `local_aab056c2-ff21-45e3-b9ab-782348cde50b` | Six token-saving layers spec | app.py seam route and whether derived prompt text may be stored on disk. |

## Archive result (read back with `list_sessions include_archived`)

Of 157 sessions: 116 archived, 41 not archived. Not archived = held, open, their dispatchers, and the 17 finished ones below, which the app refused twice as still having live work. Archive those from the sidebar.

Five of the refused dispatchers show "needs input". Their question is only how to start layer lanes past the memory gate; the all-layers ledger on `origin/dev` shows 186 layers built and none missing across 31 specs, so it no longer applies (the flagged sampling layers are shadow-first: they record, per their own docstrings).

| Refused session | Title |
|---|---|
| `local_dae0e8a6-21df-4bd1-ab0b-9718514cc7c1` | Six token-saving infrastructure layers spec |
| `local_7e44f5e8-8906-4b26-aa85-43121241ae9a` | Token-saving layers spec |
| `local_91d253c8-8fff-43df-8013-9660c30da31c` | Token-saving infrastructure layers spec |
| `local_8053637a-af9b-4eb4-85c5-39b956669cde` | Token-saving layers spec |
| `local_3f9b19c2-4f2b-4e46-a571-ca4f0f525bcc` | Join collapsing and eta-cutoff layers |
| `local_18f90a83-6375-44a3-8dbf-08b6b232b2b8` | Six token-saving infrastructure layers spec |
| `local_6f071c3a-6b6d-424c-ba0b-10f716f795aa` | Six token-saving infrastructure layers spec |
| `local_58a28e6f-3945-453a-ba6b-484b1a301a18` | Token-saving layers spec |
| `local_542780cc-6735-42e7-849d-487878cffc20` | Six token-saving layers spec |
| `local_effc335b-c6db-4c4e-828c-a733599ed3e7` | Token-saving layers spec for cheaper |
| `local_08cc6480-fdbf-4adb-8f87-7b4cd3929fc0` | Six token-saving layers spec |
| `local_2f2ba86e-4053-43d4-8715-98a1e0c42eb2` | Six unique token-saving layers spec |
| `local_c4908f06-7964-4227-9dea-eef4ac507025` | Layer: fmt_spec (dict-update set, 2 of 6) |
| `local_4c203474-e92e-42f5-9ed8-4f026d9a306b` | Layer: dict_update_collapse (dict-update set, 1 of 6) |
| `local_d5bb65c1-fcc1-4358-8110-8bc77a1a77ae` | Layer: set_add_collapse (dict-update set, 4 of 6) |
| `local_2c6e411d-5b19-4f90-b8fc-ec170a3835ea` | Layer: complexity_temp (dict-update set, 5 of 6) |
| `local_eee1f874-c031-44d9-9048-dee2ebcedd47` | Layer: presence_anneal (dict-update set, 3 of 6) |

Also: PRs #29, #37 and #96 are merged, and the `context_pack` reference commit `9372243` is on `origin/dev`.

## Other loose ends

- At 06:24Z on 2026-12-24 the watchdog had restarted three open sessions (9b6bed50, be409256, 6db01878); they were working when this was recorded, so their rows above may be out of date.
- Recovery ledger: five CI tests failing at `f711a0e9` (one `skeleton_measure`, four latency budgets).
- `relevance_decay.py:37` hard-codes cache read/write at 0.1 and 1.25; a lane reported newer prices are lower (not checked).
- Three finished handoffs are untracked in `beladed-workspace-docs/handoffs/` (set-norm, session-memory-budget, dict-update dispatch).
- `dead_code`: a lane reported its draft strips a `yield` that follows a `return` (not tested by me).
- Three watchdog sessions newer than this baseline (85a65373, e4e68c06, 9a57baea) are not counted above.
- The cheaper-app watchdog (every 30 min, resume mode) does not see archived sessions, but it can still message held sessions that read as stopped, including 3332ae42 with its uncommitted seam.

## Finished

| Session | Title |
|---|---|
| `local_35ed2a67-688d-4e04-bccc-9db179e619f1` | Cheaper web thread watchdog |
| `local_9a2e541d-3ddd-44e7-b6d4-40bfe202b33a` | Cheaper app thread watchdog |
| `local_b0be29c7-6b8a-4ff7-be0f-8757c18d0a9c` | Cheaper desktop thread watchdog |
| `local_3c9eaffb-8097-4a1e-a51c-adb1f36c68b4` | Layer 3: prompt skeleton reuse |
| `local_9d8403eb-6620-4ec2-be7f-1bedcf2ae7f4` | Layer 6: schema_delta (incremental schema inference) |
| `local_6ebdcdc7-9419-42ee-bbf3-6120699694ef` | Cheaper app thread watchdog |
| `local_b7bb9775-70e3-4edf-b8dd-65419087694e` | Six token-saving layers spec |
| `local_40484282-e082-477e-8675-3aba4910442d` | Cheaper desktop thread watchdog |
| `local_2048fd7a-cd05-4320-80fe-0e70cc5309ca` | Cheaper web thread watchdog |
| `local_dae0e8a6-21df-4bd1-ab0b-9718514cc7c1` | Six token-saving infrastructure layers spec |
| `local_1ce52c57-653a-4c22-9d18-7c297e98fa34` | Layer: path_norm (multi-line set) |
| `local_2988105e-6e24-43e7-a592-e6f86600f9b1` | Layer: adaptive structured-output forcing |
| `local_27620c8d-7b6a-4b4c-83df-0a5be5674f02` | Layer 4: branch_prune (abandoned branches) |
| `local_86c05ab5-09b9-4c00-824e-4f6b2ad61286` | Layer: try_simplify (dict-update set, 6 of 6) |
| `local_9fab4ee9-fec7-4375-8c78-a4ea0f64b63a` | Six token-saving layers spec |
| `local_3ba13a95-291a-42fd-8582-17dee4a137f9` | finally_simplify: step zero, count constant finally |
| `local_3918f8dc-df45-4b15-83d6-763e73faef07` | Layer 4: non-LLM tool-output compression |
| `local_d5b71b7f-2adf-4b86-8f2a-86112c39b1f8` | Layer 5: cross-session pattern cache (phase 2) |
| `local_7e44f5e8-8906-4b26-aa85-43121241ae9a` | Token-saving layers spec |
| `local_5f57a2c5-51f7-4e0c-aab1-f08b14500372` | Layer: topp_adapt (multi-line set) |
| `local_3bf232d6-e761-4813-a955-cc36e24615fa` | Show the six new layers' savings in tagline and dashboard |
| `local_001e8471-b34d-4d84-b7fd-779fba4da592` | Intern set: template_specialize layer |
| `local_b6ce169f-c239-4f3c-adb1-ff48db6d203c` | format_collapse: step zero, measure chains |
| `local_91d253c8-8fff-43df-8013-9660c30da31c` | Token-saving infrastructure layers spec |
| `local_f35b1c3e-adcf-410c-993f-c7ed61ffb170` | incr_collapse: step zero, count increment runs |
| `local_d0112696-6fb9-4e0b-89c6-dbb4ab604879` | Layer: block_merge (multi-line set, phase two) |
| `local_c731d386-25e5-456f-884a-687c73033335` | Intern set: effort_downgrade layer |
| `local_9707c158-5cd5-4ad1-9338-4af2e639a8db` | Intern set: prefetch_elide layer (phase two) |
| `local_6fb833da-fab4-4e08-86cf-66734ba9be7c` | Six token-saving layers spec |
| `local_2e0c0f2b-d4cf-4da6-b1ef-2329a1549014` | Layer 2: local constrained decoding |
| `local_608ea85d-4013-4618-8b7b-9ac7b1ba896a` | AST diff minimization layer (ast_diff) |
| `local_ddeed4cc-4c1b-4e35-8089-53a2ad9d4d73` | Layer: error_template (multi-line set) |
| `local_a109910a-310b-4a4f-859f-87b880e605ed` | Layer: semantic tool-result reuse (phase two) |
| `local_8053637a-af9b-4eb4-85c5-39b956669cde` | Token-saving layers spec |
| `local_4f98d8a4-5229-4bc9-8a3b-55da275ec90f` | Layer: provider-specific prompt packing (phase two) |
| `local_37a5bf23-378c-4b5e-991d-db4573477f18` | Layer 3: importance-weighted history prune |
| `local_32c52e0a-870b-40cf-a2f7-4008b7ab2515` | Layer: tokenizer-aware text normalization (phase one-b) |
| `local_b7fdfcb8-76a5-4269-a78a-d69623d8ba5f` | Layer: docstring and comment compression (phase one) |
| `local_626705cf-bc23-4c7f-9b6a-6a015f0ecad3` | Cheaper app thread watchdog |
| `local_6cb9ec8f-b4fe-4626-8182-35096790a128` | Layer: dup_line (constprop set) |
| `local_f001b8e0-d5e9-4bed-9c82-bdcafabeae57` | Layer 2: depth_limit (adaptive tool depth) |
| `local_b88d16f3-1b64-4fee-b23b-1e359f212b10` | const_table: session constant table extraction |
| `local_14c3777c-5893-484d-aefd-71c605e4b65f` | Layer: unchanged-variable elision (phase one-b) |
| `local_d1e80ceb-2858-431e-9708-e285384aea68` | Layer 1: local query rewrite (phase 1) |
| `local_56494d89-18ad-4498-a8da-2c2bb994a1b2` | Watchdog: land-and-archive loop |
| `local_fd1311dd-4fcd-43c3-a7f8-cbbb10c91cdc` | Cheaper desktop thread watchdog |
| `local_53d798d1-b811-4d7e-972d-3980afebc047` | Cheaper web thread watchdog |
| `local_e2d72f92-e3ce-4d6b-83d4-48280836a351` | Layer 1 loop_unroll (fragment set) |
| `local_de01e563-88bd-4256-bae1-422dc3a58d10` | Layer 1: dead_branch (control-flow elimination) |
| `local_3f9b19c2-4f2b-4e46-a571-ca4f0f525bcc` | Join collapsing and eta-cutoff layers |
| `local_e72291c2-f9b0-472b-b2de-8748c1e53559` | Layer 6: early_exit (phase two, shadow only) |
| `local_18f90a83-6375-44a3-8dbf-08b6b232b2b8` | Six token-saving infrastructure layers spec |
| `local_6534cbba-a6bf-44df-9741-d39a82b00397` | Six unique token-saving layers spec |
| `local_8461307c-a26b-4885-adf9-fec2b20d6443` | type_cache: in-request type-annotation labels |
| `local_95f08401-ac88-4a68-bebb-b18b4eab05fa` | url_short: long-URL shortening on the shared table |
| `local_2f871cbd-8bf2-4ec4-8bc3-f16f97f71a96` | Array truncation layer (array_trunc) |
| `local_6f071c3a-6b6d-424c-ba0b-10f716f795aa` | Six token-saving infrastructure layers spec |
| `local_5a1c5732-18aa-4ad7-9a18-cb34609b60f9` | Multi-provider parallel probe, phase two (multi_probe) |
| `local_e3a2c899-ffe6-4dfc-8aa5-f293efa2ba56` | Layer 3: prefix_fork (phase two, shadow only) |
| `local_718a342b-f242-4985-a6d5-28558cebb36d` | # Spec: Six Unique Token-Saving Layers |
| `local_58a28e6f-3945-453a-ba6b-484b1a301a18` | Token-saving layers spec |
| `local_11a2e258-5c7e-42dd-b122-170610797510` | Per-layer savings in peek tagline and dashboard |
| `local_d2cd089e-7809-41e1-96e7-2faeb92d6348` | # Spec: Six Unique Token-Saving Layers |
| `local_19dd1e3a-543e-4d13-a792-30d05cc13331` | arg_elide: tool-argument elision (phase two feasibility) |
| `local_a12d9d4e-d1ec-43ee-9dcd-94f47150f6d8` | Token-saving layers spec |
| `local_542780cc-6735-42e7-849d-487878cffc20` | Six token-saving layers spec |
| `local_cdc14b34-efde-4ab1-a33e-e324a7e8376a` | # Spec: Six Unique Token-Saving Layers |
| `local_ea6ab6a7-1a86-4fa2-aacd-94cf8a66d7fb` | Six token-saving infrastructure layers |
| `local_bf50efaa-af9a-4268-8846-1be26cddf63a` | Cheaper app thread watchdog |
| `local_1960a9fc-cfab-4aa1-bc5f-ffce10223c83` | Layer 6: slice_simplify, default slice bounds |
| `local_5460a5f9-1cae-45c4-b46d-b3d389b17c96` | Layer 3: presence_adapt, presence-penalty feasibility |
| `local_5670e881-3e69-4971-b7f1-9f253983a375` | Cheaper desktop thread watchdog |
| `local_01cfca47-d521-4a11-b68f-9e595f51d11c` | Cheaper web thread watchdog |
| `local_2834ac77-0d28-4876-b1d8-cc6d7460c644` | Layer 5: field_prune, unused tool-result fields |
| `local_18cea2a8-aa89-402d-9155-0c9a0874c87f` | Layer 4: env_collapse, repeated variable lookups |
| `local_4e111775-acd1-4264-9a01-a593c70ccc7a` | Layer 1: set_norm, set literal dedupe and sort |
| `local_972ca750-3801-4739-95fa-2362731af1e3` | Layer 6 model_switch (fragment set) |
| `local_2ea6655f-7957-401a-8aaa-822539274ea8` | Layer 2: except_extract, repeated exception handlers |
| `local_fbab55b7-40e3-470e-899a-d34dcfe11f8c` | Layer: diff_context (import-prune set) |
| `local_91aae2ea-3195-4127-b010-e35cb055e549` | Layer: const_prop (constprop set) |
| `local_39bff5f3-d84c-4a4e-8fb6-4579e6f9e4fc` | Layer 2 fragment_cache (fragment set) |
| `local_ce11104f-8cfa-48fa-8ffd-59f5e04cfc48` | Layer 3 temp_adapt (fragment set) |
| `local_1fc37ceb-4058-40b6-aea5-5e7553ed5d40` | split_collapse: string-split chain collapsing |
| `local_f0188d6f-b61c-4e16-8df2-51690624a640` | pop_collapse: dict-pop sequence collapsing |
| `local_45b75ccc-134b-43a1-b491-b7cecde8ed93` | Layer: multiline_collapse (multi-line set) |
| `local_99b4663d-bc7e-4018-bde9-c8afbfd2804a` | Layer 5 boilerplate_extract (fragment set) |
| `local_72838d3a-83e3-442f-aad7-3b941de21cd9` | Layer 4 ws_norm (fragment set) |
| `local_e30dacb9-c9db-475c-943b-ddf7db7d3f62` | typicalp_adapt: typical-p reduction, phase two |
| `local_97eeb197-d624-4ffe-8464-259138312650` | Comment promotion layer (comment_promote) |
| `local_7fdd8626-7aae-4173-aff3-a3bc0df708b9` | Layer: type-inference annotation stripping (phase one) |
| `local_42b4d22f-820e-493a-9e7d-d84dc3e67030` | Predictive tool-result pre-injection, phase two (pre_inject) |
| `local_16ac04b4-6976-4cf5-a9e5-897e873cfc6f` | Layer 1: marginal-cost context resize |
| `local_409b3949-9d82-4e44-9928-39779cc47aba` | regex_simplify: shorten regexes, proven equivalent |
| `local_0203184f-5f05-4b26-b545-2fc99cfc1f20` | alias_control: import-alias expansion control |
| `local_92bb5367-2210-47ae-8816-7139318c9538` | Session-wide common-substring hoisting (substring_hoist) |
| `local_3d3c040a-6d4f-4aef-85dd-83d8ff79f235` | Intern set: cf_flatten layer |
| `local_3151b57e-c49a-40d7-b2f0-d9847589ff65` | Layer 3: entity_coref (cross-turn aliases) |
| `local_69d2ba49-fd06-497c-b7f2-23afa358e6aa` | Layer 6: cheap-signal clustering for prompt reuse |
| `local_5c6f550b-5f53-46f6-a243-3e19e8bc34dc` | Layer 1: partial_eval (code folding) |
| `local_83eb40b1-93b1-4860-ad97-a5bb10672d82` | Intern set: num_compress layer |
| `local_e9f188c2-222a-4a63-b0da-ae08c762ed99` | Layer: import_prune (import-prune set) |
| `local_5bbd6fdb-e9b8-4d66-a648-928d96a18860` | Layer 4: model racing, cost model first (phase 2) |
| `local_877f9fc5-fe57-4cd8-a0fe-abe75e402ec2` | Layer 5: session token-budget allocator |
| `local_61879b3f-f99e-4f9a-a45d-c36522ad2ae8` | Layer: stop_opt (import-prune set) |
| `local_13c1181f-5d64-4e42-b462-d9798f9a9c14` | Layer 4: comment_strip (lexer-based comment removal) |
| `local_84856826-dce9-49bb-b988-ec5cc7c1e0d9` | Dead-code and unused-import stripping (dead_code) |
| `local_513f362f-beec-42aa-9cfb-7381f8130bb4` | Layer 4: predictive tool-call elision |
| `local_579c93ab-5d79-414e-92b3-624d3bce22e8` | Layer: eviction_predict (constprop set, phase 2) |
| `local_f97605da-16ad-49d7-8611-da98c94643f5` | length_prior: learned output-length prior per task class |
| `local_21e39913-0250-452e-ad63-a99586125348` | Layer: max_tokens_adapt (constprop set) |
| `local_065be9a0-6c5c-4d01-bb83-c9c6f9a022ef` | Layer 5: short_answer (measure first) |
| `local_d35220a3-b307-428e-9d64-82b1aa4be944` | Intern set: string_intern layer |
| `local_77a2e7ce-aa33-4e17-8213-e634c2e4891d` | Layer: bool_simplify (multi-line set) |
| `local_f89fbb7b-3ad6-442a-bf69-f6d1252dcef0` | Adaptive context relevance decay (relevance_decay) |
| `local_95190dae-0b9f-4d6f-a9a9-cc44096c1d0d` | Layer: context_pack (import-prune set) |
| `local_12cc7fe7-e4fe-48c2-8bb9-3731096c8ccc` | Layer: try_simplify (dict-update set, 6 of 6) |
| `local_286ac5fb-0673-4b5a-baba-b2dd41152eac` | Layer: set_add_collapse (dict-update set, 4 of 6) |
| `local_f2189db8-26ae-48f5-8320-bf4255c5c377` | Layer: dict_update_collapse (dict-update set, 1 of 6) |
| `local_3b11c602-07a3-4337-97cb-35545f9ecbf9` | Layer: complexity_temp (dict-update set, 5 of 6) |
| `local_1ec0a6b5-fb9e-4bd8-9b45-626ff959034a` | Layer: presence_anneal (dict-update set, 3 of 6) |
| `local_ed163b57-cdc0-4a9a-9b1f-40319f6f357c` | Layer: fmt_spec (dict-update set, 2 of 6) |
| `local_484a3dff-40b4-454e-a2e8-2319604eb318` | Layer 1: mid-stream output capping |
| `local_effc335b-c6db-4c4e-828c-a733599ed3e7` | Token-saving layers spec for cheaper |
| `local_08cc6480-fdbf-4adb-8f87-7b4cd3929fc0` | Six token-saving layers spec |
| `local_2f2ba86e-4053-43d4-8715-98a1e0c42eb2` | Six unique token-saving layers spec |
| `local_890edcb1-5891-4da4-9599-24ef79a0836a` | Layer 2: synonym_compress (phrase compression) |
| `local_c4908f06-7964-4227-9dea-eef4ac507025` | Layer: fmt_spec (dict-update set, 2 of 6) |
| `local_4c203474-e92e-42f5-9ed8-4f026d9a306b` | Layer: dict_update_collapse (dict-update set, 1 of 6) |
| `local_d5bb65c1-fcc1-4358-8110-8bc77a1a77ae` | Layer: set_add_collapse (dict-update set, 4 of 6) |
| `local_2c6e411d-5b19-4f90-b8fc-ec170a3835ea` | Layer: complexity_temp (dict-update set, 5 of 6) |
| `local_eee1f874-c031-44d9-9048-dee2ebcedd47` | Layer: presence_anneal (dict-update set, 3 of 6) |
| `local_d63e6265-70f0-4ca4-a44f-5d1b4484c282` | Layer 5: identical-request collapsing |
| `local_88db429b-bbc4-4b36-b0a0-0129a079c57f` | Cheaper: remove idle worktrees |

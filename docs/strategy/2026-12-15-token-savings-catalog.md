# Ways to spend fewer tokens and less money: the full catalog

Date: 2026-12-15. This is a brainstorm list, not a measured ranking. Each entry names one way an AI coding
workflow can spend fewer tokens or fewer dollars, and where it could live: in the **gateway**, the **CLI**, the
**harness**, or the user's **habits**.

Cheaper's core today is model routing (section 1) plus reporting what was saved (section 10). Whether Cheaper
already covers any other item has **not been checked**. That audit is the next step before this list becomes a
backlog.

Rough weights: output tokens usually cost about 5x input tokens, cache reads about 0.1x, and batch jobs about 0.5x.

## 1. Choose a cheaper model (routing)

1. Route each request to the cheapest model that can handle it: Haiku, then Sonnet, then Opus. (gateway)
2. Try the cheap model first and move up a tier only when its answer fails a check. (gateway)
3. Let a small model sort requests before the large model sees them, but only when sorting costs less than it saves. (gateway)
4. Give each subagent a model sized to its job, not a copy of the parent's model. (harness)
5. Send simple, low-stakes work to open models on OpenRouter or Hugging Face. (gateway)
6. Use free-tier models (OpenRouter `:free`) for throwaway or experimental calls. (gateway)
7. Run trivial jobs, such as formatting, renaming or summarising logs, on a local model at no cost. (gateway)
8. Turn on extended thinking only when the task needs it, and cap its budget. (gateway)
9. Lower the effort setting for mechanical work. (harness)
10. Send anything that isn't interactive through the Batch API, at about 50% off. (gateway)
11. When the main provider is rate-limited, fall back to a cheaper provider instead of retrying at full price. (gateway)
12. Learn from logged outcomes which kinds of task the cheap tier reliably gets right. (gateway)
13. Route by kind of task: lookup, edit, design, or debug. (gateway)
14. Route by how much is at stake: security, money and data-loss tasks go to the strong tier, and everything else to the cheapest that works. (gateway)
15. When providers price the same model differently, send each request to the cheapest provider for that model. (gateway)
16. Use a model trained for the job, such as code completion or embeddings, instead of a general chat model. (gateway)
17. Use a smaller context window when the request fits it and that tier is priced lower. (gateway)
18. Use speculative or draft-model patterns: the cheap model drafts and the strong model only checks. (gateway)

## 2. Caching

19. Use prompt caching, with the system prompt, tools and large documents in a stable prefix. (gateway, harness)
20. Order each prompt from most stable to least stable: system, tools, documents, history, then the new turn. (harness)
21. Keep timestamps, random IDs and reordered lists out of the cached prefix. (harness)
22. Choose the 5-minute or 1-hour cache lifetime based on how often the prefix is reused. (gateway)
23. Keep a cache warm with a cheap ping only when that costs less than rebuilding it. (gateway)
24. Cache exact responses: an identical request gets the stored answer for free. (gateway)
25. Cache by meaning: reuse the answer to a near-duplicate question, matched with embeddings. (gateway)
26. Cache tool results, such as file reads, web fetches and searches, so they are not paid for twice. (harness)
27. Share caches across sessions working in the same repository. (gateway)
28. Track cache hit rate per harness, and alert when the prefix changes on every call. (gateway, CLI)
29. Find what breaks the cache, such as injected reminders that change per turn, and move it below the cache breakpoint. (gateway)
30. Put cache breakpoints at the boundaries between stable and changing content, up to the provider's limit. (gateway)
31. Cache embeddings so the same text is never embedded twice. (gateway)

## 3. Smaller input context

32. Trim old turns from the conversation history, or summarise them. (harness)
33. Compact automatically at a set threshold instead of waiting for the context limit. (harness)
34. Drop old tool output, such as old file reads and long logs, once it has been used. (harness)
35. Remove duplicates: the same file read twice, or the same error pasted again. (gateway, harness)
36. Send only the part of a file that matters, by line range or function, not the whole file. (harness)
37. Send diffs instead of full files when the model already saw the earlier version. (harness)
38. Shorten long logs and stack traces to the first and last lines plus the error lines. (harness, gateway)
39. Strip comments, extra whitespace and generated files from code context when that changes no meaning. (harness)
40. Minify JSON and drop null or empty fields from tool results. (harness, gateway)
41. Cap tool output size, with a marker the model can use to ask for more. (harness)
42. Load tool schemas only when needed, instead of sending every tool definition every turn. (harness)
43. Load skills and rules only when needed, instead of always putting them in the system prompt. (harness)
44. Trim the system prompt by removing repeated, contradictory or rarely used rules. (habits)
45. Retrieve the relevant chunks (RAG) instead of pasting whole documents. (harness)
46. Store long-term facts in memory files and load only the relevant ones. (harness)
47. Send lower-resolution or cropped screenshots, since image tokens scale with pixel count. (harness)
48. Send extracted text instead of a PDF or image when the layout does not matter. (harness)
49. Remove hook and reminder text that is re-injected every turn but rarely changes. (harness)
50. Give subagents a short brief instead of a copy of the whole conversation. (harness)
51. Give repository maps or symbol indexes instead of directory dumps. (harness)
52. Describe large binary or generated files by size and type, not by their contents. (harness)
53. Skip lockfiles, vendored code and build output in context automatically. (harness)
54. Put tabular data in compact formats such as CSV instead of verbose JSON. (harness)
55. Replace long IDs and hashes with short aliases inside one prompt. (gateway)
56. Keep the full transcript on disk and give the model the summary plus a pointer. (harness)
57. Show which parts of the context are largest so bloat is visible. (CLI)
58. Warn before sending a request that is far larger than usual. (gateway)

## 4. Smaller output (the most expensive tokens)

59. Ask for short answers and set a sensible max-tokens limit. (harness, gateway)
60. Use stop sequences to end generation once the answer is complete. (gateway)
61. Ask for diffs or targeted edits instead of whole rewritten files. (harness)
62. Use structured output, such as JSON with a schema, instead of prose. (harness)
63. Skip preambles, recaps and restating the question. (habits)
64. Have subagents return conclusions, not file dumps. (harness)
65. Do not repeat back code the user already has. (habits)
66. Stream responses and cancel early once the answer is clear. (harness)
67. Cap the thinking budget on routine tasks. (gateway)
68. Ask for one answer, not several alternatives, unless choice is the point. (habits)
69. Keep generated code minimal: no speculative helpers or unused branches. (habits)
70. For classification or yes/no calls, ask for a single label. (harness)

## 5. Fewer calls

71. Batch several small questions into one call. (harness)
72. Run independent tool calls in parallel in one turn instead of across several round trips. (harness)
73. Do deterministic work in code instead of the model: grep, formatting, arithmetic, sorting. (harness)
74. Answer simple questions with rules or regex before calling a model. (gateway)
75. Do not start an agent just to classify something the main session already has in context. (harness)
76. Stop retry loops: fix the cause instead of re-sending the same failing request. (harness)
77. Debounce automations and hooks that fire on every keystroke or turn. (harness)
78. Run scheduled jobs less often, or only when something changed. (habits)
79. Put turn and spend caps on agents so a runaway loop stops. (harness, gateway)
80. Get it right the first time by reading before acting, because a wrong answer and its fix cost double. (habits)
81. Write a plan once with the strong model, then have a cheap model carry it out. (harness)
82. Delegate only when the subagent's private work far outweighs the brief and the result. (harness)
83. Avoid round trips that ask "is it done yet?"; use completion notifications instead. (harness)
84. Combine related edits into one turn instead of one file per turn. (habits)

## 6. Gateway safeguards

85. Set budgets and caps per user, project and harness, with alerts before they are crossed. (gateway)
86. Merge identical requests sent by parallel sessions at the same moment into one call. (gateway)
87. Use idempotency keys so a retry is never billed twice. (gateway)
88. Queue requests with awareness of rate limits so 429 errors do not waste retries. (gateway)
89. Count tokens before sending, and trim or refuse requests over budget. (gateway)
90. Route by time of day where providers price off-peak traffic lower. (gateway)
91. Set a separate compaction threshold for each harness. (gateway, harness)
92. Cancel upstream calls whose client has disconnected. (gateway)
93. Cap concurrent expensive calls per user so one runaway job cannot burn the budget. (gateway)
94. Handle quota and limit windows so long jobs start when headroom is available. (gateway, CLI)

## 7. Data and embeddings

95. Embed documents once and reuse the vectors. (gateway)
96. Use smaller embedding models or dimensions where recall allows. (gateway)
97. Retrieve fewer, better-ranked chunks instead of padding with the top 20. (harness)
98. Re-rank cheaply before sending chunks to the expensive model. (harness)
99. Index the repository incrementally instead of re-reading it every session. (harness)

## 8. Training and specialisation

100. Distil a small model for a repetitive, high-volume task. (habits)
101. Fine-tune a model for your house style so prompts need fewer instructions and examples. (habits)
102. Replace long few-shot examples with one short example, or none. (harness)
103. Keep a shared library of reusable prompts instead of rewriting instructions each time. (habits)

## 9. Habits and setup

104. Start a fresh session for a new task instead of dragging an old context along. (habits)
105. Write precise prompts, because vague ones lead to exploration. (habits)
106. Point to exact files and lines instead of asking the model to search. (habits)
107. Keep `CLAUDE.md` and rules files short, and put detail in files loaded on demand. (habits)
108. Turn off MCP servers and plugins you are not using, since each one adds tool schemas to every request. (habits)
109. Select tests by blast radius instead of pasting full-suite output into context. (habits)
110. Use plan mode for large changes so mistakes are caught before they are coded. (habits)
111. Clean up stale memories and duplicate rules regularly. (habits)
112. Prefer CLI tools with terse output, or pass quiet flags. (habits)
113. Ask the model to check with a test rather than re-read the code. (habits)

## 10. Visibility: what changes behaviour

114. Show spend and savings per chat, project and harness, with an end-of-chat savings line. (CLI)
115. Show today's savings in the menu bar or tray next to the clock. (desktop)
116. Report the most expensive prompts, so the costliest habits are visible. (CLI)
117. Show the counterfactual for every call: what it would have cost on the strong tier. (gateway, CLI)
118. Send a weekly report with specific tips, such as "your system prompt is 18K tokens and 40% of it is unused rules". (CLI)
119. Estimate the cost of large jobs before they run. (CLI)
120. Show cache hit rate and context size per turn as live gauges. (desktop, CLI)
121. Alert when a session's cost per turn suddenly jumps. (gateway)
122. Compare spend per harness for the same kind of task, to find the most efficient harness. (CLI)
123. Show spend by provider when OpenRouter, Hugging Face and Anthropic are mixed. (CLI)
124. Export spend data so teams can do their own chargeback. (CLI)
125. Keep savings honest: claim nothing for calls Cheaper did not route, and mark unpriced models clearly. (gateway, CLI)

## The likely biggest wins for a coding harness

Ranked by judgement, not measured:

1. routing (1–2, 4)
2. prompt caching done right (19–21, 29)
3. compaction and dropping stale tool output (32–34)
4. deferred tool and skill loading (42–43)
5. shorter output and diffs (59, 61)
6. batch for background work (10)
7. doing deterministic work in code (73)

## Next step

Audit this list against Cheaper's code. Mark each item done, partial or missing, then turn the missing
high-value items into a ranked backlog with owners.

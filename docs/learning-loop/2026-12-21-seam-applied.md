# Learning-loop seam applied to the handlers

**Date:** 2026-12-21 · **By:** the decide-path owner (`local_10d3b300`), board hard rule 1 · **Files:** `cli/assets/gateway/app/app.py`, `cli/assets/gateway/tests/test_learning_seam.py`

Applies `2026-12-21-learning-seam.patch` unchanged: `learning_store.observe_request(...)` after the decision in `messages()` and `chat_completions()`, and `_learn_done(u)` first in each `_record`. It reads `body` (the conversation), never `up_body`, so a layer's edit cannot change what counts as the human turn.

* **Off by default.** Nothing records unless `ROUTER_LEARNING=record` exactly; anything else creates no file. No prompt text is stored.
* **Observed:** patch applied clean to `origin/dev` `7b29302`; 495 passed across the handler-area files (`test_app*`, `test_learning*`, `test_layer_seam*`, `test_metrics`, `test_auth`, `test_reporting`) plus 79 passed in `test_metrics` and `test_learning_seam` once `cli/src` was present (one failure in the first run was only the sparse checkout missing `cli/src/peek/derive.js`). Mutant: passing `up_body` instead of `body` turns `test_the_store_reads_the_conversation_not_the_layer_edited_body` red.
* **Not verified:** behaviour on real traffic or real data, streaming, CI on this commit.
* **Affects:** only `messages()` and `chat_completions()` in `app.py`; no `decide()` or fingerprint edit.

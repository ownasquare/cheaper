# Signature of the model list (spec 006 T020, FR-007, FR-040)

**What**: `cli/src/catalog_sig.js` and `cli/assets/gateway/app/catalog_sig.py` check the signed envelope
(data-model.md, section 9) before anything in it is used. `cli/scripts/catalog/sign.js` writes it.
Nothing imports the readers yet (the store is T021 and T022), so no behaviour changes today.

**Why**: the list will arrive over the network and decide prices and routing.

**Rules implemented**: RS256 only, fixed in code; 2 MB; 1 to 4 signatures; strict base64; a signature of exactly 384
bytes below the modulus; Python compares the whole expected block. A wrong `alg`, a malformed entry or an empty list
is `bad_envelope`. With no valid signer: `bad_signature`, else `revoked_key`, else `unknown_key`. A key is ended only
by a later key in `KEY_ORDER`; a key can never end itself or a later one.

**No key exists.** The built-in public-key set is empty, so every signed list is refused until the owner makes keys
(O1) and T028 adds the public halves. `cases.json` holds two test **public** keys and pre-signed cases. Their private
halves were made in memory by `make_cases.js` and never stored (tasks.md says "test keys"; storing no private half in
a public repository is the difference).

**Proof** (`catalog_sig.test.js`, `test_catalog_sig.py`, 28 shared cases plus nesting and size):
- Comparing only the last 32 bytes turns "extra bytes before the hash" red. tasks.md names "extra bytes" after the
  hash, which that mistake does **not** accept, so the case "before the hash" was added.
- Removing the modulus comparison turns "signature plus the modulus" red in Python.

Python time per check: about 0.5 ms (1,000 checks, Python 3 on an M-series Mac).

**Review by someone other than the author**: not yet signed off.

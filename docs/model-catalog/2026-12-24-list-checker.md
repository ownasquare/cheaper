# Checker of the schema-2 model list (spec 006 T010, T011, T012; FR-001, FR-003, FR-014)

**What**: `cli/src/catalog_doc.js` and `cli/assets/gateway/app/catalog_doc.py` implement the same five functions:
`validate`, `lifecycleState`, `usableTargets`, `priceFor` and `capability`, plus `partnerForm` (snake_case in Python).
They are pure: no file access, and the caller passes the day. **Nothing imports them yet**, so no price, route or
request changes with this commit. Schema 1 and its validators are untouched.

**Why**: the fetched list will decide prices and routing, so both runtimes must refuse the same files and give the same
figures (data-model.md, sections 1 to 7). Each JSON difference between Node and Python listed in section 5 is refused.

**Shared cases** (`cli/test/fixtures/catalog/cases/`): 71 documents (54 refused, each with its code and rule name),
`expect.json` with 21 lifecycle cases, 8 stand-in cases, the 14 calls of SC-009 with their steps written out, and 18
further price rules. The expected results were written by hand, not produced by either checker.

**Choices the spec did not fix**: a refusal carries a `rule` name beside the failure code, so a case cannot pass for the
wrong reason. An empty account list means "the account has nothing"; only a missing list means unknown. A reseller's
sheet is not in the list: the caller passes the one it read, else `seller_not_priced`.

**Open**:

- **The two-person working of the calls has not happened.** tasks.md (T010) asks that two people work out three of the
  14 calls each and agree to the cent. One agent wrote them. Nobody else has.
- Real figures in the calls come from the pages read on 2026-12-24 (the address is in each row's `evidence`). Rows
  whose id starts with `example-` or `acme-` are made up for rules no real page fixes, holidays included.
- `catalog_doc` takes `canonical` from the current price module. T013 and T014 move that module's list; the function
  can move here then.

**Tests**: `cli/test/catalog_doc.test.js`, `cli/assets/gateway/tests/test_catalog_doc.py` (the second also compares every
answer of the two runtimes). Red before: the module did not exist. Broken on purpose, each turned the suite red: the
duplicate-key refusal (both), counting the retirement day as retired (both), the big-integer refusal (Node), a redirect
with no stated billing (Python).

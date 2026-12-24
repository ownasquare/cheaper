# Batch 4, family CONSTANTS: 26 new layers (owner's "Cheaper 3" paste, 2026-12-21)

Kind `code`, group `Code text`. Row file: `app/rows_b4_constants.py`. Engines: `const_branch.py` and `const_rules.py` for constant-condition
statements (read `if_else_simplify`, `while_else_simplify`, `for_else_simplify`, `try_simplify`, `match_const_simplify`, `dead_branch` first) and
a NEW `ctor_fold.py` for constant constructor expressions (you own both). Rules: pure, local, exact-span edit re-parsed and compared,
`# keep` comment skips, min block sizes per spec, kill switch default off, tokens avoided logged separately. Every rewrite must be value-equal
AND shorter (an ORACLE test: eval original and rewrite, compare value, type and repr where the spec says "construction"). Where no sound
shorter rewrite exists, ship measure-only and say so (for example Decimal('1.50') is NOT Decimal('1.5'): different exponent, so only
whitespace and sign noise may be dropped).

## Control flow on constants
if_elif_simplify (constant if/elif/else chain keeps the taken branch; 80+ tokens; the paste has it three times), if_const_simplify (constant `if`,
50+ tokens), while_const_simplify (`while <false>` removed, 50+ tokens), while_true_simplify (`while True` with a known fixed termination:
unroll only when the body has a single unconditional `break` at the end; else measure-only), try_else_simplify (try/except/else whose body is
only constant no-raise statements keeps body+else, 70+ tokens), for_range_simplify (`for i in range(<=6)` constant unroll, only if shorter),
range_unroll (`range` bound <=5, 30+ tokens), for_seq_simplify (`for x in (<=5 constants)`), for_else_const_simplify (constant sequence: taken
branch, 70+ tokens), assert_false_remove (`assert False` is NOT dead code: it raises; ship measure-only and say why).
## Constant constructors (only when shorter and value-equal; skip under the spec's token minimum)
const_dict_simplify (`dict()` to `{}`, duplicate constant keys, 15+ tokens), const_list_simplify (`list()`, `list([..])`, literal concatenation),
const_tuple_pack (`tuple([..])`, tuple concatenation), tuple_unpack_elide (`a, b, c = 1, 1, 1` to `a = b = c = 1`; 20+ tokens), const_bytearray_pack
(`bytearray(b"")`/`bytearray([])` to `bytearray()`; also the paste's const_bytearray_simp), const_slice_pack (`slice(None, 5, None)` to `slice(5)`),
const_frozenset_pack (empty and duplicate-literal forms; also const_frozenset_simp), const_range_pack (`range(0, n)`, `range(a, b, 1)`),
const_namedtuple_pack (`namedtuple("P", ["x", "y"])` to `"x y"`), const_complex_pack (`complex(1, 2)` to `1+2j`; also const_complex_simp),
const_fraction_simp (`Fraction(2, 4)` to the lowest terms), const_decimal_simp (whitespace only, see above), const_datetime_simp (drop trailing
zero arguments), const_pathlib_simp (`Path("a") / "b" / "c"` to `Path("a/b/c")`, skip any absolute, drive or backslash part), const_uuid_simp
(`urn:uuid:` prefix, braces, `hex=` keyword), const_bytes_simp (`bytes([104,105])` to `b"hi"`, literal concatenation).
Tests `tests/test_b4_constants.py` (oracle per layer, guarded case untouched, shadow/on/off), docs: family doc plus per-layer stubs.

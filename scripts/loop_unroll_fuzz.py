"""Differential fuzz of loop_unroll.unroll: random small loop programs are run before and after unrolling and
the variables they leave (and the exception type, if any) must be identical. The estimator is INVERTED so
loops that would grow are rewritten too: this exercises the rewrite and the AST gate on far more shapes than
the real estimator would ever let through. Read-only; stdlib only. `--no-gate` switches the AST gate off as
a negative control: the fuzz must then report mismatches, which it does."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import layer_kit as lk   # noqa: E402
import loop_unroll as lu  # noqa: E402

lk.est_tokens = lambda chars: 10 ** 6 - int(chars)     # "shorter" now means longer: every loop qualifies
if "--no-gate" in sys.argv:                            # negative control: the fuzz must now find mismatches
    lu._matches = lambda *a, **k: True

rnd = random.Random(20261221)
STMTS = ["acc = acc + {v}", "acc += {v}", "acc = acc * {v}", "acc -= {v} ** 2", "acc = ({v}, acc)",
         "acc = [{v}] * 2", "acc = -{v}", "acc = not {v}", "acc = {v} < 3", "acc = {v} if {v} else 0",
         "d[{v}] = acc", "lst[0] = {v}", "s = s + {v}", "acc = acc[{v}]", "acc = 1 / {v}",
         "acc = {v}.real", "acc = '{v}x'", "acc = o.{v}", "x = {v}; y = {v}", "acc = f({v})",
         "if {v}: acc = 1", "acc = (lambda: {v})()", "acc = f'{{{v}}}a'", "acc = f'{{{v}!r:>5}}'",
         "acc = [{v}, {v}]", "acc = {{{v}: 1}}", "acc = {v} == {v} or None", "acc = ({v})"]
ITEMS = ["0", "1", "-1", "2", "-3", "5", "1.5", "-2.5", "0.0", "'a'", "''", "'é'", "True", "False", "None",
         "1j", "b'z'", "10 ** 3"]
PRE = "acc = 0\ns = ''\nd = {}\nlst = [0, 0, 0]\nf = abs\nclass O: pass\no = O()\n"


def program():
    kind = rnd.choice(["range", "tuple", "list"])
    if kind == "range":
        a = [str(rnd.randint(-4, 6)) for _ in range(rnd.randint(1, 3))]
        it = "range(%s)" % ", ".join(a)
    else:
        items = [rnd.choice(ITEMS) for _ in range(rnd.randint(1, 5))]
        it = ("(%s)" if kind == "tuple" else "[%s]") % ", ".join(items) + ("" if kind == "list" else "")
        if kind == "tuple" and len(items) == 1:
            it = "(%s,)" % items[0]
    body = [rnd.choice(STMTS).format(v="v") for _ in range(rnd.randint(1, 3))]
    ind = rnd.choice(["    ", "\t", "  "])
    loop = "for v in %s:\n%s" % (it, "".join(ind + b + "\n" for b in body))
    where = rnd.choice(["module", "func"])
    if where == "func":
        loop = "def g():\n" + "".join(ind + ln + "\n" for ln in loop.splitlines())
        loop += "g()\n"
    return PRE + loop


def run(src):
    ns = {}
    try:
        exec(compile(src, "p", "exec"), ns)
        exc = None
    except BaseException as e:      # noqa: BLE001
        exc = type(e).__name__
    for k in ("__builtins__", "v", "g"):
        ns.pop(k, None)
    return exc, repr(sorted((k, repr(x)) for k, x in ns.items() if k != "O" and k != "o"))


bad = applied = seen = refused = verify = 0
for _ in range(4000):
    src = program()
    try:
        compile(src, "p", "exec")
    except SyntaxError:
        continue
    seen += 1
    r = lu.unroll(src)
    verify += r.verify_fail
    if not r.applied:
        refused += 1
        continue
    applied += 1
    if run(src) != run(r.text):
        bad += 1
        if bad <= 5:
            print("MISMATCH\n" + src + "--- became\n" + r.text, run(src), run(r.text))
print("programs %d  unrolled %d  refused %d  verify_fail %d  MISMATCHES %d" % (seen, applied, refused, verify, bad))
sys.exit(1 if bad else 0)

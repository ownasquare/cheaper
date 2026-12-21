#!/usr/bin/env bash
# Run a command under `strace -f`, recording only who executes what and who signals whom.
#
#   scripts/ci-trace-signals.sh <trace-file> <command> [args...]
#
# WHY THIS EXISTS. Between 01:10 and 01:57 UTC on 2026-12-21, five CI runs had one whole
# `node --test` FILE (html, inject_tagline x2, install x2) terminated by SIGTERM about 0.4s
# into its own run. The CI log records that the signal arrived and nothing about who sent
# it, and it never reproduced locally (15 runs of the neighbouring files, 4 full suites at
# CI's concurrency). strace's signal-delivery lines carry the SENDER's pid (si_pid), so one
# traced failure names the sender. See docs/ci/2026-12-21-sigterm-test-file-flake.md.
#
# THIS MUST NOT CHANGE WHAT THE COMMAND DOES OR HOW IT FAILS. ci.yml's policy is that no
# step is loosened to turn the job green, so:
#   * the command's exit status is the wrapper's exit status, traced or not (`exec`; strace
#     exits with its tracee's status);
#   * if strace cannot be installed or does not support the flags, the SAME command runs
#     untraced. A missing diagnostic degrades to "no trace", never to a different result;
#   * only syscalls named below are stopped on (--seccomp-bpf), so timing is barely touched.
#
# Nothing here reads or prints the environment: strace abbreviates envp to "/* N vars */".

set -u

if [ "$#" -lt 2 ]; then
  echo "usage: ci-trace-signals.sh <trace-file> <command> [args...]" >&2
  exit 64
fi

trace_file=$1
shift

# -s 512: strace cuts every string at 32 characters by default, and a test file's path
# (".../cli/test/install.test.js") is longer than that, so without it no argv names a test file
# and the report cannot tell which process was killed. Found on this diagnostic's first real
# CI run: 0 test-file processes recognised in ~5,000 trace lines.
STRACE_FLAGS=(--seccomp-bpf -f -q -ttt -s 512 -e trace=kill,tkill,tgkill,execve)

have_strace() {
  command -v strace >/dev/null 2>&1 \
    && strace "${STRACE_FLAGS[@]}" -o /dev/null -- true >/dev/null 2>&1
}

if ! have_strace; then
  # ubuntu-latest does not ship strace. Install it only on a CI runner (passwordless sudo),
  # and treat any failure here as "run untraced", not as a failed build.
  if [ -n "${CI:-}" ] && command -v sudo >/dev/null 2>&1; then
    if sudo -n apt-get update -qq >/dev/null 2>&1 \
       && sudo -n apt-get install -y -qq --no-install-recommends strace >/dev/null 2>&1; then
      echo "ci-trace-signals: installed strace" >&2
    else
      echo "ci-trace-signals: could not install strace" >&2
    fi
  fi
fi

if have_strace; then
  echo "ci-trace-signals: tracing signals and exec to ${trace_file}" >&2
  exec strace "${STRACE_FLAGS[@]}" -o "${trace_file}" -- "$@"
fi

echo "ci-trace-signals: strace unavailable; running untraced" >&2
exec "$@"

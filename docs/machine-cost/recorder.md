# The recorder

## The process sampler (spec 002, T010)

`cli/assets/gateway/app/proc_sample.py` reads one process's memory, CPU time and start time from the system, without
starting a program and without reading any process's arguments. FR-020 needs these figures once a minute; the recorder
(`resources.py`, T037) and the lab's instruments will call it. Contract: `specs/002-feature-evaluation/contracts/machine.md`,
"Recorder".

| Call | Result |
|---|---|
| `sample(pid)` | `{"memory_mb": float or None, "cpu_s": float or None}`; CPU is user plus system since the process started |
| `started(pid)` | start time in whole seconds since 1970, or None (what `ProcessRecord.started` holds) |
| `MEASURE` | what `memory_mb` is: `footprint`, `resident_less_shared` or `private_bytes` |

A figure that cannot be read is None, never 0. A process that has ended, another user's process and an impossible pid
give None.

| System | Source |
|---|---|
| macOS | `proc_pid_rusage` (physical footprint; CPU in mach units, converted) and `proc_pidinfo` (start time) |
| Linux | `/proc/<pid>/stat`, `statm`; `/proc/stat` for the boot time. `smaps_rollup` is not needed |
| Windows | `GetProcessMemoryInfo` (private bytes), `GetProcessTimes` |

The library is loaded on the first call, not at import.

### Tests, and what they do not cover

`cli/assets/gateway/tests/test_proc_sample.py`: 100 MB allocated by a child shows at least 90 MB more; one second of
work shows at least 0.8 s; the start time of a child is within 2 seconds; unreadable gives None; sampling starts no
program. The Linux reader also runs on made-up `/proc` files and the Windows reader on made-up system calls.

Not verified: a run on a real Linux computer (T010's "passes on Linux"), and anything on Windows: the `ctypes`
declarations of `_WindowsAPI` have never been executed.

### What else it affects

The module is new and nothing imports it yet. The tests that read every file in `app/` now include it
(`test_ast_diff.py`, `test_const_prop.py`, `test_attribution_codec.py`, `test_test_isolation.py`,
`test_context_pack.py`).

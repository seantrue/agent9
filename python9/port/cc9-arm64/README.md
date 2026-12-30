# CPython 3.14 for Plan 9 arm64 and amd64 on the cc9 runtime

A static CPython 3.14.11 for Plan 9: 94 built-in modules, no dynamic
loading. It began as the arm64 port, which is why the directory has that
name; `PY9_ARCH=amd64` builds the same source for amd64. Trial quality, run
under [hyper9](https://github.com/progrium/hyper9) only, never on real 9front.
Of the 431 files of CPython's regression suite that run tests:

| Build | Built on | Run on | Pass | Fail |
|---|---|---|---|---|
| arm64 | macOS | hyper9 on macOS arm64 | 407 | 24 |
| amd64 | Linux | hyper9 on Linux amd64 | 402 | 29 |

The 24 are the same files on both. Of amd64's other five, four fail the same
way when the arm64 build is run on that Linux host (two want IPv6, which the
host has off; two are TLS tests where a write to a closed connection fails),
and `test_signal` fails about one run in three there.

| File | What it is |
|---|---|
| `build_py314.py` | The build: compiles CPython and its libraries, links, converts to a.out |
| `pycfg/pyconfig.h` | Configuration: `../cc9/pyconfig.h` plus the arm64 and 3.14 differences |
| `port/` | Compatibility layer (named semaphores, termios and grp additions), and configs for liblzma, libffi and OpenSSL |
| `cpython314-plan9.patch` | The five changed files in CPython's `Lib/` |
| `build-openssl.sh` | Cross-builds OpenSSL 3.0.18 (static, no assembly) |

## What you need

1. The runtime, built. arm64: `cc9/arm64/build-rt.sh` and `build-libm.sh`.
   amd64: `cc9/host/build-runtime.sh` and `build-libm.sh` (see `cc9/README.md`).
2. A CPython 3.14.11 source tree (`PY9_SRC`, default `./cpython`):
   - apply the patch: `patch -p1 < cpython314-plan9.patch`;
   - give it frozen modules: do an ordinary native build of the same source
     somewhere else (`configure --with-ensurepip=no && make`) and copy its
     `Python/frozen_modules/*.h` into the tree.
3. One directory (`PY9_DEPS`, default `./deps`) holding the unpacked,
   unmodified releases: `bzip2-1.0.8`, `xz-5.8.1`, `libffi-3.5.2`,
   `openssl-3.0.18`, `zlib-1.3.1`, `sqlite-amalgamation-3460100`.

## Building

```sh
export CC9A_OUT=/path/to/out   # arm64: the same one the runtime was built into
./build-openssl.sh             # -> $CC9A_OUT/openssl
python3 build_py314.py         # -> $CC9A_OUT/py314/python.aout
```

For amd64, set `PY9_ARCH=amd64` for both commands. The runtime is then taken
from `cc9/lib`, and `CC9A_OUT` (default `./out-amd64`) is only where OpenSSL
and Python go. What differs between the two builds:

| | arm64 | amd64 |
|---|---|---|
| Runtime | `libcc9c.a` (C only) | `libcc9cxx.a` |
| `long double` | 64 bits, the same as `double` | x87, 80 bits in 16 bytes |
| `ctypes` calls | libffi `aarch64/` | libffi `x86/` (`ffi64.c`, `unix64.S`) |
| `ctypes` callbacks | `py9_ffi_tramp.S`, arm64 half | the same file, amd64 half |
| `math.fma` | the hardware instruction | openlibm's, corrected by `cc9/runtime/fma.c` |

On Linux, make the compiler directory with `cc9/host/mkwrap.sh` first and
point `CC9_LLVM` at it; `CC9_LLD` names `ld.lld`.

The interpreter expects its library at `/sys/lib/python314/lib/python3.14`
(CPython's `Lib/`). Make an empty `lib-dynload` directory in it: without one
every start prints "Could not find platform dependent libraries" on standard
error, which also fails every test that reads a child's output.

## Limits

- amd64: `fmal` is openlibm's, uncorrected; only `fma` goes through `fma.c`.
- No `.so` loading. `ctypes.CDLL(None)` and `pythonapi` use a symbol table
  generated at link time; callbacks use a fixed table of 4,096 trampolines.
- Not built: `readline`, `_curses`, `_tkinter`, `_dbm`, `_uuid`, `_zstd`.
- A named semaphore is visible only to the process that made it and its
  later forks. There is no named shared memory.

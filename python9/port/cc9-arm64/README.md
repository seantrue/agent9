# CPython 3.14 for Plan 9 arm64 on the cc9 runtime

A static CPython 3.14.11 for Plan 9 arm64: 94 built-in modules, no dynamic
loading. Trial quality: built on macOS, run under
[hyper9](https://github.com/progrium/hyper9) only, where CPython's
regression suite passes 406 test files and fails 25. Not run on real 9front.

| File | What it is |
|---|---|
| `build_py314.py` | The build: compiles CPython and its libraries, links, converts to a.out |
| `pycfg/pyconfig.h` | Configuration: `../cc9/pyconfig.h` plus the arm64 and 3.14 differences |
| `port/` | Compatibility layer (named semaphores, termios and grp additions), and configs for liblzma, libffi and OpenSSL |
| `cpython314-plan9.patch` | The five changed files in CPython's `Lib/` |
| `build-openssl.sh` | Cross-builds OpenSSL 3.0.18 (static, no assembly) |

## What you need

1. The arm64 runtime, built: `cc9/arm64/build-rt.sh` and `build-libm.sh`.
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
export CC9A_OUT=/path/to/out   # the same one the runtime was built into
./build-openssl.sh             # -> $CC9A_OUT/openssl
python3 build_py314.py         # -> $CC9A_OUT/py314/python.aout
```

The interpreter expects its library at `/sys/lib/python314/lib/python3.14`
(CPython's `Lib/`). Make an empty `lib-dynload` directory in it: without one
every start prints "Could not find platform dependent libraries" on standard
error, which also fails every test that reads a child's output.

## Limits

- No `.so` loading. `ctypes.CDLL(None)` and `pythonapi` use a symbol table
  generated at link time; callbacks use a fixed table of 4,096 trampolines.
- Not built: `readline`, `_curses`, `_tkinter`, `_dbm`, `_uuid`, `_zstd`.
- A named semaphore is visible only to the process that made it and its
  later forks. There is no named shared memory.

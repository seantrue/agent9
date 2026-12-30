#!/bin/bash
# Cross-build OpenSSL (static libcrypto.a, libssl.a) for Plan 9 arm64 on the
# cc9 runtime, out of tree:  $CC9A_OUT/openssl/{libcrypto.a,libssl.a,include}
# Source: $PY9_DEPS/openssl-3.0.18 (unpacked release archive, unmodified).
# usage: build-openssl.sh [configure|build]   (default: both)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CC9="$HERE/../../../cc9"
SRC="${PY9_DEPS:-$HERE/deps}/openssl-3.0.18"
INC="$CC9/runtime/include"
case "${PY9_ARCH:-arm64}" in
arm64) TGT="--target=aarch64-unknown-none -Xclang -mlong-double-64 -mno-outline-atomics"; DEFOUT="$CC9/arm64/out" ;;
amd64) TGT="--target=x86_64-unknown-none -mno-red-zone"; DEFOUT="$HERE/out-amd64" ;;
*) echo "PY9_ARCH must be arm64 or amd64"; exit 1 ;;
esac
OUT="${CC9A_OUT:-$DEFOUT}"
[ -f "$SRC/Configure" ] || { echo "no OpenSSL source at $SRC (set PY9_DEPS)"; exit 1; }
LLVM="${CC9_LLVM:-/opt/homebrew/opt/llvm/bin}"
B="$OUT/openssl"; mkdir -p "$B"; cd "$B" || exit 1
NCPU=$(sysctl -n hw.ncpu 2>/dev/null || nproc)
FLAGS="$TGT -fsigned-char -ffp-contract=off -nostdlib -funwind-tables -fno-pic -femulated-tls -D__plan9__ -isystem $INC -include $HERE/port/openssl9.h -O2 -w"
if [ "${1:-configure}" = configure ]; then
  CC="$LLVM/clang" AR="$LLVM/llvm-ar" RANLIB="$LLVM/llvm-ranlib" CFLAGS="$FLAGS" \
  perl "$SRC/Configure" linux-generic64 no-asm no-shared no-dso no-engine no-tests no-afalgeng no-async \
     no-secure-memory no-ui-console no-comp no-legacy no-module no-ssl3 no-srp no-sctp no-ktls no-devcryptoeng \
     no-capieng no-padlockeng no-autoload-config \
     --with-rand-seed=devrandom -DOPENSSL_NO_SECURE_GETENV \
     --prefix=/sys/lib/openssl --openssldir=/sys/lib/tls > configure.log 2>&1 || { tail -20 configure.log; exit 1; }
  echo "configured"
fi
if [ "${1:-build}" != configure ] || [ $# = 0 ]; then
  make -j"$NCPU" build_generated > build.log 2>&1 || { grep -a "error" build.log | head -20; exit 1; }
  make -k -j"$NCPU" libcrypto.a libssl.a >> build.log 2>&1
  ls -l libcrypto.a libssl.a 2>&1
  grep -a " error[: ]" build.log | sed 's/.*openssl-3.0.18\///' | sort | uniq -c | sort -rn | head -40
  # the grep above finds nothing on a clean build; the libraries decide the exit status
  [ -f libcrypto.a ] && [ -f libssl.a ]
fi

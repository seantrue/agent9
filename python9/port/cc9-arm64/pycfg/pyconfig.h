/* pyconfig.h for CPython 3.14 on Plan 9 arm64 with the cc9 runtime (trial).
 * Base: agent9's hand-audited cc9 pyconfig.h (written for 3.11/amd64), then the
 * arm64 differences and the macros 3.14 added. Path macros are passed by the
 * build script per file, as CPython's Makefile does. */
#ifndef PY9_ARM64_PYCONFIG314_H
#define PY9_ARM64_PYCONFIG314_H
#include "../../cc9/pyconfig.h"
#ifndef PY9_KEEP_PATHS
#undef PREFIX
#undef EXEC_PREFIX
#undef VERSION
#undef VPATH
#undef PLATLIBDIR
#endif

/* arm64 build: long double is IEEE double (-Xclang -mlong-double-64). On amd64
 * it stays the x87 80-bit type in 16 bytes, as the base file says. */
#ifdef __aarch64__
#undef SIZEOF_LONG_DOUBLE
#define SIZEOF_LONG_DOUBLE 8
#endif

/* new in 3.12..3.14 */
#ifdef __aarch64__
#define ALIGNOF_MAX_ALIGN_T 8
#else
#define ALIGNOF_MAX_ALIGN_T 16
#endif
#define HAVE___UINT128_T 1
#define _Py_STACK_GROWS_DOWN 1
#define HAVE_SOCKLEN_T 1
#define HAVE_STDIO_H 1
#define HAVE_CLOCK_T 1
#define HAVE_TIMEGM 1   /* cc9 runtime has it; 3.14 would define a clashing static */
#endif

#define HAVE_GETHOSTNAME 1     /* the runtime reads /dev/sysname */
#define HAVE_SIGSET_T 1

/* signals are carried by notes in the runtime (posix_llvm.c) */
#define HAVE_GETITIMER 1
#define HAVE_PAUSE 1
#define HAVE_PTHREAD_KILL 1
#define HAVE_SIGINTERRUPT 1
#define HAVE_SIGPENDING 1
#define HAVE_SIGWAIT 1
#define HAVE_SIGWAITINFO 1
#define HAVE_SIGTIMEDWAIT 1

/* Plan 9 has no hard links and no file system statistics: leave the functions
 * out, so that code asks hasattr() and the answer is true to the system. (They
 * used to exist and fail with ENOSYS.) os.symlink stays, failing with ENOSYS:
 * the library and its tests take its existence for granted and probe it. */
#undef HAVE_LINK
#undef HAVE_LINKAT
#undef HAVE_STATVFS
#undef HAVE_FSTATVFS
#undef HAVE_SYS_STATVFS_H
/* the runtime's one-user password database can be enumerated */
#define HAVE_GETPWENT 1

/* the runtime has flock() now (advisory locks in fs.c); without this Python
 * builds flock from fcntl record locks, which have different ownership rules */
#define HAVE_FLOCK 1
#define HAVE_SYS_FILE_H 1

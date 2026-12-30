/* libffi configuration for the Plan 9 arm64 cc9 runtime, written by hand
 * (libffi's configure is not run). ffi.h beside it is include/ffi.h.in with
 * its @...@ fields filled in: TARGET AARCH64, no long double (it is 64 bits
 * here, the same as double), no trampoline table. */
#ifndef PY9_FFICONFIG_H
#define PY9_FFICONFIG_H
#define STDC_HEADERS 1
#define HAVE_MEMCPY 1
#define HAVE_ALLOCA 1
#define HAVE_AS_CFI_PSEUDO_OP 1
#define EH_FRAME_FLAGS "a"
#define SIZEOF_DOUBLE 8
#define SIZEOF_LONG_DOUBLE 8
#define SIZEOF_SIZE_T 8
#define FFI_NO_RAW_API 1
/* Closures: Plan 9 gives a process no memory that is both writable and
 * executable, so a closure's entry point cannot be written at run time.
 * libffi's "static trampoline" interface is used instead, backed by a fixed
 * table of trampolines in the program text (py9_ffi_tramp.S, py9_ffi_closure.c). */
#define FFI_EXEC_STATIC_TRAMP 1
#define PACKAGE "libffi"
#define PACKAGE_VERSION "3.5.2"
#define VERSION "3.5.2"
#ifdef LIBFFI_ASM
#define FFI_HIDDEN(name) .hidden name
#else
#define FFI_HIDDEN __attribute__ ((visibility ("hidden")))
#endif
#endif

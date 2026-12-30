#!/usr/bin/env python3
"""Cross-build CPython 3.14 for Plan 9 arm64 or amd64 (a.out) with agent9's cc9
runtime (PY9_ARCH=arm64, the default, or amd64). Static module table, no dynamic loading.

  python3 build_py314.py [-v] [-k]     -> $CC9A_OUT/py314/python.aout
  -k: keep going and list every failing file

Environment (see README.md here):
  PY9_SRC   CPython 3.14 source tree, patched, with frozen modules  (default: ./cpython)
  PY9_DEPS  unpacked bzip2, xz, libffi, OpenSSL, zlib, SQLite       (default: ./deps)
  PY9_ARCH  arm64 or amd64                                          (default: arm64)
  CC9A_OUT  where output goes, and on arm64 where the runtime is    (default: cc9/arm64/out; amd64: out-amd64 here)
"""
import os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

A64 = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("PY9_SRC") or os.path.join(A64, "cpython")
AGENT9 = os.path.normpath(os.path.join(A64, "..", "..", ".."))
CC9 = os.path.join(AGENT9, "cc9")
ARM = os.path.join(CC9, "arm64")
# PY9_ARCH: arm64 (the default) links the C-only runtime that cc9/arm64/build-rt.sh
# builds; amd64 links upstream's cc9/lib/libcc9cxx.a and libcc9m.a
# (cc9/host/build-runtime.sh and build-libm.sh).
ARCH = os.environ.get("PY9_ARCH", "arm64")
if ARCH == "arm64":
    OUTROOT = os.environ.get("CC9A_OUT") or os.path.join(ARM, "out")
    TARGET = ["--target=aarch64-unknown-none", "-Xclang", "-mlong-double-64", "-mno-outline-atomics"]
    RTLIBS = [os.path.join(OUTROOT, "libcc9c.a"), os.path.join(OUTROOT, "libcc9m.a")]
    LDSCRIPT = os.path.join(ARM, "plan9_arm64.ld")
    FFIARCH, FFISRC = "aarch64", ("aarch64/ffi.c", "aarch64/sysv.S")
elif ARCH == "amd64":
    OUTROOT = os.environ.get("CC9A_OUT") or os.path.join(A64, "out-amd64")
    TARGET = ["--target=x86_64-unknown-none", "-mno-red-zone"]
    RTLIBS = [os.path.join(CC9, "lib", "libcc9cxx.a"), os.path.join(CC9, "lib", "libcc9m.a")]
    LDSCRIPT = os.path.join(CC9, "test", "plan9.ld")
    FFIARCH, FFISRC = "x86", ("x86/ffi64.c", "x86/unix64.S", "x86/ffiw64.c", "x86/win64.S")
else:
    sys.exit("PY9_ARCH must be arm64 or amd64")
PYDEPS = os.environ.get("PY9_DEPS") or os.path.join(A64, "deps")
DEPS = PYDEPS
ZLIB = os.path.join(DEPS, "zlib-1.3.1")
SQLITE = os.path.join(DEPS, "sqlite-amalgamation-3460100")
OUT = os.path.join(OUTROOT, "py314"); OBJ = os.path.join(OUT, "obj")
LLVM = os.environ.get("CC9_LLVM", "/opt/homebrew/opt/llvm/bin")
LLD = (os.environ.get("CC9_LLD") or "/opt/homebrew/bin/zig ld.lld").split()
PREFIX = "/sys/lib/python314"

CFLAGS = [
    *TARGET, "-fsigned-char", "-ffp-contract=off",
    "-nostdlib", "-O2", "-std=c11", "-femulated-tls", "-fno-pic",
    "-funwind-tables", "-D__plan9__", "-DNDEBUG", "-fno-strict-overflow",
    "-isystem", os.path.join(CC9, "runtime", "include"),
    "-I", os.path.join(A64, "pycfg"), "-I", os.path.join(A64, "port"),
    "-I", SRC, "-I", os.path.join(SRC, "Include"),
    "-I", os.path.join(SRC, "Include", "internal"),
    "-I", os.path.join(SRC, "Include", "internal", "mimalloc"),
    "-Wno-macro-redefined", "-Werror=implicit-function-declaration",
]
PYINC = ["-include", os.path.join(A64, "port", "py9_port.h")]
_x = [
]
CORE = ["-DPy_BUILD_CORE"]; BUILTIN = ["-DPy_BUILD_CORE_BUILTIN"]

def srcs_in(d, exclude=()):
    return sorted("%s/%s" % (d, f) for f in os.listdir(os.path.join(SRC, d))
                  if f.endswith(".c") and f not in exclude)

PARSER = srcs_in("Parser") + srcs_in("Parser/lexer") + srcs_in("Parser/tokenizer")
OBJECTS = srcs_in("Objects")
PYTHON = ["Python/" + n + ".c" for n in """_contextvars _warnings Python-ast Python-tokenize asdl assemble ast
 ast_preprocess ast_unparse bltinmodule brc ceval codecs codegen compile context critical_section crossinterp
 dynamic_annotations errors flowgraph frame frozenmain future gc gc_free_threading gc_gil getargs getcompiler
 getcopyright getplatform getversion ceval_gil hamt hashtable import importdl index_pool initconfig interpconfig
 instrumentation instruction_sequence intrinsics jit legacy_tracing lock marshal modsupport mysnprintf mystrtoul
 object_stack optimizer optimizer_analysis optimizer_symbols parking_lot pathconfig preconfig pyarena pyctype
 pyfpe pyhash pylifecycle pymath pystate pythonrun pytime qsbr bootstrap_hash specialize stackrefs structmember
 symtable sysmodule thread traceback tracemalloc uniqueid getopt pystrcmp pystrtod pystrhex dtoa
 formatter_unicode fileutils suggestions perf_trampoline perf_jit_trampoline remote_debugging frozen""".split()]

# (module name, init function, sources). init None = no table entry (helper objects).
HACL = "Modules/_hacl/"
MODS = [
 ("atexit", "PyInit_atexit", ["Modules/atexitmodule.c"]),
 ("faulthandler", "PyInit_faulthandler", ["Modules/faulthandler.c"]),
 ("posix", "PyInit_posix", ["Modules/posixmodule.c"]),
 ("_signal", "PyInit__signal", ["Modules/signalmodule.c"]),
 ("_tracemalloc", "PyInit__tracemalloc", ["Modules/_tracemalloc.c"]),
 ("_suggestions", "PyInit__suggestions", ["Modules/_suggestions.c"]),
 ("_datetime", "PyInit__datetime", ["Modules/_datetimemodule.c"]),
 ("_codecs", "PyInit__codecs", ["Modules/_codecsmodule.c"]),
 ("_collections", "PyInit__collections", ["Modules/_collectionsmodule.c"]),
 ("errno", "PyInit_errno", ["Modules/errnomodule.c"]),
 ("_io", "PyInit__io", ["Modules/_io/_iomodule.c", "Modules/_io/iobase.c", "Modules/_io/fileio.c",
     "Modules/_io/bytesio.c", "Modules/_io/bufferedio.c", "Modules/_io/textio.c", "Modules/_io/stringio.c"]),
 ("itertools", "PyInit_itertools", ["Modules/itertoolsmodule.c"]),
 ("_sre", "PyInit__sre", ["Modules/_sre/sre.c"]),
 ("_sysconfig", "PyInit__sysconfig", ["Modules/_sysconfig.c"]),
 ("_thread", "PyInit__thread", ["Modules/_threadmodule.c"]),
 ("time", "PyInit_time", ["Modules/timemodule.c"]),
 ("_types", "PyInit__types", ["Modules/_typesmodule.c"]),
 ("_typing", "PyInit__typing", ["Modules/_typingmodule.c"]),
 ("_weakref", "PyInit__weakref", ["Modules/_weakref.c"]),
 ("_abc", "PyInit__abc", ["Modules/_abc.c"]),
 ("_functools", "PyInit__functools", ["Modules/_functoolsmodule.c"]),
 ("_opcode", "PyInit__opcode", ["Modules/_opcode.c"]),
 ("_operator", "PyInit__operator", ["Modules/_operator.c"]),
 ("_stat", "PyInit__stat", ["Modules/_stat.c"]),
 ("_symtable", "PyInit__symtable", ["Modules/symtablemodule.c"]),
 # beyond the bootstrap set
 ("math", "PyInit_math", ["Modules/mathmodule.c"]),
 ("cmath", "PyInit_cmath", ["Modules/cmathmodule.c"]),
 ("_random", "PyInit__random", ["Modules/_randommodule.c"]),
 ("_bisect", "PyInit__bisect", ["Modules/_bisectmodule.c"]),
 ("_heapq", "PyInit__heapq", ["Modules/_heapqmodule.c"]),
 ("_json", "PyInit__json", ["Modules/_json.c"]),
 ("_csv", "PyInit__csv", ["Modules/_csv.c"]),
 ("_struct", "PyInit__struct", ["Modules/_struct.c"]),
 ("array", "PyInit_array", ["Modules/arraymodule.c"]),
 ("_statistics", "PyInit__statistics", ["Modules/_statisticsmodule.c"]),
 ("_pickle", "PyInit__pickle", ["Modules/_pickle.c"]),
 ("binascii", "PyInit_binascii", ["Modules/binascii.c"]),
 ("_queue", "PyInit__queue", ["Modules/_queuemodule.c"]),
 ("unicodedata", "PyInit_unicodedata", ["Modules/unicodedata.c"]),
 ("select", "PyInit_select", ["Modules/selectmodule.c"]),
 ("_posixsubprocess", "PyInit__posixsubprocess", ["Modules/_posixsubprocess.c"]),
 ("_socket", "PyInit__socket", ["Modules/socketmodule.c"]),
 ("mmap", "PyInit_mmap", ["Modules/mmapmodule.c"]),
 ("zlib", "PyInit_zlib", ["Modules/zlibmodule.c"]),
 ("_asyncio", "PyInit__asyncio", ["Modules/_asynciomodule.c"]),
 ("_zoneinfo", "PyInit__zoneinfo", ["Modules/_zoneinfo.c"]),
 ("_lsprof", "PyInit__lsprof", ["Modules/_lsprof.c", "Modules/rotatingtree.c"]),
 ("pyexpat", "PyInit_pyexpat", ["Modules/pyexpat.c", "Modules/expat/xcs.c", "Modules/expat/xmlparse.c", "Modules/expat/xmlrole.c", "Modules/expat/xmltok.c"]),
 ("_elementtree", "PyInit__elementtree", ["Modules/_elementtree.c"]),
 ("_md5", "PyInit__md5", ["Modules/md5module.c", HACL + "Hacl_Hash_MD5.c"]),
 ("_sha1", "PyInit__sha1", ["Modules/sha1module.c", HACL + "Hacl_Hash_SHA1.c"]),
 ("_sha2", "PyInit__sha2", ["Modules/sha2module.c", HACL + "Hacl_Hash_SHA2.c"]),
 ("_sha3", "PyInit__sha3", ["Modules/sha3module.c", HACL + "Hacl_Hash_SHA3.c"]),
 ("_blake2", "PyInit__blake2", ["Modules/blake2module.c", HACL + "Hacl_Hash_Blake2s.c", HACL + "Hacl_Hash_Blake2b.c", HACL + "Lib_Memzero0.c"]),
 ("_hmac", "PyInit__hmac", ["Modules/hmacmodule.c", HACL + "Hacl_HMAC.c", HACL + "Hacl_Streaming_HMAC.c"]),
 ("resource", "PyInit_resource", ["Modules/resource.c"]),
 ("fcntl", "PyInit_fcntl", ["Modules/fcntlmodule.c"]),
 ("_locale", "PyInit__locale", ["Modules/_localemodule.c"]),
 ("pwd", "PyInit_pwd", ["Modules/pwdmodule.c"]),
 ("_multibytecodec", "PyInit__multibytecodec", ["Modules/cjkcodecs/multibytecodec.c"]),
 ("_codecs_cn", "PyInit__codecs_cn", ["Modules/cjkcodecs/_codecs_cn.c"]),
 ("_codecs_hk", "PyInit__codecs_hk", ["Modules/cjkcodecs/_codecs_hk.c"]),
 ("_codecs_iso2022", "PyInit__codecs_iso2022", ["Modules/cjkcodecs/_codecs_iso2022.c"]),
 ("_codecs_jp", "PyInit__codecs_jp", ["Modules/cjkcodecs/_codecs_jp.c"]),
 ("_codecs_kr", "PyInit__codecs_kr", ["Modules/cjkcodecs/_codecs_kr.c"]),
 ("_codecs_tw", "PyInit__codecs_tw", ["Modules/cjkcodecs/_codecs_tw.c"]),
 ("_testinternalcapi", "PyInit__testinternalcapi", ["Modules/_testinternalcapi.c"] + ["Modules/_testinternalcapi/%s.c" % f for f in "test_lock pytime set test_critical_sections complex".split()]),
 ("_testcapi", "PyInit__testcapi", ["Modules/_testcapimodule.c"] + ["Modules/_testcapi/%s.c" % f for f in "vectorcall heaptype abstract unicode dict set list tuple getargs datetime docstring mem watchers long float complex numbers structmember exceptions code buffer pyatomic run file codec immortal gc hash time bytes object monitoring config import frame type function weakref".split()]),
 ("_interpreters", "PyInit__interpreters", ["Modules/_interpretersmodule.c"]),
 ("_interpchannels", "PyInit__interpchannels", ["Modules/_interpchannelsmodule.c"]),
 ("_interpqueues", "PyInit__interpqueues", ["Modules/_interpqueuesmodule.c"]),
 ("_testbuffer", "PyInit__testbuffer", ["Modules/_testbuffer.c"]),
 ("_testlimitedcapi", "PyInit__testlimitedcapi", ["Modules/_testlimitedcapi.c"] + ["Modules/_testlimitedcapi/%s.c" % f for f in "abstract bytearray bytes capsule codec complex dict eval float heaptype_relative import list long object pyos set slice sys tuple unicode vectorcall_limited version file weakref run type build".split()]),
 ("_decimal", "PyInit__decimal", ["Modules/_decimal/_decimal.c"] + ["Modules/_decimal/libmpdec/%s.c" % f for f in
     "basearith constants context convolute crt difradix2 fnt fourstep io mpalloc mpdecimal mpsignal numbertheory sixstep transpose".split()]),
 ("_multiprocessing", "PyInit__multiprocessing", ["Modules/_multiprocessing/multiprocessing.c", "Modules/_multiprocessing/semaphore.c"]),
 # _posixshmem is left out: there is no shm_open (it needs memory that unrelated
 # processes can attach by name, Plan 9's #g, which h9 does not have), and a
 # module whose every call fails with ENOSYS only makes multiprocessing.shared_memory
 # import and then fail. Without it the import fails cleanly, as on other
 # platforms without POSIX shared memory.
 ("_bz2", "PyInit__bz2", ["Modules/_bz2module.c"]),
 ("_lzma", "PyInit__lzma", ["Modules/_lzmamodule.c"]),
 ("_ssl", "PyInit__ssl", ["Modules/_ssl.c"]),
 ("_hashlib", "PyInit__hashlib", ["Modules/_hashopenssl.c"]),
 ("_ctypes", "PyInit__ctypes", ["Modules/_ctypes/%s.c" % f for f in "_ctypes callbacks callproc stgdict cfield".split()]),
 ("termios", "PyInit_termios", ["Modules/termios.c"]),
 ("grp", "PyInit_grp", ["Modules/grpmodule.c"]),
 # imported by asyncio.tools, so "python -m asyncio" needs it; reading another
 # process is not implemented for this platform (upstream: Linux, macOS, Windows)
 ("_remote_debugging", "PyInit__remote_debugging", ["Modules/_remote_debugging_module.c"]),
 ("_sqlite3", "PyInit__sqlite3", ["Modules/_sqlite/" + f + ".c" for f in
     "blob connection cursor microprotocols module prepare_protocol row statement util".split()]),
]
SKIP = set(filter(None, os.environ.get("PY9_SKIP_MODS", "").split(",")))
MODS = [m for m in MODS if m[0] not in SKIP]
MODULES = [s for m in MODS for s in m[2]] + ["Modules/getbuildinfo.c", "Modules/getpath.c", "Modules/main.c", "Modules/gcmodule.c"]
PORT = [os.path.join(OUT, "config.c"), os.path.join(A64, "port", "py9_compat.c"),
        os.path.join(SQLITE, "sqlite3.c")] + [os.path.join(ZLIB, z) for z in
        ("adler32.c","compress.c","crc32.c","deflate.c","infback.c","inffast.c","inflate.c","inftrees.c","trees.c","uncompr.c","zutil.c")]
# bzip2 and liblzma, from the archives unpacked in PYDEPS
BZ2 = os.path.join(PYDEPS, "bzip2-1.0.8")
XZ = os.path.join(PYDEPS, "xz-5.8.1", "src")
import glob as _glob
def _xz(sub, skip=()):
    return [f for f in sorted(_glob.glob(os.path.join(XZ, "liblzma", sub, "*.c"))) if os.path.basename(f) not in skip]
if not SKIP & {"_bz2"}:
    PORT += [os.path.join(BZ2, f) for f in "blocksort.c huffman.c crctable.c randtable.c compress.c decompress.c bzlib.c".split()]
if not SKIP & {"_lzma"}:
    PORT += (_xz("common", ("stream_encoder_mt.c", "stream_decoder_mt.c", "outqueue.c", "hardware_cputhreads.c"))
             + [os.path.join(XZ, "liblzma", "check", f) for f in ("check.c", "crc32_fast.c", "crc64_fast.c", "sha256.c")]
             + _xz("lz") + _xz("lzma", ("fastpos_tablegen.c",)) + [os.path.join(XZ, "liblzma", "rangecoder", "price_table.c")]
             + _xz("delta") + _xz("simple") + [os.path.join(XZ, "common", "tuklib_physmem.c")])
# OpenSSL: static libraries from build-openssl.sh
OSSL = os.path.join(OUTROOT, "openssl")
OSSL_LIBS = [] if SKIP & {"_ssl"} else [os.path.join(OSSL, "libssl.a"), os.path.join(OSSL, "libcrypto.a")]
# libffi, for _ctypes
FFI = os.path.join(PYDEPS, "libffi-3.5.2")
FFI9 = os.path.join(A64, "port", "ffi9")
FFIINC = ["-I", FFI9, "-I", os.path.join(FFI, "include"), "-I", os.path.join(FFI, "src", FFIARCH)]
if not SKIP & {"_ctypes"}:
    PORT += [os.path.join(FFI, "src", f) for f in ("prep_cif.c", "types.c") + FFISRC] + \
            [os.path.join(FFI9, "py9_ffi_closure.c"), os.path.join(FFI9, "py9_ffi_tramp.S")]
XZINC = ["-I", os.path.join(A64, "port", "xzcfg"), "-I", os.path.join(XZ, "common")] + \
        [x for d in "api common check lz rangecoder lzma delta simple".split() for x in ("-I", os.path.join(XZ, "liblzma", d))]
PROGRAM = ["Programs/python.c"]

def gen_config():
    tpl = open(os.path.join(SRC, "Modules", "config.c.in")).read()
    ext = "".join("extern PyObject* %s(void);\n" % m[1] for m in MODS)
    tab = "".join('    {"%s", %s},\n' % (m[0], m[1]) for m in MODS)
    out = tpl.replace("/* -- ADDMODULE MARKER 1 -- */", ext).replace("/* -- ADDMODULE MARKER 2 -- */", tab)
    p = os.path.join(OUT, "config.c")
    if not os.path.exists(p) or open(p).read() != out:
        open(p, "w").write(out)

def q(s): return '"%s"' % s
def flags_for(rel):
    f = flags_for0(rel)
    return f if os.path.isabs(rel) else f + PYINC

def flags_for0(rel):
    if os.path.isabs(rel):
        if rel.endswith("sqlite3.c"):
            return ["-DSQLITE_THREADSAFE=1", "-DSQLITE_OMIT_LOAD_EXTENSION", "-DSQLITE_ENABLE_FTS4",
                    "-DSQLITE_ENABLE_FTS5", "-DSQLITE_ENABLE_JSON1", "-DSQLITE_EXTRA_INIT=py9_sqlite_init", "-DSQLITE_OMIT_WAL", "-w"]
        if rel.startswith(ZLIB): return ["-w"]
        if rel.startswith(BZ2): return ["-w"]
        if (rel.startswith(FFI) or rel.startswith(FFI9)) and rel.endswith(".S"):
            return ["-w", "-DHAVE_CONFIG_H"] + FFIINC
        if rel.startswith(FFI) or rel.startswith(FFI9):
            return ["-w", "-std=gnu11", "-DHAVE_CONFIG_H", "-include", "sys/types.h", "-Dalloca=__builtin_alloca"] + FFIINC
        if rel.startswith(XZ): return ["-w", "-std=gnu11", "-DHAVE_CONFIG_H"] + XZINC
        return CORE + PYINC
    if rel == "Modules/getpath.c":
        return CORE + ['-DPY9_KEEP_PATHS', '-DPYTHONPATH=""', "-DPREFIX=" + q(PREFIX), "-DEXEC_PREFIX=" + q(PREFIX),
                       '-DVERSION="3.14"', '-DVPATH=""', '-DPLATLIBDIR="lib"', '-DPYTHONFRAMEWORK=""']
    if rel == "Python/sysmodule.c": return CORE + ['-DABIFLAGS=""']
    if rel == "Python/getplatform.c": return CORE + ['-DPLATFORM="plan9"']
    if rel.startswith("Modules/expat/"):
        return BUILTIN + ["-I", os.path.join(SRC, "Modules", "expat"), "-DHAVE_EXPAT_CONFIG_H", "-DXML_POOR_ENTROPY", "-DUSE_PYEXPAT_CAPI"]
    if rel in ("Modules/pyexpat.c", "Modules/_elementtree.c"):
        return BUILTIN + ["-I", os.path.join(SRC, "Modules", "expat")]
    if rel.startswith("Modules/_testcapi") or rel.startswith("Modules/_testlimitedcapi") or rel.startswith("Modules/_testbuffer"): return []
    if rel.startswith("Modules/_decimal/"):
        return BUILTIN + ["-I", os.path.join(SRC, "Modules", "_decimal", "libmpdec"), "-DCONFIG_64=1", "-DANSI=1", "-DHAVE_UINT128_T=1"]
    if rel.startswith("Modules/_multiprocessing/"):
        return BUILTIN + ["-I", os.path.join(SRC, "Modules", "_multiprocessing"), "-DHAVE_SEM_OPEN=1", "-DHAVE_SEM_TIMEDWAIT=1", "-DHAVE_SHM_OPEN=1", "-DHAVE_SHM_UNLINK=1", "-DHAVE_SYS_MMAN_H=1"]
    if rel in ("Modules/_ssl.c", "Modules/_hashopenssl.c"):
        return BUILTIN + ["-I", os.path.join(OSSL, "include"), "-I", os.path.join(PYDEPS, "openssl-3.0.18", "include")]
    if rel.startswith("Modules/_ctypes/"):
        return BUILTIN + FFIINC + ["-DHAVE_FFI_PREP_CIF_VAR=1", "-DHAVE_FFI_PREP_CLOSURE_LOC=1", "-DHAVE_FFI_CLOSURE_ALLOC=1", "-Dalloca=__builtin_alloca",
                                   "-I", os.path.join(SRC, "Modules", "_ctypes")]
    if rel == "Modules/_bz2module.c": return BUILTIN + ["-I", BZ2]
    if rel == "Modules/_lzmamodule.c": return BUILTIN + ["-I", os.path.join(XZ, "liblzma", "api")]
    if rel.startswith("Modules/_io/"): return BUILTIN + ["-I", os.path.join(SRC, "Modules", "_io")]
    if rel == "Modules/zlibmodule.c": return BUILTIN + ["-I", ZLIB]
    if rel.startswith("Modules/_sqlite/"): return BUILTIN + ["-I", SQLITE, "-I", os.path.join(SRC, "Modules", "_sqlite")]
    if rel.startswith(HACL) or rel in ("Modules/md5module.c", "Modules/sha1module.c", "Modules/sha2module.c",
                                       "Modules/sha3module.c", "Modules/blake2module.c", "Modules/hmacmodule.c"):
        return BUILTIN + ["-I", os.path.join(SRC, "Modules", "_hacl"), "-I", os.path.join(SRC, "Modules", "_hacl", "include"),
                          "-D_BSD_SOURCE", "-D_DEFAULT_SOURCE"]
    if rel.startswith("Modules/") and rel not in ("Modules/getbuildinfo.c", "Modules/main.c", "Modules/gcmodule.c",
            "Modules/posixmodule.c", "Modules/signalmodule.c", "Modules/_threadmodule.c", "Modules/atexitmodule.c",
            "Modules/_tracemalloc.c", "Modules/faulthandler.c"):
        return BUILTIN
    return CORE

def obj_path(path):
    if os.path.isabs(path) and path.startswith(PYDEPS + os.sep):
        rel = os.path.relpath(path, PYDEPS)      # many files there share a base name
    else:
        rel = os.path.relpath(path, SRC) if not os.path.isabs(path) or path.startswith(SRC + os.sep) else os.path.basename(path)
    return os.path.join(OBJ, re.sub(r"[/]", "__", rel) + ".o")

verbose = "-v" in sys.argv
STAMPS = [os.path.join(A64, "pycfg", "pyconfig.h"), os.path.join(AGENT9, "python9", "port", "cc9", "pyconfig.h")]
PORTDIR = os.path.join(A64, "port")
def newest_cfg():
    t = max(os.path.getmtime(p) for p in STAMPS)
    for f in os.listdir(PORTDIR):
        t = max(t, os.path.getmtime(os.path.join(PORTDIR, f)))
    return t

def compile_one(rel):
    src = rel if os.path.isabs(rel) else os.path.join(SRC, rel)
    obj = obj_path(rel)
    if os.path.exists(obj) and os.path.getmtime(obj) > max(os.path.getmtime(src), CFGT):
        return None
    cmd = [os.path.join(LLVM, "clang"), *CFLAGS, *flags_for(rel), "-c", src, "-o", obj]
    if verbose: print(" ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        return (rel, p.stderr)
    return None

def gen_symtab(elf):
    """A sorted table of the program's global symbols (the Python C API and the
    C library and maths functions), for dlsym: ctypes.pythonapi and CDLL(None)."""
    nm = subprocess.run([os.path.join(LLVM, "llvm-nm"), "--defined-only", "--extern-only", elf],
                        capture_output=True, text=True, check=True).stdout
    libsyms = set()
    for lib in RTLIBS:
        out = subprocess.run([os.path.join(LLVM, "llvm-nm"), "--defined-only", "--extern-only", lib],
                             capture_output=True, text=True).stdout
        libsyms |= {l.split()[-1] for l in out.splitlines() if len(l.split()) == 3}
    names = []
    for l in nm.splitlines():
        f = l.split()
        if len(f) != 3 or f[1] not in "TDBRW": continue
        n = f[2]
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n): continue
        if re.match(r"_?Py", n) or (n in libsyms and not re.match(r"n9_|cc9_|__n9|py9_", n)):
            names.append(n)
    names = sorted(set(names))          # byte order, as strcmp
    c = os.path.join(OUT, "py9_symtab.c")
    with open(c, "w") as f:
        f.write("/* generated by build_py314.py: the program's own symbols, for dlsym */\n")
        for i, n in enumerate(names): f.write('extern char s%d[] __asm__("%s");\n' % (i, n))
        f.write("static const struct { const char *name; void *addr; } tab[] = {\n")
        for i, n in enumerate(names): f.write('{"%s", s%d},\n' % (n, i))
        f.write("};\nint strcmp(const char *, const char *);\n"
                "void *cc9_dlsym_hook(const char *name) {\n"
                "    int lo = 0, hi = (int)(sizeof tab / sizeof tab[0]) - 1;\n"
                "    while (lo <= hi) { int mid = (lo + hi) / 2, c = strcmp(name, tab[mid].name);\n"
                "        if (c == 0) return tab[mid].addr; if (c < 0) hi = mid - 1; else lo = mid + 1; }\n"
                "    return 0;\n}\n")
    o = os.path.join(OBJ, "py9_symtab.o")
    subprocess.check_call([os.path.join(LLVM, "clang"), *[x for x in CFLAGS if not x.startswith("-Werror")], "-w", "-c", c, "-o", o])
    print("symbol table:", len(names), "names")
    return o

def main():
    global CFGT
    os.makedirs(OBJ, exist_ok=True)
    gen_config()
    CFGT = newest_cfg()
    tus = PARSER + OBJECTS + PYTHON + MODULES + PROGRAM + PORT
    print(f"{len(tus)} TUs")
    fails = []
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as ex:
        for r in ex.map(compile_one, tus):
            if r: fails.append(r)
    if fails:
        for rel, err in fails[:(999 if "-k" in sys.argv else 6)]:
            errs = [l for l in err.splitlines() if "error" in l]
            print(f"\n=== FAIL {rel} ===\n" + "\n".join(errs[:12])[:2500])
        print(f"\n{len(fails)}/{len(tus)} TUs failed")
        sys.exit(1)
    print("compile OK; linking")
    elf = os.path.join(OUT, "python.elf"); aout = os.path.join(OUT, "python.aout")
    cmd = [*LLD, "-o", elf, *[obj_path(t) for t in tus], "--start-group", *OSSL_LIBS,
           *RTLIBS, "--end-group", "-T", LDSCRIPT, "-static", "-nostdlib"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        und = sorted(set(re.findall(r"undefined symbol: (\S+)", p.stderr)))
        print("undefined:", " ".join(und)); print(p.stderr[:3000]); sys.exit(1)
    if not SKIP & {"_ctypes"}:
        symo = gen_symtab(elf)
        cmd.insert(cmd.index("--start-group"), symo)
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode: print(p.stderr[:3000]); sys.exit(1)
    subprocess.check_call(["python3", os.path.join(CC9, "host", "elf2aout.py"), elf, aout])
    os.chmod(aout, 0o755)   # APE sh refuses to run a file without the execute bit (exit 126)
    print("->", aout, os.path.getsize(aout), "bytes")

if __name__ == "__main__":
    main()

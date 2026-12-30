/* Force-included (-include) into every CPython 3.14 translation unit of the
 * Plan 9 arm64 build: declarations 3.14 assumes any POSIX system has and the
 * cc9 runtime headers do not provide. Implementations are in py9_compat.c. */
#ifndef PY9_PORT_H
#define PY9_PORT_H
#include <sys/types.h>
#include <sys/select.h>
#include <unistd.h>
#include <time.h>

int pause(void);

/* os.times(): tick = 1 ms, from /dev/cputime */
struct tms { clock_t tms_utime, tms_stime, tms_cutime, tms_cstime; };
clock_t times(struct tms *);
#undef _SC_CLK_TCK
#ifndef HZ
#define HZ 1000
#endif

/* asyncio reads os.sysconf('SC_IOV_MAX') at import; the runtime has no such name. */
#ifndef _SC_IOV_MAX
#define _SC_IOV_MAX 9060
#endif
#include <sys/resource.h>
#ifndef RLIM_NLIMITS
#define RLIM_NLIMITS 16   /* resource.c bounds-checks against it */
#endif
/* _testcapi uses these; the runtime has no thread cancellation, so the handler
 * can only ever run from pop(1). */
#include <pthread.h>
#ifndef pthread_cleanup_push
#define pthread_cleanup_push(fn, arg) do { void (*py9_cl_fn)(void *) = (fn); void *py9_cl_arg = (arg);
#define pthread_cleanup_pop(run) if (run) py9_cl_fn(py9_cl_arg); } while (0)
#endif
/* The runtime has no UNIX-domain sockets (socket(AF_UNIX) fails EAFNOSUPPORT), so
 * the socket module must not advertise them: code and tests check
 * hasattr(socket, "AF_UNIX"). socketpair() still works (pipe-backed). */
#include <sys/socket.h>
#undef AF_UNIX
#undef AF_LOCAL
#undef PF_UNIX
#undef PF_LOCAL
/* ...and descriptors cannot be passed over a socket (sendmsg refuses ancillary
 * data), so SCM_RIGHTS must not be advertised either: multiprocessing reads it
 * as "the forkserver start method works" and makes that the default. */
#undef SCM_RIGHTS
/* additions for _decimal, termios and grp */
#ifndef isascii
#define isascii(c) (((c) & ~0x7f) == 0)
#endif
#include <termios.h>
#ifndef B0
#define B0 0
#define B50 50
#define B75 75
#define B110 110
#define B134 134
#define B150 150
#define B200 200
#define B300 300
#endif
#ifndef B600
#define B600 600
#define B1200 1200
#define B1800 1800
#define B2400 2400
#define B4800 4800
#define B9600 9600
#define B19200 19200
#define B38400 38400
#endif
/* Linux values for the flags the runtime's termios.h leaves out */
#ifndef IXANY
#define IXANY 04000
#endif
#ifndef PARODD
#define PARODD 01000
#endif
#ifndef CLOCAL
#define CLOCAL 04000
#endif
#ifndef CS5
#define CS5 0000
#define CS6 0020
#define CS7 0040
#endif
#ifndef TOSTOP
#define TOSTOP 0400
#endif
#ifndef TCIFLUSH
#define TCIFLUSH 0
#define TCOFLUSH 1
#define TCIOFLUSH 2
#endif
#ifndef TCOOFF
#define TCOOFF 0
#define TCOON 1
#define TCIOFF 2
#define TCION 3
#endif
speed_t cfgetispeed(const struct termios *);
speed_t cfgetospeed(const struct termios *);
int tcsendbreak(int, int);
int tcflow(int, int);
#include <grp.h>
#ifndef _SC_GETGR_R_SIZE_MAX
#define _SC_GETGR_R_SIZE_MAX 69
#endif
void setgrent(void);
void endgrent(void);
struct group *getgrent(void);
int getgrnam_r(const char *, struct group *, char *, size_t, struct group **);
/* named semaphores (py9_compat.c): slots in a segment shared across fork */
#include <semaphore.h>
#ifndef SEM_FAILED
#define SEM_FAILED ((sem_t *)0)
#endif
#ifndef SEM_VALUE_MAX
#define SEM_VALUE_MAX 0x7fffffff
#endif
sem_t *sem_open(const char *, int, ...);
int sem_close(sem_t *);
int sem_unlink(const char *);
long py9_sysconf(int);
#define sysconf py9_sysconf
#endif

/* sysconf(_SC_OPEN_MAX): the runtime answers it (posix_llvm.c), its header lacks the name */
#ifndef _SC_OPEN_MAX
#define _SC_OPEN_MAX 4
#endif

/* threading.stack_size(): the runtime honours pthread_attr_setstacksize, its
 * header does not announce it */
#ifndef _POSIX_THREAD_ATTR_STACKSIZE
#define _POSIX_THREAD_ATTR_STACKSIZE 200809L
#endif

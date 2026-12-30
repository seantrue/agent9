/* cc9_compat.c — the few libc gaps CPython needs that cc9's runtime doesn't
 * cover. Port-local; promote into cc9/runtime if another port wants them. */

#include <stdio.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

/* CPython's bootstrap_hash falls back getrandom -> getentropy -> /dev/urandom;
 * Plan 9 has /dev/random only, so provide getentropy over it. */
int
getentropy(void *buf, unsigned long len)
{
	char *p = buf;
	int fd, n;

	if (len > 256) {
		errno = EIO;
		return -1;
	}
	fd = open("/dev/random", O_RDONLY);
	if (fd < 0)
		return -1;
	while (len > 0) {
		n = read(fd, p, len);
		if (n <= 0) {
			close(fd);
			errno = EIO;
			return -1;
		}
		p += n;
		len -= n;
	}
	close(fd);
	return 0;
}

/* ---- CPython 3.14 additions (see py9_port.h) ---- */
#include "py9_port.h"
#include <stdlib.h>

/* pause() is in the runtime (posix_llvm.c), with the rest of the signal calls */

/* /dev/cputime: six 12-byte decimal fields in ms: utime stime rtime cutime cstime */
clock_t
times(struct tms *t)
{
	char b[6*12 + 1];
	long v[5] = {0, 0, 0, 0, 0};
	int fd, n, i;

	fd = open("/dev/cputime", O_RDONLY);
	if (fd >= 0) {
		n = read(fd, b, sizeof b - 1);
		close(fd);
		if (n < 0)
			return (clock_t)-1;
		b[n] = 0;
		for (i = 0; i < 5 && i*12 < n; i++)
			v[i] = strtol(b + i*12, 0, 10);
	} else {
		/* h9 has no /dev/cputime: the same five numbers follow the name, user
		 * and state (28+28+12 bytes) in /proc/<pid>/status */
		char path[40], s[256];
		extern int cc9_proc_pid(void);
		snprintf(path, sizeof path, "/proc/%d/status", cc9_proc_pid());
		fd = open(path, O_RDONLY);
		if (fd < 0)
			return (clock_t)-1;
		n = read(fd, s, sizeof s - 1);
		close(fd);
		if (n < 68 + 5*12)
			return (clock_t)-1;
		s[n] = 0;
		for (i = 0; i < 5; i++)
			v[i] = strtol(s + 68 + i*12, 0, 10);
	}
	if (t) {
		t->tms_utime = v[0]; t->tms_stime = v[1];
		t->tms_cutime = v[3]; t->tms_cstime = v[4];
	}
	return (clock_t)v[2];
}

#undef sysconf
long
py9_sysconf(int name)
{
	if (name == _SC_IOV_MAX)
		return 1024;
	return sysconf(name);
}

/* SQLite uses its ordinary "unix" VFS: the runtime's fcntl() record locks are
 * real now (fs.c). (It used to be switched to "unix-none", which does no
 * locking at all.) The write-ahead log is left out of the build
 * (SQLITE_OMIT_WAL): it needs memory shared between processes through a
 * mapped file, which Plan 9 cannot give, and two processes would each see a
 * private copy of the index. */
int py9_sqlite_init(const char *unused) {
	(void)unused;
	return 0;
}

/* ---- termios and grp: what the runtime leaves out ---- */
#include <termios.h>
#include <grp.h>
#include <errno.h>
speed_t cfgetispeed(const struct termios *t) { return t->c_ispeed; }
speed_t cfgetospeed(const struct termios *t) { return t->c_ospeed; }
/* the console has no break and no flow control */
int tcsendbreak(int fd, int d) { (void)fd; (void)d; errno = ENOTTY; return -1; }
int tcflow(int fd, int a) { (void)fd; (void)a; errno = ENOTTY; return -1; }
/* the group database (one entry, the user's own) is the runtime's */

/* ---- named semaphores, for multiprocessing ----
 * The runtime's sem_t is a Plan 9 kernel semaphore word (semacquire and
 * semrelease on its address), and a segment of the "shared" class keeps the
 * same pages in a forked child. So a named semaphore is a slot in such a
 * segment: the creator and every process forked from it afterwards operate on
 * the same word. The segment also stays attached across exec, so a program
 * started by a descendant finds the table again and can open a semaphore by
 * name: multiprocessing's "fork" and "spawn" start methods both work. A
 * process that does not descend from the creator cannot (there is no
 * system-wide name space).
 *
 * A slot is given back when its creator has closed it and it is unlinked;
 * a descendant's close only drops that process's use, as in POSIX. */
#include <stdio.h>
#include <stdlib.h>
#include <semaphore.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
extern void *n9_segattach(unsigned long attr, const char *cls, void *va, unsigned long len);
extern long n9_semrelease(int *, int);
extern int cc9_proc_pid(void);
#define PY9_NSEM 4096      /* 256 KB: h9 charges the segment to every process that inherits it */
struct py9_sem { sem_t s; int state; int owner; char name[52]; };   /* 64 bytes */
enum { PY9_SEM_FREE = 0, PY9_SEM_OPEN = 1, PY9_SEM_CLOSED = 2 };   /* closed by its creator */
static struct py9_sem *py9_sems;      /* slot 0 is the table's lock */

/* The table outlives exec: a segment that is not SG_CEXEC stays attached, at
 * the same address, in the program that exec starts. The new program (a
 * multiprocessing "spawn" child, which is this same interpreter) has lost the
 * pointer with the rest of its memory, so it looks in /proc/<pid>/segment for
 * a shared segment of the table's size that carries the table's mark. */
#define PY9_SEM_MAGIC "py9-semaphore-table-1"
extern long n9_open(const char *, int);
extern long n9_pread(int, void *, long, long long);
extern long n9_close(int);
static struct py9_sem *py9_sem_find(void) {
    char path[48], buf[4096];
    snprintf(path, sizeof path, "/proc/%d/segment", cc9_proc_pid());
    int fd = (int)n9_open(path, 0);
    if (fd < 0) return 0;
    long n = n9_pread(fd, buf, sizeof buf - 1, 0);
    n9_close(fd);
    if (n <= 0) return 0;
    buf[n] = 0;
    for (char *l = buf; l && *l; ) {
        char *nl = strchr(l, '\n');
        if (nl) *nl = 0;
        if (strncmp(l, "Shared", 6) == 0) {
            char *q = l + 6;
            while (*q && !((*q >= '0' && *q <= '9') || (*q >= 'a' && *q <= 'f'))) q++;
            unsigned long base = strtoul(q, &q, 16), top = strtoul(q, &q, 16);
            if (base && top - base == PY9_NSEM * sizeof(struct py9_sem)) {
                struct py9_sem *t = (struct py9_sem *)base;
                if (strcmp(t[0].name, PY9_SEM_MAGIC) == 0) return t;
            }
        }
        l = nl ? nl + 1 : 0;
    }
    return 0;
}
static int py9_sem_table(void) {
    if (py9_sems) return 0;
    if ((py9_sems = py9_sem_find()) != 0) return 0;
    void *p = n9_segattach(0, "shared", 0, PY9_NSEM * sizeof(struct py9_sem));
    if (p == (void *)-1 || p == 0) { errno = ENOMEM; return -1; }
    py9_sems = p;                     /* fresh pages are zero */
    sem_init(&py9_sems[0].s, 1, 1);
    strcpy(py9_sems[0].name, PY9_SEM_MAGIC);
    py9_sems[0].state = PY9_SEM_OPEN;
    return 0;
}
static void py9_sem_lock(void) { while (sem_wait(&py9_sems[0].s) < 0) ; }
static void py9_sem_unlock(void) { sem_post(&py9_sems[0].s); }

sem_t *sem_open(const char *name, int oflag, ...) {
    unsigned value = 0;
    if (oflag & O_CREAT) {
        va_list ap; va_start(ap, oflag);
        (void)va_arg(ap, int);        /* mode */
        value = va_arg(ap, unsigned);
        va_end(ap);
    }
    if (!name || strlen(name) >= sizeof py9_sems[0].name) { errno = ENAMETOOLONG; return SEM_FAILED; }
    if (py9_sem_table() < 0) return SEM_FAILED;
    py9_sem_lock();
    int free_slot = 0;
    for (int i = 1; i < PY9_NSEM; i++) {
        struct py9_sem *e = &py9_sems[i];
        if (e->state == PY9_SEM_FREE) { if (!free_slot) free_slot = i; continue; }
        if (e->name[0] && strcmp(e->name, name) == 0) {
            py9_sem_unlock();
            if ((oflag & O_CREAT) && (oflag & O_EXCL)) { errno = EEXIST; return SEM_FAILED; }
            return &e->s;
        }
    }
    if (!(oflag & O_CREAT)) { py9_sem_unlock(); errno = ENOENT; return SEM_FAILED; }
    if (!free_slot) { py9_sem_unlock(); errno = ENOSPC; return SEM_FAILED; }
    struct py9_sem *e = &py9_sems[free_slot];
    sem_init(&e->s, 1, value);
    e->owner = cc9_proc_pid();
    strcpy(e->name, name);
    e->state = PY9_SEM_OPEN;
    py9_sem_unlock();
    return &e->s;
}

int sem_close(sem_t *s) {
    struct py9_sem *e = (struct py9_sem *)s;
    if (!py9_sems || e <= py9_sems || e >= py9_sems + PY9_NSEM) { errno = EINVAL; return -1; }
    py9_sem_lock();
    if (e->state == PY9_SEM_OPEN && e->owner == cc9_proc_pid())
        e->state = e->name[0] ? PY9_SEM_CLOSED : PY9_SEM_FREE;
    py9_sem_unlock();
    return 0;
}

int sem_unlink(const char *name) {
    if (!name || !*name || py9_sem_table() < 0) { errno = ENOENT; return -1; }
    py9_sem_lock();
    for (int i = 1; i < PY9_NSEM; i++) {
        struct py9_sem *e = &py9_sems[i];
        if (e->state != PY9_SEM_FREE && strcmp(e->name, name) == 0) {
            e->name[0] = 0;
            if (e->state == PY9_SEM_CLOSED) e->state = PY9_SEM_FREE;
            py9_sem_unlock();
            return 0;
        }
    }
    py9_sem_unlock();
    errno = ENOENT;
    return -1;
}

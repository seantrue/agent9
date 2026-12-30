/* Closure allocation for libffi on Plan 9 (arm64 and amd64), in place of libffi's
 * closures.c and tramp.c: closures come from malloc and their entry points
 * from the trampoline table in py9_ffi_tramp.S (32 bytes each). */
#include <stdlib.h>
#include <pthread.h>
#include <fficonfig.h>
#include <ffi.h>
#include <ffi_common.h>
#include <tramp.h>
#define PY9_FFI_NTRAMP 4096
extern char py9_ffi_tramps[];
struct py9_ffi_slot { void *closure; void *target; };
struct py9_ffi_slot py9_ffi_slots[PY9_FFI_NTRAMP];
static unsigned char used[PY9_FFI_NTRAMP];
static int next_free;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

int ffi_tramp_is_supported(void) { return 1; }
void *ffi_tramp_alloc(int flags) {
    (void)flags;
    void *t = 0;
    pthread_mutex_lock(&lock);
    for (int n = 0; n < PY9_FFI_NTRAMP; n++) {
        int i = (next_free + n) % PY9_FFI_NTRAMP;
        if (!used[i]) { used[i] = 1; next_free = i + 1; t = py9_ffi_tramps + 32 * i; break; }
    }
    pthread_mutex_unlock(&lock);
    return t;
}
static int tramp_index(void *t) { return (int)(((char *)t - py9_ffi_tramps) / 32); }
/* libffi's names: "data" is the function to enter, "code" what it is handed */
void ffi_tramp_set_parms(void *tramp, void *data, void *code) {
    struct py9_ffi_slot *s = &py9_ffi_slots[tramp_index(tramp)];
    s->closure = code; s->target = data;
}
void *ffi_tramp_get_addr(void *tramp) { return tramp; }
void ffi_tramp_free(void *tramp) {
    pthread_mutex_lock(&lock);
    used[tramp_index(tramp)] = 0;
    pthread_mutex_unlock(&lock);
}

void *ffi_closure_alloc(size_t size, void **code) {
    if (!code) return 0;
    ffi_closure *c = malloc(size < sizeof(ffi_closure) ? sizeof(ffi_closure) : size);
    if (!c) return 0;
    c->ftramp = ffi_tramp_alloc(0);
    if (!c->ftramp) { free(c); return 0; }     /* all 4096 trampolines in use */
    *code = c->ftramp;
    return c;
}
void ffi_closure_free(void *p) {
    if (!p) return;
    ffi_tramp_free(((ffi_closure *)p)->ftramp);
    free(p);
}
int ffi_tramp_is_present(void *closure) { (void)closure; return 1; }
void *ffi_data_to_code_pointer(void *data) { return ((ffi_closure *)data)->ftramp; }
/* libffi's dynamic-trampoline path, never taken here, still names this */
void __clear_cache(void *a, void *b) { (void)a; (void)b; }

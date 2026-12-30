/* Force-included in every OpenSSL translation unit built for Plan 9 arm64:
 * what the cc9 runtime's headers leave out. */
#ifndef PY9_OPENSSL9_H
#define PY9_OPENSSL9_H
/* entropy: Plan 9's /dev/random (there is no /dev/urandom) */
#define DEVRANDOM "/dev/random"
/* no syslog on Plan 9 */
#define NO_SYSLOG 1
#endif

#ifndef A90_GLIBC_COMPAT_H
#define A90_GLIBC_COMPAT_H
/*
 * Force pre-2.34 symbol versions so the companion loads on the A90
 * target's glibc (typically 2.17–2.24). Without this, the Ubuntu 24.04
 * cross-compiler emits @GLIBC_2.34 references for symbols that were
 * moved from libdl/libpthread into libc in 2.34.
 */
#if defined(A90_INTERPOSE) && defined(__arm__)
__asm__(".symver dlsym,dlsym@GLIBC_2.4");
__asm__(".symver dladdr,dladdr@GLIBC_2.4");
__asm__(".symver pthread_create,pthread_create@GLIBC_2.4");
__asm__(".symver pthread_once,pthread_once@GLIBC_2.4");
__asm__(".symver pthread_mutex_timedlock,pthread_mutex_timedlock@GLIBC_2.4");
#endif
#endif

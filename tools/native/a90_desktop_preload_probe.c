/* Run only under the verified factory loader, not on the vehicle. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
typedef int (*Take)(pthread_mutex_t *, unsigned long, unsigned long);
int main(void)
{
    const char *name = "_ZN12CAKSemaphore18SemaphoreMutexTakeER15pthread_mutex_tmm";
    void *factory = dlopen("libhmi_event_handler.so.25", RTLD_NOW | RTLD_NOLOAD);
    if (!factory) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    Take original = (Take)dlsym(factory, name);
    Take hooked = (Take)dlsym(RTLD_DEFAULT, name);
    Dl_info info;
    if (!original || !hooked || original == hooked ||
        !dladdr((void *)hooked, &info) ||
        !strstr(info.dli_fname, "liba90_desktop_owner")) return 2;
    pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
    if (hooked(&mutex, 0, 0) != 0) return 3;
    if (pthread_mutex_trylock(&mutex) == 0) return 4;
    if (pthread_mutex_unlock(&mutex) != 0) return 5;
    if (pthread_mutex_destroy(&mutex) != 0) return 6;
    puts("PASS: interposed semaphore delegates to factory and acquires mutex");
    return 0;
}

/* Run only under the verified factory loader, not on the vehicle. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
typedef int (*Take)(pthread_mutex_t *, unsigned long, unsigned long);
typedef void *(*Receive)(void *, unsigned long, unsigned long);
static pthread_barrier_t held;

/* Holds the notification mutex for 100 ms so factory blocking is measurable. */
static void *hold_notification(void *mutex)
{
    struct timespec hold = {0, 100000000};
    if (pthread_mutex_lock(mutex)) return mutex;
    pthread_barrier_wait(&held);
    nanosleep(&hold, NULL);
    return pthread_mutex_unlock(mutex) ? mutex : NULL;
}

/* A companion built for another executable must leave the receive factory. */
static int rejected_receive_blocks(Receive scoped)
{
    union { uint32_t align; unsigned char bytes[128]; } transport = {0};
    transport.bytes[4] = 1;
    pthread_mutex_t *queue = (pthread_mutex_t *)(transport.bytes + 0x0c);
    pthread_mutex_t *notification = (pthread_mutex_t *)(transport.bytes + 0x24);
    uint32_t head = (uint32_t)(uintptr_t)(transport.bytes + 108);
    memcpy(transport.bytes + 108, &head, sizeof(head));
    memcpy(transport.bytes + 112, &head, sizeof(head));
    pthread_t holder;
    void *held_result;
    struct timespec start, end;
    if (pthread_mutex_init(queue, NULL) || pthread_mutex_init(notification, NULL) ||
        pthread_barrier_init(&held, NULL, 2) ||
        pthread_create(&holder, NULL, hold_notification, notification)) return 40;
    pthread_barrier_wait(&held);
    if (clock_gettime(CLOCK_MONOTONIC, &start)) return 41;
    if (scoped(transport.bytes, 0, 0) != NULL) return 42;
    if (clock_gettime(CLOCK_MONOTONIC, &end)) return 43;
    if (pthread_join(holder, &held_result) || held_result) return 44;
    int64_t elapsed = (int64_t)(end.tv_sec - start.tv_sec) * 1000000000 +
                      end.tv_nsec - start.tv_nsec;
    /* The scoped path would have returned after about 20 ms. */
    if (elapsed < 90000000 || elapsed > 1000000000) return 45;
    if (pthread_mutex_trylock(notification) == 0) return 46;
    if (pthread_mutex_unlock(notification) || pthread_mutex_destroy(notification) ||
        pthread_mutex_destroy(queue) || pthread_barrier_destroy(&held)) return 47;
    printf("PASS: rejected executable keeps factory notification blocking (%lld ns)\n",
           (long long)elapsed);
    return 0;
}

/* Inactive transport: an unrelated caller must retain factory behaviour. */
static int unrelated_receive(void *factory, Receive receive)
{
    union { uint32_t align; unsigned char bytes[128]; } transport = {0};
    transport.bytes[5] = 1;
    Receive original_receive = (Receive)dlsym(factory, "_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
    if (!original_receive || original_receive == receive) return 20;
    if (receive(transport.bytes, 0, 0) != original_receive(transport.bytes, 0, 0)) return 21;
    puts("PASS: unrelated receive caller retains factory return value");
    return 0;
}

int main(int argc, char **argv)
{
    int accepted = argc == 2 && !strcmp(argv[1], "accepted");
    if (argc != 2 || (!accepted && strcmp(argv[1], "rejected"))) {
        fprintf(stderr, "usage: %s accepted|rejected\n", argv[0]);
        return 64;
    }
    typedef int (*Accepted)(void);
    Accepted companion_accepted = (Accepted)dlsym(RTLD_DEFAULT, "a90_desktop_companion_accepted");
    if (!companion_accepted || companion_accepted() != accepted) return 30;
    printf("PASS: executable guard %s this process\n", accepted ? "accepts" : "rejects");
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
    Receive scoped = (Receive)dlsym(RTLD_DEFAULT, "a90_desktop_receive");
    Receive receive = (Receive)dlsym(RTLD_DEFAULT, "_ZN19C_HMI_BaseTransport12GetEHMessageEmm");
    if (!scoped || !receive || sizeof(pthread_mutex_t) != 24) return 7;
    if (!accepted) {
        int status = rejected_receive_blocks(scoped);
        return status ? status : unrelated_receive(factory, receive);
    }
    union { uint32_t align; unsigned char bytes[128]; } transport = {0};
    transport.bytes[4] = 1;
    pthread_mutex_t *notification = (pthread_mutex_t *)(transport.bytes + 0x24);
    if (pthread_mutex_init(notification, NULL) || pthread_mutex_lock(notification)) return 8;
    struct timespec start, end;
    if (clock_gettime(CLOCK_MONOTONIC, &start)) return 9;
    if (scoped(transport.bytes, 0, 0) != NULL) return 10;
    if (clock_gettime(CLOCK_MONOTONIC, &end)) return 11;
    int64_t elapsed = (int64_t)(end.tv_sec - start.tv_sec) * 1000000000 +
                      end.tv_nsec - start.tv_nsec;
    if (elapsed < 19000000 || elapsed > 1000000000) return 12;
    if (pthread_mutex_unlock(notification)) return 13;
    printf("PASS: scoped factory receive timeout (%lld ns)\n", (long long)elapsed);
    /* Active transport, empty intrusive list, available notification. */
    pthread_mutex_t *queue = (pthread_mutex_t *)(transport.bytes + 0x0c);
    if (pthread_mutex_init(queue, NULL)) return 14;
    uint32_t head = (uint32_t)(uintptr_t)(transport.bytes + 108);
    memcpy(transport.bytes + 108, &head, sizeof(head));
    memcpy(transport.bytes + 112, &head, sizeof(head));
    if (scoped(transport.bytes, 0, 0) != NULL) return 15;
    if (pthread_mutex_trylock(queue) != 0) return 16;
    if (pthread_mutex_unlock(queue) || pthread_mutex_destroy(queue)) return 17;
    /* Factory consumes the notification when the queue is empty. */
    if (pthread_mutex_trylock(notification) == 0) return 18;
    if (pthread_mutex_unlock(notification) || pthread_mutex_destroy(notification)) return 19;
    puts("PASS: empty factory queue preserves notification and queue mutex semantics");
    return unrelated_receive(factory, receive);
}

#ifndef A90_FACTORY_BRIDGE_H
#define A90_FACTORY_BRIDGE_H
#include <stdint.h>

/* Offline companion. These five entry points replace only the corresponding
 * imports of the hash-verified A90 streaming library. */
int a90_factory_link_filtered(void *source, void *parser, void *caps);
void *a90_factory_queue_pop(void *queue);
void *a90_factory_queue_try_pop(void *queue);
void a90_factory_queue_push(void *queue, void *ticket);
void a90_factory_object_unref(void *object);

/* One in-flight request. Zero means admission refused. Acknowledgement must
 * be collected before playback. Pending=0, applied=1, rejected=-1,
 * unknown/already collected=-2. The caller must not wait on the worker. */
uint32_t a90_bridge_submit(unsigned profile);
int a90_bridge_take(uint32_t id);

/* bcm_aap-only explicit operations. Original Play import is redirected to
 * this control entry; all its call sites explicitly supply the operation.
 * 0=play, 1=accept small, 2=accept wide, 3=reject, 4=reset, 5=check,
 * 6=check desktop readiness for wide registration.
 * Returns 1 on success, 0 on rejection. */
int a90_aap_control(unsigned op);
int a90_aap_push(unsigned char *data, unsigned length);
void a90_aap_stop(void);

/* Nonblocking, non-reentrant observer on the serialized producer thread. */
int a90_bridge_set_completion_observer(int (*observer)(uint32_t, unsigned, int));

int a90_bridge_set_observers(int (*submit)(uint32_t, unsigned),
                             int (*complete)(uint32_t, unsigned, int),
                             void (*revoke)(void));

#ifdef A90_INTERPOSE
void a90_bridge_resolve(void);
void a90_bridge_on_admit(void (*cb)(void));
int a90_bridge_admitted(void);
#endif
#endif
